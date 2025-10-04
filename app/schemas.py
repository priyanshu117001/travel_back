from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List, Any
from datetime import datetime

# Auth
class UserCreate(BaseModel):
    name: str = Field(..., min_length=1)
    email: EmailStr
    password: str = Field(..., min_length=6)

class UserOut(BaseModel):
    id: str
    name: str
    email: EmailStr

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"

# Circles


class CircleCreate(BaseModel):
    name: str
    description: Optional[str] = ""

class CircleOut(BaseModel):
    id: str
    name: str
    description: Optional[str]
    admin_id: str
    member_ids: List[str]
    pending_invites: List[str]
    created_at: datetime

class InviteUser(BaseModel):
    user_id: str

class RemoveMember(BaseModel):
    user_id: str

# Chat / Messages
class MessageCreate(BaseModel):
    chat_id: str
    content: str
    reply_to: Optional[str] = None 

class MessageOut(BaseModel):
    id: str
    chat_id: str
    sender_id: str
    content: str
    created_at: datetime

# Agent
class AgentInvokeRequest(BaseModel):
    query: dict
    note: Optional[str] = None

class AgentJobOut(BaseModel):
    job_id: str
    status: str
    created_at: datetime
    result: Optional[Any] = None

class ChatCreate(BaseModel):
    circle_id: str
    title: Optional[str] = None
    
class ChatOut(BaseModel):
    id: str
    circle_id: str
    title: Optional[str]
    created_by: str
    created_at: datetime

# Trip schemas
class TripCreate(BaseModel):
    circle_id: str
    title: str
    description: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    budget: Optional[int] = None

class TripOut(BaseModel):
    id: str
    circle_id: str
    title: str
    description: Optional[str]
    created_by: str
    start_date: Optional[datetime]
    end_date: Optional[datetime]
    budget: Optional[int]
    members: List[str]
    created_at: datetime
    updated_at: Optional[datetime]

# Itinerary schemas
class ItineraryCreate(BaseModel):
    day: Optional[int] = None
    date: Optional[datetime] = None
    type: str   # hotel | transport | activity | note
    title: str
    details: Optional[str] = None

class ItineraryOut(BaseModel):
    id: str
    trip_id: str
    day: Optional[int]
    date: Optional[datetime]
    type: str
    title: str
    details: Optional[str]
    added_by: str
    created_at: datetime


class ExpenseCreate(BaseModel):
    title: str
    amount: float
    paid_by: str
    shared_with: Optional[List[str]] = None


class ExpenseOut(BaseModel):
    id: str
    trip_id: str
    title: str
    amount: float
    paid_by: str
    shared_with: List[str]
    created_at: datetime


class BalanceItem(BaseModel):
    user_id: str
    paid: float
    owed: float
    net: float


class Settlement(BaseModel):
    from_user: str
    to_user: str
    amount: float


class BudgetSummary(BaseModel):
    balances: List[BalanceItem]
    settlements: List[Settlement]


class SubscriptionCreate(BaseModel):
    type: str  # "reminders" | "trip_updates" | "marketing"
    enabled: bool = True

class SubscriptionOut(BaseModel):
    id: str
    user_id: str
    email: str
    type: str
    enabled: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

class ReminderCreate(BaseModel):
    when: Optional[datetime] = None
    offset_before_days: Optional[int] = None  # e.g. 2 means 2 days before trip start
    anchor: Optional[str] = None  # "trip_start" or None
    user_id: Optional[str] = None  # if provided, reminder is for specific user
    message: Optional[str] = None

class ReminderOut(BaseModel):
    id: str
    trip_id: str
    when: datetime
    type: str
    user_id: Optional[str]
    message: Optional[str]
    created_by: str
    status: str
    created_at: datetime

class NotificationLogOut(BaseModel):
    id: str
    reminder_id: Optional[str]
    user_id: str
    trip_id: Optional[str]
    channel: str
    to: str
    subject: str
    body: str
    status: str
    attempts: int
    last_attempt_at: Optional[datetime] = None
    error: Optional[str] = None
