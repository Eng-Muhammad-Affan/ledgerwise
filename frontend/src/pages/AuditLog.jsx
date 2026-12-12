import { Fragment, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { fmtDateTime } from "@/lib/api";
import { PageHeader, Panel, Loading, Empty, ErrorState, Pager } from "@/components/app/common";
import { SimpleSelect } from "@/components/app/inputs";

const ENTITIES = ["user", "employee", "employee_profile", "settings", "departments", "designations", "leave_types", "holidays", "attendance", "attendance_correction", "leave_request", "salary_structure", "payroll_run", "payroll_correction_run", "announcement", "company"];

export default function AuditLog() {
  const [filters, setFilters] = useState({ entity_type: "", page: 1, page_size: 25 });
  const { data, loading, error } = useFetch("/audit-logs", Object.fromEntries(Object.entries(filters).filter(([, v]) => v)));
  const [open, setOpen] = useState(null);
  return (
    <>
      <PageHeader title="Audit log" subtitle="Read-only. Credentials are redacted before anything is written.">
        <SimpleSelect value={filters.entity_type} onChange={(v) => setFilters({ ...filters, entity_type: v, page: 1 })} allLabel="All entities" options={ENTITIES.map((e) => ({ value: e, label: e }))} testId="audit-entity-filter" />
      </PageHeader>
      <Panel>
        {loading && !data ? <Loading /> : error ? <ErrorState message={error} /> : !data.items.length ? <Empty /> : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="audit-table">
                <thead><tr className="border-b text-left text-xs uppercase tracking-wider text-slate-500"><th className="py-2 pr-3">When</th><th className="pr-3">Actor</th><th className="pr-3">Action</th><th className="pr-3">Entity</th><th className="pr-3">IP</th><th>Details</th></tr></thead>
                <tbody>{data.items.map((a) => (
                  <Fragment key={a.id}>
                    <tr className="border-b hover:bg-slate-50" data-testid={`audit-row-${a.id}`}>
                      <td className="py-2 pr-3 whitespace-nowrap text-xs">{fmtDateTime(a.created_at)}</td><td className="pr-3">{a.actor_email}</td><td className="pr-3 font-medium">{a.action}</td>
                      <td className="pr-3">{a.entity_type}<span className="block font-mono text-[10px] text-slate-400">{a.entity_id}</span></td><td className="pr-3 text-xs" title={a.user_agent}>{a.ip}</td>
                      <td><button className="text-xs text-blue-800 hover:underline" onClick={() => setOpen(open === a.id ? null : a.id)} data-testid={`audit-toggle-${a.id}`}>{open === a.id ? "Hide" : "View"}</button></td>
                    </tr>
                    {open === a.id && (
                      <tr className="border-b bg-slate-50"><td colSpan={6} className="p-3">
                        <div className="grid gap-3 md:grid-cols-2" data-testid="audit-detail">
                          {[["Before", a.before_json], ["After", a.after_json]].map(([k, v]) => (
                            <div key={k}><div className="mb-1 text-xs font-semibold uppercase text-slate-500">{k}</div><pre className="max-h-64 overflow-auto rounded border bg-white p-2 font-mono text-[11px]">{v ? JSON.stringify(v, null, 2) : "—"}</pre></div>
                          ))}
                        </div>
                        <div className="mt-2 text-[11px] text-slate-400">User agent: {a.user_agent}</div>
                      </td></tr>
                    )}
                  </Fragment>
                ))}</tbody>
              </table>
            </div>
            <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={(p) => setFilters({ ...filters, page: p })} />
          </>
        )}
      </Panel>
    </>
  );
}
