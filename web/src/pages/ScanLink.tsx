import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { api, ApiError, formatTime, getDeviceId, parseQr } from "../api";
import { useAuth } from "../auth";
import { Card } from "../components/ui";
import type { ScanResult } from "../types";

type Stage =
  | { kind: "working" }
  | { kind: "done"; result: ScanResult }
  | { kind: "error"; message: string };

/**
 * Target of the QR deep link (`/s/<token>`). A phone camera app opens this, so
 * no in-app camera and no HTTPS camera permission is needed — the token in the
 * URL is submitted straight away.
 */
export default function ScanLink() {
  const { token: rawToken = "" } = useParams<{ token: string }>();
  const { user } = useAuth();
  const [stage, setStage] = useState<Stage>({ kind: "working" });
  const submitted = useRef(false);

  useEffect(() => {
    if (!user || submitted.current) return;
    submitted.current = true;

    const token = parseQr(rawToken);
    if (!token) {
      setStage({ kind: "error", message: "That link does not contain an attendance code." });
      return;
    }
    if (!user.reg_no) {
      setStage({
        kind: "error",
        message: "Your account has no registration number, so it cannot be marked.",
      });
      return;
    }

    api
      .post<ScanResult>("/api/scan", {
        token,
        reg_no: user.reg_no,
        device_id: getDeviceId(),
      })
      .then((result) => setStage({ kind: "done", result }))
      .catch((err) => {
        const expired = err instanceof ApiError && err.status === 410;
        setStage({
          kind: "error",
          message: expired
            ? "That code had already rotated. Scan the newest code on the projector — it takes a second."
            : err instanceof ApiError
              ? err.message
              : "Could not reach the server. Check your connection and scan again.",
        });
      });
  }, [rawToken, user]);

  return (
    <div className="mx-auto w-full max-w-md space-y-5">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Marking attendance</h1>
        <p className="mt-1 text-sm text-slate-600">{user?.reg_no ?? user?.email}</p>
      </header>

      {stage.kind === "working" ? (
        <Card className="p-8 text-center">
          <p className="text-sm text-slate-600">Submitting the code you scanned…</p>
        </Card>
      ) : null}

      {stage.kind === "done" ? <Result result={stage.result} /> : null}

      {stage.kind === "error" ? (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-5">
          <p className="font-semibold text-rose-800">Not marked</p>
          <p className="mt-1 text-sm text-rose-700">{stage.message}</p>
          <Link
            to="/scan"
            className="mt-4 inline-block rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-rose-700"
          >
            Open the scanner
          </Link>
        </div>
      ) : null}

      <p className="text-center text-xs text-slate-500">
        <Link to="/me" className="font-medium text-indigo-600 hover:text-indigo-800">
          My attendance
        </Link>
      </p>
    </div>
  );
}

function Result({ result }: { result: ScanResult }) {
  const already = result.status === "already_marked";
  const late = result.status === "late";
  const tone = already ? "border-slate-200 bg-white" : late ? "border-amber-200 bg-amber-50" : "border-emerald-200 bg-emerald-50";
  const heading = already ? "Already marked" : late ? "Marked late" : "You're present";

  return (
    <div className={`rounded-2xl border p-6 text-center ${tone}`}>
      <div
        className={`mx-auto grid h-14 w-14 place-items-center rounded-full ${
          already ? "bg-slate-200 text-slate-600" : late ? "bg-amber-200 text-amber-700" : "bg-emerald-600 text-white"
        }`}
      >
        {already ? (
          <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M12 8v5m0 4h.01" strokeLinecap="round" />
            <circle cx="12" cy="12" r="9" />
          </svg>
        ) : (
          <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="2.5">
            <path d="m5 13 4 4L19 7" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )}
      </div>
      <h2 className="mt-3 text-xl font-semibold text-slate-900">{heading}</h2>
      <p className="mt-1 text-sm text-slate-600">
        {already
          ? "Your attendance for this session was already recorded."
          : `${result.reg_no} marked at ${formatTime(result.marked_at)}.`}
      </p>
      {result.flagged ? (
        <p className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
          This device was used for another student in this session, so your teacher may review it.
        </p>
      ) : null}
    </div>
  );
}
