import csv
import io
import re
from datetime import datetime, timedelta
from typing import Optional, Literal

from fastapi import APIRouter, Depends, Request, UploadFile, File, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from pymongo import ReturnDocument

from core import (db, err, new_id, now_utc, hash_pw, temp_password, auth_user, roles, audit, notify, notify_hr,
                  get_settings, tz_of, today_local, rule_snapshot, require_employee, page_args)
from rules import d, working_days, split_by_year, derive_status
from services import day_matrix, leave_balances, dept_map, approved_leaves, leave_days

router = APIRouter(prefix="/api")
STATUSES = ("ACTIVE", "PROBATION", "INACTIVE", "EXITED")
DATE_RE = r"^\d{4}-\d{2}-\d{2}$"


# ---------- M3 Employees ----------
class EmployeeIn(BaseModel):
    first_name: str = Field(min_length=1)
    last_name: str = Field(min_length=1)
    email: EmailStr
    phone: Optional[str] = ""
    address: Optional[str] = ""
    department_id: str = Field(min_length=1)
    designation_id: Optional[str] = None
    join_date: str = Field(pattern=DATE_RE)
    leave_date: Optional[str] = Field(default=None, pattern=DATE_RE)
    status: Literal["ACTIVE", "PROBATION", "INACTIVE", "EXITED"] = "ACTIVE"
    gender: Optional[str] = None
    basic_salary: float = Field(gt=0)


class SelfEditIn(BaseModel):
    phone: Optional[str] = Field(default="", max_length=40)
    address: Optional[str] = Field(default="", max_length=300)


async def next_code() -> str:
    c = await db.counters.find_one_and_update({"_id": "employee_code"}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER)
    return f"EMP-{c['seq']:04d}"


async def check_refs(dept_id, desig_id):
    if not await db.departments.find_one({"id": dept_id}):
        err(400, "VALIDATION", "Unknown department")
    if desig_id and not await db.designations.find_one({"id": desig_id}):
        err(400, "VALIDATION", "Unknown designation")


async def create_employee_doc(data: dict, code: Optional[str] = None):
    basic = data.pop("basic_salary")
    emp = {"id": new_id(), "code": code or await next_code(), **data, "email": data["email"].lower(),
           "created_at": now_utc().isoformat(), "updated_at": now_utc().isoformat()}
    pw = temp_password()
    user = {"id": new_id(), "email": emp["email"], "name": f"{emp['first_name']} {emp['last_name']}", "password_hash": hash_pw(pw),
            "role": "EMPLOYEE", "employee_id": emp["id"], "must_change_password": True, "is_active": True, "created_at": now_utc().isoformat()}
    sal = {"id": new_id(), "employee_id": emp["id"], "basic": basic, "hra": round(basic * 0.4, 2), "medical": round(basic * 0.1, 2), "updated_at": now_utc().isoformat()}
    await db.employees.insert_one(emp)
    await db.users.insert_one(user)
    await db.salary_structures.insert_one(sal)
    for x in (emp, sal):
        x.pop("_id", None)
    return emp, pw, sal


def emp_query(q, department_id, status):
    query = {}
    if q:
        rx = {"$regex": re.escape(q), "$options": "i"}
        query["$or"] = [{"first_name": rx}, {"last_name": rx}, {"code": rx}, {"email": rx}]
    if department_id:
        query["department_id"] = department_id
    if status:
        query["status"] = status
    return query


@router.get("/employees")
async def list_employees(q: str = "", department_id: str = "", status: str = "", page: int = 1, page_size: int = 20, user: dict = Depends(auth_user)):
    query = emp_query(q, department_id, status)
    if user["role"] == "EMPLOYEE":
        query = {"id": user.get("employee_id")}
    skip, limit = page_args(page, page_size)
    total = await db.employees.count_documents(query)
    items = await db.employees.find(query, {"_id": 0}).sort("code", 1).skip(skip).limit(limit).to_list(limit)
    names = await dept_map()
    desig = {x["id"]: x["name"] for x in await db.designations.find({}, {"_id": 0}).to_list(1000)}
    for e in items:
        e["department"] = names.get(e.get("department_id"))
        e["designation"] = desig.get(e.get("designation_id"))
    return {"items": items, "total": total, "page": max(1, page), "page_size": limit}


@router.post("/employees")
async def register_employee(body: EmployeeIn, request: Request, user: dict = Depends(roles("HR"))):
    await check_refs(body.department_id, body.designation_id)
    email = body.email.lower()
    if await db.users.find_one({"email": email}) or await db.employees.find_one({"email": email}):
        err(409, "DUPLICATE", "Email already in use")
    emp, pw, sal = await create_employee_doc(body.model_dump())
    await audit(request, user, "CREATE", "employee", emp["id"], None, {**emp, "salary": sal})
    return {"employee": emp, "temp_password": pw}


@router.get("/employees/export")
async def export_csv(q: str = "", department_id: str = "", status: str = "", _: dict = Depends(roles("HR"))):
    items = await db.employees.find(emp_query(q, department_id, status), {"_id": 0}).sort("code", 1).to_list(100000)
    names = await dept_map()
    desig = {x["id"]: x["name"] for x in await db.designations.find({}, {"_id": 0}).to_list(1000)}
    sal = {s["employee_id"]: s["basic"] for s in await db.salary_structures.find({}, {"_id": 0}).to_list(100000)}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["code", "first_name", "last_name", "email", "phone", "department", "designation", "join_date", "leave_date", "status", "gender", "basic_salary"])
    for e in items:
        w.writerow([e["code"], e["first_name"], e["last_name"], e["email"], e.get("phone", ""), names.get(e.get("department_id"), ""),
                    desig.get(e.get("designation_id"), ""), e["join_date"], e.get("leave_date") or "", e["status"], e.get("gender") or "", sal.get(e["id"], "")])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=employees.csv"})


IMPORT_REQUIRED = ["first_name", "last_name", "email", "department", "join_date", "basic_salary"]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


async def validate_rows(rows: list):
    depts = {x["name"].lower(): x["id"] for x in await db.departments.find({}, {"_id": 0}).to_list(1000)}
    desig = {x["name"].lower(): x["id"] for x in await db.designations.find({}, {"_id": 0}).to_list(1000)}
    existing_emails = {u["email"] for u in await db.users.find({}, {"_id": 0, "email": 1}).to_list(100000)}
    existing_emails |= {e["email"] for e in await db.employees.find({}, {"_id": 0, "email": 1}).to_list(100000)}
    existing_codes = {e["code"] for e in await db.employees.find({}, {"_id": 0, "code": 1}).to_list(100000)}
    errors, valid, seen_e, seen_c = [], [], set(), set()
    for i, raw in enumerate(rows, start=2):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        row_err = []
        for f in IMPORT_REQUIRED:
            if not r.get(f):
                row_err.append((f, "required"))
        em = r.get("email", "").lower()
        if em:
            if not EMAIL_RE.match(em):
                row_err.append(("email", "invalid email"))
            elif em in existing_emails or em in seen_e:
                row_err.append(("email", "duplicate email"))
        code = r.get("code", "")
        if code and (code in existing_codes or code in seen_c):
            row_err.append(("code", "duplicate code"))
        if r.get("department") and r["department"].lower() not in depts:
            row_err.append(("department", "unknown department"))
        if r.get("designation") and r["designation"].lower() not in desig:
            row_err.append(("designation", "unknown designation"))
        if r.get("join_date"):
            try:
                if not re.match(DATE_RE, r["join_date"]):
                    raise ValueError
                datetime.strptime(r["join_date"], "%Y-%m-%d")
            except ValueError:
                row_err.append(("join_date", "must be ISO date YYYY-MM-DD"))
        if r.get("basic_salary"):
            try:
                if float(r["basic_salary"]) <= 0:
                    row_err.append(("basic_salary", "salary must be > 0"))
            except ValueError:
                row_err.append(("basic_salary", "salary must be a number"))
        st = (r.get("status") or "ACTIVE").upper()
        if st not in STATUSES:
            row_err.append(("status", "unknown status"))
        if row_err:
            errors += [{"row": i, "field": f, "reason": m} for f, m in row_err]
            continue
        seen_e.add(em)
        if code:
            seen_c.add(code)
        valid.append({"code": code or None, "data": {
            "first_name": r["first_name"], "last_name": r["last_name"], "email": em, "phone": r.get("phone", ""), "address": r.get("address", ""),
            "department_id": depts[r["department"].lower()], "designation_id": desig.get(r.get("designation", "").lower()),
            "join_date": r["join_date"], "leave_date": None, "status": st, "gender": r.get("gender") or None, "basic_salary": float(r["basic_salary"])}})
    return errors, valid


@router.post("/employees/import")
async def import_csv(request: Request, file: UploadFile = File(...), dryRun: bool = Query(True), user: dict = Depends(roles("HR"))):
    try:
        text = (await file.read()).decode("utf-8-sig")
    except UnicodeDecodeError:
        err(400, "VALIDATION", "File must be UTF-8 CSV")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        err(400, "VALIDATION", "CSV has no data rows")
    errors, valid = await validate_rows(rows)
    if dryRun:
        return {"dry_run": True, "total_rows": len(rows), "valid_rows": len(valid), "errors": errors[:100], "error_count": len(errors), "truncated": len(errors) > 100}
    if errors:
        err(422, "IMPORT_INVALID", f"{len(errors)} error(s); nothing was imported", {"errors": errors[:100], "truncated": len(errors) > 100})
    created, inserted = [], []
    try:
        for v in valid:
            emp, pw, _ = await create_employee_doc(v["data"], v["code"])
            inserted.append(emp["id"])
            created.append({"code": emp["code"], "name": f"{emp['first_name']} {emp['last_name']}", "email": emp["email"], "temp_password": pw})
    except Exception:
        await db.employees.delete_many({"id": {"$in": inserted}})
        await db.users.delete_many({"employee_id": {"$in": inserted}})
        await db.salary_structures.delete_many({"employee_id": {"$in": inserted}})
        err(409, "IMPORT_CONFLICT", "A row became invalid during commit; nothing was imported")
    await audit(request, user, "IMPORT", "employee", None, None, {"count": len(created), "codes": [c["code"] for c in created]})
    return {"dry_run": False, "imported": len(created), "logins": created}


async def scoped_employee(emp_id: str, user: dict) -> dict:
    if user["role"] == "EMPLOYEE" and user.get("employee_id") != emp_id:
        err(404, "NOT_FOUND", "Employee not found")
    emp = await db.employees.find_one({"id": emp_id}, {"_id": 0})
    if not emp:
        err(404, "NOT_FOUND", "Employee not found")
    return emp


@router.get("/employees/{emp_id}")
async def get_employee(emp_id: str, user: dict = Depends(auth_user)):
    emp = await scoped_employee(emp_id, user)
    if user["role"] != "EMPLOYEE":
        emp["salary"] = await db.salary_structures.find_one({"employee_id": emp_id}, {"_id": 0})
    return emp


@router.patch("/employees/{emp_id}")
async def edit_employee(emp_id: str, body: EmployeeIn, request: Request, user: dict = Depends(roles("HR"))):
    before = await scoped_employee(emp_id, user)
    await check_refs(body.department_id, body.designation_id)
    data = body.model_dump()
    basic = data.pop("basic_salary")
    data["email"] = data["email"].lower()
    if data["email"] != before["email"]:
        if await db.users.find_one({"email": data["email"]}) or await db.employees.find_one({"email": data["email"], "id": {"$ne": emp_id}}):
            err(409, "DUPLICATE", "Email already in use")
        await db.users.update_one({"employee_id": emp_id}, {"$set": {"email": data["email"]}})
    data["updated_at"] = now_utc().isoformat()
    await db.employees.update_one({"id": emp_id}, {"$set": data})
    sal_before = await db.salary_structures.find_one({"employee_id": emp_id}, {"_id": 0})
    sal = {"basic": basic, "hra": round(basic * 0.4, 2), "medical": round(basic * 0.1, 2), "updated_at": now_utc().isoformat()}
    await db.salary_structures.update_one({"employee_id": emp_id}, {"$set": sal, "$setOnInsert": {"id": new_id(), "employee_id": emp_id}}, upsert=True)
    await db.users.update_one({"employee_id": emp_id}, {"$set": {"name": f"{data['first_name']} {data['last_name']}"}})
    await audit(request, user, "UPDATE", "employee", emp_id, {**before, "salary": sal_before}, {**data, "salary": sal})
    return {**before, **data}


@router.patch("/me/profile")
async def edit_self(body: SelfEditIn, request: Request, user: dict = Depends(auth_user)):
    emp_id = require_employee(user)
    before = await db.employees.find_one({"id": emp_id}, {"_id": 0, "phone": 1, "address": 1})
    await db.employees.update_one({"id": emp_id}, {"$set": {"phone": body.phone, "address": body.address, "updated_at": now_utc().isoformat()}})
    await audit(request, user, "UPDATE", "employee_profile", emp_id, before, body.model_dump())
    return {"ok": True}


@router.get("/employees/{emp_id}/360")
async def employee_360(emp_id: str, user: dict = Depends(auth_user)):
    emp = await scoped_employee(emp_id, user)
    names = await dept_map()
    emp["department"] = names.get(emp.get("department_id"))
    des = await db.designations.find_one({"id": emp.get("designation_id")}, {"_id": 0}) if emp.get("designation_id") else None
    emp["designation"] = des["name"] if des else None
    today = await today_local()
    start = today - timedelta(days=60)
    matrix = (await day_matrix([emp], start, today))[emp_id]
    counts = {}
    for st in matrix.values():
        counts[st] = counts.get(st, 0) + 1
    leaves = await db.leave_requests.find({"employee_id": emp_id}, {"_id": 0}).sort("created_at", -1).to_list(50)
    types = {t["id"]: t["name"] for t in await db.leave_types.find({}, {"_id": 0}).to_list(100)}
    for lv in leaves:
        lv["type"] = types.get(lv["leave_type_id"])
    slips = await db.payslips.find({"employee_id": emp_id, "status": "FINALIZED"} if user["role"] == "EMPLOYEE" else {"employee_id": emp_id}, {"_id": 0}).sort("month", -1).to_list(24)
    return {
        "profile": emp,
        "salary": await db.salary_structures.find_one({"employee_id": emp_id}, {"_id": 0}),
        "attendance": {"from": start.isoformat(), "to": today.isoformat(), "counts": counts,
                       "days": [{"date": k, "status": v} for k, v in sorted(matrix.items(), reverse=True)][:30]},
        "leave": {"balances": await leave_balances(emp_id), "requests": leaves},
        "payroll": slips,
    }


# ---------- M4 Attendance ----------
@router.post("/attendance/check-in")
async def check_in(request: Request, user: dict = Depends(auth_user)):
    emp_id = require_employee(user)
    s = await get_settings()
    now = datetime.now(tz_of(s))
    day = now.date().isoformat()
    if await db.attendance.find_one({"employee_id": emp_id, "date": day}):
        err(409, "ALREADY_CHECKED_IN", "You have already checked in today")
    rec = {"id": new_id(), "employee_id": emp_id, "date": day, "check_in": now.isoformat(), "check_out": None,
           "rule_snapshot": await rule_snapshot(), "source": "WEB", "created_at": now_utc().isoformat()}
    try:
        await db.attendance.insert_one(rec)
    except Exception:
        err(409, "ALREADY_CHECKED_IN", "You have already checked in today")
    rec.pop("_id", None)
    rec["status"] = derive_status(rec, now.date())
    await audit(request, user, "CHECK_IN", "attendance", rec["id"], None, {"date": day, "check_in": rec["check_in"]})
    return rec


@router.post("/attendance/check-out")
async def check_out(request: Request, user: dict = Depends(auth_user)):
    emp_id = require_employee(user)
    s = await get_settings()
    now = datetime.now(tz_of(s))
    day = now.date().isoformat()
    rec = await db.attendance.find_one({"employee_id": emp_id, "date": day}, {"_id": 0})
    if not rec:
        err(409, "NOT_CHECKED_IN", "Check in first")
    if rec.get("check_out"):
        err(409, "ALREADY_CHECKED_OUT", "You have already checked out today")
    await db.attendance.update_one({"id": rec["id"]}, {"$set": {"check_out": now.isoformat()}})
    rec["check_out"] = now.isoformat()
    rec["status"] = derive_status(rec, now.date())
    await audit(request, user, "CHECK_OUT", "attendance", rec["id"], {"check_out": None}, {"check_out": rec["check_out"]})
    return rec


@router.get("/attendance/today")
async def my_today(user: dict = Depends(auth_user)):
    emp_id = require_employee(user)
    today = await today_local()
    rec = await db.attendance.find_one({"employee_id": emp_id, "date": today.isoformat()}, {"_id": 0, "rule_snapshot": 0})
    full = await db.attendance.find_one({"employee_id": emp_id, "date": today.isoformat()}, {"_id": 0})
    if rec:
        rec["status"] = derive_status(full, today)
    return {"date": today.isoformat(), "record": rec}


@router.get("/attendance")
async def attendance_board(date_from: str = Query(None, alias="from", pattern=DATE_RE), date_to: str = Query(None, alias="to", pattern=DATE_RE),
                           department_id: str = "", employee_id: str = "", user: dict = Depends(auth_user)):
    today = await today_local()
    a = d(date_from) if date_from else today
    b = d(date_to) if date_to else a
    if (b - a).days > 62:
        err(400, "VALIDATION", "Range too large (max 62 days)")
    if user["role"] == "EMPLOYEE":
        emps = [await db.employees.find_one({"id": require_employee(user)}, {"_id": 0})]
    else:
        q = {"status": {"$ne": "INACTIVE"}}
        if department_id:
            q["department_id"] = department_id
        if employee_id:
            q["id"] = employee_id
        emps = await db.employees.find(q, {"_id": 0}).sort("code", 1).to_list(10000)
    matrix = await day_matrix(emps, a, b)
    recs = {(r["employee_id"], r["date"]): r for r in await db.attendance.find({"employee_id": {"$in": [e["id"] for e in emps]}, "date": {"$gte": a.isoformat(), "$lte": b.isoformat()}}, {"_id": 0, "rule_snapshot": 0}).to_list(100000)}
    names = await dept_map()
    rows = []
    for e in emps:
        for iso, st in sorted(matrix[e["id"]].items()):
            r = recs.get((e["id"], iso), {})
            rows.append({"employee_id": e["id"], "code": e["code"], "name": f"{e['first_name']} {e['last_name']}", "department": names.get(e.get("department_id")),
                         "date": iso, "status": st, "check_in": r.get("check_in"), "check_out": r.get("check_out"), "source": r.get("source")})
    return {"from": a.isoformat(), "to": b.isoformat(), "rows": rows}


class CorrectionIn(BaseModel):
    date: str = Field(pattern=DATE_RE)
    check_in: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    check_out: Optional[str] = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    reason: str = Field(min_length=3, max_length=500)


class DecisionIn(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    comment: str = Field(default="", max_length=500)


@router.post("/attendance/corrections")
async def request_correction(body: CorrectionIn, request: Request, user: dict = Depends(auth_user)):
    emp_id = require_employee(user)
    if d(body.date) > await today_local():
        err(422, "FUTURE_DATE", "Cannot correct a future date")
    if body.check_out and body.check_out <= body.check_in:
        err(422, "INVALID_RANGE", "Check-out must be after check-in")
    if await db.attendance_corrections.find_one({"employee_id": emp_id, "date": body.date, "status": "PENDING"}):
        err(409, "DUPLICATE", "A pending correction already exists for this date")
    doc = {"id": new_id(), "employee_id": emp_id, **body.model_dump(), "status": "PENDING", "decided_by": None,
           "decision_comment": None, "created_at": now_utc().isoformat()}
    await db.attendance_corrections.insert_one(doc)
    doc.pop("_id", None)
    await audit(request, user, "CREATE", "attendance_correction", doc["id"], None, doc)
    return doc


@router.get("/attendance/corrections")
async def list_corrections(status: str = "", user: dict = Depends(auth_user)):
    q = {"status": status} if status else {}
    if user["role"] == "EMPLOYEE":
        q["employee_id"] = require_employee(user)
    items = await db.attendance_corrections.find(q, {"_id": 0}).sort("created_at", -1).to_list(500)
    emps = {e["id"]: e for e in await db.employees.find({"id": {"$in": [i["employee_id"] for i in items]}}, {"_id": 0}).to_list(1000)}
    for i in items:
        e = emps.get(i["employee_id"], {})
        i["name"] = f"{e.get('first_name', '')} {e.get('last_name', '')}".strip()
        i["code"] = e.get("code")
    return items


@router.patch("/attendance/corrections/{cid}")
async def decide_correction(cid: str, body: DecisionIn, request: Request, user: dict = Depends(roles("HR"))):
    c = await db.attendance_corrections.find_one({"id": cid}, {"_id": 0})
    if not c:
        err(404, "NOT_FOUND", "Correction not found")
    if c["status"] != "PENDING":
        err(409, "ALREADY_DECIDED", "Already decided")
    await db.attendance_corrections.update_one({"id": cid}, {"$set": {"status": body.decision, "decided_by": user["id"], "decision_comment": body.comment}})
    if body.decision == "APPROVED":
        tz = tz_of(await get_settings())
        mk = lambda t: datetime.strptime(f"{c['date']} {t}", "%Y-%m-%d %H:%M").replace(tzinfo=tz).isoformat()
        existing = await db.attendance.find_one({"employee_id": c["employee_id"], "date": c["date"]}, {"_id": 0})
        upd = {"check_in": mk(c["check_in"]), "check_out": mk(c["check_out"]) if c.get("check_out") else None, "source": "CORRECTION"}
        if existing:
            await db.attendance.update_one({"id": existing["id"]}, {"$set": upd})
        else:
            await db.attendance.insert_one({"id": new_id(), "employee_id": c["employee_id"], "date": c["date"], **upd,
                                            "rule_snapshot": await rule_snapshot(), "created_at": now_utc().isoformat()})
        await audit(request, user, "CORRECTION_APPLIED", "attendance", c["employee_id"], existing, upd)
    u = await db.users.find_one({"employee_id": c["employee_id"]}, {"_id": 0, "id": 1})
    if u:
        await notify(u["id"], "CORRECTION_DECISION", {"date": c["date"], "decision": body.decision, "comment": body.comment})
    await audit(request, user, body.decision, "attendance_correction", cid, {"status": "PENDING"}, {"status": body.decision, "comment": body.comment})
    return {"ok": True}


# ---------- M5 Leave ----------
class LeaveIn(BaseModel):
    leave_type_id: str
    start_date: str = Field(pattern=DATE_RE)
    end_date: str = Field(pattern=DATE_RE)
    reason: str = Field(min_length=1, max_length=500)


async def check_balance(emp_id: str, ltype: dict, days_by_year: dict, exclude_id: Optional[str] = None):
    if ltype.get("quota") is None:
        return
    q = {"employee_id": emp_id, "leave_type_id": ltype["id"], "status": "APPROVED"}
    if exclude_id:
        q["id"] = {"$ne": exclude_id}
    approved = await db.leave_requests.find(q, {"_id": 0}).to_list(1000)
    for year, n in days_by_year.items():
        used = sum(r["days_by_year"].get(year, 0) for r in approved)
        if n > ltype["quota"] - used:
            err(422, "OVER_BALANCE", f"Not enough {ltype['name']} balance for {year}: {ltype['quota'] - used} left, {n} requested")


@router.post("/leave")
async def apply_leave(body: LeaveIn, request: Request, user: dict = Depends(auth_user)):
    emp_id = require_employee(user)
    if body.end_date < body.start_date:
        err(422, "INVALID_RANGE", "End date is before start date")
    ltype = await db.leave_types.find_one({"id": body.leave_type_id}, {"_id": 0})
    if not ltype:
        err(422, "UNKNOWN_TYPE", "Unknown leave type")
    snap = await rule_snapshot()
    days = working_days(d(body.start_date), d(body.end_date), snap["weekend"], snap["holidays"])
    if not days:
        err(422, "NO_WORKING_DAYS", "The selected range has no working days (weekends/holidays only)")
    overlap = await db.leave_requests.find_one({"employee_id": emp_id, "status": {"$in": ["PENDING", "APPROVED"]},
                                                "start_date": {"$lte": body.end_date}, "end_date": {"$gte": body.start_date}})
    if overlap:
        err(422, "OVERLAP", "Overlaps an existing pending or approved leave request")
    dby = split_by_year(days)
    await check_balance(emp_id, ltype, dby)
    doc = {"id": new_id(), "employee_id": emp_id, **body.model_dump(), "days": len(days), "days_by_year": dby, "status": "PENDING",
           "decided_by": None, "decision_comment": None, "rule_snapshot": snap, "created_at": now_utc().isoformat(), "updated_at": now_utc().isoformat()}
    await db.leave_requests.insert_one(doc)
    doc.pop("_id", None)
    await audit(request, user, "CREATE", "leave_request", doc["id"], None, {k: v for k, v in doc.items() if k != "rule_snapshot"})
    return doc


@router.get("/leave")
async def list_leave(status: str = "", department_id: str = "", employee_id: str = "", page: int = 1, page_size: int = 20, user: dict = Depends(auth_user)):
    q = {"status": status} if status else {}
    if user["role"] == "EMPLOYEE":
        q["employee_id"] = require_employee(user)
    else:
        if employee_id:
            q["employee_id"] = employee_id
        if department_id:
            q["employee_id"] = {"$in": [e["id"] for e in await db.employees.find({"department_id": department_id}, {"_id": 0, "id": 1}).to_list(10000)]}
    skip, limit = page_args(page, page_size)
    total = await db.leave_requests.count_documents(q)
    items = await db.leave_requests.find(q, {"_id": 0, "rule_snapshot": 0}).sort("created_at", -1).skip(skip).limit(limit).to_list(limit)
    types = {t["id"]: t["name"] for t in await db.leave_types.find({}, {"_id": 0}).to_list(100)}
    emps = {e["id"]: e for e in await db.employees.find({"id": {"$in": [i["employee_id"] for i in items]}}, {"_id": 0}).to_list(1000)}
    for i in items:
        e = emps.get(i["employee_id"], {})
        i["type"] = types.get(i["leave_type_id"])
        i["name"] = f"{e.get('first_name', '')} {e.get('last_name', '')}".strip()
        i["code"] = e.get("code")
    return {"items": items, "total": total, "page": max(1, page), "page_size": limit}


@router.get("/leave/balance")
async def my_balance(year: Optional[int] = None, user: dict = Depends(auth_user)):
    return await leave_balances(require_employee(user), year)


@router.patch("/leave/{lid}/cancel")
async def cancel_leave(lid: str, request: Request, user: dict = Depends(auth_user)):
    emp_id = require_employee(user)
    lv = await db.leave_requests.find_one({"id": lid, "employee_id": emp_id}, {"_id": 0})
    if not lv:
        err(404, "NOT_FOUND", "Leave request not found")
    if lv["status"] not in ("PENDING", "APPROVED"):
        err(409, "NOT_CANCELLABLE", "Only pending or approved leave can be cancelled")
    await db.leave_requests.update_one({"id": lid}, {"$set": {"status": "CANCELLED", "updated_at": now_utc().isoformat()}})
    if lv["status"] == "APPROVED":
        await notify_hr("LEAVE_CANCELLED", {"leave_id": lid, "employee": user["name"], "start": lv["start_date"], "end": lv["end_date"], "days": lv["days"]})
    await audit(request, user, "CANCEL", "leave_request", lid, {"status": lv["status"]}, {"status": "CANCELLED"})
    return {"ok": True}


@router.patch("/leave/{lid}/decision")
async def decide_leave(lid: str, body: DecisionIn, request: Request, user: dict = Depends(roles("HR"))):
    lv = await db.leave_requests.find_one({"id": lid}, {"_id": 0})
    if not lv:
        err(404, "NOT_FOUND", "Leave request not found")
    if lv["status"] != "PENDING":
        err(409, "ALREADY_DECIDED", "Only pending requests can be decided")
    if body.decision == "APPROVED":
        ltype = await db.leave_types.find_one({"id": lv["leave_type_id"]}, {"_id": 0})
        await check_balance(lv["employee_id"], ltype, lv["days_by_year"], lid)
    await db.leave_requests.update_one({"id": lid}, {"$set": {"status": body.decision, "decided_by": user["id"], "decision_comment": body.comment, "updated_at": now_utc().isoformat()}})
    u = await db.users.find_one({"employee_id": lv["employee_id"]}, {"_id": 0, "id": 1})
    if u:
        await notify(u["id"], "LEAVE_DECISION", {"leave_id": lid, "decision": body.decision, "comment": body.comment, "start": lv["start_date"], "end": lv["end_date"]})
    await audit(request, user, body.decision, "leave_request", lid, {"status": "PENDING"}, {"status": body.decision, "comment": body.comment})
    return {"ok": True}
