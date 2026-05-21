import { create } from "zustand";
import { persist } from "zustand/middleware";

export type AuthUser = {
  id: number;
  email: string;
  role: string;
};

type AuthState = {
  user: AuthUser | null;
  accessToken: string | null;
  refreshToken: string | null;
  login: (user: AuthUser, access: string, refresh: string) => void;
  logout: () => void;
  isAuthenticated: () => boolean;
};

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null,
      accessToken: null,
      refreshToken: null,
      login: (user, access, refresh) => {
        if (typeof window !== "undefined") {
          window.localStorage.setItem("sas-access-token", access);
          window.localStorage.setItem("sas-refresh-token", refresh);
        }
        set({ user, accessToken: access, refreshToken: refresh });
      },
      logout: () => {
        if (typeof window !== "undefined") {
          window.localStorage.removeItem("sas-access-token");
          window.localStorage.removeItem("sas-refresh-token");
        }
        set({ user: null, accessToken: null, refreshToken: null });
      },
      isAuthenticated: () => get().accessToken !== null,
    }),
    { name: "sas-auth" },
  ),
);
