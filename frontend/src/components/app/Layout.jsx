import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { LayoutDashboard, Building2, Users, UserCog, Clock, CalendarCheck, FileClock, Wallet, Megaphone, ScrollText, UserCircle, Menu, LogOut, Sparkles, CalendarDays, Receipt } from "lucide-react";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";
import { NotificationBell } from "@/components/app/NotificationBell";
import { AssistantPanel } from "@/components/app/AssistantPanel";

const NAV = {
  ADMIN: [
    ["/", "Dashboard", LayoutDashboard], ["/organization", "Organization", Building2], ["/users", "Logins", UserCog],
    ["/employees", "Employees", Users], ["/attendance", "Attendance board", Clock], ["/leave/inbox", "Leave requests", CalendarCheck],
    ["/payroll", "Payroll", Wallet], ["/announcements", "Announcements", Megaphone], ["/audit", "Audit log", ScrollText],
  ],
  HR: [
    ["/", "Dashboard", LayoutDashboard], ["/employees", "Employees", Users], ["/attendance", "Attendance board", Clock],
    ["/attendance/corrections", "Corrections", FileClock], ["/leave/inbox", "Leave requests", CalendarCheck],
    ["/payroll", "Payroll", Wallet], ["/organization", "Organization", Building2], ["/announcements", "Announcements", Megaphone],
  ],
  EMPLOYEE: [
    ["/", "Dashboard", LayoutDashboard], ["/my/attendance", "My attendance", CalendarDays], ["/my/leave", "My leave", CalendarCheck],
    ["/my/payslips", "My payslips", Receipt], ["/announcements", "Announcements", Megaphone], ["/profile", "My profile", UserCircle],
  ],
};

function SideNav({ onNavigate }) {
  const { user, company, logout } = useAuth();
  const items = [...(NAV[user.role] || [])];
  if (user.role !== "EMPLOYEE") items.push(["/profile", "My profile", UserCircle]);
  return (
    <div className="flex h-full flex-col bg-slate-950 text-slate-300">
      <div className="px-5 py-5">
        <div className="font-heading text-lg font-extrabold text-white tracking-tight">HCM<span className="text-blue-400">Lite</span></div>
        <div className="mt-0.5 truncate text-xs text-slate-500" data-testid="sidebar-company">{company?.name}</div>
      </div>
      <nav className="flex-1 space-y-0.5 overflow-y-auto px-3" data-testid="sidebar-nav">
        {items.map(([to, label, Icon]) => (
          <NavLink key={to} to={to} end={to === "/"} onClick={onNavigate} data-testid={`nav-${label.toLowerCase().replace(/\s+/g, "-")}`}
            className={({ isActive }) => `flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors ${isActive ? "bg-blue-900/60 text-white" : "hover:bg-slate-800/70 hover:text-white"}`}>
            <Icon className="h-4 w-4" />{label}
          </NavLink>
        ))}
      </nav>
      <div className="border-t border-slate-800 p-4">
        <div className="truncate text-sm font-medium text-white" data-testid="sidebar-user-name">{user.name}</div>
        <div className="mb-3 truncate text-xs text-slate-500"><span data-testid="sidebar-user-role">{user.role}</span> · {user.email}</div>
        <Button variant="outline" size="sm" className="w-full border-slate-700 bg-transparent text-slate-300 hover:bg-slate-800 hover:text-white" onClick={logout} data-testid="logout-button">
          <LogOut className="mr-2 h-4 w-4" />Sign out
        </Button>
      </div>
    </div>
  );
}

export default function Layout() {
  const [mobile, setMobile] = useState(false);
  const [ai, setAi] = useState(false);
  return (
    <div className="flex min-h-screen bg-background">
      <aside className="hidden w-60 shrink-0 md:block"><div className="fixed inset-y-0 w-60"><SideNav /></div></aside>
      <Sheet open={mobile} onOpenChange={setMobile}>
        <SheetContent side="left" className="w-64 border-0 p-0"><SideNav onNavigate={() => setMobile(false)} /></SheetContent>
      </Sheet>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b bg-white/90 px-4 backdrop-blur">
          <Button variant="ghost" size="icon" className="md:hidden" onClick={() => setMobile(true)} data-testid="mobile-menu-button"><Menu className="h-5 w-5" /></Button>
          <div className="flex-1" />
          <Button variant="outline" size="sm" onClick={() => setAi(true)} className="gap-2 border-blue-200 text-blue-900 hover:bg-blue-50" data-testid="open-assistant-button">
            <Sparkles className="h-4 w-4" /><span className="hidden sm:inline">Ask assistant</span>
          </Button>
          <NotificationBell />
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6 lg:p-8"><Outlet context={{ openAssistant: () => setAi(true) }} /></main>
      </div>
      <AssistantPanel open={ai} onOpenChange={setAi} />
    </div>
  );
}
