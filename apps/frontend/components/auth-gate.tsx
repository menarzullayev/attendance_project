"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useAuthStore } from "@/stores/auth-store";

type Props = {
  children: React.ReactNode;
};

/**
 * Wraps dashboard children — redirects to /login if not authenticated.
 * Renders nothing while checking (avoids flash of dashboard).
 */
export function AuthGate({ children }: Props): JSX.Element | null {
  const router = useRouter();
  const accessToken = useAuthStore((s) => s.accessToken);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    // Allow brief SSR-to-hydration moment, then enforce
    if (!accessToken) {
      router.replace("/login");
      return;
    }
    setChecked(true);
  }, [accessToken, router]);

  if (!checked) {
    return null;
  }

  return <>{children}</>;
}
