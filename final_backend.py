import os
from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import shutil
from typing import List
import uvicorn
import threading
import time
import base64

# Load environment variables
load_dotenv()

app = FastAPI(title="RAG Document Assistant API")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_DIR = "./data"
os.makedirs(DATA_DIR, exist_ok=True)

# ---------------------------
# Pydantic models
# ---------------------------

class ChatRequest(BaseModel):
    query: str
    history: List[str] = []

class ChatResponse(BaseModel):
    response: str
    history: List[str]

class VoiceChatResponse(BaseModel):
    transcript: str
    answer: str
    audio_base64: str
    audio_format: str = "wav"

uploaded_documents = {}

# ---------------------------
# RAG SYSTEM
# ---------------------------

class SimpleRAG:
    def __init__(self):
        self.initialized = False
        self.index = None
        self.query_engine = None
        self.storage_context = None

    def initialize(self):
        try:
            from pinecone import Pinecone
            from llama_index.llms.google_genai import GoogleGenAI
            from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
            from llama_index.vector_stores.pinecone import PineconeVectorStore
            from llama_index.core import VectorStoreIndex, StorageContext, Settings

            GOOGLE_KEY = os.getenv("GOOGLE_API_KEY")
            PINECONE_KEY = os.getenv("PINECONE_API_KEY")
            INDEX_NAME = os.getenv("PINECONE_INDEX_NAME")

            if not all([GOOGLE_KEY, PINECONE_KEY, INDEX_NAME]):
                raise ValueError("Missing environment variables")

            print("✅ Loading RAG components...")

            # 🔥 FIX 1 — Reduce number of embedding calls
            Settings.embed_model = GoogleGenAIEmbedding(
                model_name="models/gemini-embedding-001",
                api_key=GOOGLE_KEY,
                dimensions=768,
                embed_batch_size=20  # IMPORTANT FIX
            )

            Settings.llm = GoogleGenAI(
                model="gemini-2.5-flash",
                api_key=GOOGLE_KEY
            )

            # 🔥 FIX 2 — Better chunk control
            Settings.chunk_size = 1500
            Settings.chunk_overlap = 200
            Settings.embed_batch_size = 1  # Minimum batch size to prevent rate limits

            pc = Pinecone(api_key=PINECONE_KEY)
            pinecone_index = pc.Index(INDEX_NAME)

            vector_store = PineconeVectorStore(pinecone_index=pinecone_index)
            storage_context = StorageContext.from_defaults(vector_store=vector_store)

            # Load existing index (no rebuild)
            self.index = VectorStoreIndex.from_vector_store(vector_store)

            self.query_engine = self.index.as_query_engine(
                similarity_top_k=5,
                system_prompt=(
                    "You are an educational AI tutor. "
                    "Only answer using the provided course materials. "
                    "If information is not found, say 'Not found in course materials.'"
                )
            )

            self.storage_context = storage_context
            self.initialized = True

            print("✅ RAG system initialized successfully")
            return True

        except Exception as e:
            print(f"⚠️ RAG initialization failed: {e}")
            self.initialized = False
            return False

    async def query(self, question: str):
        if not self.initialized or not self.query_engine:
            return "RAG system not initialized"

        try:
            response = await self.query_engine.aquery(question)
            return str(response)
        except Exception as e:
            print(f"RAG query error: {str(e)}")
            return f"Error processing query: {str(e)}"

    def add_documents(self, documents):
        """
        🔥 FIX 3 — Insert documents instead of rebuilding index
        Prevents re-embedding everything.
        """
        if not self.initialized:
            return False

        try:
            for doc in documents:
                self.index.insert(doc)
                time.sleep(0.3)  # 🔥 Small delay to avoid quota spike

            return True

        except Exception as e:
            print(f"Error adding documents: {e}")

            # 🔥 Simple quota protection
            if "429" in str(e):
                print("⚠️ Rate limit hit. Waiting 60 seconds...")
                time.sleep(60)

            return False


rag_system = SimpleRAG()

def initialize_rag_background():
    rag_system.initialize()

def startup_event():
    thread = threading.Thread(target=initialize_rag_background)
    thread.daemon = True
    thread.start()
    print("🔄 RAG initialization started in background...")

# Call startup event directly to avoid deprecation warning
startup_event()

# ---------------------------
# ROUTES
# ---------------------------

@app.get("/")
async def root():
    return {
        "message": "RAG Document Assistant API is running",
        "rag_available": rag_system.initialized
    }

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "documents_processed": len(uploaded_documents),
        "rag_available": rag_system.initialized
    }

@app.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    try:
        allowed_types = {
            'application/pdf': '.pdf',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
            'text/plain': '.txt',
            'text/csv': '.csv'
        }

        if file.content_type not in allowed_types:
            raise HTTPException(status_code=400, detail="File type not supported")

        file_path = os.path.join(DATA_DIR, file.filename)
        counter = 1
        base_name, ext = os.path.splitext(file.filename)

        while os.path.exists(file_path):
            new_filename = f"{base_name}_{counter}{ext}"
            file_path = os.path.join(DATA_DIR, new_filename)
            counter += 1

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        saved_filename = os.path.basename(file_path)

        uploaded_documents[saved_filename] = {
            "filename": saved_filename,
            "size": os.path.getsize(file_path),
            "status": "uploaded",
            "path": file_path
        }

        return uploaded_documents[saved_filename]

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")

@app.get("/documents")
async def list_documents():
    return list(uploaded_documents.values())

@app.post("/process")
async def process_documents():
    try:
        if not uploaded_documents:
            raise HTTPException(status_code=400, detail="No documents to process")

        # 🔥 FIX 4 — Process ONLY new documents
        new_files = [
            doc["path"]
            for doc in uploaded_documents.values()
            if doc["status"] != "processed"
        ]

        if not new_files:
            return {"message": "No new documents to process"}

        for filename in uploaded_documents:
            if uploaded_documents[filename]["status"] != "processed":
                uploaded_documents[filename]["status"] = "processing"

        if rag_system.initialized:
            from llama_index.core import SimpleDirectoryReader
            documents = SimpleDirectoryReader(input_files=new_files).load_data()
            rag_system.add_documents(documents)
        else:
            time.sleep(2)

        for filename in uploaded_documents:
            uploaded_documents[filename]["status"] = "processed"

        return {
            "message": "Documents processed successfully",
            "count": len(new_files)
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Processing failed: {str(e)}")

@app.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    try:
        processed_docs = [
            doc for doc in uploaded_documents.values()
            if doc["status"] == "processed"
        ]

        if not processed_docs:
            return ChatResponse(
                response="Please upload and process documents first.",
                history=request.history
            )

        if rag_system.initialized:
            response_text = await rag_system.query(request.query)
        else:
            response_text = "RAG system not ready."

        new_history = request.history + [
            f"User: {request.query}",
            f"Assistant: {response_text}"
        ]

        return ChatResponse(
            response=response_text,
            history=new_history
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/chat-voice", response_model=VoiceChatResponse)
async def chat_voice_endpoint(audio_file: UploadFile = File(...)):
    """
    Voice-to-Voice Chat using Google Gemini 2.5 Flash
    
    STT: Gemini native speech recognition (excellent accuracy)
    TTS: Gemini native neural voices (natural sounding)
    
    Accepts audio file, transcribes it, queries RAG, and returns audio.
    Does not block RAG initialization - runs asynchronously.
    Single provider: Google Gemini for everything!
    """
    from services.voice_processor import get_voice_processor, is_voice_available
    
    # Check if voice processing is available
    if not is_voice_available():
        raise HTTPException(
            status_code=503,
            detail="Voice processing not configured. Please add GOOGLE_API_KEY to your .env file."
        )
    
    voice_processor = get_voice_processor()
    
    try:
        # Read audio file
        audio_bytes = await audio_file.read()
        
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio file")
        
        # Step 1: Transcribe audio to text using Whisper Large V3 Turbo
        print(f"🎤 Transcribing audio ({len(audio_bytes)} bytes)...")
        transcribed_text = await voice_processor.transcribe_audio(audio_bytes)
        print(f"✅ Transcribed: '{transcribed_text}'")
        
        if not transcribed_text.strip():
            raise HTTPException(status_code=400, detail="No speech detected in audio")
        
        # Step 2: Query RAG system with transcribed text
        print(f"🧠 Querying RAG with: '{transcribed_text}'")
        processed_docs = [
            doc for doc in uploaded_documents.values()
            if doc["status"] == "processed"
        ]
        
        if not processed_docs:
            answer_text = "Please upload and process documents first before asking questions."
        elif rag_system.initialized:
            answer_text = await rag_system.query(transcribed_text)
        else:
            answer_text = "RAG system not ready."
        
        print(f"💬 RAG Answer: '{answer_text}'")
        
        # Step 3: Convert answer to speech using SpeechT5
        print(f"🔊 Generating speech response...")
        audio_response = await voice_processor.text_to_speech(answer_text)
        
        # Step 4: Convert audio to base64 for JSON transmission
        audio_base64 = base64.b64encode(audio_response).decode('utf-8')
        
        print(f"✅ Voice response generated ({len(audio_base64)} chars base64)")
        
        return VoiceChatResponse(
            transcript=transcribed_text,
            answer=answer_text,
            audio_base64=audio_base64,
            audio_format="wav"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ Voice chat error: {e}")
        raise HTTPException(status_code=500, detail=f"Voice processing failed: {str(e)}")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001)