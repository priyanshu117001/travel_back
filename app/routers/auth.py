# app/routers/auth.py
from fastapi import APIRouter, HTTPException, Depends, Request, Response, Cookie
from fastapi.security import OAuth2PasswordRequestForm, OAuth2PasswordBearer
from passlib.context import CryptContext
from jose import jwt, JWTError
from datetime import datetime, timedelta
from .. import db
from ..schemas import UserCreate, UserOut, Token
import os
import secrets
from bson import ObjectId

router = APIRouter()

# Password hashing context
pwd_context = CryptContext(
    schemes=["argon2", "bcrypt_sha256", "bcrypt"],
    deprecated=["bcrypt"]
)

# JWT config
SECRET_KEY = os.getenv("SECRET_KEY", "replace_this_with_random_key")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

# ---- Helpers ----
def get_password_hash(password: str) -> str:
    if not isinstance(password, str):
        raise ValueError("password must be str")
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    if plain_password is None or hashed_password is None:
        return False
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(user_id: str, expires_delta: timedelta = None):
    to_encode = {"sub": str(user_id)}
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def create_refresh_token():
    return secrets.token_urlsafe(32)  # 32-byte secure random token

async def store_refresh_token(user_id: str, token: str):
    hashed = get_password_hash(token)
    expires_at = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    await db.refresh_tokens_collection.insert_one({
        "user_id": ObjectId(user_id),
        "hashed_token": hashed,
        "created_at": datetime.utcnow(),
        "expires_at": expires_at
    })

async def verify_refresh_token(user_id: str, token: str):
    cursor = db.refresh_tokens_collection.find({"user_id": ObjectId(user_id)})
    async for doc in cursor:
        if pwd_context.verify(token, doc["hashed_token"]):
            return doc["_id"]
    return None

async def revoke_refresh_token(token_id):
    await db.refresh_tokens_collection.delete_one({"_id": token_id})

async def get_current_user(token: str = Depends(oauth2_scheme)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    user = await db.users_collection.find_one({"_id": ObjectId(user_id)})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return UserOut(id=str(user["_id"]), name=user["name"], email=user["email"])

# ---- Routes ----
@router.post("/signup", response_model=UserOut)
async def signup(user: UserCreate):
    existing = await db.users_collection.find_one({"email": user.email})
    if existing:
        raise HTTPException(status_code=400, detail="Email exists")
    hashed = get_password_hash(user.password)
    doc = {
        "name": user.name,
        "email": user.email,
        "hashed_password": hashed,
        "created_at": datetime.utcnow().isoformat()
    }
    res = await db.users_collection.insert_one(doc)
    return UserOut(id=str(res.inserted_id), name=user.name, email=user.email)

@router.post("/login", response_model=Token)
async def login(response: Response, form_data: OAuth2PasswordRequestForm = Depends()):
    user = await db.users_collection.find_one({"email": form_data.username})
    if not user or not verify_password(form_data.password, user["hashed_password"]):
        raise HTTPException(status_code=400, detail="Incorrect username or password")

    if pwd_context.needs_update(user["hashed_password"]):
        new_hash = get_password_hash(form_data.password)
        await db.users_collection.update_one({"_id": user["_id"]}, {"$set": {"hashed_password": new_hash}})

    access_token = create_access_token(str(user["_id"]))
    refresh_token = create_refresh_token()
    await store_refresh_token(str(user["_id"]), refresh_token)

    # HttpOnly cookie
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        samesite="strict",
        secure=False,  # set True in production with HTTPS
        max_age=REFRESH_TOKEN_EXPIRE_DAYS*24*3600
    )

    return {"access_token": access_token, "token_type": "bearer"}

@router.post("/refresh", response_model=Token)
async def refresh(request: Request, response: Response, refresh_token: str = Cookie(None)):
    if not refresh_token:
        raise HTTPException(status_code=401, detail="Missing refresh token")
    
    # Search token in DB
    cursor = db.refresh_tokens_collection.find({})
    user_id = None
    token_id = None
    async for doc in cursor:
        if pwd_context.verify(refresh_token, doc["hashed_token"]):
            user_id = str(doc["user_id"])
            token_id = doc["_id"]
            break
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    # Optionally rotate
    await revoke_refresh_token(token_id)
    new_refresh_token = create_refresh_token()
    await store_refresh_token(user_id, new_refresh_token)

    response.set_cookie(
        key="refresh_token",
        value=new_refresh_token,
        httponly=True,
        samesite="strict",
        secure=False,
        max_age=REFRESH_TOKEN_EXPIRE_DAYS*24*3600
    )

    access_token = create_access_token(user_id)
    return {"access_token": access_token, "token_type": "bearer"}

@router.post("/logout")
async def logout(response: Response, refresh_token: str = Cookie(None)):
    if refresh_token:
        cursor = db.refresh_tokens_collection.find({})
        async for doc in cursor:
            if pwd_context.verify(refresh_token, doc["hashed_token"]):
                await revoke_refresh_token(doc["_id"])
                break
    response.delete_cookie("refresh_token")
    return {"detail": "Logged out successfully"}

@router.get("/me", response_model=UserOut)
async def me(current_user: UserOut = Depends(get_current_user)):
    return current_user
