"use client";
import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import SignIn from "@/views/SignIn";
import { ErrorPanel, Loading } from "@/components/ui";
import { api, ApiError } from "./api";

export type User = { user_id: string; username: string; role: "viewer" | "analyst" | "admin"; email: string | null; disabled: boolean; created_at?: string; last_login_at?: string | null; shared_access?: boolean; can_edit?: boolean };
export type AuthState = { auth_enabled: boolean; user: User | null; setup_needed: boolean; registration?: "invite" | "open" };
type Ctx = { state: AuthState | null; refresh: () => void; signOut: () => void };
const AuthContext = createContext<Ctx>({ state: null, refresh: () => undefined, signOut: () => undefined });
export const useAuth = () => useContext(AuthContext);

/** Whether the person may change things in the active project. The backend decides and enforces the same rule. */
export function useCanEdit(): boolean {
  const { state } = useAuth();
  return !state?.auth_enabled || !!state.user?.can_edit;
}

export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const refresh = useCallback(() => {
    api<AuthState>("/api/auth/state").then((s) => { setState(s); setError(null); }).catch(setError);
  }, []);
  useEffect(() => {
    refresh();
    const out = () => setState((s) => (s ? { ...s, user: null } : s));
    window.addEventListener("geopulse:signed-out", out);
    return () => window.removeEventListener("geopulse:signed-out", out);
  }, [refresh]);
  const signOut = useCallback(() => {
    api("/api/auth/logout", { method: "POST" }).catch(() => undefined).finally(refresh);
  }, [refresh]);
  if (error && !state) return <div className="mx-auto max-w-xl p-8"><ErrorPanel error={error} onRetry={refresh} /></div>;
  if (!state) return <div className="p-8"><Loading label="Connecting…" /></div>;
  if (state.auth_enabled && !state.user) return <SignIn setup={state.setup_needed} open={state.registration === "open"} onDone={() => window.location.reload() /* nothing that was asked for without the sign-in is used after it */} />;
  return <AuthContext.Provider value={{ state, refresh, signOut }}>{children}</AuthContext.Provider>;
}
