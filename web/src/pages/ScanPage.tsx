import { Suspense, lazy, useCallback, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, formatTime, getDeviceId, parseQr, postWithRetry } from "../api";
import { useAuth } from "../auth";
import { Card } from "../components/ui";
import type { ScanResult } from "../types";

// The QR decoder is heavy; load it only when the camera actually starts so the
// scan page itself stays small on a congested classroom network.
const Scanner = lazy(() =>
  import("../components/Scanner").then((module) => ({ default: module.Scanner })),
);

const REG_RE = /^\d{2}[A-Z]{3}\d{4,5}$/;

type Stage =
  | { kind: "idle" }
  | { kind: "scanning" }
  | { kind: "result"; result: ScanResult }
  | { kind: "error"; message: string };

export default function ScanPage() {
  const { user } = useAuth();
  const [regNo, setRegNo] = useState(user?.reg_no ?? "");
  const [stage, setStage] = useState<Stage>({ kind: "idle" });
  const [hint, setHint] = useState<string | null>(null);
  const [cameraOn, setCameraOn] = useState(false);

  const regValid = REG_RE.test(regNo.trim().toUpperCase());

  const handleCameraError = useCallback((error: unknown) => {
    const name = (error as { name?: string })?.name ?? "";
    let message = "Could not start the camera. Ask the teacher to mark you manually.";
    if (!window.isSecureContext) {
      message =
        "Your browser only allows the camera on https:// pages. Point your phone's camera app at the QR code instead — it opens this page and marks you directly.";
    } else if (name === "NotAllowedError" || name === "SecurityError") {
      message = "Camera permission denied. Allow camera access in your browser settings, or ask the teacher to mark you manually.";
    } else if (name === "NotFoundError" || name === "OverconstrainedError") {
      message = "No camera found on this device. Ask the teacher to mark you manually.";
    }
    setCameraOn(false);
    setStage({ kind: "error", message });
  }, []);

  const submit = useCallback(
    async (text: string) => {
      const token = parseQr(text);
      if (!token) {
        setCameraOn(false);
        setStage({ kind: "error", message: "That is not an attendance QR code. Scan the code on the projector." });
        return;
      }
      setHint(null);
      try {
        const result = await postWithRetry<ScanResult>("/api/scan", {
          token,
          reg_no: regNo.trim().toUpperCase(),
          device_id: getDeviceId(),
        });
        setCameraOn(false);
        setStage({ kind: "result", result });
      } catch (err) {
        if (err instanceof ApiError && err.status === 410) {
          // Expired mid-scan: keep the camera running and try the next code.
          setHint("That code had just expired — hold still, the new one works instantly.");
          return;
        }
        setCameraOn(false);
        setStage({
          kind: "error",
          message: err instanceof ApiError ? err.message : "Could not reach the server. Try again.",
        });
      }
    },
    [regNo],
  );

  const start = () => {
    if (!regValid) return;
    setHint(null);
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      setStage({
        kind: "error",
        message:
          "This page is not on https://, so the browser refuses camera access. Use your phone's camera app on the QR code — it opens a link that marks you — or open the app over https.",
      });
      return;
    }
    setStage({ kind: "scanning" });
    setCameraOn(true);
  };

  const reset = () => {
    setHint(null);
    setStage({ kind: "idle" });
    setCameraOn(false);
  };

  return (
    <div className="mx-auto w-full max-w-md space-y-5">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Mark attendance</h1>
        <p className="mt-1 text-sm text-slate-600">
          Confirm your registration number, then scan the live code. Your phone camera app works too —
          the code is a link straight to this page.
        </p>
      </header>

      <Card className="p-5">
        <label htmlFor="reg" className="block text-sm font-medium text-slate-700">
          Registration number
        </label>
        <input
          id="reg"
          value={regNo}
          onChange={(event) => setRegNo(event.target.value.toUpperCase())}
          disabled={cameraOn || stage.kind === "result"}
          placeholder="24BCE10851"
          className={`mt-2 w-full rounded-xl border px-3 py-3 text-lg font-semibold tracking-wide outline-none transition ${
            regNo && !regValid
              ? "border-rose-300 focus:border-rose-500 focus:ring-2 focus:ring-rose-100"
              : "border-slate-300 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
          }`}
        />
        <p className="mt-1 text-xs text-slate-500">
          Taken from your institute email. It must match your signed-in account.
        </p>
      </Card>

      {stage.kind === "result" ? (
        <ResultCard result={stage.result} onReset={reset} />
      ) : null}

      {stage.kind === "error" ? (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-5">
          <p className="font-semibold text-rose-800">Could not mark attendance</p>
          <p className="mt-1 text-sm text-rose-700">{stage.message}</p>
          <button
            type="button"
            onClick={reset}
            className="mt-4 rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-rose-700"
          >
            Try again
          </button>
        </div>
      ) : null}

      {cameraOn ? (
        <>
          <Suspense
            fallback={
              <div className="grid aspect-square w-full place-items-center rounded-2xl bg-slate-900 text-sm text-white/70">
                Starting camera…
              </div>
            }
          >
            <Scanner active={cameraOn} onResult={(text) => void submit(text)} onError={handleCameraError} />
          </Suspense>
          {hint ? (
            <p className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800">{hint}</p>
          ) : null}
          <button
            type="button"
            onClick={reset}
            className="w-full rounded-xl border border-slate-300 px-4 py-3 text-sm font-semibold text-slate-700 transition hover:bg-slate-100"
          >
            Stop camera
          </button>
        </>
      ) : stage.kind === "idle" ? (
        <button
          type="button"
          onClick={start}
          disabled={!regValid}
          className="w-full rounded-xl bg-indigo-600 px-4 py-4 text-base font-semibold text-white shadow-sm transition hover:bg-indigo-700 disabled:opacity-50"
        >
          Start scanning
        </button>
      ) : null}

      <p className="text-center text-xs text-slate-500">
        No camera? Ask your teacher to mark you manually.{" "}
        <Link to="/me" className="font-medium text-indigo-600 hover:text-indigo-800">
          My attendance
        </Link>
      </p>
    </div>
  );
}

function ResultCard({ result, onReset }: { result: ScanResult; onReset: () => void }) {
  const already = result.status === "already_marked";
  const late = result.status === "late";
  const tone = already ? "slate" : late ? "amber" : "green";

  const wrapper = {
    green: "border-emerald-200 bg-emerald-50",
    amber: "border-amber-200 bg-amber-50",
    slate: "border-slate-200 bg-white",
  }[tone];
  const heading = {
    green: "text-emerald-800",
    amber: "text-amber-800",
    slate: "text-slate-800",
  }[tone];

  return (
    <div className={`rounded-2xl border p-6 text-center ${wrapper}`}>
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

      <h2 className={`mt-3 text-xl font-semibold ${heading}`}>
        {already ? "Already marked" : late ? "Marked late" : "You're present"}
      </h2>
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

      <button
        type="button"
        onClick={onReset}
        className="mt-5 rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white transition hover:bg-slate-800"
      >
        Done
      </button>
    </div>
  );
}
