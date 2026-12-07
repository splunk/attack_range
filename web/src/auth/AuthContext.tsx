import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { login as loginRequest, setUnauthorizedHandler } from "@/api/client";
import { clearSession, readSession, writeSession, type Session } from "@/auth/storage";

type AuthValue = Session & {
  expired: boolean;
  login: (user: string, password: string) => Promise<void>;
  logout: () => void;
  replaceSession: (apiKey: string, user: string) => void;
};

const AuthContext = createContext<AuthValue | null>(null);

const empty: Session = { apiKey: "", user: "" };

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session>(readSession);
  const [expired, setExpired] = useState(false);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      clearSession();
      setSession(empty);
      setExpired(true);
    });
  }, []);

  const login = useCallback(async (user: string, password: string) => {
    const result = await loginRequest(user, password);
    const name = user.trim();
    writeSession(result.api_key, name);
    setSession({ apiKey: result.api_key, user: name });
    setExpired(false);
  }, []);

  const logout = useCallback(() => {
    clearSession();
    setSession(empty);
    setExpired(false);
  }, []);

  const replaceSession = useCallback((apiKey: string, user: string) => {
    writeSession(apiKey, user);
    setSession({ apiKey, user });
    setExpired(false);
  }, []);

  const value = useMemo(
    () => ({ ...session, expired, login, logout, replaceSession }),
    [session, expired, login, logout, replaceSession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used within AuthProvider");
  return value;
}
