import { useEffect, useRef, useState, type RefObject } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";

import { api, ApiError } from "../api";
import { useAuth } from "../auth";
import type { PublicConfig, User } from "../types";

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (options: Record<string, unknown>) => void;
          renderButton: (parent: HTMLElement, options: Record<string, unknown>) => void;
        };
      };
    };
  }
}

type Console = "teacher" | "student";

const CONSOLES: Record<Console, { title: string; blurb: string; points: string[] }> = {
  teacher: {
    title: "Teacher console",
    blurb: "Create subjects, open a class slot and show the rotating QR on the projector.",
    points: ["Live attendance counter", "Slot student lists", "Excel export"],
  },
  student: {
    title: "Student console",
    blurb: "Scan the code in class and keep track of your attendance percentage.",
    points: ["Camera or phone-camera scan", "Per-subject percentage", "Recent records"],
  },
};

function homeFor(role: string): string {
  return role === "teacher" ? "/teacher" : "/scan";
}

function allows(role: string, from: string): boolean {
  if (role === "teacher") return from.startsWith("/teacher");
  return from === "/scan" || from === "/me" || from.startsWith("/s/");
}

export default function Login() {
  const { user, loginDev, loginGoogle, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const params = useParams<{ role?: string }>();
  const role: Console | undefined =
    params.role === "teacher" || params.role === "student" ? params.role : undefined;

  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [email, setEmail] = useState("");
  const [empId, setEmpId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const googleRef = useRef<HTMLDivElement>(null);

  const goHome = (signedIn: User) => {
    const from = (location.state as { from?: string } | null)?.from;
    if (from && allows(signedIn.role, from)) navigate(from, { replace: true });
    else navigate(homeFor(signedIn.role), { replace: true });
  };

  /** Sign in, then make sure the account belongs to the console being opened. */
  const signIn = async (attempt: () => Promise<User>) => {
    const signedIn = await attempt();
    if (role && signedIn.role !== role) {
      logout();
      throw new ApiError(
        403,
        `This is a ${signedIn.role} account. Open the ${signedIn.role} console instead.`,
      );
    }
    goHome(signedIn);
  };

  useEffect(() => {
    if (user) goHome(user);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);

  useEffect(() => {
    api
      .get<PublicConfig>("/api/config")
      .then(setConfig)
      .catch(() => setError("Cannot reach the attendance server."));
  }, []);

  useEffect(() => {
    if (!config?.google_client_id || !googleRef.current) return;
    let cancelled = false;
    let timer: number | undefined;

    const render = () => {
      if (cancelled || !window.google?.accounts?.id || !googleRef.current) return;
      window.google.accounts.id.initialize({
        client_id: config.google_client_id,
        hd: config.allowed_domain,
        callback: async (response: { credential: string }) => {
          setBusy(true);
          setError(null);
          try {
            await signIn(() => loginGoogle(response.credential));
          } catch (err) {
            setError(err instanceof ApiError ? err.message : "Google sign-in failed");
          } finally {
            setBusy(false);
          }
        },
      });
      window.google.accounts.id.renderButton(googleRef.current, {
        theme: "outline",
        size: "large",
        width: 320,
        text: "signin_with",
      });
    };

    if (window.google?.accounts?.id) render();
    else timer = window.setInterval(render, 300);

    return () => {
      cancelled = true;
      if (timer) window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [config, role]);

  const submitDev = async (value: string) => {
    const candidate = value.trim();
    if (!candidate) {
      setError("Enter your institute email address.");
      return;
    }
    if (role === "teacher" && empId.trim() && !/^100\d{3}$/.test(empId.trim())) {
      setError("Employee ID must be 100 followed by three digits, e.g. 100675.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await signIn(() => loginDev(candidate, role === "teacher" ? empId.trim() : ""));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  };

  const demoAccounts = (config?.demo_accounts ?? []).filter(
    (account) => !role || account.role === role,
  );

  return (
    <div className="min-h-screen bg-slate-50">
      <div className="mx-auto grid min-h-screen w-full max-w-6xl grid-cols-1 gap-10 px-4 py-10 lg:grid-cols-2 lg:items-center lg:px-8">
        <section>
          <Link to="/login" className="flex items-center gap-2">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-indigo-600 text-white">
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="currentColor" aria-hidden>
                <path d="M3 3h7v7H3V3zm2 2v3h3V5H5zM14 3h7v7h-7V3zm2 2v3h3V5h-3zM3 14h7v7H3v-7zm2 2v3h3v-3H5zM14 14h3v3h-3v-3zm5 0h2v2h-2v-2zm-5 5h2v2h-2v-2zm3 0h2v2h-2v-2zm2 2h2v2h-2v-2z" />
              </svg>
            </span>
            <span className="text-sm font-semibold tracking-tight text-slate-900">
              VIT Bhopal · Attendance
            </span>
          </Link>

          <h1 className="mt-8 text-4xl font-semibold tracking-tight text-slate-900 sm:text-5xl">
            Mark a full class in
            <span className="text-indigo-600"> under a minute.</span>
          </h1>
          <p className="mt-4 max-w-lg text-base leading-relaxed text-slate-600">
            The projector shows a QR code that changes every 5 seconds. Students scan it with their
            phone camera and are marked instantly — a screenshot forwarded to a friend is already
            dead by the time it arrives.
          </p>

          <dl className="mt-8 grid gap-4 sm:grid-cols-2">
            {[
              ["Rotating HMAC token", "Signed per session, verified in memory, no database lookup."],
              ["One row per student", "A database constraint makes duplicates impossible."],
              ["Live counter", "The teacher sees who has marked, as it happens."],
              ["Excel in one click", "Built on demand, never written to during class."],
            ].map(([title, description]) => (
              <div key={title} className="rounded-xl border border-slate-200 bg-white p-4">
                <dt className="text-sm font-semibold text-slate-900">{title}</dt>
                <dd className="mt-1 text-sm text-slate-600">{description}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section className="mx-auto w-full max-w-md">
          {role ? (
            <ConsoleSignIn
              role={role}
              config={config}
              email={email}
              setEmail={setEmail}
              empId={empId}
              setEmpId={setEmpId}
              error={error}
              busy={busy}
              googleRef={googleRef}
              demoAccounts={demoAccounts}
              onSubmit={submitDev}
            />
          ) : (
            <ConsoleChooser />
          )}
        </section>
      </div>
    </div>
  );
}

function ConsoleChooser() {
  return (
    <div className="space-y-3">
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <h2 className="text-lg font-semibold text-slate-900">Choose your console</h2>
        <p className="mt-1 text-sm text-slate-600">
          Teachers and students sign in with the same institute email, but each opens its own
          console.
        </p>
        <div className="mt-5 space-y-3">
          {(["teacher", "student"] as Console[]).map((value) => {
            const entry = CONSOLES[value];
            return (
              <Link
                key={value}
                to={`/login/${value}`}
                className="flex items-start gap-3 rounded-xl border border-slate-200 px-4 py-3 transition hover:border-indigo-300 hover:bg-indigo-50"
              >
                <span
                  className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl text-white ${
                    value === "teacher" ? "bg-indigo-600" : "bg-emerald-600"
                  }`}
                >
                  {value === "teacher" ? (
                    <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M4 5h16v11H4zM8 20h8M12 16v4" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  ) : (
                    <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M12 3 3 8v2h18V8l-9-5zM6 11v6m4-6v6m4-6v6m4-6v6M3 20h18" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  )}
                </span>
                <span className="min-w-0">
                  <span className="block text-sm font-semibold text-slate-900">{entry.title}</span>
                  <span className="mt-0.5 block text-xs text-slate-600">{entry.blurb}</span>
                </span>
                <span className="ml-auto self-center text-slate-400" aria-hidden>
                  →
                </span>
              </Link>
            );
          })}
        </div>
      </div>
      <p className="text-center text-xs text-slate-500">
        No account yet? Your teacher creates it — then sign in here with that email.
      </p>
    </div>
  );
}

function ConsoleSignIn({
  role,
  config,
  email,
  setEmail,
  empId,
  setEmpId,
  error,
  busy,
  googleRef,
  demoAccounts,
  onSubmit,
}: {
  role: Console;
  config: PublicConfig | null;
  email: string;
  setEmail: (value: string) => void;
  empId: string;
  setEmpId: (value: string) => void;
  error: string | null;
  busy: boolean;
  googleRef: RefObject<HTMLDivElement>;
  demoAccounts: PublicConfig["demo_accounts"];
  onSubmit: (value: string) => Promise<void>;
}) {
  const entry = CONSOLES[role];
  return (
    <div>
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span
              className={`grid h-8 w-8 place-items-center rounded-lg text-xs font-bold text-white ${
                role === "teacher" ? "bg-indigo-600" : "bg-emerald-600"
              }`}
            >
              {role === "teacher" ? "T" : "S"}
            </span>
            <h2 className="text-lg font-semibold text-slate-900">{entry.title}</h2>
          </div>
          <Link to="/login" className="text-xs font-medium text-slate-500 hover:text-slate-800">
            Change console
          </Link>
        </div>
        <p className="mt-1 text-sm text-slate-600">{entry.blurb}</p>
        <ul className="mt-3 flex flex-wrap gap-2">
          {entry.points.map((point) => (
            <li
              key={point}
              className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600"
            >
              {point}
            </li>
          ))}
        </ul>

        {config?.google_client_id ? (
          <div className="mt-6">
            <div ref={googleRef} className="flex justify-center" />
            {busy ? <p className="mt-3 text-center text-sm text-slate-500">Signing in…</p> : null}
          </div>
        ) : (
          <div className="mt-6 space-y-4">
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void onSubmit(email);
              }}
              className="space-y-3"
            >
              <label className="block text-sm font-medium text-slate-700" htmlFor="email">
                Institute email
              </label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder={
                  role === "teacher"
                    ? `prof.patel@${config?.allowed_domain ?? "vitbhopal.ac.in"}`
                    : `puneet.24BCE10851@${config?.allowed_domain ?? "vitbhopal.ac.in"}`
                }
                className="w-full rounded-xl border border-slate-300 px-3 py-2.5 text-sm outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
              />
              {role === "teacher" ? (
                <div>
                  <label className="block text-sm font-medium text-slate-700" htmlFor="emp-id">
                    Employee ID
                  </label>
                  <input
                    id="emp-id"
                    inputMode="numeric"
                    value={empId}
                    onChange={(event) => setEmpId(event.target.value)}
                    placeholder="100675"
                    maxLength={6}
                    className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2.5 text-sm tracking-wide outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
                  />
                  <p className="mt-1 text-xs text-slate-500">
                    100 followed by three digits. Leave it empty if your email already contains it
                    (e.g. prof.patel.100675@).
                  </p>
                </div>
              ) : null}
              <button
                type="submit"
                disabled={busy}
                className={`w-full rounded-xl px-4 py-2.5 text-sm font-semibold text-white transition disabled:opacity-60 ${
                  role === "teacher"
                    ? "bg-indigo-600 hover:bg-indigo-700"
                    : "bg-emerald-600 hover:bg-emerald-700"
                }`}
              >
                {busy ? "Signing in…" : `Open ${entry.title.toLowerCase()}`}
              </button>
            </form>

            {demoAccounts.length ? (
              <div className="rounded-xl bg-slate-50 p-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Demo accounts
                </p>
                <div className="mt-2 space-y-2">
                  {demoAccounts.map((account) => (
                    <button
                      key={account.email}
                      type="button"
                      disabled={busy}
                      onClick={() => void onSubmit(account.email)}
                      className="flex w-full items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-xs transition hover:border-indigo-300 hover:bg-indigo-50 disabled:opacity-60"
                    >
                      <span className="font-medium text-slate-800">{account.label}</span>
                      <span className="text-slate-500">{account.email}</span>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            <p className="text-xs text-slate-500">
              Local sign-in is enabled because Google OAuth is not configured on this server. Set
              <code className="mx-1 rounded bg-slate-100 px-1 py-0.5">GOOGLE_CLIENT_ID</code>
              to switch to Google.
            </p>
          </div>
        )}

        {error ? (
          <p className="mt-4 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>
        ) : null}
      </div>

      <p className="mt-4 text-center text-xs text-slate-500">
        {role === "student"
          ? "Your login is created by your teacher — ask for the exact email on the class list."
          : "Teacher login uses your institute email plus your employee ID (100xxx). Any teacher can also create it from the Accounts page."}
      </p>
    </div>
  );
}
