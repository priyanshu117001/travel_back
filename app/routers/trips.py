# app/routers/trips.py

from fastapi import APIRouter, HTTPException, Depends
from typing import List
from bson import ObjectId
from datetime import datetime

from .. import db
from ..schemas import TripCreate, TripOut, ItineraryCreate, ItineraryOut
from app.routers.auth import get_current_user, UserOut

router = APIRouter(prefix="/trips", tags=["Trips"])


# ---- Helpers ----
async def get_trip_or_404(trip_id: str):
    try:
        oid = ObjectId(trip_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid trip id")
    trip = await db.trips_collection.find_one({"_id": oid})
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


def is_trip_admin(user: UserOut, trip):
    return str(user.id) == str(trip["created_by"])


# ---- Trip Endpoints ----

@router.post("/", response_model=TripOut)
async def create_trip(payload: TripCreate, current_user: UserOut = Depends(get_current_user)):
    circle = await db.circles_collection.find_one({"_id": ObjectId(payload.circle_id)})
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member of this circle")

    doc = {
        "circle_id": ObjectId(payload.circle_id),
        "title": payload.title,
        "description": payload.description,
        "created_by": ObjectId(current_user.id),
        "start_date": payload.start_date,
        "end_date": payload.end_date,
        "budget": payload.budget,
        "members": circle.get("member_ids", []),  # default all circle members
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow(),
    }
    res = await db.trips_collection.insert_one(doc)
    return TripOut(
        id=str(res.inserted_id),
        circle_id=payload.circle_id,
        title=payload.title,
        description=payload.description,
        created_by=current_user.id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        budget=payload.budget,
        members=[str(m) for m in doc["members"]],
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


@router.get("/", response_model=List[TripOut])
async def list_trips(current_user: UserOut = Depends(get_current_user)):
    # find circles user belongs to
    cursor = db.circles_collection.find({"member_ids": ObjectId(current_user.id)})
    circle_ids = [c["_id"] async for c in cursor]

    trips_cursor = db.trips_collection.find({"circle_id": {"$in": circle_ids}})
    trips = []
    async for t in trips_cursor:
        trips.append(
            TripOut(
                id=str(t["_id"]),
                circle_id=str(t["circle_id"]),
                title=t["title"],
                description=t.get("description"),
                created_by=str(t["created_by"]),
                start_date=t.get("start_date"),
                end_date=t.get("end_date"),
                budget=t.get("budget"),
                members=[str(m) for m in t.get("members", [])],
                created_at=t["created_at"],
                updated_at=t.get("updated_at"),
            )
        )
    return trips


@router.get("/{trip_id}", response_model=TripOut)
async def get_trip(trip_id: str, current_user: UserOut = Depends(get_current_user)):
    trip = await get_trip_or_404(trip_id)
    circle = await db.circles_collection.find_one({"_id": trip["circle_id"]})
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member of this trip's circle")

    return TripOut(
        id=str(trip["_id"]),
        circle_id=str(trip["circle_id"]),
        title=trip["title"],
        description=trip.get("description"),
        created_by=str(trip["created_by"]),
        start_date=trip.get("start_date"),
        end_date=trip.get("end_date"),
        budget=trip.get("budget"),
        members=[str(m) for m in trip.get("members", [])],
        created_at=trip["created_at"],
        updated_at=trip.get("updated_at"),
    )


@router.patch("/{trip_id}", response_model=TripOut)
async def update_trip(trip_id: str, payload: TripCreate, current_user: UserOut = Depends(get_current_user)):
    trip = await get_trip_or_404(trip_id)
    if not is_trip_admin(current_user, trip):
        raise HTTPException(status_code=403, detail="Only trip admin can update")

    updates = {
        "title": payload.title,
        "description": payload.description,
        "start_date": payload.start_date,
        "end_date": payload.end_date,
        "budget": payload.budget,
        "updated_at": datetime.utcnow(),
    }
    await db.trips_collection.update_one({"_id": ObjectId(trip_id)}, {"$set": updates})
    trip = await db.trips_collection.find_one({"_id": ObjectId(trip_id)})

    return TripOut(
        id=str(trip["_id"]),
        circle_id=str(trip["circle_id"]),
        title=trip["title"],
        description=trip.get("description"),
        created_by=str(trip["created_by"]),
        start_date=trip.get("start_date"),
        end_date=trip.get("end_date"),
        budget=trip.get("budget"),
        members=[str(m) for m in trip.get("members", [])],
        created_at=trip["created_at"],
        updated_at=trip.get("updated_at"),
    )


@router.delete("/{trip_id}")
async def delete_trip(trip_id: str, current_user: UserOut = Depends(get_current_user)):
    trip = await get_trip_or_404(trip_id)
    if not is_trip_admin(current_user, trip):
        raise HTTPException(status_code=403, detail="Only trip admin can delete")
    await db.trips_collection.delete_one({"_id": ObjectId(trip_id)})
    await db.itineraries_collection.delete_many({"trip_id": ObjectId(trip_id)})
    return {"detail": "Trip deleted"}


# ---- Itinerary Endpoints ----

@router.post("/{trip_id}/itinerary", response_model=ItineraryOut)
async def add_itinerary(trip_id: str, payload: ItineraryCreate, current_user: UserOut = Depends(get_current_user)):
    trip = await get_trip_or_404(trip_id)
    circle = await db.circles_collection.find_one({"_id": trip["circle_id"]})
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member")

    doc = {
        "trip_id": ObjectId(trip_id),
        "day": payload.day,
        "date": payload.date,
        "type": payload.type,
        "title": payload.title,
        "details": payload.details,
        "added_by": ObjectId(current_user.id),
        "created_at": datetime.utcnow(),
    }
    res = await db.itineraries_collection.insert_one(doc)
    return ItineraryOut(
        id=str(res.inserted_id),
        trip_id=trip_id,
        day=payload.day,
        date=payload.date,
        type=payload.type,
        title=payload.title,
        details=payload.details,
        added_by=current_user.id,
        created_at=doc["created_at"],
    )


@router.get("/{trip_id}/itinerary", response_model=List[ItineraryOut])
async def list_itinerary(trip_id: str, current_user: UserOut = Depends(get_current_user)):
    trip = await get_trip_or_404(trip_id)
    circle = await db.circles_collection.find_one({"_id": trip["circle_id"]})
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member")

    cursor = db.itineraries_collection.find({"trip_id": ObjectId(trip_id)}).sort("created_at", 1)
    items = []
    async for i in cursor:
        items.append(
            ItineraryOut(
                id=str(i["_id"]),
                trip_id=str(i["trip_id"]),
                day=i.get("day"),
                date=i.get("date"),
                type=i.get("type"),
                title=i.get("title"),
                details=i.get("details"),
                added_by=str(i["added_by"]),
                created_at=i["created_at"],
            )
        )
    return items


@router.patch("/{trip_id}/itinerary/{item_id}", response_model=ItineraryOut)
async def update_itinerary(trip_id: str, item_id: str, payload: ItineraryCreate, current_user: UserOut = Depends(get_current_user)):
    try:
        oid = ObjectId(item_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid item id")
    item = await db.itineraries_collection.find_one({"_id": oid})
    if not item:
        raise HTTPException(status_code=404, detail="Itinerary item not found")

    trip = await get_trip_or_404(trip_id)
    is_admin = is_trip_admin(current_user, trip)
    if str(item["added_by"]) != current_user.id and not is_admin:
        raise HTTPException(status_code=403, detail="Not allowed to update this item")

    updates = {
        "day": payload.day,
        "date": payload.date,
        "type": payload.type,
        "title": payload.title,
        "details": payload.details,
    }
    await db.itineraries_collection.update_one({"_id": oid}, {"$set": updates})
    updated = await db.itineraries_collection.find_one({"_id": oid})

    return ItineraryOut(
        id=str(updated["_id"]),
        trip_id=str(updated["trip_id"]),
        day=updated.get("day"),
        date=updated.get("date"),
        type=updated.get("type"),
        title=updated.get("title"),
        details=updated.get("details"),
        added_by=str(updated["added_by"]),
        created_at=updated["created_at"],
    )


@router.delete("/{trip_id}/itinerary/{item_id}")
async def delete_itinerary(trip_id: str, item_id: str, current_user: UserOut = Depends(get_current_user)):
    try:
        oid = ObjectId(item_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid item id")
    item = await db.itineraries_collection.find_one({"_id": oid})
    if not item:
        raise HTTPException(status_code=404, detail="Itinerary item not found")

    trip = await get_trip_or_404(trip_id)
    is_admin = is_trip_admin(current_user, trip)
    if str(item["added_by"]) != current_user.id and not is_admin:
        raise HTTPException(status_code=403, detail="Not allowed to delete this item")

    await db.itineraries_collection.delete_one({"_id": oid})
    return {"detail": "Itinerary item deleted"}


# ---- Dummy Agent Endpoint ----

@router.post("/{trip_id}/agent/suggest")
async def agent_suggest(trip_id: str, query: dict, current_user: UserOut = Depends(get_current_user)):
    trip = await get_trip_or_404(trip_id)
    circle = await db.circles_collection.find_one({"_id": trip["circle_id"]})
    if ObjectId(current_user.id) not in circle.get("member_ids", []):
        raise HTTPException(status_code=403, detail="Not a member")

    # Dummy response for now
    return {
        "trip_id": trip_id,
        "query": query,
        "suggestions": [
            {"type": "hotel", "title": "ABC Hotel", "details": "Budget friendly, near city center"},
            {"type": "activity", "title": "Beach Party", "details": "Evening event at main beach"},
        ],
    }
