import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError, formatDateTime } from "../api";
import { Badge, Card, EmptyState, Spinner } from "../components/ui";
import type { Course, SessionSummary } from "../types";

export default function TeacherHome() {
  const navigate = useNavigate();
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const [courseList, sessionList] = await Promise.all([
        api.get<Course[]>("/api/courses"),
        api.get<SessionSummary[]>("/api/sessions"),
      ]);
      setCourses(courseList);
      setSessions(sessionList);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load your classes");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const startSession = async (course: Course) => {
    setStarting(course.id);
    setError(null);
    try {
      const session = await api.post<SessionSummary>("/api/sessions", { course_id: course.id });
      navigate(`/teacher/session/${session.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start the session");
    } finally {
      setStarting(null);
    }
  };

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Your classes</h1>
        <p className="mt-1 text-sm text-slate-600">
          Start a session to display a live QR. Attendance closes when you end the session.
        </p>
      </header>

      {error ? (
        <p className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>
      ) : null}

      <section className="grid gap-4 sm:grid-cols-2">
        {courses === null ? <Spinner label="Loading classes" /> : null}
        {courses?.map((course) => {
          const live = sessions?.find((s) => s.course_id === course.id && s.status === "live");
          return (
            <Card key={course.id} className="p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wide text-indigo-600">
                    {course.code}
                  </p>
                  <h2 className="mt-1 text-lg font-semibold text-slate-900">{course.title}</h2>
                  <p className="mt-1 text-sm text-slate-500">{course.enrolled} students enrolled</p>
                </div>
                {live ? <Badge tone="green">live</Badge> : null}
              </div>

              <div className="mt-5 flex flex-wrap gap-2">
                {live ? (
                  <Link
                    to={`/teacher/session/${live.id}`}
                    className="rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-emerald-700"
                  >
                    Open live session
                  </Link>
                ) : null}
                <button
                  type="button"
                  onClick={() => void startSession(course)}
                  disabled={starting === course.id}
                  className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-60"
                >
                  {starting === course.id ? "Starting…" : "Start attendance"}
                </button>
              </div>
            </Card>
          );
        })}
        {courses?.length === 0 ? (
          <EmptyState
            title="No classes assigned yet"
            description="Rosters and course assignments are managed by the department admin."
          />
        ) : null}
      </section>

      <section>
        <h2 className="text-lg font-semibold text-slate-900">Recent sessions</h2>
        <div className="mt-3 overflow-hidden rounded-2xl border border-slate-200 bg-white">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Course</th>
                <th className="px-4 py-3">Started</th>
                <th className="px-4 py-3">Marked</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(sessions ?? []).map((session) => (
                <tr key={session.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <p className="font-medium text-slate-900">{session.course_code}</p>
                    <p className="text-xs text-slate-500">{session.course_title}</p>
                  </td>
                  <td className="px-4 py-3 text-slate-600">{formatDateTime(session.started_at)}</td>
                  <td className="px-4 py-3 tabular-nums text-slate-700">
                    {session.marked} / {session.enrolled}
                  </td>
                  <td className="px-4 py-3">
                    {session.status === "live" ? <Badge tone="green">live</Badge> : <Badge>ended</Badge>}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link
                      to={`/teacher/session/${session.id}`}
                      className="text-sm font-medium text-indigo-600 hover:text-indigo-800"
                    >
                      Open
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {sessions?.length === 0 ? (
            <div className="p-6">
              <EmptyState title="No sessions yet" description="Start attendance from a class above." />
            </div>
          ) : null}
        </div>
      </section>
    </div>
  );
}
