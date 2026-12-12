import { useMemo, useState } from "react";
import { toast } from "sonner";
import { ChevronLeft, ChevronRight, FilePen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { useAuth } from "@/context/AuthContext";
import { useFetch } from "@/hooks/useFetch";
import { api, errMsg, fmtTime, fmtDateTime, todayISO } from "@/lib/api";
import { PageHeader, Panel, Loading, Empty, ErrorState, StatusBadge, Field } from "@/components/app/common";
import { DeptSelect, SimpleSelect } from "@/components/app/inputs";
import { DecisionDialog } from "@/components/app/DecisionDialog";

const ORDER = ["PRESENT", "LATE", "HALF_DAY", "MISSING_CHECKOUT", "ABSENT", "ON_LEAVE", "NOT_IN"];

export function AttendanceBoard() {
  const [day, setDay] = useState(todayISO());
  const [dept, setDept] = useState("");
  const { data, loading, error } = useFetch("/attendance", { from: day, to: day, ...(dept ? { department_id: dept } : {}) });
  const counts = useMemo(() => (data?.rows || []).reduce((a, r) => ({ ...a, [r.status]: (a[r.status] || 0) + 1 }), {}), [data]);
  return (
    <>
      <PageHeader title="Daily attendance board" subtitle="Statuses are derived from raw check-in/out times and approved leave.">
        <Input type="date" value={day} max={todayISO()} onChange={(e) => setDay(e.target.value)} className="w-40 bg-white" data-testid="board-date-input" />
        <DeptSelect value={dept} onChange={setDept} />
      </PageHeader>
      <div className="mb-4 flex flex-wrap gap-2" data-testid="board-counts">{ORDER.filter((s) => counts[s]).map((s) => <span key={s} className="flex items-center gap-1.5 rounded-md border bg-white px-2 py-1 text-sm"><StatusBadge status={s} /><b data-testid={`board-count-${s.toLowerCase()}`}>{counts[s]}</b></span>)}</div>
      <Panel>
        {loading && !data ? <Loading /> : error ? <ErrorState message={error} /> : !data.rows.length ? <Empty message="No working-day records for this date (weekend, holiday, or no employees)." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm" data-testid="attendance-board-table">
              <thead><tr className="border-b text-left text-xs uppercase tracking-wider text-slate-500"><th className="py-2 pr-3">Code</th><th className="pr-3">Name</th><th className="pr-3">Department</th><th className="pr-3">Check-in</th><th className="pr-3">Check-out</th><th className="pr-3">Status</th><th>Source</th></tr></thead>
              <tbody>{data.rows.map((r) => (
                <tr key={r.employee_id + r.date} className="border-b last:border-0 hover:bg-slate-50" data-testid={`board-row-${r.code}`}>
                  <td className="py-2 pr-3 font-mono text-xs">{r.code}</td><td className="pr-3 font-medium">{r.name}</td><td className="pr-3">{r.department || "—"}</td>
                  <td className="pr-3">{fmtTime(r.check_in)}</td><td className="pr-3">{fmtTime(r.check_out)}</td><td className="pr-3"><StatusBadge status={r.status} testId={`board-status-${r.code}`} /></td><td className="text-xs text-slate-500">{r.source || "—"}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Panel>
    </>
  );
}

export function CorrectionsInbox() {
  const { user } = useAuth();
  const [status, setStatus] = useState("PENDING");
  const { data, loading, reload } = useFetch("/attendance/corrections", status ? { status } : {});
  const [target, setTarget] = useState(null);
  const decide = async (t, decision, comment) => {
    try { await api.patch(`/attendance/corrections/${t.id}`, { decision, comment }); toast.success(`Correction ${decision.toLowerCase()}`); setTarget(null); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <>
      <PageHeader title="Attendance corrections" subtitle="Approved corrections update the day record (source: CORRECTION).">
        <SimpleSelect value={status} onChange={setStatus} allLabel="All" options={["PENDING", "APPROVED", "REJECTED"].map((s) => ({ value: s, label: s.toLowerCase() }))} testId="corrections-status-filter" />
      </PageHeader>
      <Panel>
        {loading ? <Loading /> : !data?.length ? <Empty message="No correction requests." /> : (
          <div className="divide-y">{data.map((c) => (
            <div key={c.id} className="flex flex-col gap-2 py-3 text-sm sm:flex-row sm:items-center" data-testid={`correction-row-${c.id}`}>
              <div className="flex-1"><div className="font-medium">{c.name} <span className="font-mono text-xs text-slate-400">{c.code}</span></div>
                <div className="text-slate-600">{c.date} · {c.check_in} → {c.check_out || "—"} · “{c.reason}”</div>
                {c.decision_comment && <div className="text-xs text-slate-500">HR: {c.decision_comment}</div>}</div>
              <StatusBadge status={c.status} />
              {user.role === "HR" && c.status === "PENDING" && <Button size="sm" onClick={() => setTarget(c)} data-testid={`review-correction-${c.id}`}>Review</Button>}
            </div>
          ))}</div>
        )}
      </Panel>
      <DecisionDialog target={target} onClose={() => setTarget(null)} onSubmit={decide} summary={(c) => `${c.name}: ${c.date}, ${c.check_in} → ${c.check_out || "—"}. Reason: ${c.reason}`} />
    </>
  );
}

function CorrectionDialog({ open, date, onClose, onDone }) {
  const [f, setF] = useState({ check_in: "09:00", check_out: "17:00", reason: "" });
  const submit = async (e) => {
    e.preventDefault();
    try { await api.post("/attendance/corrections", { date, ...f, check_out: f.check_out || null }); toast.success("Correction requested"); onDone(); } catch (e2) { toast.error(errMsg(e2)); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent data-testid="correction-dialog">
        <DialogHeader><DialogTitle>Request correction · {date}</DialogTitle><DialogDescription>HR reviews and approves before the record changes.</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="grid grid-cols-2 gap-3">
          <Field label="Check-in"><Input type="time" required value={f.check_in} onChange={(e) => setF({ ...f, check_in: e.target.value })} data-testid="correction-check-in" /></Field>
          <Field label="Check-out"><Input type="time" value={f.check_out} onChange={(e) => setF({ ...f, check_out: e.target.value })} data-testid="correction-check-out" /></Field>
          <Field label="Reason" className="col-span-2"><Textarea required minLength={3} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} data-testid="correction-reason" /></Field>
          <DialogFooter className="col-span-2"><Button type="submit" data-testid="correction-submit">Submit request</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

const pad = (n) => String(n).padStart(2, "0");

export function MyAttendance() {
  const [ym, setYm] = useState(todayISO().slice(0, 7));
  const [y, m] = ym.split("-").map(Number);
  const last = new Date(y, m, 0).getDate();
  const today = todayISO();
  const to = `${ym}-${pad(last)}` > today ? today : `${ym}-${pad(last)}`;
  const { data, loading, error, reload } = useFetch(`${ym}-01` > today ? null : "/attendance", { from: `${ym}-01`, to });
  const corr = useFetch("/attendance/corrections");
  const [corrDate, setCorrDate] = useState(null);
  const byDate = Object.fromEntries((data?.rows || []).map((r) => [r.date, r]));
  const shift = (n) => { const d = new Date(y, m - 1 + n, 1); setYm(`${d.getFullYear()}-${pad(d.getMonth() + 1)}`); };
  const lead = (new Date(y, m - 1, 1).getDay() + 6) % 7;
  return (
    <>
      <PageHeader title="My attendance" subtitle="Click a past day to request a correction.">
        <Button variant="outline" size="icon" onClick={() => shift(-1)} data-testid="cal-prev"><ChevronLeft className="h-4 w-4" /></Button>
        <span className="w-24 text-center font-semibold" data-testid="cal-month">{ym}</span>
        <Button variant="outline" size="icon" onClick={() => shift(1)} disabled={ym >= today.slice(0, 7)} data-testid="cal-next"><ChevronRight className="h-4 w-4" /></Button>
      </PageHeader>
      <Panel testId="attendance-calendar">
        {loading && !data ? <Loading /> : error ? <ErrorState message={error} /> : (
          <div className="grid grid-cols-7 gap-1 text-xs">
            {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="py-1 text-center font-semibold text-slate-500">{d}</div>)}
            {Array.from({ length: lead }).map((_, i) => <div key={`l${i}`} />)}
            {Array.from({ length: last }).map((_, i) => {
              const iso = `${ym}-${pad(i + 1)}`; const r = byDate[iso]; const past = iso <= today;
              return (
                <button key={iso} disabled={!past} onClick={() => setCorrDate(iso)} className={`flex min-h-[68px] flex-col items-start gap-1 rounded-md border p-1.5 text-left transition-colors ${past ? "hover:border-blue-300 hover:bg-blue-50/40" : "opacity-40"} ${iso === today ? "ring-2 ring-blue-800/30" : ""}`} data-testid={`cal-day-${iso}`}>
                  <span className="font-mono text-slate-500">{i + 1}</span>
                  {r && <StatusBadge status={r.status} testId={`cal-status-${iso}`} />}
                  {r?.check_in && <span className="hidden text-[10px] text-slate-500 sm:block">{fmtTime(r.check_in)}–{fmtTime(r.check_out)}</span>}
                </button>
              );
            })}
          </div>
        )}
      </Panel>
      <Panel title="My correction requests" className="mt-4" testId="my-corrections">
        {!corr.data?.length ? <Empty message="No correction requests." /> : corr.data.map((c) => (
          <div key={c.id} className="flex items-center justify-between border-b py-2 text-sm last:border-0"><span>{c.date} · {c.check_in} → {c.check_out || "—"} <span className="text-xs text-slate-400">{fmtDateTime(c.created_at)}</span>{c.decision_comment && <span className="block text-xs text-slate-500">HR: {c.decision_comment}</span>}</span><StatusBadge status={c.status} /></div>
        ))}
      </Panel>
      <CorrectionDialog open={!!corrDate} date={corrDate} onClose={() => setCorrDate(null)} onDone={() => { setCorrDate(null); corr.reload(); reload(); }} />
      <div className="mt-2 flex items-center gap-1 text-xs text-slate-400"><FilePen className="h-3 w-3" />Weekends and holidays are not shown as working days.</div>
    </>
  );
}
