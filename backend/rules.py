"""Pure business-rule functions (SRS §6)."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def d(s) -> date:
    return s if isinstance(s, date) else date.fromisoformat(s[:10])


def daterange(a: date, b: date):
    cur = a
    while cur <= b:
        yield cur
        cur += timedelta(days=1)


def is_working(day: date, weekend, holidays) -> bool:
    return DAY_NAMES[day.weekday()] not in weekend and day.isoformat() not in holidays


def working_days(a: date, b: date, weekend, holidays) -> list:
    hs = set(holidays)
    return [x for x in daterange(a, b) if is_working(x, weekend, hs)]


def split_by_year(days: list) -> dict:
    out = {}
    for x in days:
        out[str(x.year)] = out.get(str(x.year), 0) + 1
    return out


def derive_status(rec: dict, today: date) -> str:
    """Attendance status from raw timestamps evaluated against the record's own rule_snapshot."""
    snap = rec["rule_snapshot"]
    tz = ZoneInfo(snap.get("timezone", "Asia/Karachi"))
    cin = datetime.fromisoformat(rec["check_in"]).astimezone(tz)
    h, m = map(int, snap["office_start"].split(":"))
    limit = cin.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(minutes=int(snap["grace_minutes"]))
    late = cin > limit
    if not rec.get("check_out"):
        if d(rec["date"]) < today:
            return "MISSING_CHECKOUT"
        return "LATE" if late else "PRESENT"
    worked = (datetime.fromisoformat(rec["check_out"]) - datetime.fromisoformat(rec["check_in"])).total_seconds() / 3600
    if worked < float(snap["half_day_hours"]):
        return "HALF_DAY"
    return "LATE" if late else "PRESENT"


WEIGHT = {"PRESENT": 1, "LATE": 1, "MISSING_CHECKOUT": 1, "HALF_DAY": 0.5}


def attendance_rate(n: float, dnm: float):
    return None if dnm <= 0 else round(n / dnm * 100, 2)


def annual_tax(annual: float) -> float:
    if annual <= 600_000:
        return 0.0
    if annual <= 1_200_000:
        return (annual - 600_000) * 0.05
    if annual <= 2_400_000:
        return 30_000 + (annual - 1_200_000) * 0.15
    if annual <= 3_600_000:
        return 210_000 + (annual - 2_400_000) * 0.25
    return 510_000 + (annual - 3_600_000) * 0.35


def salary_parts(basic: float) -> dict:
    return {"basic": basic, "hra": round(basic * 0.4, 2), "medical": round(basic * 0.1, 2), "gross": round(basic * 1.5, 2)}


def compute_payslip(basic, month_wd: int, active_wd: int, absent: float, unpaid: float, half: float) -> dict:
    parts = salary_parts(basic)
    gross = parts["gross"]
    per_day = gross / month_wd if month_wd else 0
    earned = per_day * active_wd
    deductions = per_day * (absent + unpaid + 0.5 * half)
    tax = annual_tax(gross * 12) / 12
    net = max(0.0, earned - deductions - tax)
    r = lambda v: round(v, 2)
    return {
        **parts, "per_day": r(per_day), "earned_gross": r(earned), "deductions": r(deductions),
        "tax": r(tax), "net": r(net),
        "breakdown": {"month_working_days": month_wd, "active_working_days": active_wd,
                      "absent_days": absent, "unpaid_days": unpaid, "half_days": half,
                      "prorated": active_wd < month_wd},
    }
