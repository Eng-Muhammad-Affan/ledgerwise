import { useState } from "react";
import { toast } from "sonner";
import { KeyRound, UserPlus, Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { useFetch } from "@/hooks/useFetch";
import { api, errMsg, fmtDateTime } from "@/lib/api";
import { PageHeader, Panel, Loading, Empty, Field } from "@/components/app/common";

export function TempPasswordDialog({ info, onClose }) {
  return (
    <Dialog open={!!info} onOpenChange={(o) => !o && onClose()}>
      <DialogContent data-testid="temp-password-dialog">
        <DialogHeader><DialogTitle>Temporary password</DialogTitle><DialogDescription>Share it securely. It is shown only once; the user must change it at first sign-in.</DialogDescription></DialogHeader>
        {info && (
          <div className="space-y-2 text-sm">
            <div>Login: <b data-testid="temp-password-email">{info.email}</b></div>
            <div className="flex items-center gap-2 rounded-md border bg-slate-50 p-3 font-mono text-base" data-testid="temp-password-value">{info.password}
              <Button size="icon" variant="ghost" className="ml-auto" onClick={() => { navigator.clipboard?.writeText(info.password); toast.success("Copied"); }}><Copy className="h-4 w-4" /></Button></div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

export default function UsersPage() {
  const { data, loading, reload } = useFetch("/users");
  const [f, setF] = useState({ name: "", email: "" });
  const [temp, setTemp] = useState(null);
  const create = async (e) => {
    e.preventDefault();
    try { const { data: r } = await api.post("/users", f); setTemp({ email: r.user.email, password: r.temp_password }); setF({ name: "", email: "" }); reload(); }
    catch (e2) { toast.error(errMsg(e2)); }
  };
  const toggle = async (u, v) => { try { await api.patch(`/users/${u.id}/active`, { is_active: v }); toast.success(v ? "Login activated" : "Login deactivated"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  const reset = async (u) => { try { const { data: r } = await api.post(`/users/${u.id}/reset-password`); setTemp({ email: u.email, password: r.temp_password }); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <>
      <PageHeader title="Logins" subtitle="Create HR logins; deactivate or reset any HR or employee login. Employee logins are created when HR registers an employee." />
      <Panel title="Create HR login" className="mb-4" testId="create-hr-panel">
        <form onSubmit={create} className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <Field label="Full name" className="flex-1"><Input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} data-testid="hr-name-input" /></Field>
          <Field label="Email" className="flex-1"><Input type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} data-testid="hr-email-input" /></Field>
          <Button type="submit" data-testid="create-hr-button"><UserPlus className="mr-2 h-4 w-4" />Create HR login</Button>
        </form>
      </Panel>
      <Panel title="All logins" testId="users-table">
        {loading ? <Loading /> : !data?.length ? <Empty /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="border-b text-left text-xs uppercase tracking-wider text-slate-500"><th className="py-2 pr-3">Name</th><th className="pr-3">Email</th><th className="pr-3">Role</th><th className="pr-3">Password</th><th className="pr-3">Created</th><th className="pr-3">Active</th><th /></tr></thead>
              <tbody>{data.map((u) => (
                <tr key={u.id} className="border-b last:border-0 hover:bg-slate-50" data-testid={`user-row-${u.email}`}>
                  <td className="py-2 pr-3 font-medium">{u.name}</td><td className="pr-3">{u.email}</td><td className="pr-3">{u.role}</td>
                  <td className="pr-3 text-xs">{u.must_change_password ? <span className="text-amber-600">temporary</span> : "set"}</td>
                  <td className="pr-3 text-xs text-slate-500">{fmtDateTime(u.created_at)}</td>
                  <td className="pr-3">{u.role !== "ADMIN" && <Switch checked={u.is_active} onCheckedChange={(v) => toggle(u, v)} data-testid={`user-active-toggle-${u.email}`} />}</td>
                  <td>{u.role !== "ADMIN" && <Button size="sm" variant="outline" onClick={() => reset(u)} data-testid={`user-reset-${u.email}`}><KeyRound className="mr-1 h-3.5 w-3.5" />Reset</Button>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Panel>
      <TempPasswordDialog info={temp} onClose={() => setTemp(null)} />
    </>
  );
}
