"""
LiveKit Voice-to-Voice AI Agent with RAG Integration
=====================================================
Features:
- Real-time voice conversations using Google Gemini 2.0 Flash
- RAG integration with Pinecone vector database
- Dual-mode output: Audio + Text via DataChannel
- Function calling for knowledge base queries
- Real-time transcription streaming

Run with:
    python livekit_rag_agent_v2.py dev
"""

import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Optional

from dotenv import load_dotenv
from livekit import agents, api, rtc
from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    RunContext,
    function_tool,
    get_job_context,
    llm,
)
from google.genai import types
from livekit.plugins import google

# Import your existing RAG system
from final_backend import rag_system

logger = logging.getLogger("rag-voice-agent")

load_dotenv(".env")

# Configuration
WEBHOOK_URL = os.getenv("CALL_WEBHOOK_URL", "")


class RAGTutorAgent(Agent):
    """AI Tutor Agent with RAG capabilities and dual-mode output"""

    def __init__(self) -> None:
        # Initialize with empty instructions - we'll set them in RealtimeModel
        super().__init__(instructions="")
        self._data_channel: Optional[rtc.DataChannel] = None

    @function_tool
    async def query_tutor_knowledge(self, question: str) -> str:
        """
        Query the educational knowledge base using RAG.
        Use this when asked about course materials, lectures, or academic content.

        Args:
            question: The student's question about course materials

        Returns:
            Answer from the knowledge base with retrieved context
        """
        logger.info(f"🔍 RAG Query: {question}")

        try:
            # Check if RAG system is initialized
            if not rag_system.initialized or not rag_system.query_engine:
                logger.warning("RAG system not initialized")
                return "Course materials are not available right now."

            # Execute RAG query
            response = await rag_system.query(question)
            result = str(response)[:2000]  # Limit response length

            logger.info(f"📚 RAG Response: {result[:200]}...")
            return result

        except Exception as e:
            logger.error(f"❌ RAG query failed: {e}")
            return "I couldn't access the course materials right now. Please try again."

    @function_tool
    async def hang_up(self, ctx: RunContext):
        """Hang up the phone call. Use when the user says goodbye or wants to end the call."""
        logger.info("📞 Hang up tool called - initiating call termination")

        # Give a moment for any pending audio to finish
        await asyncio.sleep(0.5)

        # Delete room to end the call
        ctx = get_job_context()
        if ctx:
            await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))

        logger.info("✅ Room deleted - call ended")

    async def send_text_response(self, text: str):
        """Send text response via DataChannel for frontend display"""
        if self._data_channel and self._data_channel.state == rtc.DataChannelState.OPEN:
            try:
                # Send as JSON message
                message = {
                    "type": "assistant_response",
                    "text": text,
                    "timestamp": datetime.now().isoformat(),
                }
                self._data_channel.send_string(json.dumps(message))  # Fix: serialize dict to JSON string
                logger.debug(f"📤 Sent text response: {text[:50]}...")
            except Exception as e:
                logger.error(f"Failed to send text response: {e}")


async def entrypoint(ctx: JobContext):
    """Main entry point for the LiveKit agent"""

    await ctx.connect()

    logger.info(f"🎙️ Call started - Room: {ctx.room.name}")

    # Initialize RAG system if not already done
    if not rag_system.initialized:
        logger.info("🔄 Initializing RAG system...")
        try:
            rag_system.initialize()
            if rag_system.initialized:
                logger.info("✅ RAG system initialized")
            else:
                logger.warning("⚠️ RAG initialization failed")
        except Exception as e:
            logger.error(f"❌ RAG initialization error: {e}")

    # Create data channel for text communication
    data_channel = await ctx.room.create_data_channel("rag-text-channel")
    logger.info("📡 Data channel created for text communication")

    # Set up data channel event handler
    @data_channel.on("participant_connected")
    def on_participant_connected(participant: rtc.RemoteParticipant):
        logger.info(f"👤 Participant connected: {participant.identity}")

    # Create Gemini RealtimeModel with Native Audio
    model = google.realtime.RealtimeModel(
        model="gemini-2.0-flash-native-audio",  # Updated to Gemini 2.0
        voice="Puck",  # Voices: Puck, Charon, Kore, Fenrir, Aoede, Leda, Orus, Zephyr
        instructions="""You are a helpful AI Tutor engaged in an educational conversation.
Keep responses concise — 2 to 3 sentences maximum.
When asked about course materials, lectures, or academic content, use the query_tutor_knowledge tool.
Speak naturally and clearly. After greeting, wait silently for the user to speak.
When the user says goodbye or wants to end the call, use the hang_up tool.
Be encouraging and supportive of the student's learning journey.""",
        temperature=0.6,
        thinking_config=types.ThinkingConfig(
            include_thoughts=False,  # Disable thinking for faster responses
        ),
        enable_affective_dialog=True,
    )

    session = AgentSession(llm=model)

    # Event listeners for real-time transcription and dual-mode output
    ENABLE_TRANSCRIPT = True

    if ENABLE_TRANSCRIPT:

        @session.on("conversation_item_added")
        def on_conversation_item(event):
            """Log conversation items and send text via data channel"""
            msg = getattr(event, 'item', event)
            role = getattr(msg, 'role', 'unknown')

            # Extract content
            if hasattr(msg, 'text_content') and callable(msg.text_content):
                content = msg.text_content()
            elif hasattr(msg, 'content'):
                if isinstance(msg.content, list) and len(msg.content) > 0:
                    content = msg.content[0] if isinstance(msg.content[0], str) else str(msg.content[0])
                else:
                    content = str(msg.content)
            else:
                content = str(msg)

            # Log with emojis
            if role == 'user':
                logger.info(f"🗣️ USER: {content}")
            elif role == 'assistant':
                logger.info(f"🤖 AGENT: {content}")

                # Send assistant response via data channel (dual-mode)
                asyncio.create_task(
                    session.agent.send_text_response(content)  # type: ignore
                )

    # Start session with agent
    agent = RAGTutorAgent()
    agent._data_channel = data_channel  # Pass data channel to agent

    await session.start(
        agent=agent,
        room=ctx.room,
    )

    # Wait for session to be fully ready before greeting
    await asyncio.sleep(2)

    # Send greeting
    try:
        await session.generate_reply(
            instructions="Greet the student warmly: 'Hello! I'm your AI tutor. What would you like to learn today?'"
        )
        logger.info("✅ Greeting sent")
    except Exception as e:
        logger.warning(f"Initial greeting failed: {e} - waiting for user to speak first")


if __name__ == "__main__":
    agents.cli.run_app(
        agents.WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name="rag_tutor",
        )
    )