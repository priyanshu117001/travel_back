import os
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger
from datetime import datetime, timezone
from .. import db
from .sender import send_email
from bson import ObjectId
import asyncio
import hmac
import hashlib

scheduler = AsyncIOScheduler()

UNSUBSCRIBE_SECRET = os.getenv("UNSUBSCRIBE_SECRET", "replace_this_secret")
APP_URL = os.getenv("APP_URL", "http://localhost:3000")

def make_unsubscribe_link(user_id: str, type: str):
    msg = f"{user_id}:{type}".encode()
    sig = hmac.new(UNSUBSCRIBE_SECRET.encode(), msg, hashlib.sha256).hexdigest()
    return f"{APP_URL}/unsubscribe?user_id={user_id}&type={type}&sig={sig}"

async def process_reminder(reminder):
    trip = await db.trips_collection.find_one({"_id": reminder["trip_id"]})
    if not trip:
        await db.reminders_collection.update_one({"_id": reminder["_id"]}, {"$set": {"status": "failed"}})
        return
    if reminder.get("user_id"):
        recipients = [str(reminder["user_id"])]
    else:
        recipients = [str(x) for x in trip.get("members", [])]
    for uid in recipients:
        user = await db.users_collection.find_one({"_id": ObjectId(uid)})
        if not user:
            continue
        to = user.get("email")
        subject = f"Reminder: {trip.get('title')}"
        trip_link = f"{APP_URL}/trips/{str(trip['_id'])}"
        unsubscribe_link = make_unsubscribe_link(uid, "reminders")
        context = {
            "subject": subject,
            "message": reminder.get("message") or f"Reminder for trip {trip.get('title')}",
            "trip_title": trip.get("title"),
            "trip_start": str(trip.get("start_date")),
            "trip_end": str(trip.get("end_date")),
            "trip_link": trip_link,
            "unsubscribe_link": unsubscribe_link
        }
        log = {
            "reminder_id": reminder["_id"],
            "user_id": ObjectId(uid),
            "trip_id": trip["_id"],
            "channel": "email",
            "to": to,
            "subject": subject,
            "body": context["message"],
            "status": "pending",
            "attempts": 0,
            "last_attempt_at": None,
            "error": None
        }
        log_res = await db.notification_logs_collection.insert_one(log)
        try:
            send_email(to, subject, template_name="trip_reminder", context=context)
            await db.notification_logs_collection.update_one({"_id": log_res.inserted_id}, {"$set": {"status": "sent", "attempts": 1, "last_attempt_at": datetime.now(timezone.utc)}})
        except Exception as e:
            await db.notification_logs_collection.update_one({"_id": log_res.inserted_id}, {"$set": {"status": "failed", "attempts": 1, "last_attempt_at": datetime.now(timezone.utc), "error": str(e)}})

async def schedule_existing_reminders():
    now = datetime.now(timezone.utc)
    cursor = db.reminders_collection.find({"status": "scheduled", "when": {"$gte": now}})
    async for r in cursor:
        when = r["when"]
        try:
            scheduler.add_job(lambda rid=str(r["_id"]): asyncio.ensure_future(run_and_mark(rid)), trigger=DateTrigger(run_date=when), id=str(r["_id"]))
        except Exception:
            pass

async def run_and_mark(reminder_id: str):
    r = await db.reminders_collection.find_one({"_id": ObjectId(reminder_id)})
    if not r:
        return
    await process_reminder(r)
    await db.reminders_collection.update_one({"_id": r["_id"]}, {"$set": {"status": "sent"}})

def start():
    try:
        scheduler.start()
    except Exception:
        pass

def shutdown():
    try:
        scheduler.shutdown(wait=False)
    except Exception:
        pass
