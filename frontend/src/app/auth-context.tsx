import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { apiRequest, tokenStorage } from "../lib/api";
import { CurrentUserSchema, TokenPairSchema, type CurrentUser } from "../lib/schemas";

interface AuthContextValue {
  user: CurrentUser | null;
  activeOrgId: string | null;
  isLoading: boolean;
  setActiveOrgId: (orgId: string) => void;
  login: (email: string, password: string) => Promise<void>;
  register: (fullName: string, email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [activeOrgId, setActiveOrgIdState] = useState<string | null>(tokenStorage.getActiveOrg());
  const [isLoading, setIsLoading] = useState(true);

  const syncDefaultOrg = useCallback((profile: CurrentUser) => {
    const stored = tokenStorage.getActiveOrg();
    const exists = profile.memberships.some((m) => m.organization_id === stored);
    if (stored && exists) {
      setActiveOrgIdState(stored);
      return;
    }
    const firstOrg = profile.memberships[0]?.organization_id ?? null;
    tokenStorage.setActiveOrg(firstOrg);
    setActiveOrgIdState(firstOrg);
  }, []);

  const refreshProfile = useCallback(async () => {
    const token = tokenStorage.getAccess();
    if (!token) {
      setUser(null);
      setActiveOrgIdState(null);
      setIsLoading(false);
      return;
    }
    try {
      const profile = await apiRequest("/api/v1/auth/me", CurrentUserSchema);
      setUser(profile);
      syncDefaultOrg(profile);
    } catch {
      tokenStorage.clear();
      tokenStorage.setActiveOrg(null);
      setUser(null);
      setActiveOrgIdState(null);
    } finally {
      setIsLoading(false);
    }
  }, [syncDefaultOrg]);

  useEffect(() => {
    void refreshProfile();
  }, [refreshProfile]);

  const setActiveOrgId = useCallback((orgId: string) => {
    tokenStorage.setActiveOrg(orgId);
    setActiveOrgIdState(orgId);
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      const tokens = await apiRequest("/api/v1/auth/login", TokenPairSchema, {
        method: "POST",
        body: { email, password },
        auth: false,
      });
      tokenStorage.setTokens(tokens.access_token, tokens.refresh_token);
      const profile = await apiRequest("/api/v1/auth/me", CurrentUserSchema);
      setUser(profile);
      syncDefaultOrg(profile);
    },
    [syncDefaultOrg],
  );

  const register = useCallback(
    async (fullName: string, email: string, password: string) => {
      await apiRequest("/api/v1/auth/register", null, {
        method: "POST",
        body: { full_name: fullName, email, password },
        auth: false,
      });
      await login(email, password);
    },
    [login],
  );

  const logout = useCallback(async () => {
    const refresh = tokenStorage.getRefresh();
    if (refresh) {
      try {
        await apiRequest("/api/v1/auth/logout", null, {
          method: "POST",
          body: { refresh_token: refresh },
        });
      } catch {
        // Proceed clearing local session even if token was already revoked.
      }
    }
    tokenStorage.clear();
    tokenStorage.setActiveOrg(null);
    setUser(null);
    setActiveOrgIdState(null);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      activeOrgId,
      isLoading,
      setActiveOrgId,
      login,
      register,
      logout,
      refreshProfile,
    }),
    [user, activeOrgId, isLoading, setActiveOrgId, login, register, logout, refreshProfile],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider.");
  return ctx;
}
