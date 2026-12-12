import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/app/common";
import { api, errMsg } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

function Shell({ title, subtitle, children }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden flex-col justify-between bg-slate-950 p-12 text-slate-300 lg:flex">
        <div className="font-heading text-2xl font-extrabold text-white">HCM<span className="text-blue-400">Lite</span></div>
        <div>
          <p className="font-heading text-4xl font-extrabold leading-tight text-white">People, time and pay —<br />in one calm workspace.</p>
          <p className="mt-4 max-w-md text-sm text-slate-400">Attendance, leave, payroll and dashboards built from what actually happens in your company, with an assistant that answers from the same numbers.</p>
        </div>
        <div className="text-xs text-slate-600">Timezone Asia/Karachi · Currency PKR</div>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm fade-up">
          <h1 className="text-3xl font-extrabold tracking-tight text-slate-900">{title}</h1>
          <p className="mt-1 mb-6 text-sm text-slate-500">{subtitle}</p>
          {children}
        </div>
      </div>
    </div>
  );
}

export function LoginPage() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ email: "", password: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { api.get("/setup/status").then((r) => r.data.needs_setup && nav("/setup")).catch(() => {}); }, [nav]);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError("");
    try { await login(f.email, f.password); nav("/"); } catch (e2) { setError(errMsg(e2)); } finally { setBusy(false); }
  };
  return (
    <Shell title="Sign in" subtitle="Use the login your administrator or HR gave you.">
      <form onSubmit={submit} className="space-y-4" data-testid="login-form">
        <Field label="Email"><Input type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} data-testid="login-email-input" /></Field>
        <Field label="Password"><Input type="password" required value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} data-testid="login-password-input" /></Field>
        {error && <p className="text-sm text-rose-600" data-testid="login-error">{error}</p>}
        <Button type="submit" className="w-full" disabled={busy} data-testid="login-submit-button">{busy ? "Signing in…" : "Sign in"}</Button>
      </form>
    </Shell>
  );
}

export function SetupPage() {
  const nav = useNavigate();
  const [f, setF] = useState({ company_name: "", name: "Administrator", email: "", password: "" });
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault(); setBusy(true);
    try { await api.post("/setup", f); toast.success("Company created. Sign in — you'll be asked to change your password."); nav("/login"); }
    catch (e2) { toast.error(errMsg(e2)); } finally { setBusy(false); }
  };
  return (
    <Shell title="First-run setup" subtitle="Create your company and the first Admin account.">
      <form onSubmit={submit} className="space-y-4" data-testid="setup-form">
        <Field label="Company name"><Input required value={f.company_name} onChange={(e) => setF({ ...f, company_name: e.target.value })} data-testid="setup-company-input" /></Field>
        <Field label="Admin name"><Input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} data-testid="setup-name-input" /></Field>
        <Field label="Admin email"><Input type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} data-testid="setup-email-input" /></Field>
        <Field label="Password (min 8)"><Input type="password" minLength={8} required value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} data-testid="setup-password-input" /></Field>
        <Button type="submit" className="w-full" disabled={busy} data-testid="setup-submit-button">Create company</Button>
      </form>
    </Shell>
  );
}

export function ChangePasswordForm({ onDone, forced }) {
  const [f, setF] = useState({ current_password: "", new_password: "", confirm: "" });
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    if (f.new_password !== f.confirm) return toast.error("Passwords do not match");
    setBusy(true);
    try { await api.post("/auth/change-password", { current_password: f.current_password, new_password: f.new_password }); toast.success("Password changed"); setF({ current_password: "", new_password: "", confirm: "" }); onDone?.(); }
    catch (e2) { toast.error(errMsg(e2)); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={submit} className="space-y-4" data-testid="change-password-form">
      <Field label={forced ? "Temporary password" : "Current password"}><Input type="password" required value={f.current_password} onChange={(e) => setF({ ...f, current_password: e.target.value })} data-testid="current-password-input" /></Field>
      <Field label="New password (min 8)"><Input type="password" minLength={8} required value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} data-testid="new-password-input" /></Field>
      <Field label="Confirm new password"><Input type="password" minLength={8} required value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} data-testid="confirm-password-input" /></Field>
      <Button type="submit" className="w-full" disabled={busy} data-testid="change-password-submit">Change password</Button>
    </form>
  );
}

export function ForcedChangePage() {
  const { refresh, logout, user } = useAuth();
  return (
    <Shell title="Set a new password" subtitle={`Welcome ${user?.name}. You must replace your temporary password before continuing.`}>
      <ChangePasswordForm forced onDone={refresh} />
      <button className="mt-4 text-sm text-slate-500 hover:underline" onClick={logout} data-testid="forced-change-logout">Sign out</button>
    </Shell>
  );
}
