import asyncio
import os
import json
import struct
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from starlette.websockets import WebSocketState
from dotenv import load_dotenv

from google import genai
from google.genai import types
from google.genai.types import (
    LiveConnectConfig,
    SpeechConfig,
    VoiceConfig,
    PrebuiltVoiceConfig,
    Tool,
    FunctionDeclaration,
)

import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from final_backend import rag_system

load_dotenv()


def pcm_to_wav(
    pcm_data: bytes,
    sample_rate: int = 24000,
    channels: int = 1,
    bits_per_sample: int = 16,
) -> bytes:
    data_size = len(pcm_data)
    byte_rate = sample_rate * channels * bits_per_sample // 8
    block_align = channels * bits_per_sample // 8
    hdr = bytearray()
    hdr.extend(b'RIFF')
    hdr.extend(struct.pack('<I', data_size + 36))
    hdr.extend(b'WAVE')
    hdr.extend(b'fmt ')
    hdr.extend(struct.pack('<I', 16))
    hdr.extend(struct.pack('<H', 1))
    hdr.extend(struct.pack('<H', channels))
    hdr.extend(struct.pack('<I', sample_rate))
    hdr.extend(struct.pack('<I', byte_rate))
    hdr.extend(struct.pack('<H', block_align))
    hdr.extend(struct.pack('<H', bits_per_sample))
    hdr.extend(b'data')
    hdr.extend(struct.pack('<I', data_size))
    return bytes(hdr) + pcm_data


app = FastAPI(title="AI Tutor - Gemini 2.5 Native Audio")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Audio chunk sizing ────────────────────────────────────────────────────────
# Gemini Live API expects audio in chunks of at least 100ms.
# At 16kHz, 16-bit mono: 1 second = 32000 bytes.
# 100ms = 3200 bytes minimum per send_realtime_input call.
# Frontend sends ~1024 samples = 2048 bytes = ~64ms — TOO SMALL.
# We buffer on the backend until we have at least 100ms worth.
MIN_CHUNK_BYTES = 3200   # 100ms at 16kHz 16-bit mono
MAX_CHUNK_BYTES = 32000  # 1 second max per call — don't send too much at once


class GeminiLiveSession:
    def __init__(self, websocket: WebSocket):
        self.websocket = websocket
        self.client = genai.Client(
            api_key=os.getenv("GOOGLE_API_KEY"),
            http_options=types.HttpOptions(api_version="v1alpha"),
        )
        self.session = None
        self.is_active = True
        self.audio_output_queue = asyncio.Queue()
        self.is_gemini_speaking = False
        self.session_ready = asyncio.Event()
        self._audio_chunks_sent = 0

        # Buffer for accumulating small frontend audio chunks before sending
        self._audio_buffer = bytearray()

    async def connect(self):
        rag_tool = Tool(
            function_declarations=[
                FunctionDeclaration(
                    name="query_tutor_knowledge",
                    description="Get educational facts from the knowledge base using Pinecone RAG.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "question": {
                                "type": "string",
                                "description": "The user's question about course materials",
                            }
                        },
                        "required": ["question"],
                    },
                )
            ]
        )

        model_id = "models/gemini-2.5-flash-native-audio-preview-12-2025"

        # ── VAD Configuration ─────────────────────────────────────────────────
        # Try the full VAD config — fall back gracefully for older SDK versions.
        # KEY FIX: The SDK enum names must match exactly. Using string fallback
        # if enum lookup fails.
        vad_config = None
        try:
            from google.genai.types import (
                RealtimeInputConfig,
                AutomaticActivityDetection,
                StartSensitivity,
                EndSensitivity,
            )
            vad_config = RealtimeInputConfig(
                automatic_activity_detection=AutomaticActivityDetection(
                    disabled=False,
                    start_of_speech_sensitivity=StartSensitivity.START_SENSITIVITY_HIGH,
                    end_of_speech_sensitivity=EndSensitivity.END_SENSITIVITY_LOW,
                    prefix_padding_ms=300,
                    silence_duration_ms=1000,
                )
            )
            print("✅ VAD config loaded")
        except (ImportError, Exception) as e:
            print(f"⚠️  VAD config unavailable ({e}) — using Gemini defaults")

        config_kwargs = dict(
            response_modalities=["AUDIO"],
            system_instruction=(
                "You are a helpful AI Tutor. "
                "Keep responses concise — 2 to 3 sentences maximum. "
                "When asked about course materials, use the query_tutor_knowledge tool. "
                "Speak naturally. After greeting, wait silently for the user to speak."
            ),
            tools=[rag_tool],
            speech_config=SpeechConfig(
                voice_config=VoiceConfig(
                    prebuilt_voice_config=PrebuiltVoiceConfig(voice_name="Puck")
                )
            ),
        )
        if vad_config is not None:
            config_kwargs["realtime_input_config"] = vad_config

        config = LiveConnectConfig(**config_kwargs)

        try:
            print(f"🔌 Connecting to {model_id}...")
            async with self.client.aio.live.connect(model=model_id, config=config) as session:
                self.session = session
                print(f"✅ Connected to {model_id}")

                await self._send_welcome_message()
                self.session_ready.set()

                task_mic     = asyncio.create_task(self._forward_mic(),         name="mic")
                task_receive = asyncio.create_task(self._receive_from_gemini(), name="receive")
                task_send    = asyncio.create_task(self._send_to_client(),      name="send")

                try:
                    results = await asyncio.gather(
                        task_mic, task_receive, task_send,
                        return_exceptions=True,
                    )
                    for r in results:
                        if isinstance(r, Exception) and not isinstance(r, asyncio.CancelledError):
                            print(f"⚠️ Task error: {r}")
                finally:
                    for t in (task_mic, task_receive, task_send):
                        t.cancel()
                    await asyncio.gather(task_mic, task_receive, task_send, return_exceptions=True)

        except Exception as e:
            print(f"❌ Connection Error: {e}")
            import traceback; traceback.print_exc()
            await self._send_error(str(e))
        finally:
            self.is_active = False
            self.session_ready.set()
            print("🔴 Session ended")

    # ── Welcome ───────────────────────────────────────────────────────────────

    async def _send_welcome_message(self):
        """
        Send initial greeting using proper Gemini Live API structure.
        Uses send() with LiveClientMessage for text input that triggers audio response.
        """
        try:
            welcome = "Hello! I'm your AI tutor. What would you like to learn today?"
            print("🗣️  Sending welcome...")
            
            # CORRECT: Use send() with LiveClientMessage
            from google.genai import types
            text_part = types.Part.from_text(text=welcome)
            client_content = types.LiveClientContent(
                parts=[text_part],
                turn_complete=True  # Critical: signals end of user turn, triggers AI response
            )
            await self.session.send(client_content)
            
            print("✅ Welcome sent — waiting for audio response...")
        except Exception as e:
            print(f"⚠️  Welcome failed: {e}")
            import traceback; traceback.print_exc()

    # ── Mic forwarding ────────────────────────────────────────────────────────

    async def _forward_mic(self):
        """
        Stream mic audio to Gemini with proper buffering.
        
        KEY FIX: Buffer small frontend chunks until we have 100ms+ of audio.
        Also flush buffer when turn complete to avoid losing last syllable.
        
        Why this matters:
        - Frontend AudioWorklet sends ~1024 samples = 2048 bytes = ~64ms
        - Gemini VAD needs at least 100ms for reliable speech detection
        - Buffering gives VAD enough context to detect speech onset properly
        
        Timeout flush every 500ms ensures slow speech still gets through.
        """
        try:
            await self.session_ready.wait()
            print("🎤 Mic task started — buffering audio chunks")

            last_flush = asyncio.get_event_loop().time()

            while self.is_active:
                if self.websocket.client_state != WebSocketState.CONNECTED:
                    break

                try:
                    data = await asyncio.wait_for(
                        self.websocket.receive_bytes(),
                        timeout=0.5,   # Short timeout for periodic flush
                    )

                    # Only buffer if Gemini isn't speaking (avoid echo)
                    if not self.is_gemini_speaking:
                        self._audio_buffer.extend(data)

                except asyncio.TimeoutError:
                    # Normal timeout — continue to flush logic
                    pass
                except WebSocketDisconnect:
                    self.is_active = False
                    break
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    print(f"🎤 Receive error: {e}")
                    self.is_active = False
                    break

                # Flush conditions:
                # 1. Buffer has enough data (≥100ms)
                # 2. Timeout reached (500ms) with some data
                now = asyncio.get_event_loop().time()
                elapsed = now - last_flush
                buffer_ready = len(self._audio_buffer) >= MIN_CHUNK_BYTES
                timeout_flush = elapsed >= 0.5 and len(self._audio_buffer) > 0

                if (buffer_ready or timeout_flush) and not self.is_gemini_speaking:
                    # Send up to MAX_CHUNK_BYTES at a time
                    chunk = bytes(self._audio_buffer[:MAX_CHUNK_BYTES])
                    remaining = self._audio_buffer[MAX_CHUNK_BYTES:]
                    self._audio_buffer = bytearray(remaining)
                    last_flush = now

                    try:
                        await self.session.send_realtime_input(
                            media=types.Blob(
                                data=chunk,
                                mime_type="audio/pcm;rate=16000",
                            )
                        )
                        self._audio_chunks_sent += 1
                        if self._audio_chunks_sent % 20 == 0:
                            print(
                                f"📤 {self._audio_chunks_sent} buffered chunks → Gemini "
                                f"({len(chunk)} bytes each)"
                            )
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        print(f"🎤 Send error: {e}")
                        self.is_active = False
                        break

        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"❌ Mic task fatal: {e}")
            import traceback; traceback.print_exc()
            self.is_active = False

    # ── Gemini response receiver ──────────────────────────────────────────────

    async def _receive_from_gemini(self):
        try:
            await self.session_ready.wait()
            print("📥 Receive task started")

            async for response in self.session.receive():
                if not self.is_active:
                    break

                # Log full response for debugging (remove after confirmed working)
                if hasattr(response, '__dict__'):
                    keys = [k for k, v in vars(response).items() if v is not None]
                    if keys:
                        print(f"📨 Response fields: {keys}")

                sc = getattr(response, 'server_content', None)
                if sc:
                    # Input transcription — what the user said (VAD recognised)
                    input_tx = getattr(sc, 'input_transcription', None)
                    if input_tx:
                        text = getattr(input_tx, 'text', str(input_tx))
                        if text.strip():
                            print(f"🗣️  User: {text}")
                            await self._send_json({"type": "transcript", "role": "user", "text": text})

                    # Output transcription — what Gemini said
                    output_tx = getattr(sc, 'output_transcription', None)
                    if output_tx:
                        text = getattr(output_tx, 'text', str(output_tx))
                        if text.strip():
                            print(f"🤖 AI: {text}")
                            await self._send_json({"type": "transcript", "role": "assistant", "text": text})

                    # Audio response
                    model_turn = getattr(sc, 'model_turn', None)
                    if model_turn:
                        has_audio = any(
                            getattr(p, 'inline_data', None)
                            for p in (model_turn.parts or [])
                        )
                        if has_audio:
                            if not self.is_gemini_speaking:
                                self.is_gemini_speaking = True
                                self._audio_buffer.clear()  # Discard buffered mic during response
                                print("🔊 Gemini speaking — mic buffer cleared")
                                await self._send_status("speaking")
                            for part in (model_turn.parts or []):
                                if getattr(part, 'inline_data', None):
                                    await self.audio_output_queue.put(part.inline_data.data)

                    # Turn complete — user finished speaking
                    if getattr(sc, 'turn_complete', False):
                        self.is_gemini_speaking = False
                        print("✅ Turn complete — mic open, flushing buffer")
                        
                        # Flush any remaining audio in buffer before starting next turn
                        if len(self._audio_buffer) > 0:
                            chunk = bytes(self._audio_buffer)
                            self._audio_buffer.clear()
                            try:
                                await self.session.send_realtime_input(
                                    media=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
                                )
                                print(f"💨 Flushed final {len(chunk)} bytes from buffer")
                            except Exception as e:
                                print(f"⚠️ Final flush failed: {e}")
                        
                        await self._send_status("listening")

                # Tool calls
                tool_call = getattr(response, 'tool_call', None)
                if tool_call:
                    for fc in (tool_call.function_calls or []):
                        if fc.name == "query_tutor_knowledge":
                            question = fc.args.get('question', '')
                            print(f"🔧 RAG: {question}")
                            result = await self._execute_rag_query(question)
                            await self.session.send_tool_response(
                                function_responses=[
                                    types.FunctionResponse(
                                        name=fc.name,
                                        id=fc.id,
                                        response={"result": result},
                                    )
                                ]
                            )

        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"📡 Receive error: {e}")
            import traceback; traceback.print_exc()
            self.is_active = False

    # ── RAG ───────────────────────────────────────────────────────────────────

    async def _execute_rag_query(self, question: str) -> str:
        try:
            if not rag_system.initialized or not rag_system.query_engine:
                return "Course materials not available. Ask me general questions instead."
            response = await rag_system.query_engine.aquery(question)
            answer = str(response)
            return answer[:2000] + "... (truncated)" if len(answer) > 2000 else answer
        except Exception as e:
            print(f"❌ RAG error: {e}")
            return f"Error querying knowledge base: {e}"

    # ── Audio sender ──────────────────────────────────────────────────────────

    async def _send_to_client(self):
        """
        Send audio from Gemini to frontend.
        
        CRITICAL FIX: Send RAW PCM bytes, NOT WAV.
        Frontend expects raw PCM at 24kHz 16-bit for direct playback.
        
        Why: The browser's AudioContext.decodeAudioData() expects
        encoded audio (like WAV/MP3), but we're streaming. Instead,
        we create an AudioBuffer directly from the PCM data.
        """
        try:
            await self.session_ready.wait()
            print("🔊 Audio sender ready")

            while self.is_active:
                try:
                    chunk = await asyncio.wait_for(self.audio_output_queue.get(), timeout=1.0)
                    if self.websocket.client_state != WebSocketState.CONNECTED:
                        break
                    
                    # CORRECT: Send raw PCM without WAV headers
                    # Frontend will handle raw PCM playback
                    await self.websocket.send_bytes(chunk)
                    
                    if self._audio_chunks_sent % 50 == 0:
                        print(f"📤 Sent {self._audio_chunks_sent} audio chunks to client ({len(chunk)} bytes each)")
                    self._audio_chunks_sent += 1
                    
                except asyncio.TimeoutError:
                    continue
                except WebSocketDisconnect:
                    self.is_active = False
                    break
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    print(f"🔊 Send error: {e}")
                    self.is_active = False
                    break

        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"❌ Audio sender fatal: {e}")
            import traceback; traceback.print_exc()
            self.is_active = False

    # ── Helpers ───────────────────────────────────────────────────────────────

    async def _send_status(self, status: str):
        await self._send_json({"type": "status", "value": status})

    async def _send_json(self, payload: dict):
        try:
            if self.websocket.client_state == WebSocketState.CONNECTED:
                await self.websocket.send_text(json.dumps(payload))
        except Exception:
            pass

    async def _send_error(self, message: str):
        await self._send_json({"type": "error", "message": message})


# ── Endpoint ──────────────────────────────────────────────────────────────────

@app.websocket("/ws/tutor")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    print("🟢 WebSocket connection accepted")
    session = GeminiLiveSession(websocket)
    try:
        await session.connect()
    except WebSocketDisconnect:
        print("🔴 Client disconnected")
    except Exception as e:
        print(f"❌ WebSocket error: {e}")
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)