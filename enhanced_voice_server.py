"""
Enhanced Voice-to-Voice AI Tutor
Combines best features from lk-google-telnyx project:
- Proper transcript collection via event listeners
- End-of-call reporting
- Better error handling
- Recording support (optional)
"""

import asyncio
import base64
import os
import json
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from starlette.websockets import WebSocketState
from dotenv import load_dotenv
from datetime import datetime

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

app = FastAPI(title="AI Tutor - Enhanced Voice System")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Configuration ─────────────────────────────────────────────────────────────
ENABLE_RECORDING = os.getenv("ENABLE_RECORDING", "false").lower() == "true"
WEBHOOK_URL = os.getenv("CALL_WEBHOOK_URL", "")

# Audio chunk sizing
MIN_CHUNK_BYTES = 3200   # 100ms at 16kHz 16-bit mono
MAX_CHUNK_BYTES = 32000  # 1 second max


class EnhancedGeminiSession:
    """Enhanced session with better transcript tracking and error handling"""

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

        # Transcript collection
        self.call_transcript = []
        self.call_start_time = datetime.now()

        # Audio buffering for better VAD detection
        self._audio_buffer = bytearray()
        self._audio_chunks_sent_to_gemini = 0

    async def connect(self):
        """Establish connection to Gemini Live with RAG integration"""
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

        # VAD Configuration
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
        except Exception as e:
            print(f"⚠️  VAD config unavailable ({e}) — using Gemini defaults")

        # FIX 2: Removed wrong indentation (leading spaces) on config_kwargs block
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

        print(f"🔌 Connecting to Gemini Live: {model_id}")

        # FIX 3: Use async context manager (async with) instead of bare await.
        # The Gemini Live SDK requires async with for proper session lifecycle.
        # Storing the context manager and entering it manually so we can keep
        # the session reference alive for the duration of connect().
        self._live_cm = self.client.aio.live.connect(model=model_id, config=config)
        self.session = await self._live_cm.__aenter__()
        print("✅ Connected to Gemini Live")

    async def disconnect(self):
        """Clean up Gemini Live session"""
        if hasattr(self, "_live_cm") and self._live_cm is not None:
            try:
                await self._live_cm.__aexit__(None, None, None)
            except Exception:
                pass
            self._live_cm = None

    async def send_welcome(self):
        """Send initial greeting using proper API structure"""
        try:
            welcome_text = "Hello! I'm your AI tutor. What would you like to learn today?"
            # FIX 4: Fixed indentation — print was indented one extra level
            print(f"🗣️ Sending welcome: {welcome_text}")

            # FIX 5: Use send_client_content with proper turns structure
            # (not LiveClientContent which rejects 'parts' directly)
            await self.session.send_client_content(
                turns=[
                    types.Content(
                        role="user",
                        parts=[types.Part(text=welcome_text)]
                    )
                ],
                turn_complete=True,
            )
            print("✅ Welcome sent")

            self.call_transcript.append({
                "role": "assistant",
                "content": welcome_text,
                "timestamp": datetime.now().isoformat(),
            })

        except Exception as e:
            print(f"⚠️ Welcome failed: {e}")
            import traceback; traceback.print_exc()

    async def receive_and_forward_responses(self):
        """Receive Gemini responses and forward to client"""
        print("📥 Listening for Gemini responses...")

        try:
            async for response in self.session.receive():
                if not self.is_active:
                    break

                try:
                    # FIX 6: All branches had stray leading spaces — fixed indentation
                    # Handle server content (audio + transcripts)
                    sc = getattr(response, "server_content", None)
                    if sc:
                        # Model turn started
                        model_turn = getattr(sc, "model_turn", None)
                        if model_turn and not self.is_gemini_speaking:
                            self.is_gemini_speaking = True
                            print("🔊 Gemini started speaking")

                        # FIX 7: content.output_audio / content.output_text do NOT exist
                        # in this SDK version. Audio lives in model_turn.parts[].inline_data
                        # and transcripts in output_transcription / input_transcription.
                        if model_turn:
                            for part in (model_turn.parts or []):
                                inline = getattr(part, "inline_data", None)
                                if inline and getattr(inline, "data", None):
                                    await self.audio_output_queue.put(inline.data)

                        # Output transcription (what Gemini said)
                        output_tx = getattr(sc, "output_transcription", None)
                        if output_tx:
                            text = getattr(output_tx, "text", str(output_tx))
                            if text.strip():
                                print(f"🤖 AI: {text}")
                                self.call_transcript.append({
                                    "role": "assistant",
                                    "content": text,
                                    "timestamp": datetime.now().isoformat(),
                                })
                                await self._send_transcript("assistant", text)

                        # Input transcription (what the user said)
                        input_tx = getattr(sc, "input_transcription", None)
                        if input_tx:
                            text = getattr(input_tx, "text", str(input_tx))
                            if text.strip():
                                print(f"🗣️ User: {text}")
                                self.call_transcript.append({
                                    "role": "user",
                                    "content": text,
                                    "timestamp": datetime.now().isoformat(),
                                })
                                await self._send_transcript("user", text)

                        # Turn complete
                        if getattr(sc, "turn_complete", False):
                            print("✅ Turn complete - ready for next question")
                            self.is_gemini_speaking = False

                    # Tool calls (RAG queries)
                    tool_call = getattr(response, "tool_call", None)
                    if tool_call:
                        function_calls = getattr(tool_call, "function_calls", None) or []
                        for func in function_calls:
                            if getattr(func, "name", None) == "query_tutor_knowledge":
                                args = getattr(func, "args", {}) or {}
                                question = args.get("question", "")
                                fc_id = getattr(func, "id", None)
                                print(f"🔍 RAG Query: {question}")

                                self.call_transcript.append({
                                    "role": "user",
                                    "content": question,
                                    "timestamp": datetime.now().isoformat(),
                                })

                                result = await self._execute_rag_query(question)

                                # FIX 8: Use send_tool_response() instead of
                                # session.send(LiveClientToolResponse(...)).
                                # Also added func id for proper correlation.
                                try:
                                    await self.session.send_tool_response(
                                        function_responses=[
                                            types.FunctionResponse(
                                                name="query_tutor_knowledge",
                                                id=fc_id,
                                                response={"result": result},
                                            )
                                        ]
                                    )
                                except asyncio.CancelledError:
                                    raise
                                except Exception as e:
                                    print(f"❌ Tool response error: {e}")

                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    # FIX 9: Don't crash entire loop on one bad response
                    print(f"⚠️ Error processing response: {e}")
                    import traceback; traceback.print_exc()
                    continue

        except asyncio.CancelledError:
            pass
        except Exception as e:
            if self.is_active:
                print(f"❌ Error receiving responses: {e}")
                import traceback; traceback.print_exc()

    async def send_audio_to_client(self):
        """Forward queued audio chunks from Gemini to the WebSocket client"""
        chunks_sent = 0
        try:
            while self.is_active:
                try:
                    chunk = await asyncio.wait_for(self.audio_output_queue.get(), timeout=1.0)
                    if self.websocket.client_state != WebSocketState.CONNECTED:
                        break
                    
                    # Encode audio chunk as base64 and send as JSON
                    audio_base64 = base64.b64encode(chunk).decode('utf-8')
                    
                    await self.websocket.send_json({
                        "type": "audio",
                        "data": audio_base64,
                        "format": "pcm",
                        "sample_rate": 24000,
                    })
                    
                    chunks_sent += 1
                    if chunks_sent % 50 == 0:
                        print(f"📤 Sent {chunks_sent} audio chunks to client ({len(chunk)} bytes each)")
                except asyncio.TimeoutError:
                    continue
                except WebSocketDisconnect:
                    self.is_active = False
                    break
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    print(f"🔊 Audio send error: {e}")
                    self.is_active = False
                    break
        except asyncio.CancelledError:
            pass

    async def send_audio_to_gemini(self, pcm_data: bytes):
        """Send audio chunks to Gemini with proper buffering"""
        if not self.session or not self.is_active:
            return

        self._audio_buffer.extend(pcm_data)

        # FIX 10: Fixed indentation — if block was at wrong indent level
        if len(self._audio_buffer) >= MIN_CHUNK_BYTES:
            try:
                chunk = bytes(self._audio_buffer[:MAX_CHUNK_BYTES])
                self._audio_buffer = bytearray(self._audio_buffer[MAX_CHUNK_BYTES:])

                await self.session.send_realtime_input(
                    media=types.Blob(
                        data=chunk,
                        mime_type="audio/pcm;rate=16000",
                    )
                )
                self._audio_chunks_sent_to_gemini += 1
                if self._audio_chunks_sent_to_gemini % 20 == 0:
                    print(f"📤 {self._audio_chunks_sent_to_gemini} chunks → Gemini ({len(chunk)} bytes)")

            except asyncio.CancelledError:
                raise
            except Exception as e:
                print(f"⚠️ Audio send error: {e}")

    async def _send_transcript(self, role: str, text: str):
        """Send transcript to frontend"""
        try:
            # FIX 11: Use WebSocketState enum properly instead of .value == 1
            if self.websocket and self.websocket.client_state == WebSocketState.CONNECTED:
                await self.websocket.send_json({
                    "type": "transcript",
                    "role": role,
                    "text": text,
                })
        except Exception as e:
            print(f"⚠️ Transcript send error: {e}")

    async def _execute_rag_query(self, question: str) -> str:
        """Execute RAG query against Pinecone"""
        try:
            # FIX 12: Fixed indentation — if block was at wrong level
            if not rag_system.initialized or not rag_system.query_engine:
                return "Course materials not available."

            response = await rag_system.query_engine.aquery(question)
            result = str(response)[:2000]
            print(f"📚 RAG Response: {result[:200]}...")
            return result

        except Exception as e:
            print(f"❌ RAG query failed: {e}")
            return "I couldn't access the course materials right now."

    async def send_end_of_call_report(self):
        """Send call transcript to webhook"""
        # FIX 13: Fixed indentation — if block was at wrong level
        if not WEBHOOK_URL or not self.call_transcript:
            return

        call_end_time = datetime.now()
        duration_seconds = (call_end_time - self.call_start_time).total_seconds()

        report = {
            "call_start": self.call_start_time.isoformat(),
            "call_end": call_end_time.isoformat(),
            "duration_seconds": duration_seconds,
            "transcript": self.call_transcript,
            "message_count": len(self.call_transcript),
        }

        try:
            import httpx
            async with httpx.AsyncClient() as client:
                resp = await client.post(WEBHOOK_URL, json=report, timeout=10.0)
                print(f"✅ End-of-call report sent: {resp.status_code}")
        except Exception as e:
            print(f"⚠️ Failed to send report: {e}")


@app.websocket("/ws/voice-enhanced")
async def voice_websocket_enhanced(websocket: WebSocket):
    """Enhanced voice WebSocket endpoint with better transcript tracking"""
    await websocket.accept()
    print("🟢 Enhanced voice connection accepted")

    session = EnhancedGeminiSession(websocket)

    receive_task = None
    audio_task = None

    try:
        # Connect to Gemini (enters the live context manager)
        await session.connect()

        # Start background tasks
        receive_task = asyncio.create_task(session.receive_and_forward_responses())
        audio_task   = asyncio.create_task(session.send_audio_to_client())

        # Send welcome message
        await session.send_welcome()

        # Handle incoming audio/messages
        while session.is_active:
            try:
                message = await websocket.receive()

                # FIX 14: Fixed indentation — all if/elif inside while were
                # at the wrong indentation level
                if message["type"] == "websocket.disconnect":
                    session.is_active = False
                    break

                if "text" in message:
                    data = json.loads(message["text"])
                    msg_type = data.get("type")

                    if msg_type == "end_call":
                        print("📞 Call ended by client")
                        session.is_active = False
                        break

                elif "bytes" in message:
                    audio_data = message["bytes"]
                    await session.send_audio_to_gemini(audio_data)

            except WebSocketDisconnect:
                session.is_active = False
                break
            except asyncio.CancelledError:
                session.is_active = False
                break
            except Exception as e:
                print(f"⚠️ WebSocket error: {e}")
                session.is_active = False
                break

    except asyncio.CancelledError:
        print("🛑 Session cancelled (server shutdown)")
    except Exception as e:
        print(f"❌ Session error: {e}")
        import traceback; traceback.print_exc()
    finally:
        session.is_active = False

        # Cancel background tasks
        for task in (receive_task, audio_task):
            if task is not None:
                task.cancel()
        if receive_task or audio_task:
            await asyncio.gather(receive_task, audio_task, return_exceptions=True)

        # Cleanly close the Gemini Live session
        await session.disconnect()

        # Send end-of-call report
        await session.send_end_of_call_report()

        # Close WebSocket if still open
        try:
            # FIX 15: Use WebSocketState enum instead of .value == 1
            if websocket.client_state == WebSocketState.CONNECTED:
                await websocket.close()
        except Exception:
            pass

        print("🔴 Enhanced session closed")


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "enhanced-voice-tutor",
        "features": [
            "transcript_tracking",
            "end_of_call_reporting",
            "rag_integration",
            "vad_support",
        ],
    }


if __name__ == "__main__":
    import uvicorn
    print("\n" + "=" * 60)
    print("🎙️ Enhanced Voice-to-Voice AI Tutor")
    print("=" * 60)
    print("📍 WebSocket: ws://localhost:8000/ws/voice-enhanced")
    print("💡 Health:    http://localhost:8000/health")
    print("✨ Features:")
    print("   - Transcript tracking")
    print("   - End-of-call reporting")
    print("   - Better VAD configuration")
    print("   - Improved error handling")
    print("=" * 60 + "\n")

    uvicorn.run(app, host="0.0.0.0", port=8000)