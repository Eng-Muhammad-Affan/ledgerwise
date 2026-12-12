import { useEffect, useState } from "react";
import { Bell } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Button } from "@/components/ui/button";
import { api, fmtDateTime } from "@/lib/api";

const text = (n) => {
  const p = n.payload || {};
  if (n.type === "LEAVE_DECISION") return `Your leave ${p.start} → ${p.end} was ${String(p.decision).toLowerCase()}${p.comment ? `: "${p.comment}"` : ""}`;
  if (n.type === "PAYSLIP_READY") return `Your payslip for ${p.month} is ready to download`;
  if (n.type === "LEAVE_CANCELLED") return `${p.employee} cancelled approved leave ${p.start} → ${p.end} (${p.days} day(s) returned)`;
  if (n.type === "CORRECTION_DECISION") return `Attendance correction for ${p.date} was ${String(p.decision).toLowerCase()}`;
  return n.type;
};

export function NotificationBell() {
  const [data, setData] = useState({ items: [], unread: 0 });
  const load = () => api.get("/notifications").then((r) => setData(r.data)).catch(() => {});
  useEffect(() => { load(); const t = setInterval(load, 30000); return () => clearInterval(t); }, []);
  const markAll = async () => { await api.post("/notifications/read-all"); load(); };
  const markOne = async (id) => { await api.patch(`/notifications/${id}/read`); load(); };
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon" className="relative" data-testid="notification-bell">
          <Bell className="h-5 w-5" />
          {data.unread > 0 && <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-600 px-1 text-[10px] font-bold text-white" data-testid="notification-unread-count">{data.unread}</span>}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 p-0">
        <div className="flex items-center justify-between border-b px-3 py-2">
          <span className="text-sm font-semibold">Notifications</span>
          <button className="text-xs text-blue-800 hover:underline" onClick={markAll} data-testid="notifications-mark-all">Mark all read</button>
        </div>
        <div className="max-h-80 overflow-y-auto" data-testid="notification-list">
          {data.items.length === 0 && <p className="p-4 text-sm text-slate-500">No notifications yet.</p>}
          {data.items.map((n) => (
            <button key={n.id} onClick={() => markOne(n.id)} className={`block w-full border-b px-3 py-2 text-left text-sm hover:bg-slate-50 ${n.is_read ? "text-slate-500" : "bg-blue-50/50 text-slate-800"}`} data-testid={`notification-${n.id}`}>
              <div>{text(n)}</div>
              <div className="mt-0.5 text-[11px] text-slate-400">{fmtDateTime(n.created_at)}</div>
            </button>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}
