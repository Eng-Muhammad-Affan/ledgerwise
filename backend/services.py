from datetime import date, timedelta
from collections import defaultdict

from core import db, get_settings, today_local, holiday_dates
from rules import d, daterange, is_working, working_days, derive_status, WEIGHT, attendance_rate

ACTIVE = ["ACTIVE", "PROBATION"]


def window(emp: dict, start: date, end: date):
    a = max(start, d(emp["join_date"]))
    b = min(end, d(emp["leave_date"])) if emp.get("leave_date") else end
    return (a, b) if a <= b else None


def track_start(emp: dict) -> date:
    """Absence is only counted from when the employee existed in the system (later of join date and registration date)."""
    return max(d(emp["join_date"]), d(emp.get("created_at") or emp["join_date"]))


async def dept_map() -> dict:
    return {x["id"]: x["name"] for x in await db.departments.find({}, {"_id": 0}).to_list(1000)}


async def employees_for(department_id=None, include_inactive=False) -> list:
    q = {} if include_inactive else {"status": {"$ne": "INACTIVE"}}
    if department_id:
        q["department_id"] = department_id
    return await db.employees.find(q, {"_id": 0}).to_list(10000)


def leave_days(lv: dict) -> list:
    snap = lv.get("rule_snapshot") or {}
    return [x.isoformat() for x in working_days(d(lv["start_date"]), d(lv["end_date"]), snap.get("weekend", ["Sat", "Sun"]), snap.get("holidays", []))]


async def approved_leaves(emp_ids, start: date, end: date) -> list:
    return await db.leave_requests.find({
        "employee_id": {"$in": emp_ids}, "status": "APPROVED",
        "start_date": {"$lte": end.isoformat()}, "end_date": {"$gte": start.isoformat()},
    }, {"_id": 0}).to_list(10000)


async def day_matrix(emps: list, start: date, end: date) -> dict:
    """emp_id -> {iso_date: status} for working days in each employee's active window (up to today)."""
    today = await today_local()
    s = await get_settings()
    hol = set(await holiday_dates())
    end_eff = min(end, today)
    ids = [e["id"] for e in emps]
    recs = await db.attendance.find({"employee_id": {"$in": ids}, "date": {"$gte": start.isoformat(), "$lte": end_eff.isoformat()}}, {"_id": 0}).to_list(100000)
    by = {(r["employee_id"], r["date"]): r for r in recs}
    leave_set = set()
    for lv in await approved_leaves(ids, start, end_eff):
        for x in leave_days(lv):
            leave_set.add((lv["employee_id"], x))
    out = {}
    for e in emps:
        w = window(e, start, end_eff)
        ts = track_start(e)
        row = {}
        if w:
            for day in daterange(*w):
                iso = day.isoformat()
                rec = by.get((e["id"], iso))
                working = is_working(day, s["weekend"], hol)
                if rec:
                    if working:
                        row[iso] = derive_status(rec, today)
                elif (e["id"], iso) in leave_set:
                    row[iso] = "ON_LEAVE"
                elif working and day >= ts:
                    row[iso] = "ABSENT" if day < today else "NOT_IN"
        out[e["id"]] = row
    return out


async def attendance_stats(start: date, end: date, department_id=None) -> dict:
    emps = await employees_for(department_id)
    names = await dept_map()
    matrix = await day_matrix(emps, start, end)
    n = dnm = 0.0
    counts = defaultdict(int)
    trend = defaultdict(lambda: [0.0, 0.0])
    dept = defaultdict(lambda: [0, 0.0])
    late_by = defaultdict(int)
    for e in emps:
        for iso, st in matrix[e["id"]].items():
            counts[st] += 1
            if st in ("ON_LEAVE", "NOT_IN"):
                continue
            w = WEIGHT.get(st, 0)
            n += w
            dnm += 1
            trend[iso][0] += w
            trend[iso][1] += 1
            dk = names.get(e.get("department_id"), "Unassigned")
            dept[dk][1] += 1
            if st == "ABSENT":
                dept[dk][0] += 1
            if st == "LATE":
                late_by[e["id"]] += 1
    emp_by = {e["id"]: e for e in emps}
    top_late = sorted(late_by.items(), key=lambda x: -x[1])[:5]
    pl = counts["PRESENT"] + counts["LATE"]
    return {
        "from": start.isoformat(), "to": end.isoformat(),
        "attendance_rate": attendance_rate(n, dnm), "numerator": n, "eligible_employee_days": dnm,
        "counts": dict(counts), "late_pct": round(counts["LATE"] / pl * 100, 2) if pl else None,
        "trend": [{"date": k, "rate": attendance_rate(v[0], v[1])} for k, v in sorted(trend.items())],
        "absenteeism_by_dept": [{"department": k, "absent_days": v[0], "eligible_days": v[1],
                                 "absenteeism_pct": round(v[0] / v[1] * 100, 2) if v[1] else None} for k, v in dept.items()],
        "top_late": [{"employee_id": k, "name": f"{emp_by[k]['first_name']} {emp_by[k]['last_name']}", "code": emp_by[k]["code"], "late_count": c} for k, c in top_late],
    }


def headcount_of(emps: list, as_of: date) -> int:
    return sum(1 for e in emps if e["status"] in ACTIVE and d(e["join_date"]) <= as_of and not (e.get("leave_date") and d(e["leave_date"]) < as_of))


def in_headcount(e, as_of):
    return d(e["join_date"]) <= as_of and not (e.get("leave_date") and d(e["leave_date"]) < as_of) and e["status"] != "INACTIVE"


async def headcount(department_id=None, as_of: date = None) -> dict:
    as_of = as_of or await today_local()
    emps = await employees_for(department_id, include_inactive=True)
    names = await dept_map()
    by = defaultdict(int)
    for e in emps:
        if e["status"] in ACTIVE and in_headcount(e, as_of):
            by[names.get(e.get("department_id"), "Unassigned")] += 1
    return {"as_of": as_of.isoformat(), "headcount": sum(by.values()), "by_department": [{"department": k, "count": v} for k, v in by.items()]}


async def leave_summary(start: date, end: date, department_id=None, type_name=None) -> dict:
    emps = await employees_for(department_id, include_inactive=True)
    emp_by = {e["id"]: e for e in emps}
    types = {t["id"]: t for t in await db.leave_types.find({}, {"_id": 0}).to_list(100)}
    by_type = defaultdict(float)
    people = []
    for lv in await approved_leaves(list(emp_by), start, end):
        t = types.get(lv["leave_type_id"], {}).get("name", "?")
        if type_name and t.lower() != type_name.lower():
            continue
        days = [x for x in leave_days(lv) if start.isoformat() <= x <= end.isoformat()]
        by_type[t] += len(days)
        e = emp_by[lv["employee_id"]]
        people.append({"name": f"{e['first_name']} {e['last_name']}", "code": e["code"], "type": t, "start": lv["start_date"], "end": lv["end_date"], "days_in_period": len(days)})
    return {"from": start.isoformat(), "to": end.isoformat(), "by_type": [{"type": k, "days": v} for k, v in by_type.items()], "on_leave": people}


async def leave_balances(employee_id: str, year: int = None) -> list:
    year = year or (await today_local()).year
    out = []
    reqs = await db.leave_requests.find({"employee_id": employee_id, "status": {"$in": ["APPROVED", "PENDING"]}}, {"_id": 0}).to_list(1000)
    for t in await db.leave_types.find({}, {"_id": 0}).to_list(100):
        used = sum(r["days_by_year"].get(str(year), 0) for r in reqs if r["leave_type_id"] == t["id"] and r["status"] == "APPROVED")
        pend = sum(r["days_by_year"].get(str(year), 0) for r in reqs if r["leave_type_id"] == t["id"] and r["status"] == "PENDING")
        q = t.get("quota")
        out.append({"leave_type_id": t["id"], "type": t["name"], "quota": q, "used": used, "pending": pend,
                    "remaining": None if q is None else q - used, "year": year})
    return out


def month_bounds(month: str):
    y, m = map(int, month.split("-"))
    a = date(y, m, 1)
    b = (date(y + (m == 12), m % 12 + 1, 1)) - timedelta(days=1)
    return a, b


async def payroll_inputs(emp: dict, month: str, snap: dict) -> dict:
    """Absent/unpaid/half-day counts for one employee in a month using the run's frozen snapshot."""
    a, b = month_bounds(month)
    today = await today_local()
    mwd = working_days(a, b, snap["weekend"], snap["holidays"])
    w = window(emp, a, b)
    if not w:
        return {"month_wd": len(mwd), "active_wd": 0, "absent": 0, "unpaid": 0, "half": 0}
    active = [x for x in mwd if w[0] <= x <= w[1]]
    recs = {r["date"]: r for r in await db.attendance.find({"employee_id": emp["id"], "date": {"$gte": a.isoformat(), "$lte": b.isoformat()}}, {"_id": 0}).to_list(100)}
    unpaid_types = {t["id"] for t in await db.leave_types.find({"is_paid": False}, {"_id": 0}).to_list(100)}
    leave_set, unpaid_set = set(), set()
    for lv in await approved_leaves([emp["id"]], a, b):
        for x in leave_days(lv):
            leave_set.add(x)
            if lv["leave_type_id"] in unpaid_types:
                unpaid_set.add(x)
    absent = half = 0
    for x in active:
        iso = x.isoformat()
        if iso in recs:
            if derive_status(recs[iso], today) == "HALF_DAY":
                half += 1
        elif iso not in leave_set and track_start(emp) <= x < today:
            absent += 1
    unpaid = sum(1 for x in active if x.isoformat() in unpaid_set)
    return {"month_wd": len(mwd), "active_wd": len(active), "absent": absent, "unpaid": unpaid, "half": half}
