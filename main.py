import os
from dotenv import load_dotenv
from pinecone import Pinecone
from llama_index.llms.google_genai import GoogleGenAI
from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
from llama_index.vector_stores.pinecone import PineconeVectorStore
from llama_index.core import (
    VectorStoreIndex,
    SimpleDirectoryReader,
    StorageContext,
    Settings
)

# --------------------------------------------------
# 1️⃣ LOAD ENVIRONMENT VARIABLES (Windows-safe)
# --------------------------------------------------
load_dotenv(dotenv_path=".env")

GOOGLE_KEY = os.getenv("GOOGLE_API_KEY")
PINECONE_KEY = os.getenv("PINECONE_API_KEY")
INDEX_NAME = os.getenv("PINECONE_INDEX_NAME")

if not GOOGLE_KEY:
    raise ValueError("❌ GOOGLE_API_KEY not found in .env")

if not PINECONE_KEY:
    raise ValueError("❌ PINECONE_API_KEY not found in .env")

if not INDEX_NAME:
    raise ValueError("❌ PINECONE_INDEX_NAME not found in .env")

print("✅ Environment variables loaded successfully.")

# --------------------------------------------------
# 2️⃣ CONFIGURE GEMINI MODELS
# --------------------------------------------------
Settings.embed_model = GoogleGenAIEmbedding(
    model_name="models/gemini-embedding-001",  # Updated to available model
    api_key=GOOGLE_KEY,
    dimensions=768  # Match Pinecone index dimension
)

Settings.llm = GoogleGenAI(
    model="gemini-2.5-flash",   # Updated to latest available model
    api_key=GOOGLE_KEY
)

Settings.chunk_size = 1024

# --------------------------------------------------
# 3️⃣ CONNECT TO PINECONE
# --------------------------------------------------
pc = Pinecone(api_key=PINECONE_KEY)
pinecone_index = pc.Index(INDEX_NAME)

vector_store = PineconeVectorStore(pinecone_index=pinecone_index)
storage_context = StorageContext.from_defaults(vector_store=vector_store)

# --------------------------------------------------
# 4️⃣ LOAD EXISTING INDEX (NO RE-INDEX)
# --------------------------------------------------
index = VectorStoreIndex.from_vector_store(
    vector_store=vector_store
)

# --------------------------------------------------
# 5️⃣ OPTIONAL: INDEX NEW FILES ONLY IF DATA EXISTS
# --------------------------------------------------
DATA_PATH = "./data"

if os.path.exists(DATA_PATH) and os.listdir(DATA_PATH):
    print("📚 Reading school files...")
    documents = SimpleDirectoryReader(DATA_PATH).load_data()

    print("📌 Adding documents to Pinecone...")
    index = VectorStoreIndex.from_documents(
        documents,
        storage_context=storage_context,
        show_progress=True
    )
else:
    print("⚠️ No files found in /data folder. Skipping indexing.")

# --------------------------------------------------
# 6️⃣ QUERY TEST
# --------------------------------------------------
query_engine = index.as_query_engine(
    similarity_top_k=5,
    system_prompt=(
        "You are an educational AI tutor. "
        "Only answer using the provided course materials. "
        "If information is not found, say 'Not found in course materials.'"
    )
)

response = query_engine.query(
    "Summarize the most important definition from these files."
)

print("\n🧠 AI Response:\n")
print(response)