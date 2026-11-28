import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api, setToken, getToken } from "./api";
import type { User } from "./types";

interface AuthValue {
  user: User | null;
  loading: boolean;
  loginDev: (email: string, empId?: string) => Promise<User>;
  loginGoogle: (credential: string) => Promise<User>;
  logout: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

interface AuthPayload {
  access_token: string;
  user: User;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const bootstrap = async () => {
      if (!getToken()) {
        setLoading(false);
        return;
      }
      try {
        const me = await api.get<User>("/api/me");
        if (!cancelled) setUser(me);
      } catch {
        setToken(null);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const onExpired = () => setUser(null);
    window.addEventListener("auth:expired", onExpired);
    return () => window.removeEventListener("auth:expired", onExpired);
  }, []);

  const finishLogin = useCallback((payload: AuthPayload) => {
    setToken(payload.access_token);
    setUser(payload.user);
    return payload.user;
  }, []);

  const loginDev = useCallback(
    async (email: string, empId = "") => {
      const payload = await api.post<AuthPayload>("/api/auth/dev", { email, emp_id: empId });
      return finishLogin(payload);
    },
    [finishLogin],
  );

  const loginGoogle = useCallback(
    async (credential: string) => {
      const payload = await api.post<AuthPayload>("/api/auth/google", { credential });
      return finishLogin(payload);
    },
    [finishLogin],
  );

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  const value = useMemo<AuthValue>(
    () => ({ user, loading, loginDev, loginGoogle, logout }),
    [user, loading, loginDev, loginGoogle, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
