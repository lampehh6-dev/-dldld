# 🎓 RAG School - AI Learning Assistant

An intelligent educational platform that combines document-based learning with natural voice conversations.

---

## ✨ Features

### 📚 Document-Based Learning
- Upload PDF, DOCX, TXT, CSV files
- Automatic vector embedding creation
- Semantic search across all materials
- Context-aware answers

### 🎤 Real-Time Voice Interface
- Natural spoken conversations with AI
- Interruptible responses (barge-in)
- Ultra-low latency (<1 second)
- Professional audio quality (24kHz)

### 🤖 Advanced AI Capabilities
- Google Gemini 2.5 Flash for RAG queries
- Gemini Live API for voice conversations
- Pinecone vector database for fast retrieval
- Contextual understanding of educational content

---

## 🚀 Quick Start

### Prerequisites

- Python 3.9+
- Node.js 18+
- Google Gemini API key
- Pinecone API key

### Installation

#### 1. Backend Setup

```bash
# Install Python dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
# Edit .env with your API keys
```

#### 2. Frontend Setup

```bash
cd frontend
npm install
```

### Running the Application

#### Start Backend Server

```bash
cd backend
uvicorn main:app --reload --port 8001
```

#### Start Frontend Development Server

```bash
cd frontend
npm run dev
```

Visit `http://localhost:5173` in your browser.

---

## 📁 Project Structure

```
rag/
├── backend/                    # Python FastAPI backend
│   ├── main.py                 # Main application server
│   └── services/               # Business logic services
│
├── frontend/                   # React + Vite frontend
│   ├── src/
│   │   ├── components/         # React components
│   │   └── utils/              # Utility functions
│   └── public/
│
├── scripts/                    # Utility scripts
├── examples/                   # Example code
├── tests/                      # Test files
├── docs/                       # Documentation
├── data/                       # Sample documents
└── services/                   # Shared services
```

---

## 🎯 Usage Examples

### Upload Documents

1. Drag & drop files onto the upload zone
2. Click "Process & Build Vector Store"
3. Wait for processing to complete

### Ask Questions

**Text Chat:**
- Type your question in the chat input
- Press "Send" or hit Enter

**Voice Chat:**
- Click the microphone button 🎤
- Speak your question naturally
- Listen to AI's spoken response
- Interrupt anytime by clicking or speaking

---

## 🔧 Configuration

### Environment Variables (.env)

```env
GOOGLE_API_KEY=your_google_gemini_key
PINECONE_API_KEY=your_pinecone_key
PINECONE_INDEX_NAME=ragsys
```

### Audio Configuration

Default settings (optimized for speech):
- Input: 16kHz, 16-bit, Mono
- Output: 24kHz, 16-bit, Mono
- Chunk size: 1024 frames

---

## 🛠️ Technology Stack

### Backend
- **FastAPI** - Modern Python web framework
- **Google Gemini** - LLM and voice processing
- **Pinecone** - Vector database
- **LlamaIndex** - RAG orchestration
- **WebSockets** - Real-time communication

### Frontend
- **React 19** - UI framework
- **TypeScript** - Type safety
- **Vite** - Build tool
- **Tailwind CSS** - Styling
- **Web Audio API** - Audio processing

---

## 📚 Documentation

- **[Architecture Guide](docs/ARCHITECTURE.md)** - System design overview
- **[Setup Guide](docs/SETUP.md)** - Detailed installation instructions
- **[Voice System](docs/VOICE_SYSTEM.md)** - Voice feature documentation
- **[Troubleshooting](docs/TROUBLESHOOTING.md)** - Common issues and solutions

---

## 🧪 Testing

```bash
# Run backend tests
pytest tests/

# Test voice features
python tests/test_voice.py

# Frontend tests
cd frontend
npm test
```

---

## 🎓 Educational Use Cases

### Language Learning
Practice pronunciation and conversation with AI tutor

### Homework Help
Get instant answers about course materials

### Accessibility
Voice-first interface for students who can't type

### Multitasking
Learn while taking notes or doing other activities

---

## 🔒 Security Considerations

For production deployment:
1. Use WSS (WebSocket Secure) instead of WS
2. Implement authentication tokens
3. Add rate limiting to prevent abuse
4. Enable CORS only for trusted domains

---

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Write/update tests
5. Submit a pull request

---

## 📝 License

MIT License - See LICENSE file for details

---

## 👥 Authors

RAG School Team - Educational AI Solutions

---

## 🙏 Acknowledgments

- Google Gemini API for AI capabilities
- Pinecone for vector storage
- LlamaIndex for RAG framework
- FastAPI community
- React community

---

## 📞 Support

For issues and questions:
- Check [documentation](docs/)
- Review [troubleshooting guide](docs/TROUBLESHOOTING.md)
- Open an issue on GitHub

---

**Last Updated:** March 7, 2026  
**Version:** 2.0  
**Status:** Production Ready
