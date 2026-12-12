import { useState } from "react";
import { toast } from "sonner";
import { Sparkles, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { useAuth } from "@/context/AuthContext";
import { useFetch } from "@/hooks/useFetch";
import { api, errMsg, fmtDateTime } from "@/lib/api";
import { PageHeader, Panel, Loading, Empty, ErrorState, StatusBadge, Pager, Field } from "@/components/app/common";
import { SimpleSelect, DeptSelect } from "@/components/app/inputs";
import { DecisionDialog } from "@/components/app/DecisionDialog";

const EMPTY = { leave_type_id: "", start_date: "", end_date: "", reason: "" };

function SmartLeave({ onFill }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const go = async () => {
    setBusy(true); setMsg("");
    try {
      const { data } = await api.post("/ai/smart-leave", { text });
      if (data.ok) { onFill(data.form); setMsg("ok"); } else setMsg(data.message);
    } catch (e) { setMsg(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <div className="mb-5 rounded-lg border border-blue-100 bg-blue-50/40 p-4" data-testid="smart-leave-box">
      <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-blue-900"><Sparkles className="h-4 w-4" />Describe your leave in plain words</div>
      <div className="flex flex-col gap-2 sm:flex-row">
        <Input placeholder="e.g. I need next Monday and Tuesday off for my sister's wedding" value={text} onChange={(e) => setText(e.target.value)} className="bg-white" data-testid="smart-leave-input" />
        <Button onClick={go} disabled={busy || text.trim().length < 3} data-testid="smart-leave-button">{busy ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Sparkles className="mr-2 h-4 w-4" />}Fill the form</Button>
      </div>
      {msg === "ok" ? <p className="mt-2 text-xs text-slate-600" data-testid="smart-leave-filled"><span className="font-semibold uppercase tracking-wider text-slate-400" data-testid="ai-generated-label">AI-generated</span> — form pre-filled below. Check it, then submit.</p>
        : msg && <p className="mt-2 text-xs text-amber-700" data-testid="smart-leave-error">{msg}</p>}
    </div>
  );
}

export function MyLeave() {
  const bal = useFetch("/leave/balance");
  const [page, setPage] = useState(1);
  const list = useFetch("/leave", { page, page_size: 10 });
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [cancel, setCancel] = useState(null);
  const typeOpts = (bal.data || []).map((b) => ({ value: b.leave_type_id, label: b.type }));
  const submit = async (e) => {
    e.preventDefault();
    if (!f.leave_type_id) return toast.error("Choose a leave type");
    setBusy(true);
    try { const { data } = await api.post("/leave", f); toast.success(`Leave requested: ${data.days} working day(s)`); setF(EMPTY); bal.reload(); list.reload(); }
    catch (e2) { toast.error(errMsg(e2)); } finally { setBusy(false); }
  };
  const doCancel = async () => {
    try { await api.patch(`/leave/${cancel.id}/cancel`); toast.success("Leave cancelled"); setCancel(null); bal.reload(); list.reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <>
      <PageHeader title="My leave" subtitle="Working days only — weekends and public holidays are skipped automatically." />
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Apply for leave" className="lg:col-span-2" testId="apply-leave-panel">
          <SmartLeave onFill={(form) => setF({ leave_type_id: form.leave_type_id || "", start_date: form.start, end_date: form.end, reason: form.reason })} />
          <form onSubmit={submit} className="grid gap-3 sm:grid-cols-3">
            <Field label="Type"><SimpleSelect value={f.leave_type_id} onChange={(v) => setF({ ...f, leave_type_id: v })} options={typeOpts} placeholder="Leave type" testId="leave-type-select" className="w-full" /></Field>
            <Field label="From"><Input type="date" required value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} data-testid="leave-start-input" /></Field>
            <Field label="To"><Input type="date" required value={f.end_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} data-testid="leave-end-input" /></Field>
            <Field label="Reason" className="sm:col-span-3"><Textarea required value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} data-testid="leave-reason-input" /></Field>
            <div className="sm:col-span-3"><Button type="submit" disabled={busy} data-testid="leave-submit-button">Submit request</Button></div>
          </form>
        </Panel>
        <Panel title={`Balance · ${new Date().getFullYear()}`} testId="my-leave-balance">
          {bal.loading ? <Loading /> : bal.error ? <ErrorState message={bal.error} /> : bal.data.map((b) => (
            <div key={b.leave_type_id} className="flex items-center justify-between border-b py-2 text-sm last:border-0" data-testid={`my-balance-${b.type.toLowerCase()}`}>
              <span>{b.type}</span><span><b data-testid={`my-balance-${b.type.toLowerCase()}-remaining`}>{b.remaining ?? "∞"}</b><span className="text-xs text-slate-400">{b.quota !== null ? ` / ${b.quota}` : " unlimited"} · used {b.used}{b.pending ? ` · ${b.pending} pending` : ""}</span></span>
            </div>
          ))}
          <p className="mt-3 text-xs text-slate-500">Quotas reset on 1 January; no carry-forward.</p>
        </Panel>
      </div>
      <Panel title="History" className="mt-4" testId="leave-history">
        {list.loading && !list.data ? <Loading /> : !list.data?.items.length ? <Empty message="No leave requests yet." /> : (
          <>
            {list.data.items.map((l) => (
              <div key={l.id} className="flex flex-col gap-1 border-b py-2.5 text-sm last:border-0 sm:flex-row sm:items-center" data-testid={`leave-row-${l.id}`}>
                <div className="flex-1"><b>{l.type}</b> · {l.start_date} → {l.end_date} · {l.days} day(s) <span className="text-xs text-slate-400">{Object.keys(l.days_by_year).length > 1 && `split ${JSON.stringify(l.days_by_year)}`}</span>
                  <div className="text-xs text-slate-500">{l.reason}{l.decision_comment && ` · HR: ${l.decision_comment}`} · {fmtDateTime(l.created_at)}</div></div>
                <StatusBadge status={l.status} testId={`leave-status-${l.id}`} />
                {["PENDING", "APPROVED"].includes(l.status) && <Button size="sm" variant="outline" onClick={() => setCancel(l)} data-testid={`cancel-leave-${l.id}`}>Cancel</Button>}
              </div>
            ))}
            <Pager page={list.data.page} pageSize={list.data.page_size} total={list.data.total} onPage={setPage} />
          </>
        )}
      </Panel>
      <AlertDialog open={!!cancel} onOpenChange={(o) => !o && setCancel(null)}>
        <AlertDialogContent data-testid="cancel-leave-dialog">
          <AlertDialogHeader><AlertDialogTitle>Cancel this leave?</AlertDialogTitle>
            <AlertDialogDescription>{cancel?.status === "APPROVED" ? "This leave is approved. Cancelling returns the days to your balance and notifies HR." : "Your pending request will be withdrawn."}</AlertDialogDescription></AlertDialogHeader>
          <AlertDialogFooter><AlertDialogCancel>Keep</AlertDialogCancel><AlertDialogAction onClick={doCancel} data-testid="confirm-cancel-leave">Cancel leave</AlertDialogAction></AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

export function LeaveInbox() {
  const { user } = useAuth();
  const [filters, setFilters] = useState({ status: "PENDING", department_id: "", page: 1, page_size: 20 });
  const { data, loading, error, reload } = useFetch("/leave", Object.fromEntries(Object.entries(filters).filter(([, v]) => v)));
  const [target, setTarget] = useState(null);
  const decide = async (t, decision, comment) => {
    try { await api.patch(`/leave/${t.id}/decision`, { decision, comment }); toast.success(`Leave ${decision.toLowerCase()}`); setTarget(null); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <>
      <PageHeader title="Leave requests" subtitle={user.role === "HR" ? "Approve or reject with a comment; the employee is notified." : "View only."}>
        <SimpleSelect value={filters.status} onChange={(v) => setFilters({ ...filters, status: v, page: 1 })} allLabel="All statuses" options={["PENDING", "APPROVED", "REJECTED", "CANCELLED"].map((s) => ({ value: s, label: s.toLowerCase() }))} testId="leave-status-filter" />
        <DeptSelect value={filters.department_id} onChange={(v) => setFilters({ ...filters, department_id: v, page: 1 })} />
      </PageHeader>
      <Panel>
        {loading && !data ? <Loading /> : error ? <ErrorState message={error} /> : !data.items.length ? <Empty message="No leave requests." /> : (
          <>
            <div className="divide-y">{data.items.map((l) => (
              <div key={l.id} className="flex flex-col gap-2 py-3 text-sm sm:flex-row sm:items-center" data-testid={`inbox-leave-${l.id}`}>
                <div className="flex-1"><div className="font-medium">{l.name} <span className="font-mono text-xs text-slate-400">{l.code}</span></div>
                  <div className="text-slate-600">{l.type} · {l.start_date} → {l.end_date} · {l.days} working day(s) · “{l.reason}”</div>
                  {l.decision_comment && <div className="text-xs text-slate-500">Comment: {l.decision_comment}</div>}</div>
                <StatusBadge status={l.status} />
                {user.role === "HR" && l.status === "PENDING" && <Button size="sm" onClick={() => setTarget(l)} data-testid={`review-leave-${l.id}`}>Review</Button>}
              </div>
            ))}</div>
            <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={(p) => setFilters({ ...filters, page: p })} />
          </>
        )}
      </Panel>
      <DecisionDialog target={target} onClose={() => setTarget(null)} onSubmit={decide} summary={(l) => `${l.name} · ${l.type} · ${l.start_date} → ${l.end_date} (${l.days} day(s)). Reason: ${l.reason}`} />
    </>
  );
}
