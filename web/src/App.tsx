import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import type { ReactNode } from "react";

import { useAuth } from "./auth";
import { Shell } from "./components/Shell";
import { Spinner } from "./components/ui";
import Accounts from "./pages/Accounts";
import Login from "./pages/Login";
import MyAttendance from "./pages/MyAttendance";
import ScanLink from "./pages/ScanLink";
import ScanPage from "./pages/ScanPage";
import TeacherHome from "./pages/TeacherHome";
import TeacherSession from "./pages/TeacherSession";

function Guard({ role, children }: { role: "teacher" | "student"; children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="grid min-h-screen place-items-center">
        <Spinner label="Checking your session" />
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  if (user.role !== role) {
    return <Navigate to={user.role === "teacher" ? "/teacher" : "/scan"} replace />;
  }
  return <Shell>{children}</Shell>;
}

function HomeRedirect() {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  return <Navigate to={user.role === "teacher" ? "/teacher" : "/scan"} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/login/:role" element={<Login />} />
      <Route path="/" element={<HomeRedirect />} />
      <Route
        path="/teacher"
        element={
          <Guard role="teacher">
            <TeacherHome />
          </Guard>
        }
      />
      <Route
        path="/teacher/accounts"
        element={
          <Guard role="teacher">
            <Accounts />
          </Guard>
        }
      />
      <Route
        path="/teacher/session/:id"
        element={
          <Guard role="teacher">
            <TeacherSession />
          </Guard>
        }
      />
      <Route
        path="/scan"
        element={
          <Guard role="student">
            <ScanPage />
          </Guard>
        }
      />
      <Route
        path="/s/:token"
        element={
          <Guard role="student">
            <ScanLink />
          </Guard>
        }
      />
      <Route
        path="/me"
        element={
          <Guard role="student">
            <MyAttendance />
          </Guard>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
