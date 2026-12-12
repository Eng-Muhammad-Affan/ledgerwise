import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Trash2, Plus, Pencil, Check, X } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Checkbox } from "@/components/ui/checkbox";
import { useAuth } from "@/context/AuthContext";
import { useFetch } from "@/hooks/useFetch";
import { api, errMsg } from "@/lib/api";
import { PageHeader, Panel, Loading, Empty, Field } from "@/components/app/common";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function CompanySettings({ canEdit }) {
  const { data, loading } = useFetch("/settings");
  const { refresh } = useAuth();
  const [f, setF] = useState(null);
  useEffect(() => { if (data) setF(data); }, [data]);
  if (loading || !f) return <Loading />;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    try {
      const num = (v) => (v === "" || v === null ? null : Number(v));
      await api.put("/settings", { ...f, grace_minutes: Number(f.grace_minutes), half_day_hours: Number(f.half_day_hours), office_lat: num(f.office_lat), office_lng: num(f.office_lng), office_radius_m: num(f.office_radius_m) });
      toast.success("Settings saved — applies to new records only"); refresh();
    } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <Panel title="Company & rules" testId="company-settings-panel">
      <fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Field label="Company name"><Input value={f.name} onChange={set("name")} data-testid="settings-name" /></Field>
        <Field label="Office start"><Input type="time" value={f.office_start} onChange={set("office_start")} data-testid="settings-office-start" /></Field>
        <Field label="Grace (minutes)"><Input type="number" value={f.grace_minutes} onChange={set("grace_minutes")} data-testid="settings-grace" /></Field>
        <Field label="Half day under (hours)"><Input type="number" step="0.5" value={f.half_day_hours} onChange={set("half_day_hours")} data-testid="settings-half-day" /></Field>
        <Field label="Timezone"><Input value={f.timezone} onChange={set("timezone")} data-testid="settings-timezone" /></Field>
        <Field label="Office radius (m)"><Input type="number" value={f.office_radius_m ?? ""} onChange={set("office_radius_m")} data-testid="settings-radius" /></Field>
        <Field label="Office latitude"><Input type="number" step="any" value={f.office_lat ?? ""} onChange={set("office_lat")} data-testid="settings-lat" /></Field>
        <Field label="Office longitude"><Input type="number" step="any" value={f.office_lng ?? ""} onChange={set("office_lng")} data-testid="settings-lng" /></Field>
        <Field label="Weekend">
          <div className="flex flex-wrap gap-3 pt-1">{DAYS.map((d) => (
            <label key={d} className="flex items-center gap-1.5 text-sm"><Checkbox checked={f.weekend.includes(d)} data-testid={`settings-weekend-${d}`}
              onCheckedChange={(c) => setF({ ...f, weekend: c ? [...f.weekend, d] : f.weekend.filter((x) => x !== d) })} />{d}</label>
          ))}</div>
        </Field>
      </fieldset>
      {canEdit ? <Button className="mt-5" onClick={save} data-testid="settings-save-button">Save settings</Button> : <p className="mt-4 text-xs text-slate-500">View only — only Admin can change company rules.</p>}
    </Panel>
  );
}

function ListEditor({ path, label, canEdit, columns, empty, toBody, testKey }) {
  const { data, loading, reload } = useFetch(`/${path}`);
  const [draft, setDraft] = useState(empty);
  const [edit, setEdit] = useState(null);
  const call = async (fn, ok) => { try { await fn(); toast.success(ok); reload(); } catch (e) { toast.error(errMsg(e)); } };
  const add = () => call(async () => { await api.post(`/${path}`, toBody(draft)); setDraft(empty); }, `${label} added`);
  const save = () => call(async () => { await api.put(`/${path}/${edit.id}`, toBody(edit)); setEdit(null); }, `${label} updated`);
  const del = (id) => call(() => api.delete(`/${path}/${id}`), `${label} deleted`);
  const inputs = (obj, setObj, prefix) => columns.map((c) => c.type === "bool"
    ? <label key={c.key} className="flex items-center gap-2 text-sm"><Switch checked={!!obj[c.key]} onCheckedChange={(v) => setObj({ ...obj, [c.key]: v })} data-testid={`${prefix}-${c.key}`} />{c.label}</label>
    : <Input key={c.key} type={c.type || "text"} placeholder={c.label} value={obj[c.key] ?? ""} onChange={(e) => setObj({ ...obj, [c.key]: e.target.value })} className="sm:max-w-xs" data-testid={`${prefix}-${c.key}`} />);
  return (
    <Panel title={label + "s"} testId={`${testKey}-panel`}>
      {canEdit && (
        <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-center">
          {inputs(draft, setDraft, `${testKey}-new`)}
          <Button onClick={add} data-testid={`${testKey}-add-button`}><Plus className="mr-1 h-4 w-4" />Add</Button>
        </div>
      )}
      {loading ? <Loading /> : !data?.length ? <Empty message={`No ${label.toLowerCase()}s yet.`} /> : (
        <div className="divide-y rounded-md border">
          {data.map((row) => (
            <div key={row.id} className="flex flex-col gap-2 px-3 py-2 text-sm sm:flex-row sm:items-center" data-testid={`${testKey}-row`}>
              {edit?.id === row.id ? (
                <>{inputs(edit, setEdit, `${testKey}-edit`)}
                  <div className="flex gap-1 sm:ml-auto"><Button size="icon" variant="ghost" onClick={save} data-testid={`${testKey}-save`}><Check className="h-4 w-4" /></Button><Button size="icon" variant="ghost" onClick={() => setEdit(null)}><X className="h-4 w-4" /></Button></div></>
              ) : (
                <>
                  <div className="flex flex-1 flex-wrap gap-x-6">{columns.map((c) => <span key={c.key} className={c.key === columns[0].key ? "font-medium text-slate-800" : "text-slate-500"}>{c.render ? c.render(row) : row[c.key]}</span>)}</div>
                  {canEdit && <div className="flex gap-1"><Button size="icon" variant="ghost" onClick={() => setEdit(row)} data-testid={`${testKey}-edit-button`}><Pencil className="h-4 w-4" /></Button><Button size="icon" variant="ghost" onClick={() => del(row.id)} data-testid={`${testKey}-delete-button`}><Trash2 className="h-4 w-4 text-rose-600" /></Button></div>}
                </>
              )}
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

export default function Organization() {
  const { user } = useAuth();
  const canEdit = user.role === "ADMIN";
  const nameCol = [{ key: "name", label: "Name" }];
  return (
    <>
      <PageHeader title="Organization" subtitle={canEdit ? "Company rules, structure, leave policy and holidays." : "Read-only view of company setup."} />
      <Tabs defaultValue="company">
        <TabsList className="mb-4 flex h-auto flex-wrap justify-start">
          {["company", "departments", "designations", "leave-types", "holidays"].map((t) => <TabsTrigger key={t} value={t} className="capitalize" data-testid={`org-tab-${t}`}>{t.replace("-", " ")}</TabsTrigger>)}
        </TabsList>
        <TabsContent value="company"><CompanySettings canEdit={canEdit} /></TabsContent>
        <TabsContent value="departments"><ListEditor path="departments" label="Department" testKey="department" canEdit={canEdit} columns={nameCol} empty={{ name: "" }} toBody={(o) => ({ name: o.name })} /></TabsContent>
        <TabsContent value="designations"><ListEditor path="designations" label="Designation" testKey="designation" canEdit={canEdit} columns={nameCol} empty={{ name: "" }} toBody={(o) => ({ name: o.name })} /></TabsContent>
        <TabsContent value="leave-types">
          <ListEditor path="leave-types" label="Leave type" testKey="leave-type" canEdit={canEdit} empty={{ name: "", quota: "", is_paid: true }}
            columns={[{ key: "name", label: "Name" }, { key: "quota", label: "Quota (blank = unlimited)", type: "number", render: (r) => (r.quota === null ? "Unlimited" : `${r.quota} days/yr`) }, { key: "is_paid", label: "Paid", type: "bool", render: (r) => (r.is_paid ? "Paid" : "Unpaid") }]}
            toBody={(o) => ({ name: o.name, quota: o.quota === "" || o.quota === null ? null : Number(o.quota), is_paid: !!o.is_paid })} />
        </TabsContent>
        <TabsContent value="holidays">
          <ListEditor path="holidays" label="Holiday" testKey="holiday" canEdit={canEdit} empty={{ date: "", name: "" }}
            columns={[{ key: "date", label: "Date", type: "date" }, { key: "name", label: "Name" }]} toBody={(o) => ({ date: o.date, name: o.name })} />
        </TabsContent>
      </Tabs>
    </>
  );
}
