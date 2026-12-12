import os
import uuid
import secrets
import string
from datetime import datetime, timezone, timedelta, date
from zoneinfo import ZoneInfo
from pathlib import Path

import bcrypt
import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request
from motor.motor_asyncio import AsyncIOMotorClient

load_dotenv(Path(__file__).parent / ".env")

client = AsyncIOMotorClient(os.environ["MONGO_URL"])
db = client[os.environ["DB_NAME"]]
JWT_SECRET = os.environ["JWT_SECRET"]
COOKIE = "hcm_token"

DEFAULT_SETTINGS = {
    "name": "My Company", "office_start": "09:00", "grace_minutes": 15, "half_day_hours": 5,
    "weekend": ["Sat", "Sun"], "office_lat": None, "office_lng": None, "office_radius_m": 150,
    "timezone": "Asia/Karachi",
}
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def new_id() -> str:
    return str(uuid.uuid4())


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def err(status: int, code: str, message: str, details=None):
    raise HTTPException(status_code=status, detail={"code": code, "message": message, "details": details})


def temp_password(n: int = 10) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n - 2)) + "!" + secrets.choice(string.digits)


def hash_pw(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def check_pw(pw: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), h.encode())
    except ValueError:
        return False


def make_token(user_id: str) -> str:
    return jwt.encode({"sub": user_id, "exp": now_utc() + timedelta(hours=12)}, JWT_SECRET, algorithm="HS256")


async def get_settings() -> dict:
    s = await db.settings.find_one({"_id": "company"}, {"_id": 0})
    return {**DEFAULT_SETTINGS, **(s or {})}


def tz_of(settings: dict) -> ZoneInfo:
    return ZoneInfo(settings.get("timezone") or "Asia/Karachi")


async def today_local() -> date:
    return datetime.now(tz_of(await get_settings())).date()


async def holiday_dates() -> list:
    return [h["date"] for h in await db.holidays.find({}, {"_id": 0, "date": 1}).to_list(5000)]


async def rule_snapshot() -> dict:
    s = await get_settings()
    return {
        "office_start": s["office_start"], "grace_minutes": s["grace_minutes"],
        "half_day_hours": s["half_day_hours"], "weekend": s["weekend"],
        "holidays": await holiday_dates(), "timezone": s["timezone"],
    }


def public_user(u: dict) -> dict:
    return {k: u.get(k) for k in ("id", "email", "name", "role", "employee_id", "must_change_password", "is_active", "created_at")}


async def current_user(request: Request, allow_pw_change: bool = False) -> dict:
    token = request.cookies.get(COOKIE)
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:]
    if not token:
        err(401, "UNAUTHENTICATED", "Not signed in")
    try:
        sub = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])["sub"]
    except jwt.PyJWTError:
        err(401, "UNAUTHENTICATED", "Session expired")
    user = await db.users.find_one({"id": sub}, {"_id": 0})
    if not user:
        err(401, "UNAUTHENTICATED", "Not signed in")
    if not user.get("is_active", True):
        err(403, "DEACTIVATED", "Account deactivated")
    if user.get("must_change_password") and not allow_pw_change:
        err(403, "PASSWORD_CHANGE_REQUIRED", "Change your password first")
    return user


async def auth_user(request: Request) -> dict:
    return await current_user(request)


async def auth_user_pw(request: Request) -> dict:
    return await current_user(request, allow_pw_change=True)


def roles(*allowed: str):
    async def dep(user: dict = Depends(auth_user)) -> dict:
        if user["role"] not in allowed:
            err(403, "FORBIDDEN", "Not allowed for your role")
        return user
    return dep


def require_employee(user: dict) -> str:
    if not user.get("employee_id"):
        err(403, "FORBIDDEN", "Your login is not linked to an employee record")
    return user["employee_id"]


SENSITIVE = {"password_hash", "password", "temp_password", "token", "secret", "new_password", "current_password"}


def redact(obj):
    if isinstance(obj, dict):
        return {k: ("[REDACTED]" if (k in SENSITIVE or k.endswith("_hash")) else redact(v)) for k, v in obj.items() if k != "_id"}
    if isinstance(obj, list):
        return [redact(x) for x in obj]
    return obj


async def audit(request: Request, actor: dict, action: str, entity_type: str, entity_id, before=None, after=None):
    fwd = request.headers.get("x-forwarded-for", "")
    await db.audit_logs.insert_one({
        "id": new_id(), "actor_user_id": actor["id"] if actor else None,
        "actor_email": actor["email"] if actor else None, "action": action,
        "entity_type": entity_type, "entity_id": entity_id,
        "before_json": redact(before), "after_json": redact(after),
        "ip": fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else ""),
        "user_agent": request.headers.get("user-agent", ""), "created_at": now_utc().isoformat(),
    })


async def notify(user_id: str, ntype: str, payload: dict):
    await db.notifications.insert_one({
        "id": new_id(), "user_id": user_id, "type": ntype, "payload": payload,
        "is_read": False, "created_at": now_utc().isoformat(),
    })


async def notify_hr(ntype: str, payload: dict):
    for u in await db.users.find({"role": "HR", "is_active": True}, {"_id": 0, "id": 1}).to_list(500):
        await notify(u["id"], ntype, payload)


def page_args(page: int, page_size: int):
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    return (page - 1) * page_size, page_size
