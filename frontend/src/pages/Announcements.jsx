import { useState } from "react";
import { toast } from "sonner";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/context/AuthContext";
import { useFetch } from "@/hooks/useFetch";
import { api, errMsg, fmtDateTime } from "@/lib/api";
import { PageHeader, Panel, Loading, Empty, Field } from "@/components/app/common";

export default function Announcements() {
  const { user } = useAuth();
  const canPost = ["ADMIN", "HR"].includes(user.role);
  const { data, loading, reload } = useFetch("/announcements");
  const [f, setF] = useState({ title: "", body: "" });
  const post = async (e) => {
    e.preventDefault();
    try { await api.post("/announcements", f); toast.success("Announcement posted"); setF({ title: "", body: "" }); reload(); } catch (e2) { toast.error(errMsg(e2)); }
  };
  const del = async (id) => { try { await api.delete(`/announcements/${id}`); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <>
      <PageHeader title="Announcements" subtitle="Shown on every dashboard." />
      {canPost && (
        <Panel title="Post an announcement" className="mb-4" testId="post-announcement-panel">
          <form onSubmit={post} className="space-y-3">
            <Field label="Title"><Input required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} data-testid="announcement-title-input" /></Field>
            <Field label="Message"><Textarea required rows={3} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} data-testid="announcement-body-input" /></Field>
            <Button type="submit" data-testid="announcement-post-button">Post</Button>
          </form>
        </Panel>
      )}
      <Panel>
        {loading ? <Loading /> : !data?.length ? <Empty message="No announcements yet." /> : data.map((a) => (
          <article key={a.id} className="border-b py-3 last:border-0" data-testid={`announcement-item-${a.id}`}>
            <div className="flex items-start justify-between gap-2"><h3 className="font-semibold text-slate-900">{a.title}</h3>
              {canPost && (user.role === "ADMIN" || a.posted_by === user.id) && <Button size="icon" variant="ghost" onClick={() => del(a.id)} data-testid={`delete-announcement-${a.id}`}><Trash2 className="h-4 w-4 text-rose-600" /></Button>}</div>
            <p className="whitespace-pre-wrap text-sm text-slate-700">{a.body}</p>
            <div className="mt-1 text-xs text-slate-400">{a.posted_by_name} ({a.posted_by_role}) · {fmtDateTime(a.created_at)}</div>
          </article>
        ))}
      </Panel>
    </>
  );
}
