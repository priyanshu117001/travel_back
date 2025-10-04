# app/routers/circle.py
from fastapi import APIRouter, HTTPException, Depends
from ..schemas import CircleCreate, CircleOut, InviteUser, RemoveMember
from .. import db
from bson import ObjectId
from datetime import datetime
from app.routers.auth import get_current_user, UserOut
from typing import List

router = APIRouter(prefix="/circles", tags=["Circles"])

# ---- Helpers ----
async def get_circle_or_404(circle_id: str):
    circle = await db.circles_collection.find_one({"_id": ObjectId(circle_id)})
    if not circle:
        raise HTTPException(status_code=404, detail="Circle not found")
    return circle

def is_admin(user: UserOut, circle):
    return str(user.id) == str(circle["admin_id"])

def is_member(user: UserOut, circle):
    return str(user.id) in [str(mid) for mid in circle["member_ids"]]

# ---- Endpoints ----

# 1. Create circle
@router.post("/", response_model=CircleOut)
async def create_circle(circle: CircleCreate, current_user: UserOut = Depends(get_current_user)):
    doc = {
        "name": circle.name,
        "description": circle.description,
        "admin_id": ObjectId(current_user.id),
        "member_ids": [ObjectId(current_user.id)],
        "pending_invites": [],
        "created_at": datetime.utcnow()
    }
    res = await db.circles_collection.insert_one(doc)
    return CircleOut(
        id=str(res.inserted_id),
        name=circle.name,
        description=circle.description,
        admin_id=current_user.id,
        member_ids=[current_user.id],
        pending_invites=[],
        created_at=doc["created_at"]
    )

# 2. List circles user belongs to
@router.get("/", response_model=List[CircleOut])
async def list_circles(current_user: UserOut = Depends(get_current_user)):
    cursor = db.circles_collection.find({"member_ids": ObjectId(current_user.id)})
    circles = []
    async for circle in cursor:
        circles.append(CircleOut(
            id=str(circle["_id"]),
            name=circle["name"],
            description=circle.get("description"),
            admin_id=str(circle["admin_id"]),
            member_ids=[str(mid) for mid in circle["member_ids"]],
            pending_invites=[str(uid) for uid in circle.get("pending_invites", [])],
            created_at=circle["created_at"]
        ))
    return circles

# 8. List pending invites for current user
@router.get("/invites", response_model=List[CircleOut])
async def list_pending_invites(current_user: UserOut = Depends(get_current_user)):
    cursor = db.circles_collection.find({"pending_invites": ObjectId(current_user.id)})
    invite_list = []
    async for circle in cursor:
        invite_list.append(CircleOut(
            id=str(circle["_id"]),
            name=circle["name"],
            description=circle.get("description"),
            admin_id=str(circle["admin_id"]),
            member_ids=[str(mid) for mid in circle["member_ids"]],
            pending_invites=[str(uid) for uid in circle.get("pending_invites", [])],
            created_at=circle["created_at"]
        ))
    return invite_list

# 3. Get circle details
@router.get("/{circle_id}", response_model=CircleOut)
async def get_circle(circle_id: str, current_user: UserOut = Depends(get_current_user)):
    circle = await get_circle_or_404(circle_id)
    if not is_member(current_user, circle):
        raise HTTPException(status_code=403, detail="Not a member of this circle")
    return CircleOut(
        id=str(circle["_id"]),
        name=circle["name"],
        description=circle.get("description"),
        admin_id=str(circle["admin_id"]),
        member_ids=[str(mid) for mid in circle["member_ids"]],
        pending_invites=[str(uid) for uid in circle.get("pending_invites", [])],
        created_at=circle["created_at"]
    )

# 4. Invite user
@router.post("/{circle_id}/invite")
async def invite_user(circle_id: str, invite: InviteUser, current_user: UserOut = Depends(get_current_user)):
    circle = await get_circle_or_404(circle_id)
    if not is_admin(current_user, circle):
        raise HTTPException(status_code=403, detail="Only admin can invite members")
    # check user exists
    user = await db.users_collection.find_one({"_id": ObjectId(invite.user_id)})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if ObjectId(invite.user_id) in circle["member_ids"]:
        raise HTTPException(status_code=400, detail="User already a member")
    if ObjectId(invite.user_id) in circle.get("pending_invites", []):
        raise HTTPException(status_code=400, detail="User already invited")
    # Add to pending_invites
    await db.circles_collection.update_one(
        {"_id": ObjectId(circle_id)},
        {"$push": {"pending_invites": ObjectId(invite.user_id)}}
    )
    return {"detail": "Invite sent"}

# 5. Accept invite / join circle
@router.post("/{circle_id}/join")
async def join_circle(circle_id: str, current_user: UserOut = Depends(get_current_user)):
    circle = await get_circle_or_404(circle_id)
    user_oid = ObjectId(current_user.id)
    if user_oid not in circle.get("pending_invites", []):
        raise HTTPException(status_code=400, detail="No pending invite found")
    await db.circles_collection.update_one(
        {"_id": ObjectId(circle_id)},
        {
            "$pull": {"pending_invites": user_oid},
            "$push": {"member_ids": user_oid}
        }
    )
    return {"detail": "Joined circle successfully"}

# 6. Remove member
@router.post("/{circle_id}/remove")
async def remove_member(circle_id: str, remove: RemoveMember, current_user: UserOut = Depends(get_current_user)):
    circle = await get_circle_or_404(circle_id)
    if not is_admin(current_user, circle):
        raise HTTPException(status_code=403, detail="Only admin can remove members")
    user_oid = ObjectId(remove.user_id)
    if user_oid not in circle["member_ids"]:
        raise HTTPException(status_code=400, detail="User not a member")
    if user_oid == ObjectId(circle["admin_id"]):
        raise HTTPException(status_code=400, detail="Cannot remove admin")
    await db.circles_collection.update_one(
        {"_id": ObjectId(circle_id)},
        {"$pull": {"member_ids": user_oid}}
    )
    return {"detail": "Member removed"}

# 7. Delete circle
@router.delete("/{circle_id}")
async def delete_circle(circle_id: str, current_user: UserOut = Depends(get_current_user)):
    circle = await get_circle_or_404(circle_id)
    if not is_admin(current_user, circle):
        raise HTTPException(status_code=403, detail="Only admin can delete circle")
    await db.circles_collection.delete_one({"_id": ObjectId(circle_id)})
    return {"detail": "Circle deleted successfully"}

