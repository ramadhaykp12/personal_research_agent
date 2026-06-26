import os
import uuid
from fastapi import FastAPI, BackgroundTasks
from pydantic import BaseModel
from langchain_google_genai import ChatGoogleGenerativeAI
from tavily import TavilyClient
from dotenv import load_dotenv

# Google Auth & Docs Imports
from google_auth_oauthlib.flow import InstalledAppFlow
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

# Setup
load_dotenv()
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

app = FastAPI()

# Inisialisasi Clients
tavily = TavilyClient(api_key=TAVILY_API_KEY)
llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash", google_api_key=GEMINI_API_KEY)

# Auth Google Docs (Solusi 2: OAuth 2.0)
SCOPES = ['https://www.googleapis.com/auth/documents']

def get_docs_service():
    creds = None
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file('client_secret_1075888351056-fkh3dcq932bmu46le2736utg399jr17f.apps.googleusercontent.com.json', SCOPES)
        creds = flow.run_local_server(port=0)
        with open('token.json', 'w') as token:
            token.write(creds.to_json())
    return build('docs', 'v1', credentials=creds)

tasks = {}
 
class ResearchRequest(BaseModel):
    topic: str

class SaveRequest(BaseModel):
    task_id: str
    title: str

def perform_research(task_id: str, topic: str):
    try:
        search_result = tavily.search(query=topic, search_depth="advanced")
        context = "\n\n".join([f"Source [{i+1}] ({res['url']}): {res['content']}" for i, res in enumerate(search_result['results'])])
        
        prompt = f"""
        Anda adalah asisten peneliti profesional. Buatlah laporan riset terstruktur menggunakan markdown.
        Gunakan gaya sitasi IEEE ([1], [2]). 
        Akhiri dengan bagian "Daftar Referensi".
        
        Bahan riset: {context}
        """
        
        summary = llm.invoke(prompt).content
        tasks[task_id] = {"status": "completed", "result": summary}
    except Exception as e:
        tasks[task_id] = {"status": "failed", "error": str(e)}

@app.post("/research/start")
async def start_research(request: ResearchRequest, background_tasks: BackgroundTasks):
    task_id = str(uuid.uuid4())
    tasks[task_id] = {"status": "processing", "result": None}
    background_tasks.add_task(perform_research, task_id, request.topic)
    return {"task_id": task_id, "status": "processing"}

@app.get("/research/status/{task_id}")
async def get_status(task_id: str):
    return tasks.get(task_id, {"status": "not_found"})

@app.post("/research/save-to-docs")
async def save_to_docs(request: SaveRequest):
    task = tasks.get(request.task_id)
    if not task or task["status"] != "completed":
        return {"error": "Task tidak ditemukan atau belum selesai"}
    
    # Inisialisasi service setiap kali dipanggil untuk memastikan kredensial aktif
    docs_service = get_docs_service()
    
    # 1. Buat Dokumen baru
    doc = docs_service.documents().create(body={'title': request.title}).execute()
    doc_id = doc.get('documentId')
    
    # 2. Tulis konten ke dokumen
    requests = [{'insertText': {'location': {'index': 1}, 'text': task["result"]}}]
    docs_service.documents().batchUpdate(documentId=doc_id, body={'requests': requests}).execute()
    
    return {"status": "success", "url": f"https://docs.google.com/document/d/{doc_id}/edit"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)