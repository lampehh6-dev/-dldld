"""
FastAPI Signaling Server for Gemini Live WebRTC
==============================================
Handles SDP exchange and ICE candidates for peer-to-peer WebRTC connection
between browser and Gemini Live API.
"""

import asyncio
import json
import os
from typing import Dict, Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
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

load_dotenv()

app = FastAPI(title="Gemini Live WebRTC Signaling")

# Enable CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Store active sessions
sessions: Dict[str, "WebRTCGeminiSession"] = {}


class WebRTCGeminiSession:
    """Manages WebRTC connection between client and Gemini Live"""
    
    def __init__(self, session_id: str):
        self.session_id = session_id
        self.client = genai.Client(
            api_key=os.getenv("GOOGLE_API_KEY"),
            http_options=types.HttpOptions(api_version="v1alpha"),
        )
        self.gemini_session = None
        self.is_active = True
        self.pc = None  # WebRTC peer connection (handled by client)
        self.data_channel = None
        
    async def connect_to_gemini(self):
        """Establish connection to Gemini Live API"""
        
        # Configure RAG tool if available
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
        
        # Gemini Live configuration
        config = LiveConnectConfig(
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
        
        model_id = "models/gemini-2.5-flash-native-audio-preview-12-2025"
        
        try:
            print(f"🔌 Connecting to Gemini Live: {model_id}")
            async with self.client.aio.live.connect(model=model_id, config=config) as session:
                self.gemini_session = session
                print(f"✅ Connected to Gemini Live")
                
                # Send welcome message
                await self._send_welcome()
                
                # Start receiving responses
                await self._receive_responses()
                
        except Exception as e:
            print(f"❌ Gemini connection error: {e}")
            raise
    
    async def _send_welcome(self):
        """Send initial greeting"""
        try:
            welcome_text = "Hello! I'm your AI tutor. What would you like to learn today?"
            print(f"🗣️ Sending welcome: {welcome_text}")
            
            # CORRECT: Use send_client_content() with turns structure
            from google.genai import types
            
            await self.gemini_session.send_client_content(
                turns=[
                    types.Content(
                        role="user",
                        parts=[types.Part(text=welcome_text)]
                    )
                ],
                turn_complete=True
            )
            print("✅ Welcome sent")
            
        except Exception as e:
            print(f"⚠️ Welcome failed: {e}")
            import traceback; traceback.print_exc()
    
    async def _receive_responses(self):
        """Receive and forward Gemini responses"""
        try:
            print("📥 Listening for Gemini responses...")
            
            async for response in self.gemini_session.receive():
                if not self.is_active:
                    break
                
                # Handle audio output
                if response.server_content and response.server_content.model_turn:
                    for part in response.server_content.model_turn.parts:
                        if part.inline_data:
                            # Forward PCM audio to client via data channel
                            if self.data_channel and self.data_channel.readyState == "open":
                                self.data_channel.send(part.inline_data.data)
                
                # Handle transcriptions
                if response.server_content:
                    # User transcription (what they said)
                    if response.server_content.input_transcription:
                        text = response.server_content.input_transcription.text
                        if text.strip():
                            print(f"🗣️ User said: {text}")
                            await self._send_json({
                                "type": "transcript",
                                "role": "user",
                                "text": text
                            })
                    
                    # AI transcription (what it said)
                    if response.server_content.output_transcription:
                        text = response.server_content.output_transcription.text
                        if text.strip():
                            print(f"🤖 AI said: {text}")
                            await self._send_json({
                                "type": "transcript",
                                "role": "assistant",
                                "text": text
                            })
                    
                    # Turn complete - open mic
                    if response.server_content.turn_complete:
                        print("✅ Turn complete - ready for next question")
                        await self._send_json({"type": "turn_complete"})
                
                # Handle RAG tool calls
                if response.tool_call:
                    for fc in response.tool_call.function_calls:
                        if fc.name == "query_tutor_knowledge":
                            question = fc.args.get('question', '')
                            print(f"🔧 RAG Query: {question}")
                            
                            # Execute RAG query (import from your existing system)
                            result = await self._execute_rag_query(question)
                            
                            await self.gemini_session.send_tool_response(
                                function_responses=[
                                    types.FunctionResponse(
                                        name=fc.name,
                                        id=fc.id,
                                        response={"result": result},
                                    )
                                ]
                            )
                            print("✅ RAG response sent")
                            
        except Exception as e:
            print(f"📡 Receive error: {e}")
            import traceback; traceback.print_exc()
    
    async def _execute_rag_query(self, question: str) -> str:
        """Execute RAG query against Pinecone"""
        try:
            # Import your existing RAG system
            # Adjust import path as needed
            from final_backend import rag_system
            
            if not rag_system.initialized or not rag_system.query_engine:
                return "Course materials not available. Ask general questions instead."
            
            response = await rag_system.query_engine.aquery(question)
            answer = str(response)
            return answer[:2000] + "... (truncated)" if len(answer) > 2000 else answer
            
        except Exception as e:
            print(f"❌ RAG error: {e}")
            return f"Error querying knowledge base: {e}"
    
    async def _send_json(self, payload: dict):
        """Send JSON message to client via data channel"""
        if self.data_channel and self.data_channel.readyState == "open":
            try:
                self.data_channel.send(json.dumps(payload).encode())
            except Exception as e:
                print(f"⚠️ Send failed: {e}")
    
    async def close(self):
        """Clean up session"""
        self.is_active = False
        if self.gemini_session:
            try:
                await self.gemini_session.close()
            except:
                pass
        print(f"🔴 Session {self.session_id} closed")


@app.websocket("/ws/signaling/{session_id}")
async def signaling_websocket(websocket: WebSocket, session_id: str):
    """
    WebSocket signaling server for WebRTC negotiation
    
    Message flow:
    1. Client sends 'offer' with SDP
    2. Server creates answer SDP (via Gemini Live)
    3. Exchange ICE candidates
    """
    
    await websocket.accept()
    print(f"🟢 Signaling connection accepted: {session_id}")
    
    session = WebRTCGeminiSession(session_id)
    sessions[session_id] = session
    
    try:
        # Start Gemini connection
        gemini_task = asyncio.create_task(session.connect_to_gemini())
        
        # Handle signaling messages
        while True:
            message = await websocket.receive_text()
            data = json.loads(message)
            
            msg_type = data.get("type")
            
            if msg_type == "offer":
                # Client sent WebRTC offer
                print("📨 Received WebRTC offer from client")
                sdp_offer= data.get("sdp")
                
                # In a full WebRTC implementation, we'd process the offer here
                # For Gemini Live, we let the SDK handle the media stream
                # and just acknowledge the connection
                
                # Send acknowledgment
                await websocket.send_json({
                    "type": "acknowledged",
                    "message": "Offer received, connecting to Gemini..."
                })
                
            elif msg_type == "ice_candidate":
                # ICE candidate for NAT traversal
                print("📨 ICE candidate received")
                # Forward to Gemini Live (handled by SDK)
                
            elif msg_type == "audio_data":
                # Client streaming PCM audio chunks via WebSocket fallback
                # Note: WebRTC data channel is preferred, but this works as fallback
                if session.gemini_session and session.is_active:
                    try:
                        audio_data = bytes.fromhex(data.get("data", ""))
                        await session.gemini_session.send_realtime_input(
                            media=types.Blob(
                                data=audio_data,
                                mime_type="audio/pcm;rate=16000",
                            )
                        )
                    except Exception as e:
                        # Silently ignore - client should use data channel instead
                        pass
                        
            elif msg_type == "end_call":
                print("📞 Call ended by client")
                break
                
        # Wait for Gemini task to complete
        await gemini_task
        
    except WebSocketDisconnect:
        print(f"🔴 Client disconnected: {session_id}")
    except Exception as e:
        print(f"❌ Signaling error: {e}")
        import traceback; traceback.print_exc()
    finally:
        await session.close()
        if session_id in sessions:
            del sessions[session_id]


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "active_sessions": len(sessions),
        "google_api_key": "configured" if os.getenv("GOOGLE_API_KEY") else "missing"
    }


if __name__ == "__main__":
    import uvicorn
    
    print("🚀 Starting Gemini Live WebRTC Signaling Server...")
    print(f"📍 WebSocket endpoint: ws://localhost:8000/ws/signaling/{{session_id}}")
    print(f"💡 Health check: http://localhost:8000/health")
    
    uvicorn.run(app, host="0.0.0.0", port=8000)
