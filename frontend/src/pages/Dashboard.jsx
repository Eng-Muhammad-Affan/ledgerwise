import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import { toast } from "sonner";
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid, BarChart, Bar, PieChart, Pie, Cell, Legend } from "recharts";
import { Users, UserCheck, CalendarOff, Timer, Inbox, TrendingDown, Wallet, Banknote, Sparkles, LogIn, LogOut, Loader2, Percent } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { useAuth } from "@/context/AuthContext";
import { useFetch } from "@/hooks/useFetch";
import { api, errMsg, fmtMoney, fmtTime, fmtDateTime, pct, todayISO, monthStartISO, download } from "@/lib/api";
import { PageHeader, Kpi, Panel, Loading, ErrorState, Empty, StatusBadge } from "@/components/app/common";
import { FilterBar } from "@/components/app/inputs";

const COLORS = ["hsl(224 64% 33%)", "hsl(160 60% 38%)", "hsl(38 92% 50%)", "hsl(199 89% 48%)", "hsl(350 80% 55%)", "hsl(262 50% 50%)"];

export function AnnouncementsWidget() {
  const { data } = useFetch("/announcements");
  return (
    <Panel title="Announcements" testId="announcements-widget">
      {!data?.length ? <Empty message="No announcements." /> : (
        <ul className="space-y-3">
          {data.slice(0, 4).map((a) => (
            <li key={a.id} className="border-l-2 border-blue-800 pl-3" data-testid={`announcement-${a.id}`}>
              <div className="text-sm font-semibold text-slate-800">{a.title}</div>
              <div className="text-sm text-slate-600 line-clamp-3 whitespace-pre-wrap">{a.body}</div>
              <div className="mt-0.5 text-[11px] text-slate-400">{a.posted_by_name} · {fmtDateTime(a.created_at)}</div>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function AiSummary({ dashboard, filters }) {
  const [state, setState] = useState({ busy: false, bullets: null, msg: "" });
  const run = async () => {
    setState({ busy: true, bullets: null, msg: "" });
    try {
      const { data } = await api.post("/ai/summary", { dashboard, ...filters });
      setState({ busy: false, bullets: data.bullets, msg: data.fallback ? data.message : "" });
    } catch (e) { setState({ busy: false, bullets: [], msg: errMsg(e) }); }
  };
  return (
    <Panel title="AI summary" testId="ai-summary-panel" action={<Button size="sm" onClick={run} disabled={state.busy} data-testid="ai-summarize-button">{state.busy ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Sparkles className="mr-2 h-4 w-4" />}Summarize</Button>}>
      {state.bullets === null && !state.busy && <p className="text-sm text-slate-500">Get 3–5 insights from the numbers on this dashboard for the current filters.</p>}
      {state.busy && <Loading label="Reading the numbers…" />}
      {state.msg && <p className="text-sm text-amber-700" data-testid="ai-summary-error">{state.msg}</p>}
      {state.bullets?.length > 0 && (
        <>
          <ul className="list-disc space-y-1.5 pl-5 text-sm text-slate-700" data-testid="ai-summary-bullets">{state.bullets.map((b, i) => <li key={i}>{b}</li>)}</ul>
          <div className="mt-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400" data-testid="ai-generated-label">AI-generated</div>
        </>
      )}
    </Panel>
  );
}

const useFilters = (from) => useState({ from: from || monthStartISO(), to: todayISO(), department_id: "" });
const clean = (f) => Object.fromEntries(Object.entries(f).filter(([, v]) => v));

function HRDashboard() {
  const [filters, setFilters] = useFilters();
  const { data, loading, error } = useFetch("/analytics/hr", clean(filters));
  return (
    <>
      <PageHeader title="HR dashboard" subtitle="Live people-operations numbers, computed on the server."><FilterBar filters={filters} setFilters={setFilters} /></PageHeader>
      {loading && !data ? <Loading /> : error ? <ErrorState message={error} /> : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
            <Kpi label="Headcount" value={data.headcount} icon={Users} testId="kpi-headcount" />
            <Kpi label="Present today" value={data.today.present} icon={UserCheck} testId="kpi-present-today" />
            <Kpi label="On leave today" value={data.today.on_leave} icon={CalendarOff} testId="kpi-on-leave-today" />
            <Kpi label="Late today" value={data.today.late} icon={Timer} testId="kpi-late-today" />
            <Kpi label="Pending approvals" value={data.pending_approvals.total} icon={Inbox} hint={`${data.pending_approvals.leave} leave · ${data.pending_approvals.corrections} corrections`} testId="kpi-pending-approvals" />
            <Kpi label="Attendance rate" value={pct(data.attendance_rate)} icon={Percent} hint={`Late ${pct(data.late_pct)}`} testId="kpi-attendance-rate" />
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            <Panel title="Attendance trend" className="lg:col-span-2" testId="chart-attendance-trend">
              {!data.attendance_trend.length ? <Empty message="No attendance in this range yet." /> : (
                <ResponsiveContainer width="100%" height={240}>
                  <LineChart data={data.attendance_trend}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="date" tick={{ fontSize: 11 }} /><YAxis domain={[0, 100]} tick={{ fontSize: 11 }} unit="%" /><Tooltip /><Line type="monotone" dataKey="rate" stroke={COLORS[0]} strokeWidth={2} dot={false} /></LineChart>
                </ResponsiveContainer>
              )}
            </Panel>
            <AiSummary dashboard="hr" filters={clean(filters)} />
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            <Panel title="Absenteeism by department" testId="chart-absenteeism">
              {!data.absenteeism_by_dept.length ? <Empty /> : (
                <ResponsiveContainer width="100%" height={220}>
                  <BarChart data={data.absenteeism_by_dept}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="department" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} unit="%" /><Tooltip /><Bar dataKey="absenteeism_pct" fill={COLORS[4]} radius={[3, 3, 0, 0]} /></BarChart>
                </ResponsiveContainer>
              )}
            </Panel>
            <Panel title="Leave by type (approved days)" testId="chart-leave-by-type">
              {!data.leave_by_type.length ? <Empty message="No approved leave in range." /> : (
                <ResponsiveContainer width="100%" height={220}>
                  <PieChart><Pie data={data.leave_by_type} dataKey="days" nameKey="type" outerRadius={75} label>{data.leave_by_type.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}</Pie><Legend /><Tooltip /></PieChart>
                </ResponsiveContainer>
              )}
            </Panel>
            <Panel title="Top 5 late-comers" testId="top-late-list">
              {!data.top_late.length ? <Empty message="No late arrivals." /> : (
                <ol className="space-y-2">{data.top_late.map((t, i) => (
                  <li key={t.employee_id} className="flex items-center justify-between text-sm"><span><span className="mr-2 font-mono text-slate-400">{i + 1}</span>{t.name} <span className="text-xs text-slate-400">{t.code}</span></span><StatusBadge status="LATE" testId={`late-count-${t.code}`} /><span className="font-semibold">{t.late_count}</span></li>
                ))}</ol>
              )}
            </Panel>
          </div>
          <AnnouncementsWidget />
        </div>
      )}
    </>
  );
}

function AdminDashboard() {
  const [filters, setFilters] = useFilters(`${todayISO().slice(0, 4)}-01-01`);
  const { data, loading, error } = useFetch("/analytics/admin", clean(filters));
  return (
    <>
      <PageHeader title="Company dashboard" subtitle="Headcount, attrition, payroll and workforce mix."><FilterBar filters={filters} setFilters={setFilters} /></PageHeader>
      {loading && !data ? <Loading /> : error ? <ErrorState message={error} /> : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Kpi label="Headcount" value={data.headcount} icon={Users} testId="kpi-admin-headcount" />
            <Kpi label="Attrition YTD" value={pct(data.attrition_ytd.pct)} icon={TrendingDown} hint={`${data.attrition_ytd.exits} exits · avg ${data.attrition_ytd.avg_headcount}`} testId="kpi-attrition" />
            <Kpi label="Payroll cost (gross)" value={fmtMoney(data.payroll_cost.total_gross)} icon={Wallet} hint={`Net ${fmtMoney(data.payroll_cost.total_net)}`} testId="kpi-payroll-cost" />
            <Kpi label="Avg salary (gross)" value={fmtMoney(data.avg_salary)} icon={Banknote} testId="kpi-avg-salary" />
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            <Panel title="Headcount by department" testId="chart-headcount-dept">
              {!data.headcount_by_dept.length ? <Empty /> : (
                <ResponsiveContainer width="100%" height={220}><BarChart data={data.headcount_by_dept}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="department" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} /><Tooltip /><Bar dataKey="count" fill={COLORS[0]} radius={[3, 3, 0, 0]} /></BarChart></ResponsiveContainer>
              )}
            </Panel>
            <Panel title="Payroll cost by department" testId="chart-payroll-dept">
              {!data.payroll_cost_by_dept.length ? <Empty message="No payroll runs in range." /> : (
                <ResponsiveContainer width="100%" height={220}><BarChart data={data.payroll_cost_by_dept}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey="department" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} /><Tooltip formatter={(v) => fmtMoney(v)} /><Legend /><Bar dataKey="gross" fill={COLORS[0]} /><Bar dataKey="net" fill={COLORS[1]} /></BarChart></ResponsiveContainer>
              )}
            </Panel>
            <AiSummary dashboard="admin" filters={clean(filters)} />
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            {[["Gender", data.gender, "chart-gender"], ["Tenure", data.tenure, "chart-tenure"]].map(([t, rows, id]) => (
              <Panel key={t} title={t} testId={id}>
                {!rows.length ? <Empty /> : (
                  <ResponsiveContainer width="100%" height={200}><PieChart><Pie data={rows} dataKey="count" nameKey="label" innerRadius={45} outerRadius={75}>{rows.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}</Pie><Legend /><Tooltip /></PieChart></ResponsiveContainer>
                )}
              </Panel>
            ))}
            <Panel title="Recent activity" testId="audit-feed">
              {!data.audit_feed.length ? <Empty /> : (
                <ul className="space-y-2 text-sm">{data.audit_feed.map((a) => (
                  <li key={a.id} className="flex justify-between gap-2"><span className="truncate"><b className="font-medium">{a.action}</b> {a.entity_type}<span className="block text-xs text-slate-400 truncate">{a.actor_email}</span></span><span className="shrink-0 text-xs text-slate-400">{fmtDateTime(a.created_at)}</span></li>
                ))}</ul>
              )}
            </Panel>
          </div>
          <AnnouncementsWidget />
        </div>
      )}
    </>
  );
}

function CheckWidget({ today, reload }) {
  const [busy, setBusy] = useState(false);
  const act = async (kind) => {
    setBusy(true);
    try { const { data } = await api.post(`/attendance/${kind}`); toast.success(`${kind === "check-in" ? "Checked in" : "Checked out"} at ${fmtTime(data[kind === "check-in" ? "check_in" : "check_out"])}`); reload(); }
    catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <Panel title={`Today · ${today.date}`} testId="checkin-widget">
      <div className="flex flex-wrap items-center gap-4">
        <div className="text-sm"><div className="text-slate-500">Check-in</div><div className="text-xl font-bold font-heading" data-testid="today-check-in">{fmtTime(today.check_in)}</div></div>
        <div className="text-sm"><div className="text-slate-500">Check-out</div><div className="text-xl font-bold font-heading" data-testid="today-check-out">{fmtTime(today.check_out)}</div></div>
        {today.status && <StatusBadge status={today.status} testId="today-status" />}
        <div className="flex gap-2 sm:ml-auto">
          <Button onClick={() => act("check-in")} disabled={busy || !!today.check_in} data-testid="check-in-button"><LogIn className="mr-2 h-4 w-4" />Check in</Button>
          <Button variant="outline" onClick={() => act("check-out")} disabled={busy || !today.check_in || !!today.check_out} data-testid="check-out-button"><LogOut className="mr-2 h-4 w-4" />Check out</Button>
        </div>
      </div>
    </Panel>
  );
}

function EmployeeDashboard() {
  const { user } = useAuth();
  const { openAssistant } = useOutletContext();
  const { data, loading, error, reload } = useFetch("/analytics/me");
  if (loading && !data) return <Loading />;
  if (error) return <ErrorState message={error} />;
  const slip = data.last_payslip;
  return (
    <>
      <PageHeader title={`Hello, ${user.name.split(" ")[0]}`} subtitle="Your day, your hours, your leave and pay.">
        <Button variant="outline" onClick={openAssistant} data-testid="ask-my-assistant-button"><Sparkles className="mr-2 h-4 w-4" />Ask my assistant</Button>
      </PageHeader>
      <div className="space-y-4">
        <CheckWidget today={data.today} reload={reload} />
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="rounded-lg border bg-white p-4 shadow-sm" data-testid="kpi-hours-week">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">Hours this week</div>
            <div className="mt-2 text-2xl font-bold font-heading" data-testid="kpi-hours-week-value">{data.hours_this_week} <span className="text-sm font-normal text-slate-400">/ {data.target_hours} h</span></div>
            <Progress value={Math.min(100, (data.hours_this_week / data.target_hours) * 100)} className="mt-3 h-2" />
          </div>
          <Kpi label="Late this month" value={data.late_count_month} icon={Timer} testId="kpi-late-month" />
          <div className="rounded-lg border bg-white p-4 shadow-sm" data-testid="last-payslip-card">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">Last payslip</div>
            {slip ? (
              <>
                <div className="mt-2 text-2xl font-bold font-heading" data-testid="last-payslip-net">{fmtMoney(slip.net)}</div>
                <div className="flex items-center justify-between text-xs text-slate-500"><span>{slip.month} · net</span>
                  <button className="text-blue-800 hover:underline" onClick={() => download(`/payroll/payslips/${slip.id}/pdf`, `payslip-${slip.month}.pdf`)} data-testid="last-payslip-download">Download PDF</button></div>
              </>
            ) : <div className="mt-2 text-sm text-slate-500">No payslip yet.</div>}
          </div>
        </div>
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel title={`Leave balance · ${new Date().getFullYear()}`} testId="leave-balance-widget">
            <div className="grid grid-cols-2 gap-3">
              {data.leave_balance.map((b) => (
                <div key={b.leave_type_id} className="rounded-md border p-3" data-testid={`balance-${b.type.toLowerCase()}`}>
                  <div className="text-xs text-slate-500">{b.type}</div>
                  <div className="text-xl font-bold font-heading">{b.remaining ?? "∞"}<span className="text-xs font-normal text-slate-400">{b.quota !== null ? ` / ${b.quota}` : " unlimited"}</span></div>
                  {b.pending > 0 && <div className="text-[11px] text-amber-600">{b.pending} pending</div>}
                </div>
              ))}
            </div>
          </Panel>
          <AnnouncementsWidget />
        </div>
      </div>
    </>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  if (user.role === "ADMIN") return <AdminDashboard />;
  if (user.role === "HR") return <HRDashboard />;
  return <EmployeeDashboard />;
}
