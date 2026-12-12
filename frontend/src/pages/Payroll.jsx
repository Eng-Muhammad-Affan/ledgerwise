import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Plus, RefreshCw, Lock, FileDown, GitBranchPlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { useAuth } from "@/context/AuthContext";
import { useFetch } from "@/hooks/useFetch";
import { api, errMsg, fmtMoney, fmtDateTime, download, todayISO } from "@/lib/api";
import { PageHeader, Panel, Loading, Empty, ErrorState, StatusBadge, Kpi } from "@/components/app/common";

export function PayrollRuns() {
  const { user } = useAuth();
  const nav = useNavigate();
  const { data, loading, error, reload } = useFetch("/payroll/runs");
  const [month, setMonth] = useState(todayISO().slice(0, 7));
  const create = async () => {
    try { const { data: r } = await api.post("/payroll/runs", { month }); toast.success(`Draft created for ${r.month}`); nav(`/payroll/${r.id}`); } catch (e) { toast.error(errMsg(e)); reload(); }
  };
  return (
    <>
      <PageHeader title="Payroll" subtitle="HR prepares and recomputes drafts; Admin finalizes, which locks the month for good.">
        {user.role === "HR" && <><Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} className="w-44 bg-white" data-testid="payroll-month-input" />
          <Button onClick={create} data-testid="create-payroll-run-button"><Plus className="mr-2 h-4 w-4" />Create draft</Button></>}
      </PageHeader>
      <Panel>
        {loading ? <Loading /> : error ? <ErrorState message={error} /> : !data.length ? <Empty message="No payroll runs yet." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm" data-testid="payroll-runs-table">
              <thead><tr className="border-b text-left text-xs uppercase tracking-wider text-slate-500"><th className="py-2 pr-3">Month</th><th className="pr-3">Type</th><th className="pr-3">Employees</th><th className="pr-3">Gross</th><th className="pr-3">Net</th><th className="pr-3">Status</th><th>Finalized</th></tr></thead>
              <tbody>{data.map((r) => (
                <tr key={r.id} className="cursor-pointer border-b last:border-0 hover:bg-slate-50" onClick={() => nav(`/payroll/${r.id}`)} data-testid={`payroll-run-row-${r.month}${r.is_correction ? "-corr" : ""}`}>
                  <td className="py-2 pr-3 font-mono">{r.month}</td><td className="pr-3">{r.is_correction ? "Correction" : "Monthly"}</td><td className="pr-3">{r.totals?.employees ?? 0}</td>
                  <td className="pr-3">{fmtMoney(r.totals?.gross)}</td><td className="pr-3">{fmtMoney(r.totals?.net)}</td><td className="pr-3"><StatusBadge status={r.status} /></td><td className="text-xs text-slate-500">{r.finalized_at ? fmtDateTime(r.finalized_at) : "—"}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Panel>
    </>
  );
}

export function PayrollRunDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const nav = useNavigate();
  const { data, loading, error, reload } = useFetch(`/payroll/runs/${id}`);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const act = async (fn, ok) => { setBusy(true); try { const r = await fn(); toast.success(ok); return r; } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); reload(); } };
  if (loading && !data) return <Loading />;
  if (error) return <ErrorState message={error} />;
  const draft = data.status === "DRAFT";
  const t = data.totals || {};
  return (
    <>
      <PageHeader title={`Payroll ${data.month}${data.is_correction ? " · correction run" : ""}`} subtitle={`Prepared ${fmtDateTime(data.created_at)} · last computed ${fmtDateTime(data.computed_at)} · ${data.rule_snapshot.holidays.length} holiday(s) frozen in snapshot`}>
        <StatusBadge status={data.status} testId="payroll-run-status" />
        {user.role === "HR" && draft && <Button variant="outline" disabled={busy} onClick={() => act(() => api.post(`/payroll/runs/${id}/recompute`), "Recomputed")} data-testid="recompute-button"><RefreshCw className="mr-2 h-4 w-4" />Recompute</Button>}
        {user.role === "ADMIN" && draft && <Button disabled={busy} onClick={() => setConfirm(true)} data-testid="finalize-button"><Lock className="mr-2 h-4 w-4" />Finalize</Button>}
        {user.role === "HR" && !draft && !data.is_correction && <Button variant="outline" disabled={busy} onClick={async () => { const r = await act(() => api.post(`/payroll/runs/${id}/corrections`), "Correction run created"); if (r?.data?.id) nav(`/payroll/${r.data.id}`); }} data-testid="correction-run-button"><GitBranchPlus className="mr-2 h-4 w-4" />Correction run for late joiners</Button>}
      </PageHeader>
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi label="Employees" value={t.employees} testId="run-employees" /><Kpi label="Earned gross" value={fmtMoney(t.gross)} testId="run-gross" />
        <Kpi label="Deductions" value={fmtMoney(t.deductions)} testId="run-deductions" /><Kpi label="Tax" value={fmtMoney(t.tax)} testId="run-tax" /><Kpi label="Net" value={fmtMoney(t.net)} testId="run-net" />
      </div>
      <Panel title="Payslips">
        {!data.payslips.length ? <Empty message="No eligible employees with salary structures for this month." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm" data-testid="payslips-table">
              <thead><tr className="border-b text-left text-xs uppercase tracking-wider text-slate-500"><th className="py-2 pr-3">Employee</th><th className="pr-3">Gross</th><th className="pr-3">Days (active/month)</th><th className="pr-3">Absent · Unpaid · Half</th><th className="pr-3">Per day</th><th className="pr-3">Deductions</th><th className="pr-3">Tax</th><th className="pr-3">Net</th><th /></tr></thead>
              <tbody>{data.payslips.map((p) => (
                <tr key={p.id} className="border-b last:border-0 hover:bg-slate-50" data-testid={`payslip-row-${p.code}`}>
                  <td className="py-2 pr-3"><div className="font-medium">{p.name}</div><div className="font-mono text-xs text-slate-400">{p.code} · {p.department}</div></td>
                  <td className="pr-3">{fmtMoney(p.gross)}{p.breakdown.prorated && <div className="text-xs text-amber-600">prorated {fmtMoney(p.earned_gross)}</div>}</td>
                  <td className="pr-3">{p.breakdown.active_working_days}/{p.breakdown.month_working_days}</td>
                  <td className="pr-3">{p.breakdown.absent_days} · {p.breakdown.unpaid_days} · {p.breakdown.half_days}</td>
                  <td className="pr-3">{fmtMoney(p.per_day)}</td><td className="pr-3">{fmtMoney(p.deductions)}</td><td className="pr-3">{fmtMoney(p.tax)}</td><td className="pr-3 font-semibold" data-testid={`payslip-net-${p.code}`}>{fmtMoney(p.net)}</td>
                  <td><Button size="icon" variant="ghost" onClick={() => download(`/payroll/payslips/${p.id}/pdf`, `payslip-${p.code}-${p.month}.pdf`)} data-testid={`payslip-pdf-${p.code}`}><FileDown className="h-4 w-4" /></Button></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Panel>
      <AlertDialog open={confirm} onOpenChange={setConfirm}>
        <AlertDialogContent data-testid="finalize-confirm-dialog">
          <AlertDialogHeader><AlertDialogTitle>Finalize payroll for {data.month}?</AlertDialogTitle>
            <AlertDialogDescription>This locks the run permanently. Nobody can edit or recompute it afterwards, and employees are notified that payslips are ready. Later joiners go to next month or a correction run.</AlertDialogDescription></AlertDialogHeader>
          <AlertDialogFooter><AlertDialogCancel data-testid="finalize-cancel">Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={() => act(() => api.post(`/payroll/runs/${id}/finalize`), "Payroll finalized and locked")} data-testid="finalize-confirm">Finalize & lock</AlertDialogAction></AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

export function MyPayslips() {
  const { data, loading, error } = useFetch("/payroll/payslips");
  return (
    <>
      <PageHeader title="My payslips" subtitle="Available once Admin finalizes the month." />
      <Panel>
        {loading ? <Loading /> : error ? <ErrorState message={error} /> : !data.length ? <Empty message="No payslips yet." /> : (
          <div className="divide-y">{data.map((p) => (
            <div key={p.id} className="flex flex-wrap items-center gap-3 py-3 text-sm" data-testid={`my-payslip-${p.month}`}>
              <span className="w-24 font-mono font-semibold">{p.month}</span>{p.is_correction && <span className="text-xs text-slate-500">correction</span>}
              <span className="text-slate-500">Gross {fmtMoney(p.earned_gross)} · Deductions {fmtMoney(p.deductions)} · Tax {fmtMoney(p.tax)}</span>
              <span className="font-semibold">Net {fmtMoney(p.net)}</span>
              <Button size="sm" variant="outline" className="ml-auto" onClick={() => download(`/payroll/payslips/${p.id}/pdf`, `payslip-${p.month}.pdf`)} data-testid={`download-payslip-${p.month}`}><FileDown className="mr-1.5 h-4 w-4" />PDF</Button>
            </div>
          ))}</div>
        )}
      </Panel>
    </>
  );
}
