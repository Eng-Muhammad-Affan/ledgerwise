import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { useFetch } from "@/hooks/useFetch";

const NONE = "__all__";

export function SimpleSelect({ value, onChange, options, placeholder = "Select", allLabel, testId, className }) {
  return (
    <Select value={value ? String(value) : allLabel ? NONE : undefined} onValueChange={(v) => onChange(v === NONE ? "" : v)}>
      <SelectTrigger className={className || "w-full sm:w-48 bg-white"} data-testid={testId}><SelectValue placeholder={placeholder} /></SelectTrigger>
      <SelectContent>
        {allLabel && <SelectItem value={NONE}>{allLabel}</SelectItem>}
        {options.map((o) => <SelectItem key={o.value} value={String(o.value)} data-testid={`${testId}-opt-${o.label}`}>{o.label}</SelectItem>)}
      </SelectContent>
    </Select>
  );
}

export function useDepartments() {
  const { data } = useFetch("/departments");
  return (data || []).map((d) => ({ value: d.id, label: d.name }));
}

export function DeptSelect({ value, onChange, testId = "dept-filter" }) {
  const opts = useDepartments();
  return <SimpleSelect value={value} onChange={onChange} options={opts} allLabel="All departments" testId={testId} />;
}

export function FilterBar({ filters, setFilters, showDept = true }) {
  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="filter-bar">
      <Input type="date" value={filters.from} onChange={(e) => setFilters({ ...filters, from: e.target.value })} className="w-40 bg-white" data-testid="filter-from" />
      <span className="text-slate-400 text-sm">to</span>
      <Input type="date" value={filters.to} onChange={(e) => setFilters({ ...filters, to: e.target.value })} className="w-40 bg-white" data-testid="filter-to" />
      {showDept && <DeptSelect value={filters.department_id} onChange={(v) => setFilters({ ...filters, department_id: v })} />}
    </div>
  );
}
