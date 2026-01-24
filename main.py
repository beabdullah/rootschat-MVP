from fastapi import FastAPI, UploadFile, File, HTTPException, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from PyPDF2 import PdfReader
from anthropic import Anthropic
import uuid
import re
import os
from typing import Dict
from dotenv import load_dotenv

# Load environment variables (for local dev only; Render ignores .env)
load_dotenv()

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load Claude API key from environment variable (Render sets this in dashboard)
CLAUDE_API_KEY = os.getenv("ANTHROPIC_API_KEY")

if not CLAUDE_API_KEY:
    raise RuntimeError(
        "ANTHROPIC_API_KEY is not set. "
        "Please add it in Render.com Dashboard → Environment Variables."
    )

client = Anthropic(api_key=CLAUDE_API_KEY)

# In-memory storage for chatbots (PDF text)
chatbots: Dict[str, str] = {}

app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/", response_class=HTMLResponse)
async def home():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()

@app.post("/create_chatbot")
async def create_chatbot(file: UploadFile = File(...), request: Request = None):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are allowed")

    reader = PdfReader(file.file)
    text = ""
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            text += page_text + "\n"

    text = re.sub(r'\s+', ' ', text).strip()

    if len(text) < 50:
        raise HTTPException(status_code=400, detail="PDF contains too little text")

    # Truncate safely for Claude context
    if len(text) > 180000:
        text = text[:180000] + "\n\n[Content truncated for optimal performance]"

    chatbot_id = str(uuid.uuid4())
    chatbots[chatbot_id] = text

    # Dynamically get the current server URL (works on Render/localhost)
    base_url = str(request.base_url).rstrip('/')
    embed_code = f"""<script src="{base_url}/static/chat-widget.js"></script>
<script>
    initChatWidget("{chatbot_id}", "{base_url}");
</script>"""

    note = "<!-- Embed code auto-generated with your deployed URL -->"

    return {
        "message": "Claude AI-Powered Chatbot created successfully! 🤖",
        "chatbot_id": chatbot_id,
        "embed_code": embed_code + "\n" + note
    }

@app.post("/ask_question")
async def ask_question(chatbot_id: str = Form(...), question: str = Form(...)):
    if chatbot_id not in chatbots:
        raise HTTPException(status_code=404, detail="Chatbot not found or expired")

    pdf_text = chatbots[chatbot_id]
    question = question.strip()

    if not question:
        return {"answer": "Please ask a question."}

    try:
        message = client.messages.create(
            model="claude-3-haiku-20240307",
            max_tokens=350,
            temperature=0.3,
            system="You are an expert assistant that answers questions based ONLY on the provided PDF content. "
                   "Be accurate, concise, natural, and helpful. "
                   "Also answer the Greetings. "
                   "If the answer is not in the PDF, only respond with: "
                   "'I am sorry I cannot answer this. The answer of that question is not in the provided PDF document.'",
            messages=[
                {
                    "role": "user",
                    "content": f"PDF Content:\n\"\"\"\n{pdf_text}\n\"\"\"\n\nQuestion: {question}"
                }
            ]
        )

        answer = message.content[0].text.strip()

    except Exception as e:
        answer = "Sorry, there was an error. Please try again."

    return {"answer": answer}

@app.get("/chat/{chatbot_id}", response_class=HTMLResponse)
async def embedded_chat(chatbot_id: str):
    if chatbot_id not in chatbots:
        return HTMLResponse(
            content="<h3 style='text-align:center;padding:80px;color:#999;'>Chatbot not found or expired.</h3>",
            status_code=404
        )

    return f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>RootsChat - AI PDF Chatbot</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="/static/chatbot.css">
</head>
<body>
    <div class="chat-container">
        <div class="chat-header">
            <div class="header-content">
                <h1>RootsChat</h1>
                <p><span class="status-indicator"></span> Online</p>
            </div>
        </div>
        <div id="chat-window" class="chat-window"></div>
        <div class="input-area">
            <div class="input-wrapper">
                <input 
                    type="text" 
                    id="question-input" 
                    placeholder="Ask me anything about the PDF..." 
                    autocomplete="off"
                >
            </div>
            <button id="send-question" title="Send message">
                ➤
            </button>
        </div>
    </div>
    <script>
        window.chatbotId = "{chatbot_id}";
    </script>
    <script src="/static/chatbot.js"></script>
</body>
</html>
"""