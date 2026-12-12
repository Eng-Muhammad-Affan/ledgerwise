import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/context/AuthContext";
import { api, errMsg } from "@/lib/api";
import { PageHeader, Panel, Field } from "@/components/app/common";
import { ChangePasswordForm } from "@/pages/Auth";

export default function Profile() {
  const { user, employee, refresh } = useAuth();
  const [f, setF] = useState({ phone: "", address: "" });
  useEffect(() => { if (employee) setF({ phone: employee.phone || "", address: employee.address || "" }); }, [employee]);
  const save = async (e) => {
    e.preventDefault();
    try { await api.patch("/me/profile", f); toast.success("Profile updated"); refresh(); } catch (e2) { toast.error(errMsg(e2)); }
  };
  return (
    <>
      <PageHeader title="My profile" subtitle={`${user.name} · ${user.email} · ${user.role}`} />
      <div className="grid gap-4 lg:grid-cols-2">
        {employee && (
          <Panel title="Contact details" testId="profile-contact-panel">
            <div className="mb-4 grid grid-cols-2 gap-2 text-sm text-slate-600"><span>Code: <b>{employee.code}</b></span><span>Joined: <b>{employee.join_date}</b></span></div>
            <form onSubmit={save} className="space-y-3">
              <Field label="Phone"><Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} data-testid="profile-phone-input" /></Field>
              <Field label="Address"><Input value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} data-testid="profile-address-input" /></Field>
              <p className="text-xs text-slate-500">Only phone and address can be changed here. Ask HR for other changes.</p>
              <Button type="submit" data-testid="profile-save-button">Save</Button>
            </form>
          </Panel>
        )}
        <Panel title="Change password" testId="profile-password-panel"><ChangePasswordForm /></Panel>
      </div>
    </>
  );
}
