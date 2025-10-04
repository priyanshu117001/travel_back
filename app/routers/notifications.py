from fastapi import APIRouter, HTTPException, Depends, Request
from .. import db
from ..schemas import SubscriptionCreate, ReminderCreate
from app.routers.auth import get_current_user, UserOut
from bson import ObjectId
from datetime import datetime, timezone, timedelta
import hmac
import hashlib
import os

router = APIRouter(prefix="/notifications", tags=["Notifications"])

UNSUBSCRIBE_SECRET = os.getenv("UNSUBSCRIBE_SECRET", "replace_this_secret")
APP_URL = os.getenv("APP_URL", "http://localhost:3000")

def make_unsubscribe_sig(user_id: str, type: str):
    msg = f"{user_id}:{type}".encode()
    return hmac.new(UNSUBSCRIBE_SECRET.encode(), msg, hashlib.sha256).hexdigest()

@router.get("/subscriptions")
async def list_subscriptions(current_user: UserOut = Depends(get_current_user)):
    cursor = db.subscriptions_collection.find({"user_id": ObjectId(current_user.id)})
    out = []
    async for s in cursor:
        out.append({
            "id": str(s["_id"]),
            "user_id": str(s["user_id"]),
            "email": s["email"],
            "type": s["type"],
            "enabled": s.get("enabled", True),
            "created_at": s.get("created_at"),
            "updated_at": s.get("updated_at")
        })
    return out

@router.post("/subscriptions")
async def upsert_subscription(payload: SubscriptionCreate, current_user: UserOut = Depends(get_current_user)):
    doc = {
        "user_id": ObjectId(current_user.id),
        "email": getattr(current_user, "email", None),
        "type": payload.type,
        "enabled": payload.enabled,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc)
    }
    await db.subscriptions_collection.update_one({"user_id": ObjectId(current_user.id), "type": payload.type}, {"$set": doc}, upsert=True)
    return {"detail": "Subscription updated"}

@router.delete("/subscriptions/{type}")
async def unsubscribe(type: str, current_user: UserOut = Depends(get_current_user)):
    await db.subscriptions_collection.update_one({"user_id": ObjectId(current_user.id), "type": type}, {"$set": {"enabled": False, "updated_at": datetime.now(timezone.utc)}}, upsert=True)
    return {"detail": "Unsubscribed"}

@router.get("/unsubscribe")
async def unsubscribe_link(user_id: str, type: str, sig: str, request: Request):
    expected = make_unsubscribe_sig(user_id, type)
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(status_code=400, detail="Invalid signature")
    await db.subscriptions_collection.update_one({"user_id": ObjectId(user_id), "type": type}, {"$set": {"enabled": False, "updated_at": datetime.now(timezone.utc)}}, upsert=True)
    return {"detail": "Unsubscribed"}

@router.post("/trips/{trip_id}/reminders")
async def create_reminder(trip_id: str, payload: ReminderCreate, current_user: UserOut = Depends(get_current_user)):
    try:
        trip = await db.trips_collection.find_one({"_id": ObjectId(trip_id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid trip id")
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    circle = await db.circles_collection.find_one({"_id": trip["circle_id"]})
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member")
    when = None
    if payload.when:
        when = payload.when
    elif payload.offset_before_days and payload.anchor == "trip_start":
        start = trip.get("start_date")
        if not start:
            raise HTTPException(status_code=400, detail="Trip has no start_date to anchor offset")
        when = start - timedelta(days=payload.offset_before_days)
    else:
        raise HTTPException(status_code=400, detail="Either when or offset_before_days+anchor required")
    doc = {
        "trip_id": ObjectId(trip_id),
        "when": when,
        "type": "trip_reminder",
        "user_id": ObjectId(payload.user_id) if payload.user_id else None,
        "message": payload.message,
        "created_by": ObjectId(current_user.id),
        "created_at": datetime.now(timezone.utc),
        "status": "scheduled"
    }
    res = await db.reminders_collection.insert_one(doc)
    return {"id": str(res.inserted_id), "when": when.isoformat()}

@router.get("/trips/{trip_id}/reminders")
async def list_reminders(trip_id: str, current_user: UserOut = Depends(get_current_user)):
    try:
        trip = await db.trips_collection.find_one({"_id": ObjectId(trip_id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid trip id")
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    circle = await db.circles_collection.find_one({"_id": trip["circle_id"]})
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member")
    cursor = db.reminders_collection.find({"trip_id": ObjectId(trip_id)})
    out = []
    async for r in cursor:
        out.append({
            "id": str(r["_id"]),
            "trip_id": str(r["trip_id"]),
            "when": r["when"],
            "type": r.get("type"),
            "user_id": str(r["user_id"]) if r.get("user_id") else None,
            "message": r.get("message"),
            "created_by": str(r["created_by"]),
            "status": r.get("status"),
            "created_at": r.get("created_at")
        })
    return out

@router.delete("/reminders/{reminder_id}")
async def delete_reminder(reminder_id: str, current_user: UserOut = Depends(get_current_user)):
    try:
        r = await db.reminders_collection.find_one({"_id": ObjectId(reminder_id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid id")
    if not r:
        raise HTTPException(status_code=404, detail="Reminder not found")
    trip = await db.trips_collection.find_one({"_id": r["trip_id"]})
    is_admin = str(trip["created_by"]) == current_user.id
    if str(r["created_by"]) != current_user.id and not is_admin:
        raise HTTPException(status_code=403, detail="Not allowed")
    await db.reminders_collection.delete_one({"_id": r["_id"]})
    return {"detail": "Deleted"}

@router.post("/trips/{trip_id}/notify")
async def immediate_notify(trip_id: str, payload: dict, current_user: UserOut = Depends(get_current_user)):
    try:
        trip = await db.trips_collection.find_one({"_id": ObjectId(trip_id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid trip id")
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    if str(trip["created_by"]) != current_user.id:
        raise HTTPException(status_code=403, detail="Only trip admin can send immediate notifications")
    members = [str(x) for x in trip.get("members", [])]
    subject = payload.get("subject", f"Update for trip {trip.get('title')}")
    message = payload.get("message", "")
    for uid in members:
        user = await db.users_collection.find_one({"_id": ObjectId(uid)})
        if not user:
            continue
        sub = await db.subscriptions_collection.find_one({"user_id": ObjectId(uid), "type": "trip_updates"})
        if sub and not sub.get("enabled", True):
            continue
        from ..notifications.sender import send_email
        trip_link = f"{APP_URL}/trips/{str(trip['_id'])}"
        unsubscribe_link = f"{APP_URL}/unsubscribe?user_id={uid}&type=trip_updates&sig={make_unsubscribe_sig(uid, 'trip_updates')}"
        try:
            send_email(user.get("email"), subject, template_name="trip_reminder", context={"subject": subject, "message": message, "trip_title": trip.get("title"), "trip_start": str(trip.get("start_date")), "trip_end": str(trip.get("end_date")), "trip_link": trip_link, "unsubscribe_link": unsubscribe_link})
        except Exception:
            pass
    return {"detail": "Notifications triggered"}
