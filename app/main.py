from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from datetime import datetime
import os
from dotenv import load_dotenv
from .routers import auth, circles, trips, agent, chats,expenses,notifications

load_dotenv()

app = FastAPI(
    title="Travel Planner API",
    description="Backend for Travel Planner (FastAPI + MongoDB)",
    version="0.1.0",
)

# CORS - adjust in production
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # restrict in prod
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(circles.router)
app.include_router(trips.router)
app.include_router(agent.router, prefix="/agent", tags=["agent"])
app.include_router(chats.router)
app.include_router(notifications.router)
app.include_router(expenses.router)
@app.get("/")
async def root():
    return {"message": "Travel Planner API is up", "time": datetime.utcnow().isoformat()}

# Simple single-process WebSocket connection manager (for chat)
class ConnectionManager:
    def __init__(self):
        self.active_connections: dict = {}  # chat_id -> list of websockets

    async def connect(self, chat_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.setdefault(chat_id, []).append(websocket)

    def disconnect(self, chat_id: str, websocket: WebSocket):
        conns = self.active_connections.get(chat_id, [])
        if websocket in conns:
            conns.remove(websocket)
        if not conns:
            self.active_connections.pop(chat_id, None)

    async def broadcast(self, chat_id: str, message: dict):
        conns = self.active_connections.get(chat_id, [])
        for conn in list(conns):
            try:
                await conn.send_json(message)
            except:
                # ignore for now; in production log and cleanup
                pass

manager = ConnectionManager()

@app.websocket("/ws/{chat_id}")
async def websocket_endpoint(websocket: WebSocket, chat_id: str):
    # simple token check could be done here via query params or headers
    await manager.connect(chat_id, websocket)
    try:
        while True:
            data = await websocket.receive_json()
            # expected data: {"type":"message:new", "content": "...", "sender_id": "...", "temp_id": "..."}
            await manager.broadcast(chat_id, {"type":"message:new", "payload": data})
    except WebSocketDisconnect:
        manager.disconnect(chat_id, websocket)

# Notifications scheduler startup
from .notifications import scheduler as notifications_scheduler

@app.on_event("startup")
async def start_notifications_scheduler():
    try:
        await notifications_scheduler.schedule_existing_reminders()
    except Exception:
        pass
    notifications_scheduler.start()

@app.on_event("shutdown")
async def stop_notifications_scheduler():
    try:
        notifications_scheduler.shutdown()
    except Exception:
        pass