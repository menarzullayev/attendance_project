"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { toast } from "sonner";

import { api } from "@/lib/api-client";
import { useAuthStore } from "@/stores/auth-store";

type LoginResponse = {
  access_token: string;
  refresh_token: string;
  expires_in: number;
  token_type: string;
};

type MeResponse = {
  id: number;
  email: string;
  role: string;
  full_name: string;
};

export default function LoginPage(): JSX.Element {
  const router = useRouter();
  const login = useAuthStore((s) => s.login);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const loginMutation = useMutation({
    mutationFn: async () => {
      const tokens = await api.post<LoginResponse>("/api/v1/auth/login", { email, password });
      // Store token immediately so /users/me can use it
      if (typeof window !== "undefined") {
        window.localStorage.setItem("sas-access-token", tokens.access_token);
      }
      // Fetch real user info
      const me = await api.get<MeResponse>("/api/v1/users/me");
      return { tokens, me };
    },
    onSuccess: ({ tokens, me }) => {
      login(
        { id: me.id, email: me.email, role: me.role },
        tokens.access_token,
        tokens.refresh_token,
      );
      toast.success(`Xush kelibsiz, ${me.full_name || me.email}`);
      router.push("/dashboard");
    },
    onError: (err) => {
      if (typeof window !== "undefined") {
        window.localStorage.removeItem("sas-access-token");
      }
      toast.error(`Kirish xatosi: ${(err as Error).message}`);
    },
  });

  function handleSubmit(e: React.FormEvent): void {
    e.preventDefault();
    loginMutation.mutate();
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-muted/30 p-4">
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-md rounded-2xl border border-border bg-card p-8 shadow-apple-lg"
      >
        <h1 className="text-2xl font-bold tracking-tight">SAS Login</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Sammu Attendance System
        </p>

        <div className="mt-6 space-y-4">
          <div>
            <label htmlFor="email" className="block text-sm font-medium">
              Email
            </label>
            <input
              id="email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full rounded-lg border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              required
              autoComplete="email"
              disabled={loginMutation.isPending}
            />
          </div>
          <div>
            <label htmlFor="password" className="block text-sm font-medium">
              Parol
            </label>
            <input
              id="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              required
              autoComplete="current-password"
              disabled={loginMutation.isPending}
              minLength={6}
            />
          </div>
          <button
            type="submit"
            disabled={loginMutation.isPending}
            className="w-full rounded-lg bg-primary py-2 text-sm font-medium text-primary-foreground shadow-apple-sm transition-all hover:shadow-apple-md disabled:opacity-50"
          >
            {loginMutation.isPending ? "Kutilmoqda..." : "Kirish"}
          </button>
        </div>

        <p className="mt-6 text-center text-xs text-muted-foreground">
          Dev: admin@local.dev / Test1234!
        </p>
      </form>
    </main>
  );
}
