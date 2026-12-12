import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Plus, Upload, Download, Search, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { useAuth } from "@/context/AuthContext";
import { useFetch } from "@/hooks/useFetch";
import { api, errMsg, download } from "@/lib/api";
import { PageHeader, Panel, Loading, Empty, ErrorState, Pager, StatusBadge, Field } from "@/components/app/common";
import { SimpleSelect, DeptSelect, useDepartments } from "@/components/app/inputs";
import { TempPasswordDialog } from "@/pages/Users";

const STATUSES = ["ACTIVE", "PROBATION", "INACTIVE", "EXITED"].map((s) => ({ value: s, label: s.toLowerCase() }));
const EMPTY = { first_name: "", last_name: "", email: "", phone: "", address: "", department_id: "", designation_id: "", join_date: "", leave_date: "", status: "ACTIVE", gender: "", basic_salary: "" };

export function EmployeeDialog({ open, onClose, initial, onSaved }) {
  const depts = useDepartments();
  const { data: desigs } = useFetch("/designations");
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setF(initial ? { ...EMPTY, ...initial, basic_salary: initial.salary?.basic ?? "", leave_date: initial.leave_date || "", designation_id: initial.designation_id || "", gender: initial.gender || "" } : EMPTY); }, [open, initial]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    if (!f.department_id) return toast.error("Select a department");
    setBusy(true);
    const body = { ...f, basic_salary: Number(f.basic_salary), leave_date: f.leave_date || null, designation_id: f.designation_id || null, gender: f.gender || null };
    ["id", "code", "salary", "created_at", "updated_at", "department", "designation"].forEach((k) => delete body[k]);
    try {
      if (initial) { await api.patch(`/employees/${initial.id}`, body); toast.success("Employee updated"); onSaved(null); }
      else { const { data } = await api.post("/employees", body); toast.success(`Registered ${data.employee.code}`); onSaved({ email: data.employee.email, password: data.temp_password }); }
    } catch (e2) { toast.error(errMsg(e2)); } finally { setBusy(false); }
  };
  const basic = Number(f.basic_salary) || 0;
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl" data-testid="employee-dialog">
        <DialogHeader><DialogTitle>{initial ? `Edit ${initial.code}` : "Register employee"}</DialogTitle>
          <DialogDescription>{initial ? "Update job details and salary structure." : "A login with a temporary password is created automatically."}</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
          <Field label="First name"><Input required value={f.first_name} onChange={set("first_name")} data-testid="emp-first-name" /></Field>
          <Field label="Last name"><Input required value={f.last_name} onChange={set("last_name")} data-testid="emp-last-name" /></Field>
          <Field label="Email"><Input type="email" required value={f.email} onChange={set("email")} data-testid="emp-email" /></Field>
          <Field label="Phone"><Input value={f.phone} onChange={set("phone")} data-testid="emp-phone" /></Field>
          <Field label="Department"><SimpleSelect value={f.department_id} onChange={(v) => setF({ ...f, department_id: v })} options={depts} placeholder="Select department" testId="emp-department" className="w-full" /></Field>
          <Field label="Designation"><SimpleSelect value={f.designation_id} onChange={(v) => setF({ ...f, designation_id: v })} options={(desigs || []).map((d) => ({ value: d.id, label: d.name }))} placeholder="Select designation" testId="emp-designation" className="w-full" /></Field>
          <Field label="Join date"><Input type="date" required value={f.join_date} onChange={set("join_date")} data-testid="emp-join-date" /></Field>
          <Field label="Leave date (exit)"><Input type="date" value={f.leave_date} onChange={set("leave_date")} data-testid="emp-leave-date" /></Field>
          <Field label="Status"><SimpleSelect value={f.status} onChange={(v) => setF({ ...f, status: v })} options={STATUSES} testId="emp-status" className="w-full" /></Field>
          <Field label="Gender (optional)"><SimpleSelect value={f.gender} onChange={(v) => setF({ ...f, gender: v })} options={["Male", "Female", "Other"].map((g) => ({ value: g, label: g }))} placeholder="Not specified" testId="emp-gender" className="w-full" /></Field>
          <Field label="Address" className="sm:col-span-2"><Input value={f.address} onChange={set("address")} data-testid="emp-address" /></Field>
          <Field label="Basic salary (PKR / month)"><Input type="number" min="1" required value={f.basic_salary} onChange={set("basic_salary")} data-testid="emp-basic-salary" /></Field>
          <div className="rounded-md border bg-slate-50 p-3 text-xs text-slate-600" data-testid="salary-preview">
            HRA 40%: <b>{(basic * 0.4).toLocaleString()}</b> · Medical 10%: <b>{(basic * 0.1).toLocaleString()}</b><br />Gross (1.5 × basic): <b>{(basic * 1.5).toLocaleString()}</b>
          </div>
          <DialogFooter className="sm:col-span-2"><Button type="submit" disabled={busy} data-testid="employee-save-button">{initial ? "Save changes" : "Register"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function ImportDialog({ open, onClose, onDone }) {
  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const [created, setCreated] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) { setFile(null); setResult(null); setCreated(null); } }, [open]);
  const send = async (dry) => {
    const fd = new FormData(); fd.append("file", file);
    setBusy(true);
    try {
      const { data } = await api.post(`/employees/import?dryRun=${dry}`, fd);
      if (dry) setResult(data); else { setCreated(data.logins); toast.success(`Imported ${data.imported} employees`); onDone(); }
    } catch (e) {
      const det = e?.response?.data?.error?.details;
      if (det?.errors) setResult({ errors: det.errors, error_count: det.errors.length, truncated: det.truncated, valid_rows: 0 });
      toast.error(errMsg(e));
    } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl" data-testid="import-dialog">
        <DialogHeader><DialogTitle>Import employees from CSV</DialogTitle>
          <DialogDescription>Columns: first_name, last_name, email, department, join_date (YYYY-MM-DD), basic_salary — optional: code, designation, phone, address, gender, status. Run a dry run first; the commit re-checks every row and imports all or nothing.</DialogDescription></DialogHeader>
        {created ? (
          <div className="space-y-2" data-testid="import-created-list">
            <p className="text-sm font-medium">Logins created (temporary passwords shown once):</p>
            <div className="max-h-64 overflow-y-auto rounded border text-xs">{created.map((c) => <div key={c.code} className="flex justify-between border-b px-2 py-1 font-mono"><span>{c.code} {c.email}</span><span>{c.temp_password}</span></div>)}</div>
          </div>
        ) : (
          <>
            <Input type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files[0]); setResult(null); }} data-testid="import-file-input" />
            {result && (
              <div className="space-y-2 text-sm" data-testid="import-result">
                <p>{result.total_rows !== undefined && `${result.total_rows} rows · `}<b className="text-emerald-700">{result.valid_rows} valid</b> · <b className="text-rose-700" data-testid="import-error-count">{result.error_count} errors</b>{result.truncated && " (showing first 100)"}</p>
                {result.errors?.length > 0 && (
                  <div className="max-h-56 overflow-y-auto rounded border"><table className="w-full text-xs"><thead><tr className="bg-slate-50 text-left"><th className="p-1.5">Row</th><th>Field</th><th>Reason</th></tr></thead>
                    <tbody>{result.errors.map((er, i) => <tr key={i} className="border-t" data-testid="import-error-row"><td className="p-1.5 font-mono">{er.row}</td><td>{er.field}</td><td>{er.reason}</td></tr>)}</tbody></table></div>
                )}
              </div>
            )}
            <DialogFooter className="gap-2">
              <Button variant="outline" disabled={!file || busy} onClick={() => send(true)} data-testid="import-dry-run-button">Dry run</Button>
              <Button disabled={!file || busy || !result || result.error_count > 0} onClick={() => send(false)} data-testid="import-commit-button">Commit import</Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

export default function Employees() {
  const { user } = useAuth();
  const nav = useNavigate();
  const isHR = user.role === "HR";
  const [q, setQ] = useState("");
  const [filters, setFilters] = useState({ q: "", department_id: "", status: "", page: 1, page_size: 20 });
  const params = Object.fromEntries(Object.entries(filters).filter(([, v]) => v));
  const { data, loading, error, reload } = useFetch("/employees", params);
  const [dialog, setDialog] = useState({ open: false, initial: null });
  const [importOpen, setImportOpen] = useState(false);
  const [temp, setTemp] = useState(null);
  const openEdit = async (id) => { try { const { data: e } = await api.get(`/employees/${id}`); setDialog({ open: true, initial: e }); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <>
      <PageHeader title="Employees" subtitle="Server-side search, filters and paging.">
        {isHR && <>
          <Button variant="outline" onClick={() => download("/employees/export", "employees.csv", { q: filters.q, department_id: filters.department_id, status: filters.status })} data-testid="export-csv-button"><Download className="mr-2 h-4 w-4" />Export CSV</Button>
          <Button variant="outline" onClick={() => setImportOpen(true)} data-testid="import-csv-button"><Upload className="mr-2 h-4 w-4" />Import CSV</Button>
          <Button onClick={() => setDialog({ open: true, initial: null })} data-testid="add-employee-button"><Plus className="mr-2 h-4 w-4" />Register employee</Button>
        </>}
      </PageHeader>
      <Panel>
        <form className="mb-4 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setFilters({ ...filters, q, page: 1 }); }}>
          <div className="relative w-full sm:w-72"><Search className="absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" /><Input className="pl-8" placeholder="Search name, code, email" value={q} onChange={(e) => setQ(e.target.value)} data-testid="employee-search-input" /></div>
          <Button type="submit" variant="secondary" data-testid="employee-search-button">Search</Button>
          <DeptSelect value={filters.department_id} onChange={(v) => setFilters({ ...filters, department_id: v, page: 1 })} />
          <SimpleSelect value={filters.status} onChange={(v) => setFilters({ ...filters, status: v, page: 1 })} options={STATUSES} allLabel="All statuses" testId="status-filter" />
        </form>
        {loading && !data ? <Loading /> : error ? <ErrorState message={error} /> : !data.items.length ? <Empty message="No employees match. HR can register employees or import a CSV." /> : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="employees-table">
                <thead><tr className="border-b text-left text-xs uppercase tracking-wider text-slate-500"><th className="py-2 pr-3">Code</th><th className="pr-3">Name</th><th className="pr-3">Email</th><th className="pr-3">Department</th><th className="pr-3">Designation</th><th className="pr-3">Joined</th><th className="pr-3">Status</th><th /></tr></thead>
                <tbody>{data.items.map((e) => (
                  <tr key={e.id} className="cursor-pointer border-b last:border-0 hover:bg-slate-50" onClick={() => nav(`/employees/${e.id}`)} data-testid={`employee-row-${e.code}`}>
                    <td className="py-2 pr-3 font-mono text-xs">{e.code}</td><td className="pr-3 font-medium">{e.first_name} {e.last_name}</td><td className="pr-3 text-slate-500">{e.email}</td>
                    <td className="pr-3">{e.department || "—"}</td><td className="pr-3">{e.designation || "—"}</td><td className="pr-3">{e.join_date}</td><td className="pr-3"><StatusBadge status={e.status} /></td>
                    <td onClick={(ev) => ev.stopPropagation()}>{isHR && <Button size="icon" variant="ghost" onClick={() => openEdit(e.id)} data-testid={`edit-employee-${e.code}`}><Pencil className="h-4 w-4" /></Button>}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
            <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={(p) => setFilters({ ...filters, page: p })} />
          </>
        )}
      </Panel>
      <EmployeeDialog open={dialog.open} initial={dialog.initial} onClose={() => setDialog({ open: false, initial: null })} onSaved={(t) => { setDialog({ open: false, initial: null }); if (t) setTemp(t); reload(); }} />
      <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} onDone={reload} />
      <TempPasswordDialog info={temp} onClose={() => setTemp(null)} />
    </>
  );
}
