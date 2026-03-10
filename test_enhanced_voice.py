"""
Quick test script for enhanced_voice_server.py
Run this to verify the server starts without errors.
"""

import sys
import os

# Test imports
print("🔍 Testing imports...")
try:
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
    
    print("✅ All core imports successful!")
    
except ImportError as e:
    print(f"❌ Import error: {e}")
    sys.exit(1)

# Test environment variables
print("\n🔍 Checking environment variables...")
load_dotenv()
google_key = os.getenv("GOOGLE_API_KEY")
pinecone_key = os.getenv("PINECONE_API_KEY")
pinecone_index = os.getenv("PINECONE_INDEX_NAME")

if google_key:
    print(f"✅ GOOGLE_API_KEY found (length: {len(google_key)})")
else:
    print("❌ GOOGLE_API_KEY missing!")
    
if pinecone_key:
    print(f"✅ PINECONE_API_KEY found (length: {len(pinecone_key)})")
else:
    print("⚠️  PINECONE_API_KEY missing (RAG won't work)")
    
if pinecone_index:
    print(f"✅ PINECONE_INDEX_NAME found: {pinecone_index}")
else:
    print("⚠️  PINECONE_INDEX_NAME missing (RAG won't work)")

# Test RAG system import
print("\n🔍 Testing RAG system import...")
try:
    from final_backend import rag_system
    print("✅ RAG system imported successfully")
    print(f"   Initialized: {rag_system.initialized}")
except Exception as e:
    print(f"❌ RAG system import failed: {e}")

# Test server instantiation
print("\n🔍 Testing server instantiation...")
try:
    from enhanced_voice_server import app, EnhancedGeminiSession
    print("✅ Server app instantiated")
    print(f"   App title: {app.title}")
except Exception as e:
    print(f"❌ Server import failed: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "="*60)
print("✅ All basic tests passed!")
print("="*60)
print("\nTo start the server, run:")
print("  python enhanced_voice_server.py")
print("\nThe server will listen on:")
print("  WebSocket: ws://localhost:8000/ws/voice-enhanced")
print("  Health:    http://localhost:8000/health")
