import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";

import { useAuth } from "../auth";

function navClass({ isActive }: { isActive: boolean }) {
  return `rounded-lg px-3 py-2 text-sm font-medium transition ${
    isActive ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
  }`;
}

export function Shell({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const isTeacher = user?.role === "teacher";

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/85 backdrop-blur">
        <div className="mx-auto flex w-full max-w-6xl items-center gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2">
            <span
              className={`grid h-9 w-9 place-items-center rounded-xl text-white ${
                isTeacher ? "bg-indigo-600" : "bg-emerald-600"
              }`}
            >
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="currentColor" aria-hidden>
                <path d="M3 3h7v7H3V3zm2 2v3h3V5H5zM14 3h7v7h-7V3zm2 2v3h3V5h-3zM3 14h7v7H3v-7zm2 2v3h3v-3H5zM14 14h3v3h-3v-3zm5 0h2v2h-2v-2zm-5 5h2v2h-2v-2zm3 0h2v2h-2v-2zm2 2h2v2h-2v-2z" />
              </svg>
            </span>
            <div className="leading-tight">
              <p className="text-sm font-semibold text-slate-900">QR Attendance</p>
              <p className="text-[11px] text-slate-500">
                {isTeacher ? "Teacher console" : "Student console"}
              </p>
            </div>
          </div>

          <nav className="ml-4 flex items-center gap-1">
            {isTeacher ? (
              <>
                <NavLink to="/teacher" className={navClass}>
                  Classes
                </NavLink>
                <NavLink to="/teacher/accounts" className={navClass}>
                  Accounts
                </NavLink>
              </>
            ) : (
              <>
                <NavLink to="/scan" className={navClass}>
                  Scan
                </NavLink>
                <NavLink to="/me" className={navClass}>
                  My attendance
                </NavLink>
              </>
            )}
          </nav>

          <div className="ml-auto flex items-center gap-3">
            <div className="hidden text-right sm:block">
              <p className="text-sm font-medium text-slate-900">{user?.name}</p>
              <p className="text-xs text-slate-500">
                {user?.emp_id ? `${user.emp_id} · ${user.email}` : user?.reg_no ?? user?.email}
              </p>
            </div>
            <button
              type="button"
              onClick={logout}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 transition hover:bg-slate-100"
            >
              Sign out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 sm:py-8">{children}</main>
    </div>
  );
}
