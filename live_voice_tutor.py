"""
Real-Time Voice AI Tutor using Gemini Multimodal Live API
==========================================================

Features:
- Low-latency voice conversation using gemini-2.0-flash-exp
- Interruptible AI (Voice Activity Detection)
- Real-time audio streaming (16kHz input, 24kHz output)
- Warm, encouraging AI tutor persona

Requirements:
    pip install google-genai pyaudio asyncio

Usage:
    python live_voice_tutor.py
"""

import asyncio
import os
import queue
import sys
from typing import Optional
from dotenv import load_dotenv
import numpy as np

# Load environment variables from .env file
load_dotenv()

try:
    import pyaudio
except ImportError:
    print("❌ PyAudio not installed!")
    print("Install with: pip install pyaudio")
    sys.exit(1)

from google import genai
from google.genai.types import (
    LiveConnectConfig,
    SpeechConfig,
    VoiceConfig,
    PrebuiltVoiceConfig,
)


class LiveVoiceTutor:
    """
    Real-time AI Tutor with interruptible voice conversation.
    
    Uses Gemini 2.0 Flash Experimental for lowest latency.
    """
    
    def __init__(self):
        # Configuration
        self.api_key = os.getenv("GOOGLE_API_KEY")
        if not self.api_key:
            raise ValueError("GOOGLE_API_KEY not found in environment variables")
        
        # Audio formats
        self.input_sample_rate = 16000  # 16kHz for microphone input
        self.output_sample_rate = 24000  # 24kHz for Gemini output
        self.channels = 1  # Mono
        self.sample_width = 2  # 16-bit PCM
        self.chunk_size = 1024  # Audio chunk size in frames
        
        # State management
        self.audio_input_queue = asyncio.Queue()  # Mic → Gemini
        self.audio_output_queue = asyncio.Queue()  # Gemini → Playback
        self.is_speaking = False
        self.interrupted = False
        
        # PyAudio setup
        self.pa = pyaudio.PyAudio()
        
        # Client setup - Use default API version (let SDK choose the best one)
        self.client = genai.Client(api_key=self.api_key)
        self.session = None
        
        print("✅ Live Voice Tutor initialized")
        print(f"   Input: {self.input_sample_rate}Hz, 16-bit, Mono")
        print(f"   Output: {self.output_sample_rate}Hz, 16-bit, Mono")
        print(f"   Model: gemini-2.0-flash-exp")
    
    async def connect(self):
        """Establish live connection with Gemini"""
        try:
            print("🔌 Connecting to Gemini Live API...")
            
            # Configure the live session for real-time audio
            config = LiveConnectConfig(
                response_modalities=["AUDIO"],
                speech_config=SpeechConfig(
                    voice_config=VoiceConfig(
                        prebuilt_voice_config=PrebuiltVoiceConfig(
                            voice_name="Kore"  # Warm, encouraging tutor voice
                        )
                    )
                ),
                system_instruction=(
                    "You are a helpful AI Tutor specializing in education. "
                    "Speak in a warm, encouraging, and patient tone. "
                    "Keep responses concise and educational. "
                    "If the user interrupts you, stop talking immediately and listen. "
                    "Help students understand complex topics clearly."
                ),
                input_audio_transcription={},  # Enable transcription for interruption detection
            )
            
            # Connect to Gemini Live API using gemini-2.0-flash-exp
            # This model supports real-time bidirectional audio streaming
            async with self.client.aio.live.connect(
                model="gemini-2.0-flash-exp",
                config=config
            ) as session:
                self.session = session
                print("✅ Connected to Gemini Live API successfully!")
                print("   You can now start speaking...")
                await self._run_session()
        
        except Exception as e:
            print(f"\n❌ Connection error: {e}")
            print("\n💡 Troubleshooting:")
            print("   • Check that your GOOGLE_API_KEY is valid")
            print("   • Verify internet connection")
            print("   • The gemini-2.0-flash-exp model may have limited availability")
            raise
        finally:
            self.session = None
            print("🔌 Disconnected from Gemini")
    
    async def _run_session(self):
        """Main session loop managing all concurrent tasks"""
        try:
            async with asyncio.TaskGroup() as tg:
                # Task 1: Listen to microphone and send to Gemini
                tg.create_task(self._listen_mic())
                
                # Task 2: Receive audio responses from Gemini
                tg.create_task(self._receive_audio())
                
                # Task 3: Play audio responses
                tg.create_task(self._play_audio())
                
                # Task 4: Monitor for interruptions
                tg.create_task(self._monitor_interruptions())
                
        except Exception as e:
            print(f"❌ Session error: {e}")
            raise
    
    async def _listen_mic(self):
        """Capture microphone audio and send to Gemini"""
        stream = None
        try:
            # Open microphone stream
            stream = self.pa.open(
                format=pyaudio.paInt16,
                channels=self.channels,
                rate=self.input_sample_rate,
                input=True,
                frames_per_buffer=self.chunk_size,
            )
            
            print("🎤 Microphone started")
            
            while True:
                # Check if we should pause (AI is speaking and not interrupted)
                if self.is_speaking and not self.interrupted:
                    await asyncio.sleep(0.05)
                    continue
                
                # Read audio chunk from mic
                try:
                    audio_data = stream.read(self.chunk_size, exception_on_overflow=False)
                    
                    # Send to Gemini
                    if self.session:
                        await self.session.send(input=audio_data)
                        await self.audio_input_queue.put(audio_data)
                    
                except OSError as e:
                    print(f"⚠️ Mic read error (recovering): {e}")
                    await asyncio.sleep(0.1)
                
        except asyncio.CancelledError:
            pass
        finally:
            if stream:
                stream.stop_stream()
                stream.close()
            print("🎤 Microphone stopped")
    
    async def _receive_audio(self):
        """Receive audio responses from Gemini"""
        try:
            print("📥 Audio receiver started")
            
            async for response in self.session.receive():
                # Check for server content
                if response.server_content:
                    # Handle interruption detection
                    if response.server_content.interrupted:
                        print("⚡ INTERRUPTION DETECTED!")
                        self.interrupted = True
                        self.is_speaking = False
                        # Clear the playback queue
                        while not self.audio_output_queue.empty():
                            try:
                                self.audio_output_queue.get_nowait()
                            except queue.Empty:
                                break
                        continue
                    
                    # Handle audio data
                    if response.server_content.model_turn:
                        for part in response.server_content.model_turn.parts:
                            if hasattr(part, 'inline_data') and part.inline_data:
                                # Mark that AI is speaking
                                self.is_speaking = True
                                self.interrupted = False
                                
                                # Queue audio for playback
                                await self.audio_output_queue.put(part.inline_data.data)
                    
                    # Handle end of turn
                    elif response.server_content.turn_complete:
                        self.is_speaking = False
                        
                # Handle tool calls if needed (future feature)
                elif response.tool_call:
                    print(f"🔧 Tool call requested: {response.tool_call}")
        
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"❌ Audio receive error: {e}")
        finally:
            print("📥 Audio receiver stopped")
    
    async def _play_audio(self):
        """Play audio responses from queue"""
        play_stream = None
        try:
            # Open output stream for playback
            play_stream = self.pa.open(
                format=pyaudio.paInt16,
                channels=self.channels,
                rate=self.output_sample_rate,
                output=True,
                frames_per_buffer=self.chunk_size,
            )
            
            print("🔊 Audio playback started")
            
            while True:
                # Get audio chunk from queue
                try:
                    audio_chunk = await asyncio.wait_for(
                        self.audio_output_queue.get(),
                        timeout=0.5
                    )
                    
                    # Skip if interrupted
                    if self.interrupted:
                        continue
                    
                    # Play the audio chunk
                    if play_stream and not self.interrupted:
                        play_stream.write(audio_chunk)
                    
                except asyncio.TimeoutError:
                    # No audio available, check if we should reset speaking state
                    if self.audio_output_queue.empty():
                        self.is_speaking = False
                    continue
                except OSError as e:
                    print(f"⚠️ Playback error (recovering): {e}")
                    await asyncio.sleep(0.1)
        
        except asyncio.CancelledError:
            pass
        finally:
            if play_stream:
                play_stream.stop_stream()
                play_stream.close()
            print("🔊 Audio playback stopped")
    
    async def _monitor_interruptions(self):
        """Monitor for user interruptions and manage state"""
        try:
            print("👂 Interruption monitor started")
            
            while True:
                await asyncio.sleep(0.1)
                
                # Simple VAD simulation - check if audio input level is high
                # In production, use proper VAD library like webrtcvad
                try:
                    latest_input = await asyncio.wait_for(
                        self.audio_input_queue.get(),
                        timeout=0.05
                    )
                    
                    # Calculate RMS energy
                    audio_array = np.frombuffer(latest_input, dtype=np.int16)
                    rms = np.sqrt(np.mean(audio_array.astype(float) ** 2))
                    
                    # If user is speaking loudly while AI is talking → interrupt
                    if rms > 500 and self.is_speaking:  # Threshold may need tuning
                        if not self.interrupted:
                            print("🗣️ User started speaking (VAD trigger)")
                            self.interrupted = True
                            
                except asyncio.TimeoutError:
                    continue
                except Exception as e:
                    print(f"⚠️ Monitor error: {e}")
        
        except asyncio.CancelledError:
            pass
        finally:
            print("👂 Interruption monitor stopped")
    
    def cleanup(self):
        """Clean up PyAudio resources"""
        self.pa.terminate()
        print("🧹 Cleanup complete")


async def main():
    """Main entry point"""
    print("=" * 60)
    print("🎓 Live Voice AI Tutor")
    print("=" * 60)
    print()
    print("Instructions:")
    print("  • Speak your questions clearly")
    print("  • You can interrupt the AI by speaking while it talks")
    print("  • Press Ctrl+C to exit")
    print()
    
    tutor = LiveVoiceTutor()
    
    try:
        await tutor.connect()
    except KeyboardInterrupt:
        print("\n\n🛑 Stopping...")
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
    finally:
        tutor.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
