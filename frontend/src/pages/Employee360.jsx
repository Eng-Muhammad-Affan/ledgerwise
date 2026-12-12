import { useParams } from "react-router-dom";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useFetch } from "@/hooks/useFetch";
import { fmtMoney, download } from "@/lib/api";
import { PageHeader, Panel, Loading, ErrorState, Empty, StatusBadge } from "@/components/app/common";

const Row = ({ k, v }) => <div className="flex justify-between border-b py-2 text-sm last:border-0"><span className="text-slate-500">{k}</span><span className="font-medium text-right">{v || "—"}</span></div>;

export default function Employee360() {
  const { id } = useParams();
  const { data, loading, error } = useFetch(`/employees/${id}/360`);
  if (loading) return <Loading />;
  if (error) return <ErrorState message={error} />;
  const p = data.profile;
  return (
    <>
      <PageHeader title={`${p.first_name} ${p.last_name}`} subtitle={`${p.code} · ${p.designation || "No designation"} · ${p.department || "No department"}`}><StatusBadge status={p.status} /></PageHeader>
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Profile" testId="e360-profile">
          <Row k="Email" v={p.email} /><Row k="Phone" v={p.phone} /><Row k="Address" v={p.address} /><Row k="Joined" v={p.join_date} /><Row k="Exit date" v={p.leave_date} /><Row k="Gender" v={p.gender} />
          {data.salary && <><Row k="Basic" v={fmtMoney(data.salary.basic)} /><Row k="HRA / Medical" v={`${fmtMoney(data.salary.hra)} / ${fmtMoney(data.salary.medical)}`} /><Row k="Gross" v={fmtMoney(data.salary.basic * 1.5)} /></>}
        </Panel>
        <div className="lg:col-span-2">
          <Tabs defaultValue="attendance">
            <TabsList><TabsTrigger value="attendance" data-testid="e360-tab-attendance">Attendance</TabsTrigger><TabsTrigger value="leave" data-testid="e360-tab-leave">Leave</TabsTrigger><TabsTrigger value="payroll" data-testid="e360-tab-payroll">Payroll</TabsTrigger></TabsList>
            <TabsContent value="attendance">
              <Panel title={`Last 60 days (${data.attendance.from} → ${data.attendance.to})`} testId="e360-attendance">
                <div className="mb-3 flex flex-wrap gap-2">{Object.entries(data.attendance.counts).map(([k, v]) => <span key={k} className="flex items-center gap-1 text-sm"><StatusBadge status={k} />{v}</span>)}</div>
                {!data.attendance.days.length ? <Empty /> : <div className="grid grid-cols-2 gap-1 sm:grid-cols-3">{data.attendance.days.map((d) => <div key={d.date} className="flex items-center justify-between rounded border px-2 py-1 text-xs"><span className="font-mono">{d.date}</span><StatusBadge status={d.status} /></div>)}</div>}
              </Panel>
            </TabsContent>
            <TabsContent value="leave">
              <Panel title="Balances & requests" testId="e360-leave">
                <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-4">{data.leave.balances.map((b) => <div key={b.leave_type_id} className="rounded border p-2 text-sm"><div className="text-xs text-slate-500">{b.type}</div><b>{b.remaining ?? "∞"}</b>{b.quota !== null && <span className="text-xs text-slate-400"> / {b.quota}</span>}</div>)}</div>
                {!data.leave.requests.length ? <Empty message="No leave requests." /> : data.leave.requests.map((l) => <div key={l.id} className="flex items-center justify-between border-b py-2 text-sm"><span>{l.type} · {l.start_date} → {l.end_date} ({l.days}d)</span><StatusBadge status={l.status} /></div>)}
              </Panel>
            </TabsContent>
            <TabsContent value="payroll">
              <Panel title="Payslips" testId="e360-payroll">
                {!data.payroll.length ? <Empty message="No payslips." /> : data.payroll.map((s) => (
                  <div key={s.id} className="flex flex-wrap items-center justify-between gap-2 border-b py-2 text-sm"><span className="font-mono">{s.month}{s.is_correction && " (corr.)"}</span><span>Net <b>{fmtMoney(s.net)}</b></span><StatusBadge status={s.status} />
                    <button className="text-blue-800 hover:underline" onClick={() => download(`/payroll/payslips/${s.id}/pdf`, `payslip-${s.code}-${s.month}.pdf`)} data-testid={`e360-payslip-download-${s.month}`}>PDF</button></div>
                ))}
              </Panel>
            </TabsContent>
          </Tabs>
        </div>
      </div>
    </>
  );
}
