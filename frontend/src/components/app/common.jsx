import { Loader2, AlertCircle, Inbox, ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const STATUS = {
  PRESENT: "bg-emerald-50 text-emerald-700 border-emerald-200",
  APPROVED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  FINALIZED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  ACTIVE: "bg-emerald-50 text-emerald-700 border-emerald-200",
  LATE: "bg-amber-50 text-amber-700 border-amber-200",
  PENDING: "bg-amber-50 text-amber-700 border-amber-200",
  DRAFT: "bg-amber-50 text-amber-700 border-amber-200",
  PROBATION: "bg-amber-50 text-amber-700 border-amber-200",
  HALF_DAY: "bg-orange-50 text-orange-700 border-orange-200",
  MISSING_CHECKOUT: "bg-violet-50 text-violet-700 border-violet-200",
  ABSENT: "bg-rose-50 text-rose-700 border-rose-200",
  REJECTED: "bg-slate-100 text-slate-700 border-slate-300",
  CANCELLED: "bg-slate-100 text-slate-500 border-slate-300",
  INACTIVE: "bg-slate-100 text-slate-500 border-slate-300",
  EXITED: "bg-slate-100 text-slate-500 border-slate-300",
  ON_LEAVE: "bg-sky-50 text-sky-700 border-sky-200",
  NOT_IN: "bg-slate-50 text-slate-500 border-slate-200",
};

export const statusLabel = (s) => (s === "NOT_IN" ? "Not in yet" : (s || "").replace(/_/g, " ").toLowerCase());

export function StatusBadge({ status, testId }) {
  return (
    <span data-testid={testId || `status-${(status || "").toLowerCase()}`}
      className={cn("inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium capitalize whitespace-nowrap", STATUS[status] || "bg-slate-50 text-slate-600 border-slate-200")}>
      {statusLabel(status)}
    </span>
  );
}

export function PageHeader({ title, subtitle, children }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between fade-up">
      <div>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900" data-testid="page-title">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function Loading({ label = "Loading…" }) {
  return <div className="flex items-center gap-2 py-10 justify-center text-sm text-slate-500" data-testid="loading-state"><Loader2 className="h-4 w-4 animate-spin" />{label}</div>;
}

export function ErrorState({ message }) {
  return <div className="flex items-center gap-2 rounded-md border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700" data-testid="error-state"><AlertCircle className="h-4 w-4" />{message}</div>;
}

export function Empty({ message = "Nothing here yet." }) {
  return <div className="flex flex-col items-center gap-2 py-10 text-sm text-slate-500" data-testid="empty-state"><Inbox className="h-6 w-6 text-slate-300" />{message}</div>;
}

export function Panel({ title, action, children, className, testId }) {
  return (
    <section className={cn("rounded-lg border bg-white shadow-sm fade-up", className)} data-testid={testId}>
      {title && (
        <div className="flex items-center justify-between border-b px-4 py-3">
          <h3 className="text-sm font-semibold text-slate-800">{title}</h3>
          {action}
        </div>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Kpi({ label, value, icon: Icon, hint, testId }) {
  return (
    <div className="rounded-lg border bg-white p-4 shadow-sm fade-up" data-testid={testId}>
      <div className="flex items-start justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</span>
        {Icon && <Icon className="h-4 w-4 text-slate-400" />}
      </div>
      <div className="mt-2 text-2xl sm:text-3xl font-bold text-slate-900 font-heading" data-testid={testId ? `${testId}-value` : undefined}>{value ?? "—"}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export function Pager({ page, pageSize, total, onPage }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="flex items-center justify-between pt-3 text-sm text-slate-500">
      <span data-testid="pager-info">{total} total · page {page} of {pages}</span>
      <div className="flex gap-1">
        <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)} data-testid="pager-prev"><ChevronLeft className="h-4 w-4" /></Button>
        <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)} data-testid="pager-next"><ChevronRight className="h-4 w-4" /></Button>
      </div>
    </div>
  );
}

export function Field({ label, children, className }) {
  return (
    <label className={cn("flex flex-col gap-1.5", className)}>
      <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</span>
      {children}
    </label>
  );
}
