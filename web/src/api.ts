const TOKEN_KEY = "attendance.token";
const DEVICE_KEY = "attendance.device";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function getDeviceId(): string {
  let id = localStorage.getItem(DEVICE_KEY);
  if (!id) {
    id =
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `dev-${Math.random().toString(36).slice(2)}-${Date.now()}`;
    localStorage.setItem(DEVICE_KEY, id);
  }
  return id;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const response = await fetch(path, { ...init, headers });
  if (response.status === 401) {
    setToken(null);
    window.dispatchEvent(new Event("auth:expired"));
  }
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (typeof data?.detail === "string") message = data.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, message);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: "POST",
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
};

const RETRYABLE = new Set([502, 503, 504]);

/**
 * POST with a couple of short retries.
 *
 * Scanning is idempotent server-side, so a busy or briefly unreachable server
 * costs the student a second rather than their attendance. Rate-limit (429) and
 * expired-code (410) answers are never retried.
 */
export async function postWithRetry<T>(path: string, body: unknown, attempts = 3): Promise<T> {
  let lastError: unknown;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try {
      return await api.post<T>(path, body);
    } catch (err) {
      lastError = err;
      const retryable = err instanceof ApiError ? RETRYABLE.has(err.status) : true;
      if (!retryable || attempt === attempts - 1) throw err;
      await new Promise((resolve) => setTimeout(resolve, 300 * 2 ** attempt));
    }
  }
  throw lastError;
}

/** Download an authenticated file (Excel export) through a blob. */
export async function downloadFile(path: string): Promise<void> {
  const token = getToken();
  const response = await fetch(path, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!response.ok) throw new ApiError(response.status, "Could not download the export");

  const disposition = response.headers.get("content-disposition") || "";
  const match = /filename="?([^"]+)"?/.exec(disposition);
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = match?.[1] || "attendance.xlsx";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export const QR_PREFIX = /^ATT1\.[0-9a-fA-F-]{8,64}\.\d+\.[0-9a-fA-F]{16}$/;

/**
 * Accepts either the raw token (in-app scanner) or the link the QR encodes
 * (`https://host/s/ATT1.…`), so both scanning paths produce the same token.
 */
export function parseQr(text: string): string | null {
  const trimmed = text.trim();
  if (!trimmed) return null;
  if (QR_PREFIX.test(trimmed)) return trimmed;

  let path = trimmed;
  try {
    const url = new URL(trimmed, window.location.origin);
    const fromQuery = url.searchParams.get("t");
    if (fromQuery && QR_PREFIX.test(fromQuery)) return fromQuery;
    path = url.pathname;
  } catch {
    return null;
  }

  try {
    const segments = path.split("/").filter(Boolean);
    for (let index = segments.length - 1; index >= 0; index -= 1) {
      const candidate = decodeURIComponent(segments[index]);
      if (QR_PREFIX.test(candidate)) return candidate;
    }
  } catch {
    return null;
  }
  return null;
}

export function formatTime(iso: string | null): string {
  if (!iso) return "—";
  const date = new Date(iso);
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function formatDateTime(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString([], {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}
