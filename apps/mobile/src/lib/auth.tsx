import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { ApiError, apiFetch, setSession } from "@/lib/api";
import { loadToken, removeAllOfflineTrips, saveAiConsent, saveToken } from "@/lib/storage";
import type { AuthResponse, AuthUser } from "@/lib/types";

interface AuthContextValue {
  user: AuthUser | null;
  /** True until the stored session has been checked, so screens do not flash the signed-out state. */
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: { email: string; password: string; display_name: string }) => Promise<void>;
  logout: () => Promise<void>;
  deleteAccount: (password: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  const clearDevice = useCallback(async () => {
    setSession(null);
    setUser(null);
    await Promise.all([saveToken(null), removeAllOfflineTrips()]);
  }, []);

  useEffect(() => {
    let active = true;
    void (async () => {
      const token = await loadToken();
      if (token) {
        setSession(token, () => void clearDevice());
        try {
          const me = await apiFetch<AuthUser>("/api/v1/auth/me");
          if (active) setUser(me);
        } catch (error) {
          // Offline keeps the session for the next launch; only a rejected token ends it.
          if (error instanceof ApiError && error.status === 401) await clearDevice();
        }
      }
      if (active) setLoading(false);
    })();
    return () => {
      active = false;
    };
  }, [clearDevice]);

  const open = useCallback(
    async (res: AuthResponse) => {
      setSession(res.access_token, () => void clearDevice());
      await saveToken(res.access_token);
      setUser(res.user);
    },
    [clearDevice],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      loading,
      login: async (email, password) =>
        open(await apiFetch<AuthResponse>("/api/v1/auth/login", { method: "POST", token: null, body: { email, password } })),
      // The app registers travelers only. Guide tools stay on the website.
      register: async (payload) =>
        open(
          await apiFetch<AuthResponse>("/api/v1/auth/register", {
            method: "POST",
            token: null,
            body: { ...payload, role: "TRAVELER" },
          }),
        ),
      logout: async () => {
        try {
          await apiFetch<void>("/api/v1/auth/logout", { method: "POST" });
        } catch {
          // Signing out must work offline; the server session then expires on its own.
        }
        await clearDevice();
      },
      deleteAccount: async (password) => {
        await apiFetch<void>("/api/v1/auth/me", { method: "DELETE", body: { password } });
        await Promise.all([clearDevice(), saveAiConsent(false)]);
      },
    }),
    [user, loading, open, clearDevice],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
