// Who is signed in (FR-SEC-1, FR-SEC-2). The token is kept in this tab's sessionStorage, so a
// refresh keeps the user signed in and closing the tab signs them out; it is dropped when it
// expires, when the API refuses it, or on sign-out (D-059).

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api, onSignedOut, setToken } from "../api/client";
import type { Role, TokenResponse, User } from "../api/types";

const STORAGE_KEY = "biochem.session";

interface Session {
  token: string;
  expiresAt: string;
  user: User;
}

// "access_changed": an admin removed their own admin role or deactivated themselves (R28-02).
export type SignOutReason = "signed_out" | "expired" | "access_changed";

interface AuthValue {
  user: User | null;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: (reason?: SignOutReason) => void;
  /** Why the last session ended, for the sign-in page to explain. */
  lastSignOut: SignOutReason | null;
}

const AuthContext = createContext<AuthValue | null>(null);

function readSession(): Session | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const session = JSON.parse(raw) as Session;
    return Date.parse(session.expiresAt) > Date.now() ? session : null;
  } catch {
    return null; // storage blocked, or a value from an older version
  }
}

function writeSession(session: Session | null): void {
  try {
    if (session) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // storage blocked: the session then lasts until the page is reloaded
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(() => {
    const stored = readSession();
    setToken(stored?.token ?? null);
    return stored;
  });
  const [lastSignOut, setLastSignOut] = useState<SignOutReason | null>(null);
  const queryClient = useQueryClient();

  const signOut = useCallback((reason: SignOutReason = "signed_out") => {
    setToken(null);
    // Everything fetched for this user goes too, so the next person to sign in on this
    // browser never sees it, not even for a moment before their own data loads.
    queryClient.clear();
    writeSession(null);
    setSession(null);
    setLastSignOut(reason);
  }, [queryClient]);

  const signIn = useCallback(async (email: string, password: string) => {
    const response = await api<TokenResponse>("/auth/login", { method: "POST", json: { email, password } });
    const next = { token: response.access_token, expiresAt: response.expires_at, user: response.user };
    queryClient.clear();
    setToken(next.token);
    writeSession(next);
    setSession(next);
    setLastSignOut(null);
  }, [queryClient]);

  // The API refused the token: expired, or the account was deactivated since sign-in.
  useEffect(() => onSignedOut(() => signOut("expired")), [signOut]);

  // Sign out when the token runs out, rather than at the next failed request.
  useEffect(() => {
    if (!session) return;
    const remaining = Date.parse(session.expiresAt) - Date.now();
    const timer = window.setTimeout(() => signOut("expired"), Math.max(remaining, 0));
    return () => window.clearTimeout(timer);
  }, [session, signOut]);

  const value = useMemo(() => ({ user: session?.user ?? null, signIn, signOut, lastSignOut }),
    [session, signIn, signOut, lastSignOut]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}

/** The screens each role may use (REQUIREMENTS §2): admins see no patient data (Q9). */
export const CAN = {
  seePatients: (role: Role) => role === "lab_scientist" || role === "clinician",
  upload: (role: Role) => role === "lab_scientist",
  administer: (role: Role) => role === "admin",
};
