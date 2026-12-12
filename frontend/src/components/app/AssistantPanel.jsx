import { useEffect, useRef, useState } from "react";
import { Sparkles, Send, Loader2 } from "lucide-react";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api, errMsg } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

const SUGGEST = {
  ADMIN: ["How many active employees do we have?", "What is this month's payroll cost?", "What is the late arrival rule?"],
  HR: ["Who is on leave this week?", "Who came late most often this month?", "What is this month's attendance rate?"],
  EMPLOYEE: ["How many sick leaves do I have left this year?", "How is my net pay calculated?", "Show my last payslip"],
};

export function AssistantPanel({ open, onOpenChange }) {
  const { user } = useAuth();
  const [msgs, setMsgs] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, busy]);

  const send = async (text) => {
    const q = (text ?? input).trim();
    if (!q || busy) return;
    setInput("");
    const history = msgs.filter((m) => !m.error).map(({ role, content }) => ({ role, content }));
    setMsgs((m) => [...m, { role: "user", content: q }]);
    setBusy(true);
    try {
      const { data } = await api.post("/ai/chat", { message: q, history });
      setMsgs((m) => [...m, { role: "assistant", content: data.answer, ai: !data.fallback, error: data.fallback }]);
    } catch (e) {
      setMsgs((m) => [...m, { role: "assistant", content: errMsg(e), error: true }]);
    } finally { setBusy(false); }
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="flex w-full flex-col gap-0 p-0 sm:max-w-md" data-testid="assistant-panel">
        <SheetHeader className="border-b px-4 py-3 text-left">
          <SheetTitle className="flex items-center gap-2 font-heading"><Sparkles className="h-4 w-4 text-blue-800" />HCM Assistant</SheetTitle>
          <p className="text-xs text-slate-500">Answers come from live company data, limited to what your role may see.</p>
        </SheetHeader>
        <div className="flex-1 space-y-3 overflow-y-auto p-4" data-testid="assistant-messages">
          {msgs.length === 0 && (
            <div className="space-y-2">
              <p className="text-sm text-slate-500">Try asking:</p>
              {(SUGGEST[user?.role] || []).map((s) => (
                <button key={s} onClick={() => send(s)} className="block w-full rounded-md border bg-slate-50 px-3 py-2 text-left text-sm hover:bg-slate-100" data-testid="assistant-suggestion">{s}</button>
              ))}
            </div>
          )}
          {msgs.map((m, i) => (
            <div key={i} className={m.role === "user" ? "ml-8 rounded-lg bg-blue-900 px-3 py-2 text-sm text-white" : `mr-4 rounded-lg border px-3 py-2 text-sm ${m.error ? "border-amber-200 bg-amber-50 text-amber-800" : "bg-white text-slate-800"}`} data-testid={`assistant-msg-${m.role}`}>
              <div className="whitespace-pre-wrap">{m.content}</div>
              {m.ai && <div className="mt-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-400" data-testid="ai-generated-label">AI-generated</div>}
            </div>
          ))}
          {busy && <div className="flex items-center gap-2 text-sm text-slate-500" data-testid="assistant-thinking"><Loader2 className="h-4 w-4 animate-spin" />Looking up your data…</div>}
          <div ref={end} />
        </div>
        <form className="flex gap-2 border-t p-3" onSubmit={(e) => { e.preventDefault(); send(); }}>
          <Textarea rows={2} value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask about headcount, attendance, leave, payroll or policy…"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} className="resize-none" data-testid="assistant-input" />
          <Button type="submit" disabled={busy || !input.trim()} data-testid="assistant-send"><Send className="h-4 w-4" /></Button>
        </form>
      </SheetContent>
    </Sheet>
  );
}
