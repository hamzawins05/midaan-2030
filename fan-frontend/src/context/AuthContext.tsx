import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { apiClient, ApiClientError, getStoredToken, setStoredToken } from "../api/client";
import type { UserProfileResponse } from "../types/api";

interface AuthContextValue {
  token: string | null;
  user: UserProfileResponse | null;
  loadingUser: boolean;
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: {
    email: string;
    password: string;
    full_name?: string;
    nationality_code?: string;
  }) => Promise<UserProfileResponse>;
  logout: () => void;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => getStoredToken());
  const [user, setUser] = useState<UserProfileResponse | null>(null);
  const [loadingUser, setLoadingUser] = useState<boolean>(() => Boolean(getStoredToken()));

  const refreshUser = useCallback(async () => {
    const activeToken = getStoredToken();
    if (!activeToken) {
      setUser(null);
      setLoadingUser(false);
      return;
    }
    setLoadingUser(true);
    try {
      const profile = await apiClient.getMe();
      setUser(profile);
    } catch (err) {
      if (err instanceof ApiClientError && (err.status === 401 || err.status === 403)) {
        setStoredToken(null);
        setToken(null);
        setUser(null);
      }
    } finally {
      setLoadingUser(false);
    }
  }, []);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  const login = useCallback(async (email: string, password: string) => {
    const tokenRes = await apiClient.login({ email, password });
    setStoredToken(tokenRes.access_token);
    setToken(tokenRes.access_token);
    const profile = await apiClient.getMe();
    setUser(profile);
  }, []);

  const register = useCallback(
    async (payload: {
      email: string;
      password: string;
      full_name?: string;
      nationality_code?: string;
    }) => {
      return apiClient.register(payload);
    },
    []
  );

  const logout = useCallback(() => {
    setStoredToken(null);
    setToken(null);
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        token,
        user,
        loadingUser,
        isAuthenticated: Boolean(token && user),
        login,
        register,
        logout,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
