import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Toaster } from "@/components/ui/sonner";
import { AuthProvider, useAuth } from "@/context/AuthContext";
import Layout from "@/components/app/Layout";
import { Loading } from "@/components/app/common";
import { LoginPage, SetupPage, ForcedChangePage } from "@/pages/Auth";
import Dashboard from "@/pages/Dashboard";
import Organization from "@/pages/Organization";
import UsersPage from "@/pages/Users";
import Employees from "@/pages/Employees";
import Employee360 from "@/pages/Employee360";
import { AttendanceBoard, CorrectionsInbox, MyAttendance } from "@/pages/Attendance";
import { MyLeave, LeaveInbox } from "@/pages/Leave";
import { PayrollRuns, PayrollRunDetail, MyPayslips } from "@/pages/Payroll";
import Announcements from "@/pages/Announcements";
import AuditLog from "@/pages/AuditLog";
import Profile from "@/pages/Profile";

function Guard({ roles, children }) {
  const { user } = useAuth();
  if (roles && !roles.includes(user.role)) return <Navigate to="/" replace />;
  return children;
}

function AppRoutes() {
  const { loading, user } = useAuth();
  if (loading) return <Loading />;
  if (!user) {
    return (
      <Routes>
        <Route path="/setup" element={<SetupPage />} />
        <Route path="*" element={<LoginPage />} />
      </Routes>
    );
  }
  if (user.must_change_password) return <ForcedChangePage />;
  const S = ["ADMIN", "HR"];
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="organization" element={<Guard roles={S}><Organization /></Guard>} />
        <Route path="users" element={<Guard roles={["ADMIN"]}><UsersPage /></Guard>} />
        <Route path="employees" element={<Guard roles={S}><Employees /></Guard>} />
        <Route path="employees/:id" element={<Employee360 />} />
        <Route path="attendance" element={<Guard roles={S}><AttendanceBoard /></Guard>} />
        <Route path="attendance/corrections" element={<Guard roles={S}><CorrectionsInbox /></Guard>} />
        <Route path="leave/inbox" element={<Guard roles={S}><LeaveInbox /></Guard>} />
        <Route path="payroll" element={<Guard roles={S}><PayrollRuns /></Guard>} />
        <Route path="payroll/:id" element={<Guard roles={S}><PayrollRunDetail /></Guard>} />
        <Route path="my/attendance" element={<MyAttendance />} />
        <Route path="my/leave" element={<MyLeave />} />
        <Route path="my/payslips" element={<MyPayslips />} />
        <Route path="announcements" element={<Announcements />} />
        <Route path="audit" element={<Guard roles={["ADMIN"]}><AuditLog /></Guard>} />
        <Route path="profile" element={<Profile />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
        <Toaster richColors position="top-right" />
      </AuthProvider>
    </BrowserRouter>
  );
}
