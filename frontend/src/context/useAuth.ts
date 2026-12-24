import { createContext, useContext } from "react";

import type { UserProfile } from "../types/api";

export interface AuthContextValue {
  token: string | null;
  user: UserProfile | null;
  loading: boolean;
  sessionExpired: boolean;
  setSession: (token: string, user: UserProfile) => void;
  refreshProfile: () => Promise<void>;
  logout: () => void;
}

export const AuthContext = createContext<AuthContextValue | undefined>(
  undefined
);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
