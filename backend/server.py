import os
import re
import logging
from typing import Optional, List

from fastapi import FastAPI, APIRouter, Depends, Request, Response, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from pymongo import ReturnDocument
from starlette.middleware.cors import CORSMiddleware

from core import (db, err, new_id, now_utc, hash_pw, check_pw, make_token, temp_password, COOKIE,
                  get_settings, public_user, auth_user, auth_user_pw, roles, audit, DEFAULT_SETTINGS, DAY_NAMES)

app = FastAPI(title="HCM Lite")
api = APIRouter(prefix="/api")
logger = logging.getLogger("hcm")


@app.exception_handler(HTTPException)
async def http_exc(_, exc: HTTPException):
    det = exc.detail if isinstance(exc.detail, dict) else {"code": str(exc.status_code), "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content={"error": det})


@app.exception_handler(RequestValidationError)
async def val_exc(_, exc: RequestValidationError):
    details = [{"field": ".".join(str(x) for x in e["loc"][1:]), "reason": e["msg"]} for e in exc.errors()]
    msg = "; ".join(f"{x['field']}: {x['reason']}" for x in details[:3])
    return JSONResponse(status_code=400, content={"error": {"code": "VALIDATION", "message": msg, "details": details}})


# ---------- M1 Auth ----------
class LoginIn(BaseModel):
    email: EmailStr
    password: str


class SetupIn(BaseModel):
    company_name: str = Field(min_length=1)
    email: EmailStr
    password: str = Field(min_length=8)
    name: str = "Administrator"


class ChangePwIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


def set_cookie(resp: Response, token: str):
    resp.set_cookie(COOKIE, token, httponly=True, secure=True, samesite="lax", max_age=12 * 3600, path="/")


@api.get("/setup/status")
async def setup_status():
    return {"needs_setup": await db.users.count_documents({"role": "ADMIN"}) == 0}


@api.post("/setup")
async def first_run(body: SetupIn, request: Request):
    if await db.users.count_documents({"role": "ADMIN"}) > 0:
        err(409, "ALREADY_SETUP", "Company is already set up")
    await db.settings.update_one({"_id": "company"}, {"$set": {"name": body.company_name}}, upsert=True)
    user = {"id": new_id(), "email": body.email.lower(), "name": body.name, "password_hash": hash_pw(body.password),
            "role": "ADMIN", "employee_id": None, "must_change_password": True, "is_active": True, "created_at": now_utc().isoformat()}
    await db.users.insert_one(user)
    await audit(request, user, "SETUP", "company", "company", None, {"company_name": body.company_name, "admin": user})
    return {"ok": True}


@api.post("/auth/login")
async def login(body: LoginIn, request: Request, response: Response):
    user = await db.users.find_one({"email": body.email.lower()}, {"_id": 0})
    if not user or not check_pw(body.password, user["password_hash"]):
        err(401, "INVALID_CREDENTIALS", "Invalid email or password")
    if not user.get("is_active", True):
        err(403, "DEACTIVATED", "This account has been deactivated")
    token = make_token(user["id"])
    set_cookie(response, token)
    await audit(request, user, "LOGIN", "user", user["id"])
    return {"user": public_user(user), "token": token}


@api.post("/auth/logout")
async def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@api.get("/auth/me")
async def me(user: dict = Depends(auth_user_pw)):
    s = await get_settings()
    emp = await db.employees.find_one({"id": user.get("employee_id")}, {"_id": 0}) if user.get("employee_id") else None
    return {"user": public_user(user), "employee": emp, "company": {"name": s["name"], "timezone": s["timezone"]}}


@api.post("/auth/change-password")
async def change_password(body: ChangePwIn, request: Request, user: dict = Depends(auth_user_pw)):
    if not check_pw(body.current_password, user["password_hash"]):
        err(400, "BAD_PASSWORD", "Current password is incorrect")
    if body.current_password == body.new_password:
        err(400, "SAME_PASSWORD", "New password must differ from the current one")
    await db.users.update_one({"id": user["id"]}, {"$set": {"password_hash": hash_pw(body.new_password), "must_change_password": False}})
    await audit(request, user, "CHANGE_PASSWORD", "user", user["id"], {"must_change_password": user["must_change_password"]}, {"must_change_password": False})
    return {"ok": True}


# ---------- M2 Setup ----------
class SettingsIn(BaseModel):
    name: str = Field(min_length=1)
    office_start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    grace_minutes: int = Field(ge=0, le=240)
    half_day_hours: float = Field(gt=0, le=24)
    weekend: List[str]
    office_lat: Optional[float] = None
    office_lng: Optional[float] = None
    office_radius_m: Optional[int] = Field(default=None, ge=0)
    timezone: str = "Asia/Karachi"


@api.get("/settings")
async def read_settings(_: dict = Depends(roles("ADMIN", "HR"))):
    return await get_settings()


@api.put("/settings")
async def update_settings(body: SettingsIn, request: Request, user: dict = Depends(roles("ADMIN"))):
    if any(w not in DAY_NAMES for w in body.weekend):
        err(400, "VALIDATION", "Weekend days must be Mon..Sun")
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(body.timezone)
    except Exception:
        err(400, "VALIDATION", "Unknown timezone")
    before = await get_settings()
    await db.settings.update_one({"_id": "company"}, {"$set": body.model_dump()}, upsert=True)
    await audit(request, user, "UPDATE", "settings", "company", before, body.model_dump())
    return await get_settings()


class NameIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class LeaveTypeIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    quota: Optional[int] = Field(default=None, ge=0)
    is_paid: bool = True


class HolidayIn(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    name: str = Field(min_length=1)


def crud(path: str, coll: str, model, unique: str, ref_field: Optional[str] = None):
    @api.get(f"/{path}", name=f"list_{coll}")
    async def _list(_: dict = Depends(roles("ADMIN", "HR"))):
        return await db[coll].find({}, {"_id": 0}).sort(unique, 1).to_list(1000)

    @api.post(f"/{path}", name=f"create_{coll}")
    async def _create(body: model, request: Request, user: dict = Depends(roles("ADMIN"))):
        data = body.model_dump()
        if await db[coll].find_one({unique: {"$regex": f"^{re.escape(data[unique])}$", "$options": "i"}} if unique == "name" else {unique: data[unique]}):
            err(409, "DUPLICATE", f"{unique} already exists")
        doc = {"id": new_id(), **data, "created_at": now_utc().isoformat()}
        await db[coll].insert_one(doc)
        await audit(request, user, "CREATE", coll, doc["id"], None, doc)
        doc.pop("_id", None)
        return doc

    @api.put(f"/{path}/{{item_id}}", name=f"update_{coll}")
    async def _update(item_id: str, body: model, request: Request, user: dict = Depends(roles("ADMIN"))):
        before = await db[coll].find_one({"id": item_id}, {"_id": 0})
        if not before:
            err(404, "NOT_FOUND", "Not found")
        data = body.model_dump()
        dup = await db[coll].find_one({unique: data[unique], "id": {"$ne": item_id}})
        if dup:
            err(409, "DUPLICATE", f"{unique} already exists")
        await db[coll].update_one({"id": item_id}, {"$set": data})
        await audit(request, user, "UPDATE", coll, item_id, before, data)
        return {**before, **data}

    @api.delete(f"/{path}/{{item_id}}", name=f"delete_{coll}")
    async def _delete(item_id: str, request: Request, user: dict = Depends(roles("ADMIN"))):
        before = await db[coll].find_one({"id": item_id}, {"_id": 0})
        if not before:
            err(404, "NOT_FOUND", "Not found")
        if ref_field:
            target = "leave_requests" if coll == "leave_types" else "employees"
            if await db[target].find_one({ref_field: item_id}):
                err(409, "IN_USE", "In use by existing records; cannot delete")
        await db[coll].delete_one({"id": item_id})
        await audit(request, user, "DELETE", coll, item_id, before, None)
        return {"ok": True}


crud("departments", "departments", NameIn, "name", "department_id")
crud("designations", "designations", NameIn, "name", "designation_id")
crud("leave-types", "leave_types", LeaveTypeIn, "name", "leave_type_id")
crud("holidays", "holidays", HolidayIn, "date")


# ---------- Users (Admin) ----------
class HrIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1)


class ActiveIn(BaseModel):
    is_active: bool


@api.get("/users")
async def list_users(_: dict = Depends(roles("ADMIN"))):
    users = await db.users.find({}, {"_id": 0, "password_hash": 0}).sort("created_at", -1).to_list(5000)
    return [public_user(u) for u in users]


@api.post("/users")
async def create_hr(body: HrIn, request: Request, user: dict = Depends(roles("ADMIN"))):
    email = body.email.lower()
    if await db.users.find_one({"email": email}) or await db.employees.find_one({"email": email}):
        err(409, "DUPLICATE", "Email already in use")
    pw = temp_password()
    doc = {"id": new_id(), "email": email, "name": body.name, "password_hash": hash_pw(pw), "role": "HR",
           "employee_id": None, "must_change_password": True, "is_active": True, "created_at": now_utc().isoformat()}
    await db.users.insert_one(doc)
    await audit(request, user, "CREATE", "user", doc["id"], None, doc)
    return {"user": public_user(doc), "temp_password": pw}


@api.patch("/users/{user_id}/active")
async def set_active(user_id: str, body: ActiveIn, request: Request, user: dict = Depends(roles("ADMIN"))):
    target = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not target:
        err(404, "NOT_FOUND", "User not found")
    if target["role"] == "ADMIN":
        err(403, "FORBIDDEN", "Admin accounts cannot be deactivated here")
    await db.users.update_one({"id": user_id}, {"$set": {"is_active": body.is_active}})
    await audit(request, user, "DEACTIVATE" if not body.is_active else "ACTIVATE", "user", user_id, {"is_active": target["is_active"]}, {"is_active": body.is_active})
    return {"ok": True}


@api.post("/users/{user_id}/reset-password")
async def reset_pw(user_id: str, request: Request, user: dict = Depends(roles("ADMIN"))):
    target = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not target:
        err(404, "NOT_FOUND", "User not found")
    if target["role"] == "ADMIN":
        err(403, "FORBIDDEN", "Admin passwords cannot be reset here")
    pw = temp_password()
    await db.users.update_one({"id": user_id}, {"$set": {"password_hash": hash_pw(pw), "must_change_password": True}})
    await audit(request, user, "RESET_PASSWORD", "user", user_id, None, {"must_change_password": True})
    return {"temp_password": pw}


from people import router as people_router  # noqa: E402
from payroll import router as payroll_router  # noqa: E402
from misc import router as misc_router  # noqa: E402
from ai import router as ai_router  # noqa: E402

app.include_router(api)
for r in (people_router, payroll_router, misc_router, ai_router):
    app.include_router(r)

app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_origin_regex=".*", allow_methods=["*"], allow_headers=["*"])


@app.get("/")
def init():
    return {"status":"ok"}

@app.on_event("startup")
async def startup():
    await db.users.create_index("email", unique=True)
    await db.employees.create_index("code", unique=True)
    await db.employees.create_index("email", unique=True)
    await db.employees.create_index("department_id")
    await db.attendance.create_index([("employee_id", 1), ("date", 1)], unique=True)
    await db.attendance.create_index("date")
    await db.leave_requests.create_index([("employee_id", 1), ("status", 1)])
    await db.leave_requests.create_index([("start_date", 1), ("end_date", 1)])
    await db.payroll_runs.create_index("month", unique=True, partialFilterExpression={"is_correction": False})
    await db.payslips.create_index([("payroll_run_id", 1), ("employee_id", 1)], unique=True)
    await db.notifications.create_index([("user_id", 1), ("is_read", 1)])
    await db.audit_logs.create_index("created_at")
    if not await db.settings.find_one({"_id": "company"}):
        await db.settings.insert_one({"_id": "company", **DEFAULT_SETTINGS})
    if await db.leave_types.count_documents({}) == 0:
        for name, q, paid in (("Annual", 14, True), ("Sick", 8, True), ("Casual", 10, True), ("Unpaid", None, False)):
            await db.leave_types.insert_one({"id": new_id(), "name": name, "quota": q, "is_paid": paid, "created_at": now_utc().isoformat()})
    email, pw = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
    if email and pw:
        email = email.strip().lower()
        existing = await db.users.find_one({"email": email})
        if not existing:
            await db.users.insert_one({"id": new_id(), "email": email, "name": "Administrator", "password_hash": hash_pw(pw),
                                       "role": "ADMIN", "employee_id": None, "must_change_password": False,
                                       "is_active": True, "created_at": now_utc().isoformat(), "seeded": True})
        elif existing.get("seeded") and not check_pw(pw, existing["password_hash"]):
            await db.users.update_one({"email": email}, {"$set": {"password_hash": hash_pw(pw)}})
