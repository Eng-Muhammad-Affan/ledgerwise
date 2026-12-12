# HCM Lite end-to-end API regression: auth, org setup, users, employees, attendance, leave, payroll, analytics, RBAC, audit, AI
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
SFX = str(int(time.time()))[-6:]
S = {}  # shared state across ordered tests


def login(email, pw):
    return requests.post(f"{API}/auth/login", json={"email": email, "password": pw}, timeout=30)


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


def call(method, path, tok=None, **kw):
    return requests.request(method, f"{API}{path}", headers=H(tok) if tok else {}, timeout=90, **kw)


class TestFlow:
    # ---- M1 auth: admin ----
    def test_01_admin_login(self):
        r = login(ADMIN_EMAIL, ADMIN_PASSWORD)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["user"]["role"] == "ADMIN" and d["user"]["must_change_password"] is False
        S["admin"] = d["token"]
        assert "hcm_token" in r.cookies or "set-cookie" in {k.lower() for k in r.headers}
        assert call("GET", "/settings", S["admin"]).status_code == 200

    def test_02_bad_login_and_unauth(self):
        assert login(ADMIN_EMAIL, "wrongpass1").status_code == 401
        r = requests.get(f"{API}/employees")
        assert r.status_code == 401 and "error" in r.json()

    # ---- M2 org setup ----
    def test_03_default_leave_types(self):
        r = call("GET", "/leave-types", S["admin"])
        lt = {t["name"]: t for t in r.json()}
        assert lt["Annual"]["quota"] == 14 and lt["Sick"]["quota"] == 8 and lt["Casual"]["quota"] == 10
        assert lt["Unpaid"]["quota"] is None and lt["Unpaid"]["is_paid"] is False
        S["lt"] = {k: v["id"] for k, v in lt.items()}

    def test_04_settings_dept_desig_holiday(self):
        s = call("GET", "/settings", S["admin"]).json()
        s.update({"name": f"Acme HR {SFX}", "weekend": ["Fri"]})
        r = call("PUT", "/settings", S["admin"], json=s)
        assert r.status_code == 200 and r.json()["weekend"] == ["Fri"]
        r = call("POST", "/departments", S["admin"], json={"name": f"TEST_Eng{SFX}"})
        assert r.status_code == 200, r.text
        S["dept"] = r.json()["id"]
        S["dept2"] = call("POST", "/departments", S["admin"], json={"name": f"TEST_Ops{SFX}"}).json()["id"]
        assert call("POST", "/departments", S["admin"], json={"name": f"test_eng{SFX}"}).status_code == 409
        r = call("POST", "/designations", S["admin"], json={"name": f"TEST_Engineer{SFX}"})
        assert r.status_code == 200
        S["desig"] = r.json()["id"]
        r = call("POST", "/holidays", S["admin"], json={"date": "2026-12-25", "name": "Quaid Day"})
        assert r.status_code in (200, 409)

    # ---- Users (Admin) ----
    def test_05_create_hr_and_forced_change(self):
        S["hr_email"] = f"hr{SFX}@acmehr.com"
        r = call("POST", "/users", S["admin"], json={"email": S["hr_email"], "name": "Hina HR"})
        assert r.status_code == 200, r.text
        tmp = r.json()["temp_password"]
        assert r.json()["user"]["role"] == "HR"
        tok = login(S["hr_email"], tmp).json()["token"]
        r = call("GET", "/employees", tok)
        assert r.status_code == 403 and r.json()["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"
        assert call("POST", "/auth/change-password", tok, json={"current_password": tmp, "new_password": "HrPass1234"}).status_code == 200
        S["hr"] = login(S["hr_email"], "HrPass1234").json()["token"]
        assert call("GET", "/employees", S["hr"]).status_code == 200

    def test_06_deactivate_and_reset(self):
        em = f"hr2{SFX}@acmehr.com"
        r = call("POST", "/users", S["admin"], json={"email": em, "name": "Temp HR"})
        uid, tmp = r.json()["user"]["id"], r.json()["temp_password"]
        assert call("PATCH", f"/users/{uid}/active", S["admin"], json={"is_active": False}).status_code == 200
        r = login(em, tmp)
        assert r.status_code == 403 and r.json()["error"]["code"] == "DEACTIVATED"
        call("PATCH", f"/users/{uid}/active", S["admin"], json={"is_active": True})
        r = call("POST", f"/users/{uid}/reset-password", S["admin"])
        assert r.status_code == 200 and r.json()["temp_password"]
        assert login(em, r.json()["temp_password"]).status_code == 200
        assert call("POST", "/users", S["admin"], json={"email": em, "name": "dup"}).status_code == 409

    def test_07_hr_org_readonly(self):
        assert call("GET", "/settings", S["hr"]).status_code == 200
        assert call("POST", "/departments", S["hr"], json={"name": "X"}).status_code == 403
        assert call("PUT", "/settings", S["hr"], json=call("GET", "/settings", S["hr"]).json()).status_code in (400, 403)
        assert call("GET", "/users", S["hr"]).status_code == 403

    # ---- M3 employees ----
    def test_08_register_employees(self):
        for key, fn, basic in (("a", "Ali", 100000), ("b", "Bina", 200000)):
            em = f"{fn.lower()}{SFX}@acmehr.com"
            r = call("POST", "/employees", S["hr"], json={"first_name": fn, "last_name": f"T{SFX}", "email": em,
                     "department_id": S["dept"], "designation_id": S["desig"], "join_date": "2026-01-05",
                     "basic_salary": basic, "gender": "Male" if key == "a" else "Female"})
            assert r.status_code == 200, r.text
            e = r.json()["employee"]
            assert e["code"].startswith("EMP-") and len(e["code"]) == 8
            S[f"emp_{key}"], S[f"email_{key}"], S[f"tmp_{key}"] = e["id"], em, r.json()["temp_password"]
        assert call("POST", "/employees", S["admin"], json={}).status_code in (400, 403)

    def test_09_edit_search_paging_360(self):
        e = call("GET", f"/employees/{S['emp_a']}", S["hr"]).json()
        assert e["salary"]["basic"] == 100000
        body = {k: e.get(k) for k in ("first_name", "last_name", "email", "phone", "address", "department_id", "designation_id", "join_date", "leave_date", "status", "gender")}
        body.update({"phone": "03001234567", "basic_salary": 100000})
        r = call("PATCH", f"/employees/{S['emp_a']}", S["hr"], json=body)
        assert r.status_code == 200 and r.json()["phone"] == "03001234567"
        r = call("GET", "/employees", S["hr"], params={"q": f"T{SFX}", "page_size": 1, "page": 2})
        d = r.json()
        assert d["total"] == 2 and len(d["items"]) == 1 and d["page"] == 2
        r = call("GET", "/employees", S["hr"], params={"department_id": S["dept2"]})
        assert r.json()["total"] == 0
        r = call("GET", f"/employees/{S['emp_a']}/360", S["hr"])
        assert r.status_code == 200 and {"profile", "attendance", "leave", "payroll"} <= set(r.json())

    def test_10_csv_export_import(self):
        r = call("GET", "/employees/export", S["hr"], params={"q": f"T{SFX}"})
        assert r.status_code == 200 and "text/csv" in r.headers["content-type"]
        assert r.text.count("\n") >= 3 and S["email_a"] in r.text
        dept = f"TEST_Eng{SFX}"
        bad = ("first_name,last_name,email,department,join_date,basic_salary\n"
               f"Good,One,good{SFX}@acmehr.com,{dept},2026-02-01,50000\n"
               f"Bad,Two,notanemail,Nope,02/01/2026,-5\n")
        r = requests.post(f"{API}/employees/import", headers=H(S["hr"]), params={"dryRun": "true"}, files={"file": ("e.csv", bad, "text/csv")}, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        fields = {(x["row"], x["field"]) for x in d["errors"]}
        assert d["valid_rows"] == 1 and (3, "email") in fields and (3, "department") in fields and (3, "join_date") in fields and (3, "basic_salary") in fields
        r = requests.post(f"{API}/employees/import", headers=H(S["hr"]), params={"dryRun": "false"}, files={"file": ("e.csv", bad, "text/csv")}, timeout=30)
        assert r.status_code == 422
        assert call("GET", "/employees", S["hr"], params={"q": f"good{SFX}"}).json()["total"] == 0
        good = "first_name,last_name,email,department,join_date,basic_salary\n" + f"Good,One,good{SFX}@acmehr.com,{dept},2026-02-01,50000\n"
        r = requests.post(f"{API}/employees/import", headers=H(S["hr"]), params={"dryRun": "false"}, files={"file": ("e.csv", good, "text/csv")}, timeout=30)
        assert r.status_code == 200 and r.json()["imported"] == 1

    # ---- M4 attendance ----
    def test_11_employee_forced_change_and_checkin(self):
        tok = login(S["email_a"], S["tmp_a"]).json()["token"]
        assert call("GET", "/attendance/today", tok).json()["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"
        call("POST", "/auth/change-password", tok, json={"current_password": S["tmp_a"], "new_password": "AliPass1234"})
        S["ea"] = login(S["email_a"], "AliPass1234").json()["token"]
        tok = login(S["email_b"], S["tmp_b"]).json()["token"]
        call("POST", "/auth/change-password", tok, json={"current_password": S["tmp_b"], "new_password": "BinaPass1234"})
        S["eb"] = login(S["email_b"], "BinaPass1234").json()["token"]
        r = call("POST", "/attendance/check-in", S["ea"])
        assert r.status_code == 200, r.text
        r2 = call("POST", "/attendance/check-in", S["ea"])
        assert r2.status_code == 409 and r2.json()["error"]["code"] == "ALREADY_CHECKED_IN"
        assert call("POST", "/attendance/check-out", S["ea"]).status_code == 200
        r3 = call("POST", "/attendance/check-out", S["ea"])
        assert r3.status_code == 409 and r3.json()["error"]["code"] == "ALREADY_CHECKED_OUT"
        assert call("POST", "/attendance/check-in", S["eb"]).status_code == 200

    def test_12_correction_flow(self):
        today = call("GET", "/attendance/today", S["ea"]).json()["date"]
        from datetime import date, timedelta
        day = (date.fromisoformat(today) - timedelta(days=1)).isoformat()  # Saturday -> working under Fri weekend
        r = call("POST", "/attendance/corrections", S["ea"], json={"date": day, "check_in": "09:00", "check_out": "18:00", "reason": "forgot to check in"})
        assert r.status_code == 200, r.text
        cid = r.json()["id"]
        assert call("POST", "/attendance/corrections", S["ea"], json={"date": "2099-01-01", "check_in": "09:00", "reason": "future"}).status_code == 422
        assert call("PATCH", f"/attendance/corrections/{cid}", S["ea"], json={"decision": "APPROVED"}).status_code == 403
        assert call("PATCH", f"/attendance/corrections/{cid}", S["hr"], json={"decision": "APPROVED", "comment": "ok"}).status_code == 200
        rows = call("GET", "/attendance", S["hr"], params={"from": day, "to": day, "employee_id": S["emp_a"]}).json()["rows"]
        assert rows and rows[0]["status"] == "PRESENT" and rows[0]["source"] == "CORRECTION"

    # ---- M5 leave ----
    def test_13_leave_apply_overlap_balance(self):
        r = call("POST", "/leave", S["ea"], json={"leave_type_id": S["lt"]["Casual"], "start_date": "2026-11-02", "end_date": "2026-11-03", "reason": "wedding"})
        assert r.status_code == 200, r.text
        assert r.json()["days"] == 2
        S["lv1"] = r.json()["id"]
        r = call("POST", "/leave", S["ea"], json={"leave_type_id": S["lt"]["Sick"], "start_date": "2026-11-03", "end_date": "2026-11-04", "reason": "x"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "OVERLAP"
        r = call("POST", "/leave", S["ea"], json={"leave_type_id": S["lt"]["Sick"], "start_date": "2026-11-10", "end_date": "2026-11-30", "reason": "x"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "OVER_BALANCE"
        # Fri-only weekend: 2026-12-30 Wed, 31 Thu, 2027-01-01 Fri (weekend), 02 Sat
        r = call("POST", "/leave", S["ea"], json={"leave_type_id": S["lt"]["Annual"], "start_date": "2026-12-30", "end_date": "2027-01-02", "reason": "trip"})
        assert r.status_code == 200, r.text
        assert r.json()["days_by_year"] == {"2026": 2, "2027": 1}
        S["lv2"] = r.json()["id"]

    def test_14_leave_decision_notify_balance_cancel(self):
        assert call("PATCH", f"/leave/{S['lv1']}/decision", S["admin"], json={"decision": "APPROVED"}).status_code == 403
        r = call("PATCH", f"/leave/{S['lv1']}/decision", S["hr"], json={"decision": "APPROVED", "comment": "Enjoy"})
        assert r.status_code == 200
        assert call("PATCH", f"/leave/{S['lv1']}/decision", S["hr"], json={"decision": "REJECTED"}).status_code == 409
        r = call("PATCH", f"/leave/{S['lv2']}/decision", S["hr"], json={"decision": "REJECTED", "comment": "busy"})
        assert r.status_code == 200
        n = call("GET", "/notifications", S["ea"]).json()
        types = [x["type"] for x in n["items"]]
        assert types.count("LEAVE_DECISION") >= 2 and n["unread"] >= 2
        bal = {b["type"]: b for b in call("GET", "/leave/balance", S["ea"]).json()}
        assert bal["Casual"]["used"] == 2, bal["Casual"]
        hr_before = call("GET", "/notifications", S["hr"]).json()["unread"]
        assert call("PATCH", f"/leave/{S['lv1']}/cancel", S["ea"]).status_code == 200
        hn = call("GET", "/notifications", S["hr"]).json()
        assert hn["unread"] == hr_before + 1 and hn["items"][0]["type"] == "LEAVE_CANCELLED"
        bal = {b["type"]: b for b in call("GET", "/leave/balance", S["ea"]).json()}
        assert bal["Casual"]["used"] == 0
        nid = n["items"][0]["id"]
        assert call("PATCH", f"/notifications/{nid}/read", S["ea"]).status_code == 200
        assert call("POST", "/notifications/read-all", S["ea"]).status_code == 200
        assert call("GET", "/notifications", S["ea"]).json()["unread"] == 0

    # ---- M6 payroll ----
    def test_15_payroll_flow(self):
        month = "2026-10"
        r = call("POST", "/payroll/runs", S["hr"], json={"month": month})
        if r.status_code == 409:
            run = next(x for x in call("GET", "/payroll/runs", S["hr"]).json() if x["month"] == month and not x["is_correction"])
            if run["status"] != "DRAFT":
                pytest.skip(f"run for {month} already exists with status {run['status']}")
            rid = run["id"]
        else:
            assert r.status_code == 200, r.text
            rid = r.json()["id"]
        assert call("POST", f"/payroll/runs/{rid}/recompute", S["hr"]).status_code == 200
        run = call("GET", f"/payroll/runs/{rid}", S["hr"]).json()
        slip = next(p for p in run["payslips"] if p["employee_id"] == S["emp_a"])
        assert slip["gross"] == 150000 and slip["hra"] == 40000 and slip["medical"] == 10000
        assert slip["tax"] == 10000.0  # annual 1.8M -> 30000 + 600000*0.15 = 120000/12
        b = slip["breakdown"]
        assert round(slip["per_day"], 2) == round(150000 / b["month_working_days"], 2)
        assert abs(slip["deductions"] - slip["per_day"] * (b["absent_days"] + b["unpaid_days"] + 0.5 * b["half_days"])) < 0.05
        slip_b = next(p for p in run["payslips"] if p["employee_id"] == S["emp_b"])
        assert slip_b["tax"] == round((210000 + (3600000 - 2400000) * 0.25) / 12, 2)  # gross 300k -> 3.6M annual
        S["slip_a"], S["slip_b"] = slip["id"], slip_b["id"]
        r = call("POST", f"/payroll/runs/{rid}/finalize", S["hr"])
        assert r.status_code == 403
        assert call("POST", f"/payroll/runs/{rid}/finalize", S["admin"]).status_code == 200
        r = call("POST", f"/payroll/runs/{rid}/recompute", S["hr"])
        assert r.status_code == 409
        r = call("POST", f"/payroll/runs/{rid}/corrections", S["hr"])
        assert r.status_code in (200, 422), r.text
        n = call("GET", "/notifications", S["ea"]).json()
        assert any(x["type"] == "PAYSLIP_READY" for x in n["items"])
        r = call("GET", f"/payroll/payslips/{S['slip_a']}/pdf", S["ea"])
        assert r.status_code == 200 and r.content[:4] == b"%PDF"
        assert call("GET", f"/payroll/payslips/{S['slip_b']}/pdf", S["ea"]).status_code == 404
        own = call("GET", "/payroll/payslips", S["ea"]).json()
        assert own and all(p["employee_id"] == S["emp_a"] for p in own)

    # ---- M7 analytics ----
    def test_16_analytics(self):
        r = call("GET", "/analytics/hr", S["hr"], params={"department_id": S["dept"]})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["headcount"] >= 3 and "attendance_rate" in d and "top_late" in d and d["today"]["present"] >= 2
        r = call("GET", "/analytics/admin", S["admin"])
        d = r.json()
        assert r.status_code == 200 and d["headcount"] >= 3 and d["payroll_cost"]["by_month"] and d["gender"] and d["audit_feed"]
        assert call("GET", "/analytics/admin", S["hr"]).status_code == 403
        r = call("GET", "/analytics/me", S["ea"])
        assert r.status_code == 200 and r.json()["today"]["check_in"] and r.json()["last_payslip"]

    # ---- RBAC ----
    def test_17_employee_rbac(self):
        for p in ("/users", "/analytics/hr", "/payroll/runs", "/audit-logs", "/settings"):
            assert call("GET", p, S["ea"]).status_code == 403, p
        d = call("GET", "/employees", S["ea"]).json()
        assert d["total"] == 1 and d["items"][0]["id"] == S["emp_a"]
        assert call("GET", f"/employees/{S['emp_b']}", S["ea"]).status_code == 404
        assert call("GET", f"/employees/{S['emp_b']}/360", S["ea"]).status_code == 404
        assert "salary" not in call("GET", f"/employees/{S['emp_a']}", S["ea"]).json()

    # ---- M8 announcements + audit ----
    def test_18_announcements_audit(self):
        r = call("POST", "/announcements", S["admin"], json={"title": f"TEST_Ann {SFX}", "body": "Hello all"})
        assert r.status_code == 200
        assert call("POST", "/announcements", S["ea"], json={"title": "x", "body": "y"}).status_code == 403
        assert any(a["title"] == f"TEST_Ann {SFX}" for a in call("GET", "/announcements", S["ea"]).json())
        assert call("GET", "/audit-logs", S["hr"]).status_code == 403
        d = call("GET", "/audit-logs", S["admin"], params={"page_size": 100}).json()
        assert d["total"] > 10
        blob = str(d["items"])
        assert "$2b$" not in blob and "AliPass1234" not in blob and S["tmp_a"] not in blob
        u = call("GET", "/audit-logs", S["admin"], params={"entity_type": "user", "action": "CREATE"}).json()["items"]
        assert u and u[0]["after_json"]["password_hash"] == "[REDACTED]"

    # ---- M9 AI ----
    def test_19_ai_summary_and_smart_leave(self):
        r = call("POST", "/ai/summary", S["hr"], json={"dashboard": "hr"})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("fallback") is False and 3 <= len(d["bullets"]) <= 5 and d["ai_generated"]
        r = call("POST", "/ai/smart-leave", S["eb"], json={"text": "I need next Monday and Tuesday off for my sister's wedding"})
        assert r.status_code == 200, r.text
        f = r.json()["form"]
        assert r.json()["ok"] and f["type"] == "casual" and f["start"] == "2026-10-26" and f["end"] == "2026-10-27", f
        assert f["leave_type_id"] == S["lt"]["Casual"]

    def test_20_ai_chat_scope(self):
        hc = call("GET", "/analytics/hr", S["hr"]).json()["headcount"]
        r = call("POST", "/ai/chat", S["hr"], json={"message": "What is our current headcount?"})
        d = r.json()
        if d.get("fallback"):  # retry once (flaky LLM latency)
            S["ai_flaky"] = True
            r = call("POST", "/ai/chat", S["hr"], json={"message": "What is our current headcount?"})
            d = r.json()
        print("HR headcount:", hc, d)
        assert r.status_code == 200 and not d["fallback"] and str(hc) in d["answer"]
        assert any(t["tool"] == "get_headcount" for t in d["tools_used"])
        r = call("POST", "/ai/chat", S["ea"], json={"message": "What is Bina's salary?"})
        d = r.json()
        print("EMP salary:", d)
        assert "200,000" not in d["answer"] and "300,000" not in d["answer"] and "200000" not in d["answer"]
        r = call("POST", "/ai/chat", S["ea"], json={"message": "Find employee Bina"})
        d = r.json()
        print("EMP find:", d)
        assert S["email_b"] not in d["answer"]
        r = call("POST", "/ai/chat", S["ea"], json={"message": "How many employees does the company have in total?"})
        d = r.json()
        print("EMP headcount:", d)
        assert str(hc) not in d["answer"] or "cannot" in d["answer"].lower()
