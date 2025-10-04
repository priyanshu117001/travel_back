from fastapi import WebSocket
from typing import Dict, List

class ConnectionManager:
    def __init__(self):
        # chat_id -> list of websockets
        self.active_connections: Dict[str, List[WebSocket]] = {}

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
        # iterate over a copy
        for conn in list(conns):
            try:
                await conn.send_json(message)
            except Exception:
                # ignore errors per-connection
                pass

manager = ConnectionManager()
