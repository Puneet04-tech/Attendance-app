import { QRCodeSVG } from "qrcode.react";
import { useEffect, useState } from "react";

import { api, ApiError } from "../api";
import type { QrPayload } from "../types";
import { Spinner } from "./ui";

interface Props {
  sessionId: string;
  active: boolean;
  onEnded?: () => void;
}

/**
 * Polls the server for the current token, aligned to the step boundary, and
 * shows a countdown ring that restarts with every new code.
 */
export function QrDisplay({ sessionId, active, onEnded }: Props) {
  const [qr, setQr] = useState<QrPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    let timer: number | undefined;

    const load = async () => {
      try {
        const data = await api.get<QrPayload>(`/api/sessions/${sessionId}/qr`);
        if (cancelled) return;
        setQr(data);
        setError(null);
        timer = window.setTimeout(load, Math.max(300, data.expires_in_ms - 120));
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 409) {
          onEnded?.();
          return;
        }
        setError(err instanceof ApiError ? err.message : "Could not refresh the QR code");
        timer = window.setTimeout(load, 2000);
      }
    };

    void load();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [sessionId, active, onEnded]);

  if (!active) {
    return (
      <div className="grid place-items-center rounded-xl bg-slate-50 py-16 text-sm text-slate-500">
        Session closed — the QR is no longer displayed.
      </div>
    );
  }

  if (!qr) {
    return (
      <div className="grid place-items-center rounded-xl bg-slate-50 py-16">
        {error ? <p className="text-sm text-rose-600">{error}</p> : <Spinner label="Loading live code" />}
      </div>
    );
  }

  // A phone can only open what the code contains, so the QR holds a link. If
  // that link points at this machine's loopback, no phone can follow it.
  const loopback = /^(localhost|127\.|\[::1\]|0\.0\.0\.0)$/.test(
    new URL(qr.scan_url || "http://localhost", window.location.origin).hostname,
  );

  return (
    <div className="flex flex-col items-center gap-4">
      <div className="rounded-2xl bg-white p-4 shadow-[0_0_0_1px_rgba(15,23,42,0.06)]">
        <QRCodeSVG
          value={qr.scan_url || qr.token}
          size={288}
          level="M"
          marginSize={2}
          bgColor="#ffffff"
          fgColor="#0f172a"
          aria-label="Attendance QR code"
        />
      </div>

      <div className="flex w-full max-w-sm items-center gap-3">
        <svg viewBox="0 0 44 44" className="h-11 w-11 -rotate-90" aria-hidden>
          <circle cx="22" cy="22" r="18" fill="none" stroke="#e2e8f0" strokeWidth="4" />
          <circle
            key={qr.token}
            cx="22"
            cy="22"
            r="18"
            fill="none"
            stroke="#4f46e5"
            strokeWidth="4"
            strokeLinecap="round"
            strokeDasharray="113.1"
            className="ring-sm"
            style={{ animationDuration: `${qr.expires_in_ms}ms` }}
          />
        </svg>
        <div className="text-left">
          <p className="text-sm font-medium text-slate-900">Code refreshes every {qr.step_seconds}s</p>
          <p className="text-xs text-slate-500">
            Old codes stop working after {qr.step_seconds * qr.valid_steps}s · step {qr.step}
          </p>
        </div>
      </div>

      <p className="text-center text-xs text-slate-500">
        Point any phone camera at the code — it opens the attendance page. No app needed.
      </p>

      {loopback ? (
        <p className="w-full rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-800">
          This code points at <span className="font-mono">{qr.scan_url}</span>, which only exists on
          this computer — a phone cannot open it. Set{" "}
          <code className="rounded bg-amber-100 px-1">PUBLIC_BASE_URL</code> to a reachable https
          origin (a tunnel, or the deployed URL) and reload.
        </p>
      ) : null}

      {error ? <p className="text-sm text-rose-600">{error}</p> : null}
    </div>
  );
}
