import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError, formatDateTime } from "../api";
import { Badge, Card, EmptyState, Spinner } from "../components/ui";
import type { Course, SessionSummary, StudentImport } from "../types";

const EMAIL_HINT =
  "puneet.24BCE10851@vitbhopal.ac.in\nrahul.kumar.23BAI10123@vitbhopal.ac.in";

function splitEmails(text: string): string[] {
  return text
    .split(/[\s,;]+/)
    .map((part) => part.trim())
    .filter(Boolean);
}

export default function TeacherHome() {
  const navigate = useNavigate();
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [starting, setStarting] = useState<number | null>(null);

  // "Start attendance" with an uploaded list, or "Add students" to a subject.
  const [dialog, setDialog] = useState<{ mode: "slot" | "students"; course: Course } | null>(null);
  const [dialogText, setDialogText] = useState("");
  const [dialogBusy, setDialogBusy] = useState(false);
  const [dialogError, setDialogError] = useState<string | null>(null);

  // New subject form.
  const [newSubject, setNewSubject] = useState(false);
  const [newCode, setNewCode] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [savingSubject, setSavingSubject] = useState(false);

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

  const openDialog = (mode: "slot" | "students", course: Course) => {
    setDialog({ mode, course });
    setDialogText("");
    setDialogError(null);
  };

  const closeDialog = () => {
    setDialog(null);
    setDialogBusy(false);
    setDialogError(null);
  };

  const submitDialog = async () => {
    if (!dialog) return;
    const emails = splitEmails(dialogText);
    if (emails.length === 0) {
      setDialogError("Paste at least one student email.");
      return;
    }
    setDialogBusy(true);
    setDialogError(null);
    try {
      if (dialog.mode === "slot") {
        const session = await api.post<SessionSummary>("/api/sessions", {
          course_id: dialog.course.id,
          roster: emails,
        });
        closeDialog();
        navigate(`/teacher/session/${session.id}`);
        return;
      }

      const result = await api.post<StudentImport>(
        `/api/courses/${dialog.course.id}/students`,
        { students: emails },
      );
      closeDialog();
      const bits = [
        `${result.added} account${result.added === 1 ? "" : "s"} created`,
        `${result.enrolled} added to ${dialog.course.code}`,
        `${result.total_on_roster} on the roster`,
      ];
      if (result.invalid.length) bits.push(`skipped: ${result.invalid.join(", ")}`);
      if (result.conflicts.length) bits.push(result.conflicts.join("; "));
      setNotice(bits.join(" · "));
      await load();
    } catch (err) {
      setDialogError(err instanceof ApiError ? err.message : "Could not save those students");
      setDialogBusy(false);
    }
  };

  const startWholeClass = async (course: Course) => {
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

  const createSubject = async () => {
    if (!newCode.trim() || !newTitle.trim()) {
      setError("Enter both a subject code and a title.");
      return;
    }
    setSavingSubject(true);
    setError(null);
    try {
      await api.post<Course>("/api/courses", {
        code: newCode.trim(),
        title: newTitle.trim(),
      });
      setNewCode("");
      setNewTitle("");
      setNewSubject(false);
      setNotice("Subject created. Add its students, then start a slot.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the subject");
    } finally {
      setSavingSubject(false);
    }
  };

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Your classes</h1>
          <p className="mt-1 text-sm text-slate-600">
            Start a session to display a live QR. Attendance closes when you end the session.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setNewSubject((open) => !open)}
          className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-100"
        >
          {newSubject ? "Cancel" : "New subject"}
        </button>
      </header>

      {error ? (
        <p className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>
      ) : null}
      {notice ? (
        <p className="rounded-xl bg-indigo-50 px-4 py-3 text-sm text-indigo-800">{notice}</p>
      ) : null}

      {newSubject ? (
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-900">Create a subject</h2>
          <div className="mt-3 flex flex-wrap gap-2">
            <input
              value={newCode}
              onChange={(event) => setNewCode(event.target.value.toUpperCase())}
              placeholder="CSE2001"
              className="w-36 rounded-lg border border-slate-300 px-3 py-2 text-sm uppercase outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
            />
            <input
              value={newTitle}
              onChange={(event) => setNewTitle(event.target.value)}
              placeholder="Operating Systems"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
            />
            <button
              type="button"
              onClick={() => void createSubject()}
              disabled={savingSubject}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-60"
            >
              {savingSubject ? "Creating…" : "Create"}
            </button>
          </div>
        </Card>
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
                  onClick={() => openDialog("slot", course)}
                  className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-indigo-700"
                >
                  Start a slot
                </button>
                <button
                  type="button"
                  onClick={() => void startWholeClass(course)}
                  disabled={starting === course.id}
                  className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-100 disabled:opacity-60"
                >
                  {starting === course.id ? "Starting…" : "Whole class"}
                </button>
                <button
                  type="button"
                  onClick={() => openDialog("students", course)}
                  className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-100"
                >
                  Add students
                </button>
              </div>
            </Card>
          );
        })}
        {courses?.length === 0 ? (
          <EmptyState
            title="No classes yet"
            description="Create a subject, add its students, then start a slot."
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

      {dialog ? (
        <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/40 p-4">
          <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-xl">
            <h2 className="text-lg font-semibold text-slate-900">
              {dialog.mode === "slot" ? "Start a slot" : "Add students"} · {dialog.course.code}
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              {dialog.mode === "slot"
                ? "Paste the emails of the students in this class. Only they can be marked present."
                : "Paste the emails of students taking this subject. Missing accounts are created."}
            </p>
            <textarea
              value={dialogText}
              onChange={(event) => setDialogText(event.target.value)}
              rows={7}
              spellCheck={false}
              placeholder={EMAIL_HINT}
              className="mt-4 w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-xs outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
            />
            <p className="mt-2 text-xs text-slate-500">
              One per line or separated by commas. Any case works — 24bce10851 and 24BCE10851
              are the same student.
            </p>
            {dialogError ? (
              <p className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">
                {dialogError}
              </p>
            ) : null}
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={closeDialog}
                className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-100"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void submitDialog()}
                disabled={dialogBusy}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-60"
              >
                {dialogBusy
                  ? "Saving…"
                  : dialog.mode === "slot"
                    ? "Start attendance"
                    : "Add to subject"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
