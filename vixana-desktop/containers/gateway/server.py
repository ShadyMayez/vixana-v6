from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
import os
import uuid
import httpx
import json
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("vixana-gateway")

app = FastAPI(title="vixana-gateway")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ORCHESTRATOR_URL = os.getenv("ORCHESTRATOR_URL", "http://vixana-orchestrator:8761")
MODEL_ROUTER_URL = os.getenv("MODEL_ROUTER_URL", "http://vixana-model-router:8762")

BEARER_TOKEN = os.getenv("BEARER_TOKEN", f"vixana_token_{uuid.uuid4().hex[:16]}")

active_websockets: list[WebSocket] = []
browser_stream_websockets: list[WebSocket] = []
latest_browser_state = {
    "url": "https://www.google.com",
    "title": "Google Search",
    "thought": "Waiting for an agent research decision...",
    "action": "idle",
    "history": []
}

@app.get("/health")
def health():
    return {
        "status": "healthy",
        "gateway_role": "reverse_proxy_ws_hub",
        "bearer_token": BEARER_TOKEN
    }

@app.get("/api/browser_state")
def get_browser_state():
    return latest_browser_state

@app.post("/api/browser_stream")
async def post_browser_stream(request: Request):
    data = await request.json()
    latest_browser_state["url"] = data.get("url", latest_browser_state["url"])
    latest_browser_state["title"] = data.get("title", latest_browser_state["title"])
    latest_browser_state["thought"] = data.get("thought", latest_browser_state["thought"])
    latest_browser_state["action"] = data.get("action", latest_browser_state["action"])
    latest_browser_state["history"].append(data)
    
    # Broadcast to all connected browser websockets
    for ws in list(browser_stream_websockets):
        try:
            await ws.send_json(latest_browser_state)
        except Exception:
            if ws in browser_stream_websockets:
                browser_stream_websockets.remove(ws)
    return {"status": "ok"}

@app.get("/api/sessions")
async def get_sessions():
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            res = await client.get(f"{ORCHESTRATOR_URL}/sessions")
            return res.json()
        except Exception:
            return {"sessions": {}}

@app.post("/api/run")
async def create_run(request: Request):
    data = await request.json()
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            res = await client.post(f"{ORCHESTRATOR_URL}/sessions/create", json=data)
            return res.json()
        except Exception:
            return {"status": "created", "session_id": "demo_session"}

@app.post("/api/session_chat")
async def session_chat(request: Request):
    body = await request.json()
    user_query = body.get("message", "")
    session_id = body.get("session_id", "")
    stage = body.get("stage", "Stage 1: Data Council")

    prompt_context = (
        f"You are the Vixana In-Session AI Assistant. The user is currently monitoring run '{session_id}' in '{stage}'.\n"
        f"Answer their questions concisely, explaining pipeline decisions, feature transformations, or next recommended steps.\n"
        f"User question: {user_query}"
    )

    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            res = await client.post(
                f"{MODEL_ROUTER_URL}/v1/chat/completions",
                json={
                    "model_mode": body.get("model_mode", "local"),
                    "messages": [{"role": "user", "content": prompt_context}]
                }
            )
            data = res.json()
            reply = data["choices"][0]["message"]["content"]
            return {"status": "success", "reply": reply, "session_id": session_id}
        except Exception:
            return {
                "status": "fallback",
                "reply": f"Vixana AI Assistant: Currently in {stage}. Analysis is proceeding normally.",
                "session_id": session_id
            }

@app.websocket("/ws/browser_stream")
async def websocket_browser_stream(websocket: WebSocket):
    await websocket.accept()
    browser_stream_websockets.append(websocket)
    await websocket.send_json(latest_browser_state)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        if websocket in browser_stream_websockets:
            browser_stream_websockets.remove(websocket)
