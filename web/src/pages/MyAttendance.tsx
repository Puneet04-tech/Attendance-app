import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { api, ApiError, formatDateTime } from "../api";
import { Badge, Card, EmptyState, Spinner } from "../components/ui";
import type { MyAttendance as MyAttendancePayload } from "../types";

export default function MyAttendance() {
  const [data, setData] = useState<MyAttendancePayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .get<MyAttendancePayload>("/api/me/attendance")
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Could not load your attendance"));
  }, []);

  if (error) {
    return <p className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>;
  }
  if (!data) return <Spinner label="Loading your attendance" />;

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">My attendance</h1>
        <p className="mt-1 text-sm text-slate-600">
          {data.reg_no ? `${data.reg_no} · ` : ""}percentage per course, updated after every session.
        </p>
      </header>

      <section className="grid gap-4 sm:grid-cols-2">
        {data.courses.map((course) => {
          const percentage = course.percentage ?? 0;
          const tone = percentage >= 75 ? "bg-emerald-500" : percentage >= 60 ? "bg-amber-500" : "bg-rose-500";
          return (
            <Card key={course.course_id} className="p-5">
              <div className="flex items-baseline justify-between">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wide text-indigo-600">
                    {course.code}
                  </p>
                  <h2 className="mt-1 font-semibold text-slate-900">{course.title}</h2>
                </div>
                <p className="text-2xl font-semibold tabular-nums text-slate-900">
                  {course.percentage === null ? "—" : `${course.percentage}%`}
                </p>
              </div>
              <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-100">
                <div className={`h-full rounded-full ${tone}`} style={{ width: `${percentage}%` }} />
              </div>
              <p className="mt-2 text-xs text-slate-500">
                {course.attended} of {course.total_sessions} sessions attended
              </p>
            </Card>
          );
        })}
        {data.courses.length === 0 ? (
          <EmptyState
            title="No courses on your roster yet"
            description="Ask your department to add you to the class roster."
          />
        ) : null}
      </section>

      <section>
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-slate-900">Recent records</h2>
          <Link to="/scan" className="text-sm font-medium text-indigo-600 hover:text-indigo-800">
            Scan now
          </Link>
        </div>
        <div className="mt-3 overflow-hidden rounded-2xl border border-slate-200 bg-white">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Course</th>
                <th className="px-4 py-3">Marked</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.recent.map((record) => (
                <tr key={`${record.session_id}-${record.marked_at}`}>
                  <td className="px-4 py-3">
                    <p className="font-medium text-slate-900">{record.course_code}</p>
                    <p className="text-xs text-slate-500">{record.course_title}</p>
                  </td>
                  <td className="px-4 py-3 text-slate-600">{formatDateTime(record.marked_at)}</td>
                  <td className="px-4 py-3">
                    {record.status === "present" ? (
                      <Badge tone="green">present</Badge>
                    ) : (
                      <Badge tone="amber">late</Badge>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.recent.length === 0 ? (
            <div className="p-6">
              <EmptyState title="No attendance yet" description="Scan the QR in class to start your record." />
            </div>
          ) : null}
        </div>
      </section>
    </div>
  );
}
