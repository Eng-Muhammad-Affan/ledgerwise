"""Unit tests for SRS business rules (run: python -m pytest tests_rules.py)."""
from datetime import date
from rules import attendance_rate, annual_tax, compute_payslip, working_days, split_by_year, derive_status
from core import redact

SNAP = {"office_start": "09:00", "grace_minutes": 15, "half_day_hours": 5, "weekend": ["Sat", "Sun"], "holidays": [], "timezone": "Asia/Karachi"}


def test_attendance_rate_worked_example():
    dnm = 10 * 22 + 1 * 10 - 2
    n = 200 + 3 + 1 + 0.5 * 2
    assert dnm == 228 and n == 205
    assert attendance_rate(n, dnm) == 89.91
    assert attendance_rate(0, 0) is None


def test_tax_slabs():
    assert annual_tax(600_000) == 0
    assert annual_tax(1_200_000) == 30_000
    assert annual_tax(2_400_000) == 210_000
    assert annual_tax(3_600_000) == 510_000
    assert annual_tax(4_000_000) == 510_000 + 400_000 * 0.35


def test_payroll_math_and_proration():
    p = compute_payslip(100_000, 22, 22, 1, 1, 2)
    assert p["gross"] == 150_000 and p["hra"] == 40_000 and p["medical"] == 10_000
    assert p["deductions"] == round(150_000 / 22 * 3, 2)
    assert p["tax"] == round(annual_tax(1_800_000) / 12, 2)
    joiner = compute_payslip(100_000, 22, 10, 0, 0, 0)
    assert joiner["earned_gross"] == round(150_000 / 22 * 10, 2) and joiner["breakdown"]["prorated"]


def test_leave_working_days_and_year_split():
    days = working_days(date(2026, 12, 30), date(2027, 1, 4), ["Sat", "Sun"], ["2027-01-01"])
    assert [x.isoformat() for x in days] == ["2026-12-30", "2026-12-31", "2027-01-04"]
    assert split_by_year(days) == {"2026": 2, "2027": 1}


def test_status_rules():
    base = {"date": "2026-06-01", "rule_snapshot": SNAP}
    today = date(2026, 6, 2)
    assert derive_status({**base, "check_in": "2026-06-01T09:10:00+05:00", "check_out": "2026-06-01T17:00:00+05:00"}, today) == "PRESENT"
    assert derive_status({**base, "check_in": "2026-06-01T09:20:00+05:00", "check_out": "2026-06-01T17:00:00+05:00"}, today) == "LATE"
    assert derive_status({**base, "check_in": "2026-06-01T09:00:00+05:00", "check_out": "2026-06-01T13:00:00+05:00"}, today) == "HALF_DAY"
    assert derive_status({**base, "check_in": "2026-06-01T09:00:00+05:00", "check_out": None}, today) == "MISSING_CHECKOUT"
    later = {**SNAP, "office_start": "10:00"}
    assert derive_status({"date": "2026-06-01", "rule_snapshot": later, "check_in": "2026-06-01T09:20:00+05:00", "check_out": "2026-06-01T17:00:00+05:00"}, today) == "PRESENT"


def test_redaction():
    out = redact({"email": "a@b.com", "password_hash": "x", "temp_password": "y", "nested": {"token": "t", "api_hash": "h"}, "basic": 5})
    assert out["password_hash"] == "[REDACTED]" and out["temp_password"] == "[REDACTED]"
    assert out["nested"] == {"token": "[REDACTED]", "api_hash": "[REDACTED]"} and out["basic"] == 5
