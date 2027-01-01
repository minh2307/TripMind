"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ApiError, apiFetch, getStoredToken, removePersonalOfflineTrips } from "@/lib/api";

export interface AuthUser {
  id: string;
  email: string;
  display_name: string;
  role: string;
  is_verified_local_guide?: boolean;
  commission_tier?: string;
  verified_contributions_count?: number;
}

interface AuthResponse {
  access_token: string;
  role: string;
  user: AuthUser;
}

interface AuthContextValue {
  user: AuthUser | null;
  token: string | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<AuthUser>;
  register: (payload: {
    email: string;
    password: string;
    display_name: string;
    role: "TRAVELER" | "TOUR_GUIDE";
  }) => Promise<AuthUser>;
  logout: () => Promise<void>;
  refreshMe: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function getDefaultRouteForRole(role?: string | null): string {
  if (role === "ADMIN" || role === "DATA_ADMIN") return "/data-portal";
  if (role === "TOUR_GUIDE") return "/guide/studio";
  return "/explore";
}

export function isAdminRole(role?: string | null): boolean {
  return role === "ADMIN" || role === "DATA_ADMIN";
}

export function isGuideRole(role?: string | null): boolean {
  return role === "TOUR_GUIDE" || isAdminRole(role);
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshMe = useCallback(async (overrideToken?: string | null) => {
    const activeToken = overrideToken === undefined ? getStoredToken() : overrideToken;

    if (!activeToken) {
      setToken(null);
      setUser(null);
      setLoading(false);
      return;
    }

    try {
      const me = await apiFetch<AuthUser>("/api/v1/auth/me", { token: activeToken });
      if (getStoredToken() !== activeToken) return;
      setToken(activeToken);
      setUser(me);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401 && getStoredToken() === activeToken) {
        window.localStorage.removeItem("tripmind_token");
        setToken(null);
        setUser(null);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshMe();
  }, [refreshMe]);

  const login = useCallback(async (email: string, password: string): Promise<AuthUser> => {
    const res = await apiFetch<AuthResponse>("/api/v1/auth/login", {
      method: "POST",
      token: null,
      body: JSON.stringify({ email, password }),
    });
    if (typeof window !== "undefined") {
      window.localStorage.setItem("tripmind_token", res.access_token);
    }
    setToken(res.access_token);
    setUser(res.user);
    return res.user;
  }, []);

  const register = useCallback(
    async (payload: {
      email: string;
      password: string;
      display_name: string;
      role: "TRAVELER" | "TOUR_GUIDE";
    }): Promise<AuthUser> => {
      const res = await apiFetch<AuthResponse>("/api/v1/auth/register", {
        method: "POST",
        token: null,
        body: JSON.stringify(payload),
      });
      if (typeof window !== "undefined") {
        window.localStorage.setItem("tripmind_token", res.access_token);
      }
      setToken(res.access_token);
      setUser(res.user);
      return res.user;
    },
    []
  );

  const logout = useCallback(async () => {
    const activeToken = getStoredToken();
    if (activeToken) {
      try {
        await apiFetch<void>("/api/v1/auth/logout", { method: "POST", token: activeToken });
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 401) throw error;
      }
    }
    if (getStoredToken() === activeToken) {
      window.localStorage.removeItem("tripmind_token");
      removePersonalOfflineTrips();
      setToken(null);
      setUser(null);
    }
  }, []);

  return (
    <AuthContext.Provider value={{ user, token, loading, login, register, logout, refreshMe }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
