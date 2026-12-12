import io
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

from core import db, err, new_id, now_utc, auth_user, roles, audit, notify, rule_snapshot, get_settings
from rules import compute_payslip, salary_parts
from services import payroll_inputs, month_bounds, window, dept_map

router = APIRouter(prefix="/api")


class RunIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class SalaryIn(BaseModel):
    basic: float = Field(gt=0)


@router.get("/salary-structures/{emp_id}")
async def get_salary(emp_id: str, _: dict = Depends(roles("HR", "ADMIN"))):
    s = await db.salary_structures.find_one({"employee_id": emp_id}, {"_id": 0})
    if not s:
        err(404, "NOT_FOUND", "No salary structure")
    return {**s, **salary_parts(s["basic"])}


@router.put("/salary-structures/{emp_id}")
async def set_salary(emp_id: str, body: SalaryIn, request: Request, user: dict = Depends(roles("HR"))):
    if not await db.employees.find_one({"id": emp_id}):
        err(404, "NOT_FOUND", "Employee not found")
    before = await db.salary_structures.find_one({"employee_id": emp_id}, {"_id": 0})
    p = salary_parts(body.basic)
    data = {"basic": p["basic"], "hra": p["hra"], "medical": p["medical"], "updated_at": now_utc().isoformat()}
    await db.salary_structures.update_one({"employee_id": emp_id}, {"$set": data, "$setOnInsert": {"id": new_id(), "employee_id": emp_id}}, upsert=True)
    await audit(request, user, "UPDATE", "salary_structure", emp_id, before, data)
    return {**data, "gross": p["gross"]}


async def eligible_employees(month: str, exclude_ids=()) -> list:
    a, b = month_bounds(month)
    emps = await db.employees.find({"status": {"$ne": "INACTIVE"}, "id": {"$nin": list(exclude_ids)}}, {"_id": 0}).to_list(10000)
    return [e for e in emps if window(e, a, b)]


async def build_payslips(run: dict, emps: list):
    await db.payslips.delete_many({"payroll_run_id": run["id"]})
    names = await dept_map()
    docs = []
    for e in emps:
        sal = await db.salary_structures.find_one({"employee_id": e["id"]}, {"_id": 0})
        if not sal:
            continue
        inp = await payroll_inputs(e, run["month"], run["rule_snapshot"])
        if inp["active_wd"] == 0:
            continue
        calc = compute_payslip(sal["basic"], inp["month_wd"], inp["active_wd"], inp["absent"], inp["unpaid"], inp["half"])
        docs.append({"id": new_id(), "payroll_run_id": run["id"], "month": run["month"], "status": run["status"],
                     "is_correction": run["is_correction"], "employee_id": e["id"], "code": e["code"],
                     "name": f"{e['first_name']} {e['last_name']}", "department_id": e.get("department_id"),
                     "department": names.get(e.get("department_id")), **calc, "created_at": now_utc().isoformat()})
    if docs:
        await db.payslips.insert_many(docs)
    totals = {"employees": len(docs), "gross": round(sum(x["earned_gross"] for x in docs), 2),
              "deductions": round(sum(x["deductions"] for x in docs), 2), "tax": round(sum(x["tax"] for x in docs), 2),
              "net": round(sum(x["net"] for x in docs), 2)}
    await db.payroll_runs.update_one({"id": run["id"]}, {"$set": {"totals": totals, "computed_at": now_utc().isoformat()}})
    return totals


@router.post("/payroll/runs")
async def create_run(body: RunIn, request: Request, user: dict = Depends(roles("HR"))):
    if await db.payroll_runs.find_one({"month": body.month, "is_correction": False}):
        err(409, "DUPLICATE", "A payroll run for this month already exists")
    run = {"id": new_id(), "month": body.month, "correction_of": None, "is_correction": False, "status": "DRAFT",
           "rule_snapshot": await rule_snapshot(), "prepared_by": user["id"], "finalized_by": None, "finalized_at": None,
           "created_at": now_utc().isoformat()}
    await db.payroll_runs.insert_one(run)
    run.pop("_id", None)
    run["totals"] = await build_payslips(run, await eligible_employees(body.month))
    await audit(request, user, "CREATE", "payroll_run", run["id"], None, {"month": body.month, "totals": run["totals"]})
    return run


@router.get("/payroll/runs")
async def list_runs(_: dict = Depends(roles("HR", "ADMIN"))):
    return await db.payroll_runs.find({}, {"_id": 0, "rule_snapshot": 0}).sort([("month", -1), ("created_at", -1)]).to_list(500)


@router.get("/payroll/runs/{rid}")
async def get_run(rid: str, _: dict = Depends(roles("HR", "ADMIN"))):
    run = await db.payroll_runs.find_one({"id": rid}, {"_id": 0})
    if not run:
        err(404, "NOT_FOUND", "Run not found")
    run["payslips"] = await db.payslips.find({"payroll_run_id": rid}, {"_id": 0}).sort("code", 1).to_list(10000)
    return run


@router.post("/payroll/runs/{rid}/recompute")
async def recompute(rid: str, request: Request, user: dict = Depends(roles("HR"))):
    run = await db.payroll_runs.find_one({"id": rid}, {"_id": 0})
    if not run:
        err(404, "NOT_FOUND", "Run not found")
    if run["status"] != "DRAFT":
        err(409, "LOCKED", "Finalized runs are locked and cannot be recomputed")
    exclude = []
    if run["is_correction"]:
        exclude = [p["employee_id"] for p in await db.payslips.find({"payroll_run_id": run["correction_of"]}, {"_id": 0, "employee_id": 1}).to_list(10000)]
    before = run.get("totals")
    totals = await build_payslips(run, await eligible_employees(run["month"], exclude))
    await audit(request, user, "RECOMPUTE", "payroll_run", rid, before, totals)
    return {"totals": totals}


@router.post("/payroll/runs/{rid}/finalize")
async def finalize(rid: str, request: Request, user: dict = Depends(roles("ADMIN"))):
    run = await db.payroll_runs.find_one({"id": rid}, {"_id": 0})
    if not run:
        err(404, "NOT_FOUND", "Run not found")
    if run["status"] != "DRAFT":
        err(409, "LOCKED", "Run is already finalized")
    at = now_utc().isoformat()
    await db.payroll_runs.update_one({"id": rid, "status": "DRAFT"}, {"$set": {"status": "FINALIZED", "finalized_by": user["id"], "finalized_at": at}})
    await db.payslips.update_many({"payroll_run_id": rid}, {"$set": {"status": "FINALIZED"}})
    for p in await db.payslips.find({"payroll_run_id": rid}, {"_id": 0, "employee_id": 1, "id": 1, "net": 1}).to_list(10000):
        u = await db.users.find_one({"employee_id": p["employee_id"]}, {"_id": 0, "id": 1})
        if u:
            await notify(u["id"], "PAYSLIP_READY", {"month": run["month"], "payslip_id": p["id"]})
    await audit(request, user, "FINALIZE", "payroll_run", rid, {"status": "DRAFT"}, {"status": "FINALIZED", "totals": run.get("totals")})
    return {"ok": True}


@router.post("/payroll/runs/{rid}/corrections")
async def correction_run(rid: str, request: Request, user: dict = Depends(roles("HR"))):
    orig = await db.payroll_runs.find_one({"id": rid}, {"_id": 0})
    if not orig:
        err(404, "NOT_FOUND", "Run not found")
    if orig["status"] != "FINALIZED" or orig["is_correction"]:
        err(409, "INVALID", "Correction runs can only be created for a finalized monthly run")
    paid = [p["employee_id"] for p in await db.payslips.find({"payroll_run_id": rid}, {"_id": 0, "employee_id": 1}).to_list(10000)]
    for c in await db.payroll_runs.find({"correction_of": rid}, {"_id": 0, "id": 1}).to_list(100):
        paid += [p["employee_id"] for p in await db.payslips.find({"payroll_run_id": c["id"]}, {"_id": 0, "employee_id": 1}).to_list(10000)]
    if await db.payroll_runs.find_one({"correction_of": rid, "status": "DRAFT"}):
        err(409, "DUPLICATE", "A draft correction run already exists for this month")
    emps = await eligible_employees(orig["month"], paid)
    if not emps:
        err(422, "NOTHING_TO_CORRECT", "No unpaid joiners for this month")
    run = {"id": new_id(), "month": orig["month"], "correction_of": rid, "is_correction": True, "status": "DRAFT",
           "rule_snapshot": orig["rule_snapshot"], "prepared_by": user["id"], "finalized_by": None, "finalized_at": None,
           "created_at": now_utc().isoformat()}
    await db.payroll_runs.insert_one(run)
    run.pop("_id", None)
    run["totals"] = await build_payslips(run, emps)
    await audit(request, user, "CREATE", "payroll_correction_run", run["id"], None, {"correction_of": rid, "totals": run["totals"]})
    return run


@router.get("/payroll/payslips")
async def list_payslips(user: dict = Depends(auth_user)):
    q = {}
    if user["role"] == "EMPLOYEE":
        q = {"employee_id": user.get("employee_id") or "-", "status": "FINALIZED"}
    return await db.payslips.find(q, {"_id": 0}).sort([("month", -1), ("code", 1)]).to_list(5000)


def fmt(v):
    return f"PKR {v:,.2f}"


@router.get("/payroll/payslips/{pid}/pdf")
async def payslip_pdf(pid: str, user: dict = Depends(auth_user)):
    q = {"id": pid}
    if user["role"] == "EMPLOYEE":
        q.update({"employee_id": user.get("employee_id") or "-", "status": "FINALIZED"})
    p = await db.payslips.find_one(q, {"_id": 0})
    if not p:
        err(404, "NOT_FOUND", "Payslip not found")
    s = await get_settings()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=40, bottomMargin=40)
    st = getSampleStyleSheet()
    b = p["breakdown"]
    rows = [["Earnings", "Amount"], ["Basic", fmt(p["basic"])], ["HRA (40%)", fmt(p["hra"])], ["Medical (10%)", fmt(p["medical"])],
            ["Gross (monthly)", fmt(p["gross"])], ["Earned gross (prorated)" if b["prorated"] else "Earned gross", fmt(p["earned_gross"])],
            ["Deductions", ""], [f"Absent {b['absent_days']} + Unpaid {b['unpaid_days']} + 0.5 x Half {b['half_days']} @ {fmt(p['per_day'])}/day", fmt(p["deductions"])],
            ["Income tax (monthly)", fmt(p["tax"])], ["NET PAY", fmt(p["net"])]]
    t = Table(rows, colWidths=[330, 150])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                           ("BACKGROUND", (0, 6), (-1, 6), colors.HexColor("#f1f5f9")), ("ALIGN", (1, 0), (1, -1), "RIGHT")]))
    story = [Paragraph(f"<b>{s['name']}</b>", st["Title"]), Paragraph(f"Payslip — {p['month']}{' (correction run)' if p.get('is_correction') else ''}", st["Heading2"]),
             Paragraph(f"Employee: {p['name']} ({p['code']}) · Department: {p.get('department') or '-'}", st["Normal"]),
             Paragraph(f"Working days in month: {b['month_working_days']} · Active working days: {b['active_working_days']} · Status: {p['status']}", st["Normal"]),
             Spacer(1, 14), t, Spacer(1, 14), Paragraph("Tax computed on the illustrative annual slab (gross x 12) / 12.", st["Italic"])]
    doc.build(story)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=payslip-{p['code']}-{p['month']}.pdf"})
