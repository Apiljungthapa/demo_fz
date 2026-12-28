import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router";
import { SESSION_ENDED, api, currentPortal, hasSessionMarker, setTabPortal } from "./api";
import type { Admin, SessionResponse } from "./types";
import { ADMIN, STAFF_LOGIN } from "../config/admin";
import { OPS } from "../ops/paths";

export type Portal = "admin" | "staff";

/** Which login page this tab used, so an expired session goes back to the right one. */
export const loginPath = (portal?: Portal) => ((portal ?? currentPortal()) === "staff" ? STAFF_LOGIN : `${ADMIN}/login`);

interface AuthState {
  admin: Admin | null;
  loading: boolean;
  login: (email: string, password: string, portal: Portal) => Promise<void>;
  logout: () => Promise<void>;
  setSession: (res: SessionResponse) => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  // The login is a cookie that scripts cannot read. Its readable twin tells us whether there is one worth asking about.
  const [hasSession, setHasSession] = useState(hasSessionMarker);

  useEffect(() => {
    const ended = () => {
      setHasSession(false);
      queryClient.removeQueries({ queryKey: ["admin"] });
    };
    window.addEventListener(SESSION_ENDED, ended);
    return () => window.removeEventListener(SESSION_ENDED, ended);
  }, [queryClient]);

  const me = useQuery({
    queryKey: ["admin", "me"],
    queryFn: () => api<Admin>("/api/admin/auth/me"),
    enabled: hasSession,
    staleTime: 5 * 60_000,
    retry: false,
  });

  const setSession = useCallback(
    (res: SessionResponse) => {
      queryClient.setQueryData(["admin", "me"], res.admin);
      setHasSession(true);
    },
    [queryClient],
  );

  const login = useCallback(
    async (email: string, password: string, portal: Portal) => {
      const res = await api<SessionResponse>("/api/admin/auth/login", { method: "POST", body: { email, password, portal } });
      setTabPortal(portal);
      setSession(res);
    },
    [setSession],
  );

  const logout = useCallback(async () => {
    try {
      await api<void>("/api/admin/auth/logout", { method: "POST" });
    } catch {
      // Even if the server cannot be reached, forget the login on this screen.
    }
    setHasSession(false);
    queryClient.removeQueries({ queryKey: ["admin"] });
  }, [queryClient]);

  // A login that the server no longer accepts counts as logged out.
  const admin = hasSession && !me.isError ? (me.data ?? null) : null;
  const value = useMemo<AuthState>(
    () => ({ admin, loading: hasSession && me.isPending, login, logout, setSession }),
    [admin, hasSession, me.isPending, login, logout, setSession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

export function RequireAdmin({ children }: { children: ReactNode }) {
  const { admin, loading } = useAuth();
  const location = useLocation();
  if (loading) return <div className="loading">Loading…</div>;
  if (!admin) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`${loginPath()}?next=${next}`} replace />;
  }
  return <>{children}</>;
}

/** Whether this login has the part ticked (an owner has every part). */
/** `permission`: one part, or several with "|" between them when any one of them is enough. */
export function can(admin: Admin | null | undefined, permission: string): boolean {
  return !!admin && permission.split("|").some((p) => admin.permissions.includes(p));
}

export function useCan(permission: string): boolean {
  return can(useAuth().admin, permission);
}

/** The first screen a person may open: where they land after logging in, and where a screen they may not open sends them. */
export function homePath(admin: Admin | null | undefined): string {
  const screens: [string, string][] = [
    ["dashboard", admin?.role === "admin" ? ADMIN : OPS.business],
    ["bookings", ADMIN + "/bookings"],
    ["frontdesk", OPS.rooms],
    ["pos", OPS.pos],
    ["kitchen", OPS.kitchen],
    ["stock", OPS.stock],
    ["reports", OPS.reports],
    ["rooms", ADMIN + "/rooms"],
    ["prices", ADMIN + "/prices"],
    ["gallery", ADMIN + "/gallery"],
    ["menu", ADMIN + "/menu"],
    ["staff", ADMIN + "/team"],
    ["payroll", OPS.payroll],
    ["biometric", ADMIN + "/biometric"],
    ["settings", OPS.settings],
    ["activity", ADMIN + "/activity"],
  ];
  return screens.find(([p]) => can(admin, p))?.[1] ?? ADMIN + "/account";
}

/** A screen only people with this part ticked may open. Anyone else goes to the first screen they may open. */
export function RequirePerm({ perm, children }: { perm: string; children: ReactNode }) {
  const { admin } = useAuth();
  const location = useLocation();
  if (!admin || can(admin, perm)) return <>{children}</>;
  const home = homePath(admin);
  if (home === location.pathname) return <div className="loading">Your account cannot open anything here yet. Ask the owner to tick a part for you.</div>;
  return <Navigate to={home} replace />;
}
