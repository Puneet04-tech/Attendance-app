import { BrowserQRCodeReader } from "@zxing/browser";
import { useEffect, useRef } from "react";

interface Props {
  active: boolean;
  onResult: (text: string) => void;
  onError: (error: unknown) => void;
}

/** In-browser camera scanner (no native app, works on any phone browser). */
export function Scanner({ active, onResult, onError }: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const resultRef = useRef(onResult);
  const errorRef = useRef(onError);

  resultRef.current = onResult;
  errorRef.current = onError;

  useEffect(() => {
    if (!active || !videoRef.current) return;

    let stopped = false;
    let controls: { stop: () => void } | null = null;
    const reader = new BrowserQRCodeReader();

    reader
      .decodeFromConstraints(
        { video: { facingMode: { ideal: "environment" } } },
        videoRef.current,
        (result) => {
          if (result) resultRef.current(result.getText());
        },
      )
      .then((handle) => {
        if (stopped) handle.stop();
        else controls = handle;
      })
      .catch((error: unknown) => {
        if (!stopped) errorRef.current(error);
      });

    return () => {
      stopped = true;
      controls?.stop();
    };
  }, [active]);

  return (
    <div className="relative overflow-hidden rounded-2xl bg-slate-900">
      <video ref={videoRef} className="aspect-square w-full object-cover" muted playsInline />
      <div className="pointer-events-none absolute inset-0 grid place-items-center">
        <div className="h-3/5 w-3/5 rounded-2xl border-2 border-white/80 shadow-[0_0_0_9999px_rgba(15,23,42,0.35)]" />
      </div>
      <p className="pointer-events-none absolute inset-x-0 bottom-3 text-center text-xs font-medium text-white/90">
        Point the camera at the QR on the projector
      </p>
    </div>
  );
}
