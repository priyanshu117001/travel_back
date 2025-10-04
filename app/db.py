from motor.motor_asyncio import AsyncIOMotorClient
import os
from dotenv import load_dotenv

load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "travel_planner")

client = AsyncIOMotorClient(MONGODB_URI)
db = client[MONGO_DB]

# Collections helpers for convenient access
users_collection = db.get_collection("users")
circles_collection = db.get_collection("circles")
circle_members_collection = db.get_collection("circle_members")
chats_collection = db.get_collection("chats")
messages_collection = db.get_collection("messages")
itinerary_collection = db.get_collection("itinerary_items")
expenses_collection = db.get_collection("expenses")
place_cache_collection = db.get_collection("place_cache")
agent_jobs_collection = db.get_collection("agent_jobs")
refresh_tokens_collection = db["refresh_tokens"]
trips_collection = db.get_collection("trips")
itineraries_collection = db.get_collection("itineraries")
subscriptions_collection = db.get_collection("subscriptions")
reminders_collection = db.get_collection("reminders")
notification_logs_collection = db.get_collection("notification_logs")