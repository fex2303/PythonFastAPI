from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import uvicorn
import requests
import json
import re
import uuid
import os
from dotenv import load_dotenv

# ---------- ENV ----------
load_dotenv()
app = FastAPI()

print("🚀 FastAPI app starting...", flush=True)

# ---------- n8n Webhooks ----------
N8N_ASK_WEBHOOK_URL = os.getenv("N8N_ASK_WEBHOOK_URL")
N8N_FILE_WEBHOOK_URL = os.getenv("N8N_FILE_WEBHOOK_URL")

print("N8N_ASK_WEBHOOK_URL:", N8N_ASK_WEBHOOK_URL, flush=True)
print("N8N_FILE_WEBHOOK_URL:", N8N_FILE_WEBHOOK_URL, flush=True)

# ---------- Request Schema ----------
class AskRequest(BaseModel):
    query: str
    sessionId: str | None = None


# ---------- SERVE HTML FILE ----------
@app.get("/", response_class=HTMLResponse)
def serve_ui():
    try:
        with open("ui/index.html", "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        return f"<h1>UI not found</h1><pre>{str(e)}</pre>"


# ---------- CLEAN LLM JSON ----------
def clean_llm_json(text: str):
    """
    Removes ```json ``` or ``` wrappers and parses JSON
    """
    print("🧹 Cleaning LLM output", flush=True)
    try:
        cleaned = text.strip()

        # remove markdown fences
        cleaned = re.sub(r"^```json", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"^```", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()

        print("🧹 Cleaned text:", cleaned, flush=True)

        return json.loads(cleaned)

    except Exception as e:
        print("❌ JSON CLEAN FAILED:", str(e), flush=True)
        return {
            "answer": cleaned,
            "source": []
        }


# ---------- Call n8n (JSON) ----------
def call_n8n_json(payload: dict):
    print("➡️ call_n8n_json payload:", payload, flush=True)

    try:
        resp = requests.post(
            N8N_ASK_WEBHOOK_URL,
            json=payload,
            timeout=30
        )

        print("⬅️ ASK status:", resp.status_code, flush=True)
        print("⬅️ ASK raw response:", resp.text, flush=True)

        resp.raise_for_status()
        return resp.json()

    except Exception as e:
        print("❌ ASK FAILED:", str(e), flush=True)
        raise HTTPException(status_code=500, detail=str(e))


# ---------- Call n8n (File Upload) ----------
def call_n8n_file(file: UploadFile):
    print("➡️ call_n8n_file:", file.filename, flush=True)

    try:
        files = {
            "FileData": (file.filename, file.file, file.content_type)
        }

        resp = requests.post(
            N8N_FILE_WEBHOOK_URL,
            files=files,
            timeout=60
        )

        print("⬅️ FILE status:", resp.status_code, flush=True)
        print("⬅️ FILE raw response:", resp.text, flush=True)

        resp.raise_for_status()

        try:
            data = resp.json()
        except Exception:
            return {"success": True, "message": "File uploaded successfully"}

        # detect PDF-like response
        if isinstance(data, dict) and (
            "metadata" in data or "pageContent" in data
        ):
            return {"success": True, "message": "File uploaded successfully"}

        return data

    except Exception as e:
        print("❌ FILE FAILED:", str(e), flush=True)
        raise HTTPException(status_code=500, detail=str(e))


# ---------- APIs ----------
@app.post("/ask")
def ask(req: AskRequest):
    print("📩 /ask called", req.dict(), flush=True)

    session_id = req.sessionId or str(uuid.uuid4())
    payload = {
        "query": req.query,
        "sessionId": session_id
    }

    response = call_n8n_json(payload)

    if "output" not in response:
        raise HTTPException(status_code=500, detail="Invalid n8n response")

    output = response["output"]

    # 🔥 FIX: handle markdown-wrapped JSON
    if isinstance(output, str):
        return clean_llm_json(output)

    return output


@app.post("/upload")
def upload_file(file: UploadFile = File(...)):
    print("📩 /upload called", flush=True)
    return call_n8n_file(file)


@app.get("/health")
def health():
    print("❤️ /health called", flush=True)
    return {"status": "OK"}


# ---------- Server ----------
if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=os.getenv("APP_HOST", "0.0.0.0"),
        port=int(os.getenv("APP_PORT", 8000)),
        reload=os.getenv("APP_RELOAD", "false").lower() == "true"
    )
