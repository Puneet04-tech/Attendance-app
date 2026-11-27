import { useEffect, useRef, useState } from "react";

import { api, getToken } from "./api";
import type { LivePayload } from "./types";

/**
 * Live attendance for the teacher screen: WebSocket push, with a polling
 * fallback whenever the socket is not connected.
 */
export function useLiveSession(
  sessionId: string | undefined,
  onUpdate: (payload: LivePayload) => void,
): { connected: boolean } {
  const [connected, setConnected] = useState(false);
  const callbackRef = useRef(onUpdate);
  const connectedRef = useRef(false);
  callbackRef.current = onUpdate;
  connectedRef.current = connected;

  useEffect(() => {
    if (!sessionId) return;
    let closed = false;
    let socket: WebSocket | null = null;
    let retries = 0;
    let retryTimer: number | undefined;

    const connect = () => {
      if (closed) return;
      const token = getToken();
      if (!token) return;
      const scheme = window.location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(
        `${scheme}://${window.location.host}/api/sessions/${sessionId}/live?token=${encodeURIComponent(token)}`,
      );

      socket.onopen = () => {
        retries = 0;
        setConnected(true);
      };
      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data) as { type: string } & Partial<LivePayload>;
          if (message.type === "live") callbackRef.current(message as LivePayload);
        } catch {
          /* ignore malformed frames */
        }
      };
      socket.onclose = () => {
        setConnected(false);
        if (closed) return;
        retryTimer = window.setTimeout(connect, Math.min(8000, 800 * 2 ** retries));
        retries += 1;
      };
      socket.onerror = () => socket?.close();
    };

    connect();
    return () => {
      closed = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      socket?.close();
    };
  }, [sessionId]);

  // Fallback polling keeps the counter correct if the socket cannot connect.
  useEffect(() => {
    if (!sessionId) return;
    const id = window.setInterval(async () => {
      if (connectedRef.current || document.hidden) return;
      try {
        const payload = await api.get<LivePayload>(`/api/sessions/${sessionId}/attendance`);
        callbackRef.current(payload);
      } catch {
        /* transient network error */
      }
    }, 4000);
    return () => window.clearInterval(id);
  }, [sessionId]);

  return { connected };
}
