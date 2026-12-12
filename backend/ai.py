import asyncio
import json
import os
import re
import time
from datetime import date, datetime, timedelta
from typing import List, Literal, Optional

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, ValidationError, model_validator

from core import db, err, new_id, now_utc, auth_user, roles, today_local, get_settings, holiday_dates
from rules import d
from services import headcount, attendance_stats, leave_summary, leave_balances, dept_map, month_bounds
from misc import hr_kpis, admin_kpis, period

router = APIRouter(prefix="/api")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
TIMEOUT_S = 15
RATE_LIMIT = 20
FALLBACK = "The assistant is taking too long or is unavailable right now. Please try again in a moment, or use the dashboard and forms directly."

POLICY = """COMPANY RULES (SRS §6) — the ONLY policy source:
- Auth: login with email+password; every API checks role and data scope; Employees read only their own rows. New HR/Employee logins get a temporary password and must change it on first sign-in.
- Setup: office start 09:00, grace 15 minutes, half day if worked under 5 hours, weekend Saturday-Sunday, office location + radius (e.g. 150 m), timezone Asia/Karachi. Settings apply to new records only (each record keeps a rule snapshot).
- Attendance: server stamps check-in/out time in company timezone. One record per employee per day; a second check-in or check-out the same day is refused (409). Late = check-in after 09:15 (start + grace). Half day = worked under 5 h. Absent = no record and no approved leave on a working day. Missing checkout = checked in but never checked out. On leave = covered by approved leave (no attendance row). Employees request corrections; HR approves.
- Leave: counts working days only (skips weekends and public holidays). Quotas per calendar year: annual 14, sick 8, casual 10, unpaid unlimited. Overlap with pending/approved leave or exceeding balance is rejected (422). Quotas reset on 1 January, no carry-forward; year-spanning requests are split by year. Cancelling approved leave returns the days and notifies HR, no re-approval needed. HR approves/rejects with a comment.
- Payroll: Gross = 1.5 x basic (basic + HRA 40% of basic + medical 10% of basic). Per-day = gross / working days in month. Deduction = per-day x (absent days + unpaid leave days + 0.5 x half days). Joiners/leavers are prorated on active working days. Tax: annual taxable = gross x 12; slab 0-600,000: 0; 600,001-1,200,000: 5% of amount over 600k; 1,200,001-2,400,000: 30,000 + 15% over 1.2M; 2,400,001-3,600,000: 210,000 + 25% over 2.4M; above 3,600,000: 510,000 + 35% over 3.6M. Monthly tax = annual/12. Net = gross - deductions - tax. HR prepares drafts; Admin finalizes; finalized runs are locked; post-finalize joiners go to next month's run or a correction run. Currency PKR.
- Dashboards: computed on the server, filterable by date range and department. Attendance rate = (present + late + missing_checkout + 0.5 x half_day) / (eligible working employee-days - approved leave days).
- Comms: announcements on all dashboards; in-app notifications for leave decisions and payslips; audit log (Admin only) with credentials redacted."""


def tool(name, desc, props, required=()):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {"type": "object", "properties": props, "required": list(required)}}}


DATE = {"type": "string", "description": "ISO date YYYY-MM-DD"}
DEPT = {"type": "string", "description": "Department name (optional)"}
TOOLS = [
    tool("get_headcount", "Active+probation headcount, optionally per department, as of a date. Admin/HR only.", {"department": DEPT, "asOf": DATE}),
    tool("get_attendance_summary", "Attendance rate, late %, status counts and absenteeism for a date range. Admin/HR only.", {"from": DATE, "to": DATE, "department": DEPT}, ["from", "to"]),
    tool("get_late_comers", "Employees who came late most often in a date range. Admin/HR only.", {"from": DATE, "to": DATE, "department": DEPT, "limit": {"type": "integer"}}, ["from", "to"]),
    tool("get_leave_summary", "Approved leave days by type and who is on leave in a date range. Admin/HR only.", {"from": DATE, "to": DATE, "department": DEPT, "type": {"type": "string"}}, ["from", "to"]),
    tool("get_my_leave_balance", "The caller's own leave balances for the current year.", {}),
    tool("get_payroll_summary", "Payroll for a month (YYYY-MM). Admin/HR get aggregates; an Employee gets only their own payslip.", {"month": {"type": "string", "description": "YYYY-MM"}, "department": DEPT}, ["month"]),
    tool("search_employees", "Search the employee directory. For an Employee this returns only their own profile.", {"query": {"type": "string"}, "department": DEPT, "limit": {"type": "integer"}}, ["query"]),
]


async def resolve_dept(name):
    if not name:
        return None
    for k, v in (await dept_map()).items():
        if v.lower() == str(name).strip().lower():
            return k
    err(422, "UNKNOWN_DEPARTMENT", f"Unknown department '{name}'")


async def run_tool(name: str, args: dict, user: dict):
    role = user["role"]
    staff = role in ("ADMIN", "HR")
    try:
        if name in ("get_headcount", "get_attendance_summary", "get_late_comers", "get_leave_summary") and not staff:
            return {"error": "FORBIDDEN", "message": "Employees cannot access company-wide data."}
        if name == "get_headcount":
            return await headcount(await resolve_dept(args.get("department")), d(args["asOf"]) if args.get("asOf") else None)
        if name in ("get_attendance_summary", "get_late_comers", "get_leave_summary"):
            a, b, _ = await period(args.get("from"), args.get("to"))
            dep = await resolve_dept(args.get("department"))
            if name == "get_leave_summary":
                return await leave_summary(a, b, dep, args.get("type"))
            s = await attendance_stats(a, b, dep)
            if name == "get_late_comers":
                return {"from": s["from"], "to": s["to"], "top_late": s["top_late"][: int(args.get("limit") or 5)]}
            s.pop("trend", None)
            return s
        if name == "get_my_leave_balance":
            if not user.get("employee_id"):
                return {"error": "NOT_LINKED", "message": "Your login has no employee record, so no personal leave balance."}
            return {"balances": await leave_balances(user["employee_id"])}
        if name == "get_payroll_summary":
            month = str(args.get("month", ""))[:7]
            if not re.match(r"^\d{4}-\d{2}$", month):
                return {"error": "VALIDATION", "message": "month must be YYYY-MM"}
            if not staff:
                p = await db.payslips.find_one({"employee_id": user.get("employee_id") or "-", "month": month, "status": "FINALIZED"}, {"_id": 0})
                return {"own": {k: p[k] for k in ("month", "gross", "earned_gross", "deductions", "tax", "net")} if p else None}
            q = {"month": month}
            dep = await resolve_dept(args.get("department"))
            if dep:
                q["department_id"] = dep
            slips = await db.payslips.find(q, {"_id": 0}).to_list(100000)
            return {"month": month, "employees": len(slips), "gross": round(sum(p["earned_gross"] for p in slips), 2),
                    "deductions": round(sum(p["deductions"] for p in slips), 2), "tax": round(sum(p["tax"] for p in slips), 2),
                    "net": round(sum(p["net"] for p in slips), 2), "statuses": sorted({p["status"] for p in slips})}
        if name == "search_employees":
            names = await dept_map()
            if not staff:
                e = await db.employees.find_one({"id": user.get("employee_id") or "-"}, {"_id": 0})
                return {"results": [{"name": f"{e['first_name']} {e['last_name']}", "code": e["code"], "department": names.get(e.get("department_id"))}] if e else [],
                        "note": "Employees can only view their own profile."}
            rx = {"$regex": re.escape(str(args.get("query", ""))), "$options": "i"}
            q = {"$or": [{"first_name": rx}, {"last_name": rx}, {"code": rx}, {"email": rx}]}
            dep = await resolve_dept(args.get("department"))
            if dep:
                q["department_id"] = dep
            res = await db.employees.find(q, {"_id": 0}).limit(min(int(args.get("limit") or 10), 25)).to_list(25)
            return {"results": [{"name": f"{e['first_name']} {e['last_name']}", "code": e["code"], "email": e["email"],
                                 "department": names.get(e.get("department_id")), "status": e["status"], "join_date": e["join_date"]} for e in res]}
        return {"error": "UNKNOWN_TOOL"}
    except Exception as ex:
        detail = getattr(ex, "detail", None)
        return {"error": "TOOL_ERROR", "message": detail.get("message") if isinstance(detail, dict) else str(ex)[:200]}


async def llm(messages, tools=None, json_mode=False):
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        err(503, "AI_NOT_CONFIGURED", "The AI assistant is not configured yet (missing OpenRouter key).")
    body = {"model": os.environ.get("AI_MODEL", "openai/gpt-4o-mini"), "messages": messages, "temperature": 0.2}
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    async with httpx.AsyncClient(timeout=TIMEOUT_S) as c:
        r = await c.post(OPENROUTER_URL, json=body, headers={"Authorization": f"Bearer {key}", "X-Title": "HCM Lite"})
    if r.status_code >= 400:
        raise RuntimeError(f"LLM HTTP {r.status_code}: {r.text[:200]}")
    return r.json()["choices"][0]["message"]


async def guard(user):
    since = (now_utc() - timedelta(hours=1)).isoformat()
    if await db.ai_logs.count_documents({"user_id": user["id"], "created_at": {"$gte": since}}) >= RATE_LIMIT:
        err(429, "RATE_LIMITED", "You've reached the assistant limit (20 requests per hour). Please try again later.")


async def log(user, kind, prompt, tools_used, result, t0, ok=True):
    await db.ai_logs.insert_one({"id": new_id(), "user_id": user["id"], "kind": kind, "prompt": prompt[:2000], "tools_used": tools_used,
                                 "result": str(result)[:4000], "ok": ok, "latency_ms": int((time.time() - t0) * 1000), "created_at": now_utc().isoformat()})


async def context_line(user):
    s = await get_settings()
    today = await today_local()
    return (f"Today is {today.isoformat()} ({today.strftime('%A')}) in timezone {s['timezone']}. Current month: {today.isoformat()[:7]}. "
            f"Company: {s['name']}. Weekend: {', '.join(s['weekend'])}. Caller: {user['name']} role={user['role']}.")


class Msg(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: List[Msg] = []


@router.post("/ai/chat")
async def chat(body: ChatIn, user: dict = Depends(auth_user)):
    await guard(user)
    t0 = time.time()
    sys = (f"You are the HCM Lite HR assistant. {await context_line(user)}\n"
           "Answer ONLY from tool results or the company rules below. Never invent numbers. If you cannot find it, say you don't know.\n"
           "ALWAYS call the relevant tool for any data question before answering; the backend enforces permissions, so never refuse on your own before calling a tool. "
           f"{'The caller is ' + user['role'] + ', who IS authorized to use every company-wide tool (headcount, attendance, late comers, leave, payroll aggregates, employee search). ' if user['role'] in ('ADMIN', 'HR') else ''}"
           "For 'this month' use the 1st of the current month to today. "
           "Data scope: Admin sees all company data; HR sees people-operations data; an EMPLOYEE may only see their OWN data. "
           "If an Employee searches for someone, show only the own-profile result the tool returns and explain they can only see their own profile. "
           "For an Employee, payroll answers must describe only their own payslip and must never aggregate. Politely refuse any request about another employee's salary or personal data. "
           "When a tool returns FORBIDDEN, explain politely that it's outside their access. Be concise; use short bullet lists for multiple items. Money is PKR.\n\n" + POLICY)
    msgs = [{"role": "system", "content": sys}] + [m.model_dump() for m in body.history[-10:]] + [{"role": "user", "content": body.message}]
    used = []

    async def loop():
        for _ in range(5):
            m = await llm(msgs, TOOLS)
            calls = m.get("tool_calls") or []
            if not calls:
                return m.get("content") or ""
            msgs.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
            for c in calls:
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                res = await run_tool(c["function"]["name"], args, user)
                used.append({"tool": c["function"]["name"], "args": args})
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(res, default=str)})
        return "I couldn't complete that request. Please rephrase it."

    try:
        answer = await asyncio.wait_for(loop(), TIMEOUT_S)
    except asyncio.TimeoutError:
        await log(user, "chat", body.message, used, "TIMEOUT", t0, False)
        return {"answer": FALLBACK, "fallback": True, "tools_used": used}
    except Exception as ex:
        if getattr(ex, "status_code", None) == 503:
            raise
        await log(user, "chat", body.message, used, f"ERROR {ex}", t0, False)
        return {"answer": FALLBACK, "fallback": True, "tools_used": used}
    await log(user, "chat", body.message, used, answer, t0)
    return {"answer": answer, "fallback": False, "tools_used": used, "ai_generated": True}


class SummaryIn(BaseModel):
    dashboard: Literal["hr", "admin"] = "hr"
    date_from: Optional[str] = Field(default=None, alias="from")
    date_to: Optional[str] = Field(default=None, alias="to")
    department_id: Optional[str] = None


@router.post("/ai/summary")
async def summary(body: SummaryIn, user: dict = Depends(roles("ADMIN", "HR"))):
    if body.dashboard == "admin" and user["role"] != "ADMIN":
        err(403, "FORBIDDEN", "Admin dashboard only")
    await guard(user)
    t0 = time.time()
    a, b, _ = await period(body.date_from, body.date_to)
    kpis = await (admin_kpis if body.dashboard == "admin" else hr_kpis)(a, b, body.department_id or None)
    kpis.pop("audit_feed", None)
    msgs = [{"role": "system", "content": "You summarize HR dashboard KPIs. Use ONLY the numbers in the provided JSON; never invent numbers. "
             'Return JSON {"bullets": [3 to 5 short insight strings]}. Mention attendance rate, notable departments, lateness, leave or payroll as available. If data is empty, say so.'},
            {"role": "user", "content": json.dumps(kpis, default=str)}]
    try:
        m = await asyncio.wait_for(llm(msgs, json_mode=True), TIMEOUT_S)
        bullets = [str(x) for x in json.loads(m.get("content") or "{}").get("bullets", [])][:5]
        if not bullets:
            raise ValueError("empty")
    except Exception as ex:
        if getattr(ex, "status_code", None) == 503:
            raise
        await log(user, "summary", body.dashboard, [], f"ERROR {ex}", t0, False)
        return {"bullets": [], "fallback": True, "message": FALLBACK}
    await log(user, "summary", body.dashboard, [], bullets, t0)
    return {"bullets": bullets, "fallback": False, "ai_generated": True}


class SmartLeave(BaseModel):
    type: Literal["annual", "sick", "casual", "unpaid"]
    start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    end: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def order(self):
        date.fromisoformat(self.start)
        date.fromisoformat(self.end)
        if self.end < self.start:
            raise ValueError("end before start")
        return self


class SmartIn(BaseModel):
    text: str = Field(min_length=3, max_length=500)


@router.post("/ai/smart-leave")
async def smart_leave(body: SmartIn, user: dict = Depends(auth_user)):
    if not user.get("employee_id"):
        err(403, "FORBIDDEN", "Your login is not linked to an employee record")
    await guard(user)
    t0 = time.time()
    today = await today_local()
    upcoming = ", ".join(f"{(today + timedelta(days=i)).strftime('%A')} {(today + timedelta(days=i)).isoformat()}" for i in range(1, 15))
    hol = [h for h in await holiday_dates() if h >= today.isoformat()][:15]
    msgs = [{"role": "system", "content": f"{await context_line(user)} Upcoming dates: {upcoming}. Public holidays: {hol or 'none'}.\n"
             "Convert the employee's sentence into a leave request. 'next Monday' means the first Monday after today. "
             "Type must be one of annual, sick, casual, unpaid (weddings/family events/personal errands -> casual; illness -> sick; vacation/trip -> annual). "
             'Return ONLY JSON {"type":"...","start":"YYYY-MM-DD","end":"YYYY-MM-DD","reason":"short reason"}.'},
            {"role": "user", "content": body.text}]
    parsed, last_err = None, ""
    for _ in range(2):
        try:
            m = await asyncio.wait_for(llm(msgs, json_mode=True), TIMEOUT_S)
            parsed = SmartLeave.model_validate(json.loads(m.get("content") or "{}"))
            break
        except (ValidationError, json.JSONDecodeError, ValueError) as ex:
            last_err = str(ex)[:200]
            msgs.append({"role": "user", "content": f"That output was invalid ({last_err}). Return valid JSON only."})
        except Exception as ex:
            if getattr(ex, "status_code", None) == 503:
                raise
            last_err = str(ex)[:200]
            break
    if not parsed:
        await log(user, "smart_leave", body.text, [], f"FAILED {last_err}", t0, False)
        return {"ok": False, "message": "Couldn't understand that — please fill in the form below."}
    lt = await db.leave_types.find_one({"name": {"$regex": f"^{parsed.type}$", "$options": "i"}}, {"_id": 0})
    out = {**parsed.model_dump(), "leave_type_id": lt["id"] if lt else None}
    await log(user, "smart_leave", body.text, [], out, t0)
    return {"ok": True, "form": out, "ai_generated": True}
