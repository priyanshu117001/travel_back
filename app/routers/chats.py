from fastapi import APIRouter, HTTPException, Depends, Query
from ..schemas import ChatCreate, ChatOut, MessageCreate, MessageOut
from .. import db
from bson import ObjectId
from datetime import datetime
from typing import List, Optional
from app.routers.auth import get_current_user, UserOut
from ..websocket_manager import manager

router = APIRouter(prefix="/chats", tags=["Chats"])

# Helpers
async def get_chat_or_404(chat_id: str):
    try:
        oid = ObjectId(chat_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid chat id")
    chat = await db.chats_collection.find_one({"_id": oid})
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    return chat

# Create chat (linked to a circle)
@router.post("/", response_model=ChatOut)
async def create_chat(payload: ChatCreate, current_user: UserOut = Depends(get_current_user)):
    # validate circle exists and user is member
    circle = await db.circles_collection.find_one({"_id": ObjectId(payload.circle_id)})
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member of circle")
    doc = {
        "circle_id": ObjectId(payload.circle_id),
        "title": payload.title or "",
        "created_by": ObjectId(current_user.id),
        "created_at": datetime.utcnow(),
    }
    res = await db.chats_collection.insert_one(doc)
    return ChatOut(id=str(res.inserted_id), circle_id=payload.circle_id, title=payload.title, created_by=current_user.id, created_at=doc["created_at"])

# List chats for user (by circles they belong to)
@router.get("/", response_model=List[ChatOut])
async def list_chats(current_user: UserOut = Depends(get_current_user)):
    cursor = db.chats_collection.find({"circle_id": {"$in": [ObjectId(x) for x in await _user_circle_ids(current_user.id)]}})
    out = []
    async for chat in cursor:
        out.append(ChatOut(id=str(chat["_id"]), circle_id=str(chat["circle_id"]), title=chat.get("title"), created_by=str(chat["created_by"]), created_at=chat["created_at"]))
    return out

async def _user_circle_ids(user_id: str):
    cursor = db.circles_collection.find({"member_ids": ObjectId(user_id)})
    ids = []
    async for c in cursor:
        ids.append(c["_id"])
    return ids

# Get chat details
@router.get("/{chat_id}", response_model=ChatOut)
async def get_chat(chat_id: str, current_user: UserOut = Depends(get_current_user)):
    chat = await get_chat_or_404(chat_id)
    # verify user is member of circle
    circle = await db.circles_collection.find_one({"_id": chat["circle_id"]})
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member of chat's circle")
    return ChatOut(id=str(chat["_id"]), circle_id=str(chat["circle_id"]), title=chat.get("title"), created_by=str(chat["created_by"]), created_at=chat["created_at"])

# Get messages (paginated by before timestamp or cursor)
@router.get("/{chat_id}/messages", response_model=List[MessageOut])
async def get_messages(chat_id: str, limit: int = Query(50, le=200), before: Optional[str] = None, current_user: UserOut = Depends(get_current_user)):
    chat = await get_chat_or_404(chat_id)
    circle = await db.circles_collection.find_one({"_id": chat["circle_id"]})
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member")
    query = {"chat_id": ObjectId(chat_id)}
    if before:
        try:
            # expecting ISO datetime
            from dateutil import parser
            before_dt = parser.isoparse(before)
            query["created_at"] = {"$lt": before_dt}
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid before timestamp")
    cursor = db.messages_collection.find(query).sort("created_at", -1).limit(limit)
    messages = []
    async for m in cursor:
        messages.append(MessageOut(
            id=str(m["_id"]),
            chat_id=str(m["chat_id"]),
            sender_id=str(m.get("sender_id")) if m.get("sender_id") else None,
            content=m.get("content"),
            type=m.get("type"),
            created_at=m.get("created_at"),
            reply_to=str(m.get("reply_to")) if m.get("reply_to") else None
        ))
    # return in chronological order
    return list(reversed(messages))

# Post message via REST (fallback)
@router.post("/{chat_id}/messages", response_model=MessageOut)
async def post_message(chat_id: str, payload: MessageCreate, current_user: UserOut = Depends(get_current_user)):
    chat = await get_chat_or_404(chat_id)
    circle = await db.circles_collection.find_one({"_id": chat["circle_id"]})
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member")
    doc = {
        "chat_id": ObjectId(chat_id),
        "sender_id": ObjectId(current_user.id),
        "content": payload.content,
        "type": "user",
        "created_at": datetime.utcnow()
    }
    if payload.reply_to:
        try:
            doc["reply_to"] = ObjectId(payload.reply_to)
        except Exception:
            doc["reply_to"] = None
    res = await db.messages_collection.insert_one(doc)
    message = MessageOut(id=str(res.inserted_id), chat_id=chat_id, sender_id=current_user.id, content=payload.content, type="user", created_at=doc["created_at"], reply_to=str(doc.get("reply_to")) if doc.get("reply_to") else None)
    # broadcast if any live connections
    await manager.broadcast(chat_id, {"type": "message:new", "payload": message.dict()})
    return message

# Edit message
@router.patch("/{chat_id}/messages/{message_id}", response_model=MessageOut)
async def edit_message(chat_id: str, message_id: str, payload: MessageCreate, current_user: UserOut = Depends(get_current_user)):
    # find message
    try:
        mid = ObjectId(message_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid message id")
    msg = await db.messages_collection.find_one({"_id": mid})
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    if str(msg.get("sender_id")) != current_user.id:
        raise HTTPException(status_code=403, detail="Only sender can edit message")
    await db.messages_collection.update_one({"_id": mid}, {"$set": {"content": payload.content, "edited_at": datetime.utcnow()}})
    updated = await db.messages_collection.find_one({"_id": mid})
    message = MessageOut(id=str(updated["_id"]), chat_id=str(updated["chat_id"]), sender_id=str(updated.get("sender_id")), content=updated.get("content"), type=updated.get("type"), created_at=updated.get("created_at"), reply_to=str(updated.get("reply_to")) if updated.get("reply_to") else None)
    await manager.broadcast(chat_id, {"type": "message:edit", "payload": message.dict()})
    return message

# Delete message
@router.delete("/{chat_id}/messages/{message_id}")
async def delete_message(chat_id: str, message_id: str, current_user: UserOut = Depends(get_current_user)):
    try:
        mid = ObjectId(message_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid message id")
    msg = await db.messages_collection.find_one({"_id": mid})
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    # allow sender or circle admin to delete
    chat = await db.chats_collection.find_one({"_id": ObjectId(chat_id)})
    circle = await db.circles_collection.find_one({"_id": chat["circle_id"]})
    is_admin = (str(circle["admin_id"]) == current_user.id)
    if str(msg.get("sender_id")) != current_user.id and not is_admin:
        raise HTTPException(status_code=403, detail="Not allowed to delete")
    await db.messages_collection.delete_one({"_id": mid})
    await manager.broadcast(chat_id, {"type": "message:deleted", "payload": {"id": message_id}})
    return {"detail": "Deleted"}

# Agent invoke (dummy): creates a job and inserts dummy agent message into chat
@router.post("/{chat_id}/agent/invoke")
async def agent_invoke(chat_id: str, payload: dict, current_user: UserOut = Depends(get_current_user)):
    chat = await get_chat_or_404(chat_id)
    circle = await db.circles_collection.find_one({"_id": chat["circle_id"]})
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member")
    job_id = str(ObjectId())
    job = {
        "job_id": job_id,
        "chat_id": ObjectId(chat_id),
        "created_by": ObjectId(current_user.id),
        "query": payload,
        "status": "completed",
        "result": {"summary": "DUMMY: This is a planning summary based on chat history."},
        "created_at": datetime.utcnow()
    }
    await db.agent_jobs_collection.insert_one(job)
    agent_doc = {
        "chat_id": ObjectId(chat_id),
        "sender_id": None,
        "content": job["result"],
        "type": "agent",
        "created_at": datetime.utcnow()
    }
    res = await db.messages_collection.insert_one(agent_doc)
    agent_id = str(res.inserted_id)
    out = {
        "job_id": job_id,
        "status": "completed",
        "result": job["result"],
        "message": {
            "id": agent_id,
            "chat_id": chat_id,
            "sender_id": None,
            "content": job["result"],
            "type": "agent",
            "created_at": agent_doc["created_at"].isoformat()
        }
    }
    # broadcast to live connections
    await manager.broadcast(chat_id, {"type": "agent:job:response", "payload": out})
    return out
