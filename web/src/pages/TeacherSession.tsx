import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { api, ApiError, downloadFile, formatDateTime, formatTime } from "../api";
import { QrDisplay } from "../components/QrDisplay";
import { Badge, Card, Spinner, Stat } from "../components/ui";
import { useLiveSession } from "../hooks";
import type { LivePayload, SessionDetail } from "../types";

export default function TeacherSession() {
  const { id = "" } = useParams();
  const [session, setSession] = useState<SessionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [manualReg, setManualReg] = useState("");
  const [busy, setBusy] = useState(false);
  const wakeLockRef = useRef<{ release: () => Promise<void> } | null>(null);

  const load = useCallback(async () => {
    try {
      const detail = await api.get<SessionDetail>(`/api/sessions/${id}`);
      setSession(detail);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load the session");
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  // Keep the projector awake: a locked screen would freeze the QR.
  useEffect(() => {
    const request = async () => {
      try {
        const wakeLock = (navigator as Navigator & {
          wakeLock?: { request: (type: "screen") => Promise<{ release: () => Promise<void> }> };
        }).wakeLock;
        if (wakeLock) wakeLockRef.current = await wakeLock.request("screen");
      } catch {
        /* not supported or denied */
      }
    };
    void request();
    return () => {
      void wakeLockRef.current?.release().catch(() => undefined);
      wakeLockRef.current = null;
    };
  }, []);

  const onLive = useCallback((payload: LivePayload) => {
    setSession((current) =>
      current
        ? {
            ...current,
            status: payload.status,
            enrolled: payload.enrolled,
            present: payload.present,
            late: payload.late,
            marked: payload.marked,
            flagged: payload.flagged,
            attendance: payload.attendance,
          }
        : current,
    );
  }, []);

  const { connected } = useLiveSession(session?.status === "live" ? id : undefined, onLive);
  const isLive = session?.status === "live";

  const filtered = useMemo(() => {
    const rows = session?.attendance ?? [];
    const query = search.trim().toUpperCase();
    if (!query) return rows;
    return rows.filter(
      (row) => row.reg_no.includes(query) || row.name.toUpperCase().includes(query),
    );
  }, [session?.attendance, search]);

  const manualAdd = async () => {
    if (!manualReg.trim()) return;
    setBusy(true);
    setNotice(null);
    try {
      const updated = await api.post<SessionDetail>(`/api/sessions/${id}/manual`, {
        reg_no: manualReg.trim(),
        action: "add",
      });
      setSession(updated);
      setManualReg("");
      setNotice("Student marked present manually.");
    } catch (err) {
      setNotice(err instanceof ApiError ? err.message : "Could not add the student");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (regNo: string) => {
    setBusy(true);
    try {
      const updated = await api.post<SessionDetail>(`/api/sessions/${id}/manual`, {
        reg_no: regNo,
        action: "remove",
      });
      setSession(updated);
      setNotice(`${regNo} removed from this session.`);
    } catch (err) {
      setNotice(err instanceof ApiError ? err.message : "Could not remove the student");
    } finally {
      setBusy(false);
    }
  };

  const endSession = async () => {
    if (!window.confirm("End this session? The QR stops working immediately.")) return;
    setBusy(true);
    try {
      const updated = await api.post<SessionDetail>(`/api/sessions/${id}/end`);
      setSession(updated);
      setNotice("Session ended. The Excel export is ready.");
    } catch (err) {
      setNotice(err instanceof ApiError ? err.message : "Could not end the session");
    } finally {
      setBusy(false);
    }
  };

  const exportWorkbook = async () => {
    try {
      await downloadFile(`/api/sessions/${id}/export.xlsx`);
    } catch (err) {
      setNotice(err instanceof ApiError ? err.message : "Could not download the export");
    }
  };

  if (error) {
    return (
      <div className="space-y-3">
        <p className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>
        <Link to="/teacher" className="text-sm font-medium text-indigo-600 hover:text-indigo-800">
          ← Back to classes
        </Link>
      </div>
    );
  }

  if (!session) return <Spinner label="Loading session" />;

  const percentage = session.enrolled
    ? Math.round((session.marked / session.enrolled) * 100)
    : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link to="/teacher" className="text-xs font-medium text-slate-500 hover:text-slate-700">
            ← All classes
          </Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
            {session.course_code} · {session.course_title}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Started {formatDateTime(session.started_at)} · late after {session.late_after_minutes} min
            {isLive ? " · live QR" : " · session closed"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {isLive ? <Badge tone="green">live</Badge> : <Badge>ended</Badge>}
          <Badge tone={connected ? "indigo" : "slate"}>
            {connected ? "live feed" : "reconnecting…"}
          </Badge>
        </div>
      </div>

      {notice ? (
        <p className="rounded-xl bg-indigo-50 px-4 py-3 text-sm text-indigo-800">{notice}</p>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
        <Card className="p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
              Projector code
            </h2>
            <span className="text-xs text-slate-400">auto-refreshing</span>
          </div>
          <div className="mt-4">
            <QrDisplay sessionId={id} active={isLive} onEnded={() => void load()} />
          </div>

          <div className="mt-5 grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => void exportWorkbook()}
              className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-100"
            >
              Export .xlsx
            </button>
            <button
              type="button"
              onClick={() => void endSession()}
              disabled={!isLive || busy}
              className="rounded-xl bg-slate-900 px-3 py-2 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:opacity-50"
            >
              {isLive ? "End session" : "Ended"}
            </button>
          </div>
        </Card>

        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat
              label="Marked"
              value={`${session.marked}/${session.enrolled}`}
              hint={`${percentage}% of ${session.slot_roster ? "this slot's list" : "roster"}`}
              tone="good"
            />
            <Stat label="Present" value={session.present} />
            <Stat label="Late" value={session.late} tone="warn" />
            <Stat label="Flagged" value={session.flagged} tone={session.flagged ? "bad" : "default"} hint="shared device" />
          </div>

          <Card className="overflow-hidden">
            <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 px-4 py-3">
              <h2 className="text-sm font-semibold text-slate-900">Marked students</h2>
              <input
                type="search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search reg no or name"
                className="ml-auto w-48 rounded-lg border border-slate-300 px-3 py-1.5 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
              />
            </div>

            <div className="max-h-[26rem] overflow-y-auto">
              <table className="min-w-full divide-y divide-slate-100 text-sm">
                <thead className="sticky top-0 bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-2">Reg no</th>
                    <th className="px-4 py-2">Name</th>
                    <th className="px-4 py-2">Time</th>
                    <th className="px-4 py-2">Status</th>
                    <th className="px-4 py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filtered.map((row) => (
                    <tr key={row.id} className={row.flagged ? "bg-amber-50/60" : ""}>
                      <td className="px-4 py-2 font-medium text-slate-900">{row.reg_no}</td>
                      <td className="px-4 py-2 text-slate-600">
                        {row.name || "—"}
                        {row.method === "manual" ? (
                          <span className="ml-2 text-[11px] uppercase text-slate-400">manual</span>
                        ) : null}
                      </td>
                      <td className="px-4 py-2 tabular-nums text-slate-500">{formatTime(row.marked_at)}</td>
                      <td className="px-4 py-2">
                        <span className="flex items-center gap-1">
                          {row.status === "present" ? <Badge tone="green">present</Badge> : <Badge tone="amber">late</Badge>}
                          {row.flagged ? <Badge tone="rose">flag</Badge> : null}
                        </span>
                      </td>
                      <td className="px-4 py-2 text-right">
                        <button
                          type="button"
                          onClick={() => void remove(row.reg_no)}
                          className="text-xs font-medium text-slate-400 transition hover:text-rose-600"
                        >
                          remove
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {filtered.length === 0 ? (
                <p className="px-4 py-10 text-center text-sm text-slate-500">
                  {search ? "No student matches that search." : "No one has marked yet."}
                </p>
              ) : null}
            </div>

            <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 bg-slate-50 px-4 py-3">
              <input
                value={manualReg}
                onChange={(event) => setManualReg(event.target.value.toUpperCase())}
                placeholder="24BCE10851"
                className="w-40 rounded-lg border border-slate-300 px-3 py-1.5 text-sm uppercase outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
              />
              <button
                type="button"
                onClick={() => void manualAdd()}
                disabled={busy}
                className="rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-60"
              >
                Mark manually
              </button>
              <span className="text-xs text-slate-500">For dead phones or broken cameras — audited.</span>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
