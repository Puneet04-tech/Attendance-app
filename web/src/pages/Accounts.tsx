import { useCallback, useEffect, useState } from "react";

import { api, ApiError } from "../api";
import { Badge, Card, EmptyState, Spinner } from "../components/ui";
import type { AccountLists, User } from "../types";

type NewRole = "student" | "teacher";

export default function Accounts() {
  const [lists, setLists] = useState<AccountLists | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [empId, setEmpId] = useState("");
  const [role, setRole] = useState<NewRole>("student");
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<User[]>([]);

  const load = useCallback(async () => {
    try {
      setLists(await api.get<AccountLists>("/api/accounts"));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load accounts");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const create = async () => {
    if (!email.trim()) {
      setError("Enter the institute email address.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const account = await api.post<User>("/api/accounts", {
        email: email.trim(),
        name: name.trim(),
        role,
        emp_id: role === "teacher" ? empId.trim() : "",
      });
      setCreated((rows) => [account, ...rows]);
      setEmail("");
      setName("");
      setEmpId("");
      setNotice(
        `${account.email} can now sign in — as a ${account.role}` +
          (account.reg_no ? ` (${account.reg_no}).` : "."),
      );
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the account");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Accounts</h1>
        <p className="mt-1 text-sm text-slate-600">
          Create a login for a colleague or a student. They sign in with that email and land in
          their own console — no admin needed.
        </p>
      </header>

      {error ? <p className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p> : null}
      {notice ? (
        <p className="rounded-xl bg-indigo-50 px-4 py-3 text-sm text-indigo-800">{notice}</p>
      ) : null}

      <Card className="p-5">
        <h2 className="text-sm font-semibold text-slate-900">Create an account</h2>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <label className="block text-sm">
            <span className="font-medium text-slate-700">Institute email</span>
            <input
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="ananya.24BCE12345@vitbhopal.ac.in"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
            />
          </label>
          <label className="block text-sm">
            <span className="font-medium text-slate-700">Name (optional)</span>
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Ananya Patel"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
            />
          </label>
        </div>

        {role === "teacher" ? (
          <label className="mt-3 block text-sm">
            <span className="font-medium text-slate-700">Employee ID</span>
            <input
              value={empId}
              onChange={(event) => setEmpId(event.target.value)}
              placeholder="100675"
              inputMode="numeric"
              maxLength={6}
              className="mt-1 w-40 rounded-lg border border-slate-300 px-3 py-2 text-sm tracking-wide outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
            />
            <span className="ml-2 text-xs text-slate-500">
              100 followed by three digits; not needed if the email contains it.
            </span>
          </label>
        ) : null}

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <div className="inline-flex rounded-xl border border-slate-300 p-1">
            {(["student", "teacher"] as NewRole[]).map((value) => (
              <button
                key={value}
                type="button"
                onClick={() => setRole(value)}
                className={`rounded-lg px-3 py-1.5 text-sm font-medium capitalize transition ${
                  role === value ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {value}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => void create()}
            disabled={busy}
            className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-60"
          >
            {busy ? "Creating…" : "Create account"}
          </button>
        </div>

        <p className="mt-3 text-xs text-slate-500">
          {role === "student"
            ? "The email must contain the registration number — it is taken from there and matched in any case (24bce10851 = 24BCE10851)."
            : "Teacher logins are identified by the employee ID (100xxx) and can create subjects, sessions and other accounts."}
        </p>
      </Card>

      {created.length ? (
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-900">Created just now</h2>
          <ul className="mt-3 divide-y divide-slate-100 text-sm">
            {created.map((account) => (
              <li key={account.id} className="flex flex-wrap items-center gap-2 py-2">
                <span className="font-medium text-slate-900">{account.email}</span>
                <Badge tone={account.role === "teacher" ? "indigo" : "slate"}>{account.role}</Badge>
                <span className="text-xs text-slate-500">
                  {account.reg_no ?? account.name}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      {lists === null ? <Spinner label="Loading accounts" /> : null}

      <section className="grid gap-4 lg:grid-cols-2">
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-900">Teachers</h2>
            <span className="text-xs text-slate-500">{lists?.teachers.length ?? 0}</span>
          </div>
          <ul className="divide-y divide-slate-100 text-sm">
            {(lists?.teachers ?? []).map((teacher) => (
              <li key={teacher.id} className="px-4 py-3">
                <p className="font-medium text-slate-900">{teacher.name}</p>
                <p className="text-xs text-slate-500">{teacher.email}</p>
              </li>
            ))}
          </ul>
        </div>

        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-900">Students in your subjects</h2>
            <span className="text-xs text-slate-500">{lists?.students.length ?? 0}</span>
          </div>
          <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto text-sm">
            {(lists?.students ?? []).map((student) => (
              <li key={student.id} className="flex items-center justify-between px-4 py-3">
                <div>
                  <p className="font-medium text-slate-900">{student.name}</p>
                  <p className="text-xs text-slate-500">{student.email}</p>
                </div>
                <span className="text-xs font-semibold tabular-nums text-slate-600">
                  {student.reg_no}
                </span>
              </li>
            ))}
          </ul>
          {lists && lists.students.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title="No students yet"
                description="Create student accounts here, then add them to a subject."
              />
            </div>
          ) : null}
        </div>
      </section>
    </div>
  );
}
