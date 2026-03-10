# 🎓 Voice-to-Voice AI Agent - LiveKit + Gemini 2.0 + RAG

## Complete Implementation Guide

This is a **production-ready voice-to-voice AI tutor** that combines:
- 🎙️ **LiveKit Agents** for real-time WebRTC communication
- 🤖 **Gemini 2.0 Flash Native Audio** for natural conversations
- 📚 **Pinecone RAG** for knowledge base queries
- ⚡ **FastAPI** for token generation
- ⚛️ **React** with LiveKit components for frontend

---

## ✨ What You Get

### Backend Files (3 files):

1. **`livekit_rag_agent_v2.py`** - Main voice agent
   - ✅ Joins LiveKit rooms automatically
   - ✅ Listens to user via microphone
   - ✅ Uses Gemini 2.0 Flash for responses
   - ✅ Queries Pinecone RAG before responding
   - ✅ Sends dual-mode output (audio + text)

2. **`routes/livekit_routes.py`** - FastAPI routes
   - ✅ `/get-token` - Generate LiveKit access tokens
   - ✅ `/health` - Health check endpoint
   - ✅ `/rooms` - List active rooms

3. **`final_backend.py`** - Your existing RAG system (already exists)

### Frontend Files (2 files):

4. **`react-rag-frontend/src/components/LiveKitVoiceTutor.tsx`** - Main component
   - ✅ Connects to LiveKit room
   - ✅ Manages microphone
   - ✅ Displays real-time transcriptions
   - ✅ Shows call duration
   - ✅ Beautiful gradient UI

5. **`react-rag-frontend/src/examples/VoiceTutorIntegrationExamples.tsx`** - Integration examples
   - ✅ Route integration
   - ✅ Modal popup
   - ✅ Full page
   - ✅ Dashboard integration

### Documentation (1 file):

6. **`LIVEKIT_V2_GUIDE.md`** - Complete setup guide

---

## 🚀 Quick Start (15 minutes)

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

# Google AI
GOOGLE_API_KEY=your_google_api_key

# Pinecone (already configured)
PINECONE_API_KEY=pcsk_xxx
PINECONE_INDEX_NAME=ragsys
```

### Step 3: Create LiveKit Account

1. Go to [cloud.livekit.io](https://cloud.livekit.io)
2. Sign up (free)
3. Create a project
4. Copy credentials to `.env`

### Step 4: Run Three Servers

**Terminal 1- FastAPI (Token Server):**
```bash
python -m uvicorn routes.livekit_routes:app --host 0.0.0.0 --port 8001
```

Output:
```
🎫 LiveKit Integration API
============================================================
📍 Endpoints:
   POST   http://localhost:8001/get-token
   GET    http://localhost:8001/health
============================================================
```

**Terminal 2 - Agent Worker:**
```bash
python livekit_rag_agent_v2.py dev
```

Output:
```
🎙️ Call started - Room: rag-tutor-xxx
✅ Greeting sent
🤖 AGENT: Hello! I'm your AI tutor...
```

**Terminal 3 - React Frontend:**
```bash
cd react-rag-frontend

# Install LiveKit React packages
npm install @livekit/components-react @livekit/components-styles livekit-client

# Run dev server
npm run dev
```

---

## 💬 How It Works

### Flow Diagram

```
User Opens App
      ↓
Click "Start Voice Session"
      ↓
Frontend requests token from FastAPI
      ↓
FastAPI returns {token, url}
      ↓
Frontend connects to LiveKit Cloud
      ↓
Agent automatically joins same room
      ↓
Conversation begins:
  User speaks → LiveKit → Agent → Gemini → RAG Query → Response
      ↓
Dual output:
  • Audio → LiveKit → User's speakers
  • Text → DataChannel → Frontend display
```

### Code Flow

**1. Frontend Gets Token:**
```typescript
const response = await fetch("http://localhost:8001/get-token", {
  method: "POST",
  body: JSON.stringify({ 
  room: `rag-tutor-${Date.now()}`,
    name: "Student"
  }),
});
const { token, url } = await response.json();
```

**2. Frontend Connects:**
```typescript
<LiveKitRoom token={token} serverUrl={url} connect={true}>
  <LiveKitVoiceTutor />
</LiveKitRoom>
```

**3. Agent Joins:**
```python
@entrypoint(ctx: JobContext)
    await ctx.connect()  # Auto-joins room
    agent = RAGTutorAgent()
    await session.start(agent=agent, room=ctx.room)
```

**4. Conversation Happens:**
```
User: "What is machine learning?"
  ↓
Agent hears → Transcribes → Queries RAG → Responds
  ↓
Audio: "Machine learning is..." → Speakers
Text: "Machine learning is..." → Chat display
```

---

## 🎯 Key Features

### 1. RAG Integration

Before responding, agent queries Pinecone:

```python
@function_tool
async def query_tutor_knowledge(self, question: str) -> str:
  if not rag_system.initialized:
      return "Course materials not available."
    
  response = await rag_system.query(question)
  return str(response)[:2000]
```

**Example:**
```
User: "What did the course say about neural networks?"
  ↓
Agent calls: query_tutor_knowledge("neural networks")
  ↓
RAG queries Pinecone → Returns relevant chunks
  ↓
Agent responds with retrieved context
```

### 2. Dual-Mode Output

Sends audio AND text simultaneously:

**Backend (Python):**
```python
async def send_text_response(self, text: str):
  if self._data_channel.state == rtc.DataChannelState.OPEN:
        message = {
            "type": "assistant_response",
            "text": text,
            "timestamp": datetime.now().isoformat(),
        }
        self._data_channel.send_string(message)
```

**Frontend (TypeScript):**
```typescript
dataChannel.onmessage = (event: MessageEvent) => {
  const message: TranscriptMessage = JSON.parse(event.data);
  setTranscript((prev) => [...prev, message]);
};
```

### 3. Real-Time Transcription

Event listener captures all conversation:

```python
@session.on("conversation_item_added")
def on_conversation_item(event):
    msg = getattr(event, 'item', event)
  role = getattr(msg, 'role', 'unknown')
    content = msg.text_content()
    
  if role == 'assistant':
        # Send to frontend for display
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

Expected:
```json
{
  "token": "eyJhbGciOiJIUzI1NiIs...",
  "url": "wss://your-project.livekit.cloud",
  "room": "test-room",
  "expires_in": 3600
}
```

### Test Agent (Console Mode)

```bash
python livekit_rag_agent_v2.py console
```

Speak into microphone and ask questions!

### Test Frontend

Add route to your `App.tsx`:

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

Navigate to `/voice-tutor` and test!

---

## 🔧 Customization

### Change Voice

```python
model = google.realtime.RealtimeModel(
    voice="Zephyr",  # Options: Puck, Charon, Kore, Fenrir, Aoede, Leda, Orus, Zephyr
    ...
)
```

### Modify Personality

```python
instructions="""You are a patient and encouraging AI tutor.
Explain complex concepts in simple terms.
Always ask follow-up questions."""
```

### Adjust Temperature

```python
model = google.realtime.RealtimeModel(
    temperature=0.7,  # Higher = more creative
    ...
)
```

---

## 🛠️ Troubleshooting

| Problem | Solution |
|---------|----------|
| **"Failed to get token"** | Check FastAPI running at port 8001 |
| **"Agent not connecting"** | Ensure `python livekit_rag_agent_v2.py dev` is running |
| **"No audio heard"** | Grant mic permissions, try Chrome/Edge |
| **"RAG not available"** | Verify Pinecone credentials in .env |
| **"No text displayed"** | Check data channel name matches |

---

## 📊 Costs

### Free Tiers

```
LiveKit Cloud: 1,000 minutes/month free
Google Gemini: 60 requests/minute free
Pinecone: 1 index, 100K vectors free
```

### Example Usage

```
100 calls × 10 minutes = 1,000 minutes
= FREE per month!
```

After free tier: ~$4-10/month for moderate usage

---

## 📁 Project Structure

```
rag/
├── Backend:
│   ├── livekit_rag_agent_v2.py     ← Main agent
│   ├── routes/
│   │   └── livekit_routes.py        ← Token generator
│   └── final_backend.py             ← Your RAG system
│
├── Frontend:
│   └── react-rag-frontend/src/
│       ├── components/
│       │   └── LiveKitVoiceTutor.tsx  ← Main component
│       └── examples/
│           └── VoiceTutorIntegrationExamples.tsx
│
└── Documentation:
    └── LIVEKIT_V2_GUIDE.md          ← Detailed guide
```

---

## 🎯 Next Steps

### Immediate (Test Now)
1. ✅ Install dependencies
2. ✅ Add credentials to `.env`
3. ✅ Run three servers
4. ✅ Test with frontend

### This Week
1. ✅ Understand code flow
2. ✅ Customize personality
3. ✅ Upload course materials to Pinecone
4. ✅ Test thoroughly

### This Month (Production)
1. ✅ Deploy to LiveKit Cloud
2. ✅ Set up monitoring
3. ✅ Add analytics webhooks
4. ✅ Optimize costs

---

## 📚 Resources

- **Setup Guide**: [`LIVEKIT_V2_GUIDE.md`](./LIVEKIT_V2_GUIDE.md)
- **Integration Examples**: See `VoiceTutorIntegrationExamples.tsx`
- **LiveKit Docs**: https://docs.livekit.io
- **Gemini Audio**: https://ai.google.dev/gemini-api/docs/native-audio

---

## ✨ Summary

You now have a **complete voice-to-voice AI tutor**:

- ✅ **Backend**: LiveKit agent + Gemini 2.0 + RAG
- ✅ **Frontend**: React component with LiveKit
- ✅ **Token Service**: FastAPI route
- ✅ **Dual-Mode**: Audio + Text output
- ✅ **Documentation**: Complete guides

**Three commands to run:**
```bash
# Terminal 1
python -m uvicorn routes.livekit_routes:app --port 8001

# Terminal 2
python livekit_rag_agent_v2.py dev

# Terminal 3
cd react-rag-frontend && npm run dev
```

**Then test!** 🎓🎤

---

**Questions? Check [`LIVEKIT_V2_GUIDE.md`](./LIVEKIT_V2_GUIDE.md) or the code comments!** 📚
