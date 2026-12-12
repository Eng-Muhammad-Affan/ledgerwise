from collections import defaultdict
from datetime import date, timedelta, datetime

from fastapi import APIRouter, Depends, Request, Query
from pydantic import BaseModel, Field

from core import db, err, new_id, now_utc, auth_user, roles, audit, today_local, require_employee, page_args
from rules import d, derive_status
from services import attendance_stats, headcount, leave_summary, leave_balances, day_matrix, employees_for, dept_map, in_headcount, ACTIVE

router = APIRouter(prefix="/api")
DATE_RE = r"^\d{4}-\d{2}-\d{2}$"


async def period(date_from, date_to):
    today = await today_local()
    a = d(date_from) if date_from else today.replace(day=1)
    b = d(date_to) if date_to else today
    if b < a:
        err(400, "VALIDATION", "'to' is before 'from'")
    if (b - a).days > 400:
        err(400, "VALIDATION", "Range too large (max ~13 months)")
    return a, b, today


async def hr_kpis(a: date, b: date, department_id=None) -> dict:
    today = await today_local()
    emps = await employees_for(department_id)
    tm = await day_matrix(emps, today, today)
    t = defaultdict(int)
    for row in tm.values():
        for st in row.values():
            t[st] += 1
    stats = await attendance_stats(a, b, department_id)
    emp_ids = [e["id"] for e in emps]
    pending_leave = await db.leave_requests.count_documents({"status": "PENDING", "employee_id": {"$in": emp_ids}})
    pending_corr = await db.attendance_corrections.count_documents({"status": "PENDING", "employee_id": {"$in": emp_ids}})
    hc = await headcount(department_id, b)
    return {
        "filters": {"from": a.isoformat(), "to": b.isoformat(), "department_id": department_id or None},
        "headcount": hc["headcount"],
        "today": {"date": today.isoformat(), "present": t["PRESENT"] + t["LATE"] + t["HALF_DAY"] + t["MISSING_CHECKOUT"],
                  "late": t["LATE"], "on_leave": t["ON_LEAVE"], "not_checked_in": t["NOT_IN"]},
        "pending_approvals": {"leave": pending_leave, "corrections": pending_corr, "total": pending_leave + pending_corr},
        "attendance_rate": stats["attendance_rate"], "late_pct": stats["late_pct"], "status_counts": stats["counts"],
        "attendance_trend": stats["trend"], "absenteeism_by_dept": stats["absenteeism_by_dept"],
        "leave_by_type": (await leave_summary(a, b, department_id))["by_type"], "top_late": stats["top_late"],
    }


async def admin_kpis(a: date, b: date, department_id=None) -> dict:
    emps = await employees_for(department_id, include_inactive=True)
    names = await dept_map()
    desig = {x["id"]: x["name"] for x in await db.designations.find({}, {"_id": 0}).to_list(1000)}
    hc_end = sum(1 for e in emps if e["status"] in ACTIVE and in_headcount(e, b))
    ystart = date(b.year, 1, 1)
    hc_start = sum(1 for e in emps if in_headcount(e, ystart) and e["status"] != "INACTIVE")
    exits = sum(1 for e in emps if e.get("leave_date") and ystart <= d(e["leave_date"]) <= b)
    avg_hc = (hc_start + hc_end) / 2
    sal = {s["employee_id"]: s["basic"] * 1.5 for s in await db.salary_structures.find({}, {"_id": 0}).to_list(100000)}
    active = [e for e in emps if e["status"] in ACTIVE and in_headcount(e, b)]
    by_dept, gender, tenure, sal_dept, sal_desig = defaultdict(int), defaultdict(int), defaultdict(int), defaultdict(list), defaultdict(list)
    for e in active:
        dn = names.get(e.get("department_id"), "Unassigned")
        by_dept[dn] += 1
        gender[(e.get("gender") or "Not specified").title()] += 1
        yrs = (b - d(e["join_date"])).days / 365.25
        tenure["< 1 yr" if yrs < 1 else "1-3 yrs" if yrs < 3 else "3-5 yrs" if yrs < 5 else "5+ yrs"] += 1
        if e["id"] in sal:
            sal_dept[dn].append(sal[e["id"]])
            sal_desig[desig.get(e.get("designation_id"), "Unassigned")].append(sal[e["id"]])
    all_sal = [s for v in sal_dept.values() for s in v]
    emp_ids = {e["id"] for e in emps}
    months = sorted({r["month"] for r in await db.payroll_runs.find({"month": {"$gte": a.isoformat()[:7], "$lte": b.isoformat()[:7]}}, {"_id": 0, "month": 1}).to_list(500)})
    cost_month, cost_dept = [], defaultdict(lambda: [0.0, 0.0])
    for m in months:
        slips = [p for p in await db.payslips.find({"month": m}, {"_id": 0}).to_list(100000) if p["employee_id"] in emp_ids]
        cost_month.append({"month": m, "gross": round(sum(p["earned_gross"] for p in slips), 2), "net": round(sum(p["net"] for p in slips), 2),
                           "finalized": all(p["status"] == "FINALIZED" for p in slips) if slips else False})
        for p in slips:
            cost_dept[p.get("department") or "Unassigned"][0] += p["earned_gross"]
            cost_dept[p.get("department") or "Unassigned"][1] += p["net"]
    audit_feed = await db.audit_logs.find({}, {"_id": 0, "before_json": 0, "after_json": 0}).sort("created_at", -1).limit(8).to_list(8)
    return {
        "filters": {"from": a.isoformat(), "to": b.isoformat(), "department_id": department_id or None},
        "headcount": hc_end, "attrition_ytd": {"exits": exits, "avg_headcount": avg_hc, "pct": round(exits / avg_hc * 100, 2) if avg_hc else None},
        "payroll_cost": {"by_month": cost_month, "total_gross": round(sum(x["gross"] for x in cost_month), 2), "total_net": round(sum(x["net"] for x in cost_month), 2)},
        "payroll_cost_by_dept": [{"department": k, "gross": round(v[0], 2), "net": round(v[1], 2)} for k, v in cost_dept.items()],
        "avg_salary": round(sum(all_sal) / len(all_sal), 2) if all_sal else None,
        "avg_salary_by_dept": [{"department": k, "avg_gross": round(sum(v) / len(v), 2)} for k, v in sal_dept.items()],
        "avg_salary_by_designation": [{"designation": k, "avg_gross": round(sum(v) / len(v), 2)} for k, v in sal_desig.items()],
        "headcount_by_dept": [{"department": k, "count": v} for k, v in by_dept.items()],
        "gender": [{"label": k, "count": v} for k, v in gender.items()], "tenure": [{"label": k, "count": v} for k, v in tenure.items()],
        "audit_feed": audit_feed,
    }


@router.get("/analytics/hr")
async def analytics_hr(date_from: str = Query(None, alias="from", pattern=DATE_RE), date_to: str = Query(None, alias="to", pattern=DATE_RE),
                       department_id: str = "", _: dict = Depends(roles("HR", "ADMIN"))):
    a, b, _t = await period(date_from, date_to)
    return await hr_kpis(a, b, department_id or None)


@router.get("/analytics/admin")
async def analytics_admin(date_from: str = Query(None, alias="from", pattern=DATE_RE), date_to: str = Query(None, alias="to", pattern=DATE_RE),
                          department_id: str = "", _: dict = Depends(roles("ADMIN"))):
    a, b, _t = await period(date_from, date_to)
    if not date_from:
        a = date(b.year, 1, 1)
    return await admin_kpis(a, b, department_id or None)


@router.get("/analytics/me")
async def analytics_me(user: dict = Depends(auth_user)):
    emp_id = require_employee(user)
    today = await today_local()
    emp = await db.employees.find_one({"id": emp_id}, {"_id": 0})
    week_start = today - timedelta(days=today.weekday())
    recs = await db.attendance.find({"employee_id": emp_id, "date": {"$gte": min(week_start, today.replace(day=1)).isoformat()}}, {"_id": 0}).to_list(100)
    hours = 0.0
    for r in recs:
        if r["date"] >= week_start.isoformat() and r.get("check_out"):
            hours += (datetime.fromisoformat(r["check_out"]) - datetime.fromisoformat(r["check_in"])).total_seconds() / 3600
    month = (await day_matrix([emp], today.replace(day=1), today))[emp_id]
    late = sum(1 for s in month.values() if s == "LATE")
    today_rec = next((r for r in recs if r["date"] == today.isoformat()), None)
    last = await db.payslips.find({"employee_id": emp_id, "status": "FINALIZED"}, {"_id": 0}).sort("month", -1).limit(1).to_list(1)
    return {
        "today": {"date": today.isoformat(), "check_in": today_rec and today_rec["check_in"], "check_out": today_rec and today_rec.get("check_out"),
                  "status": derive_status(today_rec, today) if today_rec else month.get(today.isoformat())},
        "hours_this_week": round(hours, 2), "target_hours": 40, "late_count_month": late,
        "month_status_counts": {k: sum(1 for s in month.values() if s == k) for k in set(month.values())},
        "leave_balance": await leave_balances(emp_id), "last_payslip": last[0] if last else None,
    }


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    body: str = Field(min_length=1, max_length=3000)


@router.get("/announcements")
async def list_announcements(_: dict = Depends(auth_user)):
    return await db.announcements.find({}, {"_id": 0}).sort("created_at", -1).limit(30).to_list(30)


@router.post("/announcements")
async def post_announcement(body: AnnouncementIn, request: Request, user: dict = Depends(roles("ADMIN", "HR"))):
    doc = {"id": new_id(), **body.model_dump(), "posted_by": user["id"], "posted_by_name": user["name"], "posted_by_role": user["role"], "created_at": now_utc().isoformat()}
    await db.announcements.insert_one(doc)
    doc.pop("_id", None)
    await audit(request, user, "CREATE", "announcement", doc["id"], None, doc)
    return doc


@router.delete("/announcements/{aid}")
async def delete_announcement(aid: str, request: Request, user: dict = Depends(roles("ADMIN", "HR"))):
    a = await db.announcements.find_one({"id": aid}, {"_id": 0})
    if not a:
        err(404, "NOT_FOUND", "Not found")
    if user["role"] != "ADMIN" and a["posted_by"] != user["id"]:
        err(403, "FORBIDDEN", "You can only delete your own announcements")
    await db.announcements.delete_one({"id": aid})
    await audit(request, user, "DELETE", "announcement", aid, a, None)
    return {"ok": True}


@router.get("/notifications")
async def list_notifications(user: dict = Depends(auth_user)):
    items = await db.notifications.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).limit(30).to_list(30)
    return {"items": items, "unread": await db.notifications.count_documents({"user_id": user["id"], "is_read": False})}


@router.patch("/notifications/{nid}/read")
async def read_notification(nid: str, user: dict = Depends(auth_user)):
    r = await db.notifications.update_one({"id": nid, "user_id": user["id"]}, {"$set": {"is_read": True}})
    if not r.matched_count:
        err(404, "NOT_FOUND", "Not found")
    return {"ok": True}


@router.post("/notifications/read-all")
async def read_all(user: dict = Depends(auth_user)):
    await db.notifications.update_many({"user_id": user["id"]}, {"$set": {"is_read": True}})
    return {"ok": True}


@router.get("/audit-logs")
async def audit_logs(entity_type: str = "", action: str = "", page: int = 1, page_size: int = 25, _: dict = Depends(roles("ADMIN"))):
    q = {}
    if entity_type:
        q["entity_type"] = entity_type
    if action:
        q["action"] = action
    skip, limit = page_args(page, page_size)
    total = await db.audit_logs.count_documents(q)
    items = await db.audit_logs.find(q, {"_id": 0}).sort("created_at", -1).skip(skip).limit(limit).to_list(limit)
    return {"items": items, "total": total, "page": max(1, page), "page_size": limit}
