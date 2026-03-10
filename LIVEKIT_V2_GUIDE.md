# 🎓 Voice-to-Voice AI Agent with LiveKit - Complete Guide

## Overview

This implementation creates a **production-ready voice-to-voice AI tutor** using:
- ✅ **LiveKit Agents** (Python) for real-time WebRTC communication
- ✅ **Gemini 2.0 Flash Native Audio** for natural conversations
- ✅ **Pinecone RAG** for knowledge base queries
- ✅ **FastAPI** for token generation
- ✅ **React** with LiveKit components for frontend

---

## 📁 Files Created

### Backend (3 files):

1. **`livekit_rag_agent_v2.py`** - Main voice agent with RAG integration
2. **`routes/livekit_routes.py`** - FastAPI routes for token generation
3. **`final_backend.py`** - Your existing RAG system (already exists)

### Frontend (1 file):

3. **`react-rag-frontend/src/components/LiveKitVoiceTutor.tsx`** - React component

---

## 🚀 Quick Start

### Step 1: Install Dependencies

```bash
cd c:\pfe_najeh_saidani\code\Manuscript\rag

# Install LiveKit packages
pip install livekit-agents[google] livekit-api livekit-client
```

### Step 2: Configure Environment

Add to your `.env` file:

```bash
# LiveKit Configuration (get from cloud.livekit.io)
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=your_api_key_here
LIVEKIT_API_SECRET=your_api_secret_here

# Google AI Configuration
GOOGLE_API_KEY=your_google_api_key

# Pinecone (already configured)
PINECONE_API_KEY=pcsk_xxx
PINECONE_INDEX_NAME=ragsys
```

### Step 3: Create LiveKit Cloud Account

1. Go to [cloud.livekit.io](https://cloud.livekit.io)
2. Create a free account
3. Create a new project
4. Get your API credentials (URL, API Key, Secret)

### Step 4: Run the Services

You need to run **THREE servers**:

#### Server 1: FastAPI Backend (includes RAG + Token endpoint)

Add the route to your existing `main.py` or `final_backend.py`:

```python
# In main.py or final_backend.py
from routes.livekit_routes import app as livekit_app

# Mount or include the routes
app.mount("/api", livekit_app)
```

Or run separately:

```bash
python -m uvicorn routes.livekit_routes:app --host 0.0.0.0 --port 8001
```

#### Server 2: LiveKit Agent Worker

```bash
python livekit_rag_agent_v2.py dev
```

#### Server 3: React Frontend

```bash
cd react-rag-frontend
npm install @livekit/components-react @livekit/components-styles livekit-client
npm run dev
```

---

## 🏗️ Architecture

```
┌─────────────────────────┐
│   React Frontend        │
│   LiveKitVoiceTutor.tsx │
└──────────┬──────────────┘
           │
           │ 1. GET /get-token
           ↓
┌─────────────────────────┐
│   FastAPI :8001         │
│   (Token Generator)     │
└──────────┬──────────────┘
           │
           │ 2. Returns {token, url}
           ↓
┌─────────────────────────┐
│   LiveKit Cloud         │
│   (WebRTC Server)       │
└──────────┬──────────────┘
           │
           │ 3. WebSocket + DataChannel
           ↓
┌─────────────────────────┐
│   Agent Worker          │
│   livekit_rag_agent_v2  │
│   ├─ Gemini 2.0 Flash   │
│   └─ RAG (Pinecone)     │
└─────────────────────────┘
```

---

## 💬 How It Works

### 1. Frontend Requests Token

```typescript
// LiveKitVoiceTutor.tsx
const response = await fetch("http://localhost:8001/get-token", {
  method: "POST",
  body: JSON.stringify({ 
  room: `rag-tutor-${Date.now()}`,
    name: "Student"
  }),
});
const { token, url } = await response.json();
```

### 2. Frontend Connects to LiveKit

```typescript
<LiveKitRoom token={token} serverUrl={url} connect={true}>
  <LiveKitVoiceTutor />
</LiveKitRoom>
```

### 3. Agent Automatically Joins

```python
# livekit_rag_agent_v2.py
@entrypoint(ctx: JobContext)
    await ctx.connect()  # Joins same room
    agent = RAGTutorAgent()
    await session.start(agent=agent, room=ctx.room)
```

### 4. Dual-Mode Communication

**Voice Path:**
```
User speaks → LiveKit streams audio → Agent receives
                                      ↓
                              Gemini STT → LLM
                                      ↓
                              Gemini TTS → Audio
                                      ↓
                              LiveKit → User's speakers
```

**Text Path (DataChannel):**
```python
# Agent sends text via data channel
await agent.send_text_response(text)
```

```typescript
// Frontend receives text
dataChannel.onmessage = (event) => {
  const message = JSON.parse(event.data);
  setTranscript((prev) => [...prev, message]);
};
```

---

## 🎯 Key Features

### ✅ RAG Integration

Before responding, the agent queries Pinecone:

```python
@function_tool
async def query_tutor_knowledge(self, question: str) -> str:
   if not rag_system.initialized:
       return "Course materials not available."
    
   response = await rag_system.query(question)
   return str(response)[:2000]
```

### ✅ Dual-Mode Output

Sends both audio AND text simultaneously:

```python
# Send via DataChannel for frontend display
async def send_text_response(self, text: str):
   if self._data_channel.state == rtc.DataChannelState.OPEN:
        message = {
            "type": "assistant_response",
            "text": text,
            "timestamp": datetime.now().isoformat(),
        }
        self._data_channel.send_string(message)
```

### ✅ Real-Time Transcription

Event listener captures conversation items:

```python
@session.on("conversation_item_added")
def on_conversation_item(event):
    msg = getattr(event, 'item', event)
  role = getattr(msg, 'role', 'unknown')
    content = msg.text_content()
    
    # Log and potentially send to frontend
  if role == 'assistant':
        asyncio.create_task(
            session.agent.send_text_response(content)
        )
```

---

## 🧪 Testing

### Test Token Endpoint

```bash
curl -X POST http://localhost:8001/get-token \
  -H "Content-Type: application/json" \
  -d '{"room":"test-room","name":"John"}'
```

Expected response:
```json
{
  "token": "eyJhbGciOiJIUzI1NiIs...",
  "url": "wss://your-project.livekit.cloud",
  "room": "test-room",
  "expires_in": 3600
}
```

### Test Agent in Console Mode

```bash
python livekit_rag_agent_v2.py console
```

Speak into your microphone and test RAG queries!

### Test Frontend Component

In your React app:

```tsx
import LiveKitVoiceTutorWrapper from './components/LiveKitVoiceTutor';

function App() {
  return (
    <Routes>
      <Route path="/voice-tutor" element={<LiveKitVoiceTutorWrapper />} />
    </Routes>
  );
}
```

---

## 🔧 Customization

### Change Voice

Available Gemini voices:

```python
model = google.realtime.RealtimeModel(
    voice="Zephyr",  # Options: Puck, Charon, Kore, Fenrir, Aoede, Leda, Orus, Zephyr
    ...
)
```

### Modify Personality

Edit instructions in `RealtimeModel`:

```python
instructions="""You are a patient and encouraging AI tutor.
Explain complex concepts in simple terms.
Always ask follow-up questions to check understanding."""
```

### Adjust Temperature

Higher = more creative, Lower = more focused:

```python
model = google.realtime.RealtimeModel(
    temperature=0.7,  # Default: 0.6
    ...
)
```

---

## 🛠️ Troubleshooting

### Issue: "Failed to get token"

**Symptoms**: Frontend shows connection error

**Solutions**:
1. Check FastAPI server running: `http://localhost:8001/health`
2. Verify LIVEKIT credentials in `.env`
3. Check CORS allows frontend origin

### Issue: "Agent not connecting"

**Symptoms**: Frontend connects but no audio from agent

**Solutions**:
1. Ensure `python livekit_rag_agent_v2.py dev` is running
2. Check LiveKit Cloud dashboard for active workers
3. Verify GOOGLE_API_KEY is valid

### Issue: "RAG not available"

**Solutions**:
1. Check Pinecone credentials
2. Verify RAG initialized: `python-c "from final_backend import rag_system; print(rag_system.initialized)"`
3. Ensure Pinecone index exists

### Issue: "No text displayed"

**Solutions**:
1. Check data channel name matches: `"rag-text-channel"`
2. Verify DataChannel state is OPEN before sending
3. Check browser console for errors

---

## 📊 Costs & Limits

### LiveKit Cloud Free Tier
- ✅ **1,000 participant-minutes/month free**
- After free tier: $0.004/minute
- Example: 10-minute call = $0.04

### Google Gemini API
- ✅ **Free tier**: 60 requests/minute
- Paid: ~$0.000125 per request

### Pinecone
- ✅ **Free starter plan**: 1 index, 100K vectors

**Total estimated cost for testing: FREE** 🎉

---

## 🎯 Next Steps

### Immediate (Test Locally -15 minutes)
1. ✅ Install dependencies
2. ✅ Add LIVEKIT credentials to `.env`
3. ✅ Run FastAPI server: `python -m uvicorn routes.livekit_routes:app --port 8001`
4. ✅ Run agent worker: `python livekit_rag_agent_v2.py dev`
5. ✅ Test frontend component

### Short-term (Deploy to Cloud - 30 minutes)
1. Create LiveKit Cloud account
2. Deploy agent: `lk agent deploy`
3. Update frontend URL to production
4. Test from different devices

### Long-term (Production Features)
1. Set up Telnyx for phone calls
2. Configure Supabase recording
3. Add webhook analytics
4. Monitor usage and optimize costs

---

## 📚 Resources

- **LiveKit Docs**: https://docs.livekit.io
- **Agents Framework**: https://github.com/livekit/agents
- **Gemini 2.0 Flash**: https://ai.google.dev/gemini-api/docs/native-audio
- **Your Code**: See created files above

---

## ✨ Summary

You now have a **complete, production-ready voice-to-voice AI tutor**:

- ✅ **Backend**: LiveKit agent with RAG + Gemini 2.0 Flash
- ✅ **Frontend**: React component with LiveKit integration
- ✅ **Token Service**: FastAPI route for authentication
- ✅ **Dual-Mode**: Audio + Text output simultaneously
- ✅ **Documentation**: Complete setup guides

**Three servers to run:**
1. FastAPI (`python -m uvicorn routes.livekit_routes:app --port 8001`)
2. Agent Worker (`python livekit_rag_agent_v2.py dev`)
3. React Frontend (`npm run dev`)

**Then test your voice tutor!** 🎓🎤

---

**Questions? Check the code comments or LiveKit documentation!** 📚
