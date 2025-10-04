from fastapi import APIRouter, Depends
from ..schemas import AgentInvokeRequest, AgentJobOut
from .. import db
from datetime import datetime
from app.routers.auth import get_current_user, UserOut
from bson import ObjectId
import uuid

router = APIRouter()

@router.post("/jobs", response_model=AgentJobOut)
async def create_agent_job(payload: AgentInvokeRequest, current_user: UserOut = Depends(get_current_user)):
    job_id = str(uuid.uuid4())
    doc = {
        "job_id": job_id,
        "created_by": ObjectId(current_user.id),
        "query": payload.query,
        "note": payload.note,
        "status": "completed",
        "result": {"summary": "DUMMY AGENT RESPONSE"},
        "created_at": datetime.utcnow().isoformat(),
    }
    await db.agent_jobs_collection.insert_one(doc)
    return {"job_id": job_id, "status": "completed", "created_at": datetime.utcnow()}
