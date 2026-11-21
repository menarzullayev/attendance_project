"use client";

import Link from "next/link";
import { useEffect } from "react";

type Props = {
  error: Error & { digest?: string };
  reset: () => void;
};

export default function ErrorPage({ error, reset }: Props): JSX.Element {
  useEffect(() => {
    // Log to monitoring (Phase 4: Sentry/GlitchTip)
    if (process.env.NODE_ENV === "development") {
      // Allowed in dev for debugging
      // eslint-disable-next-line no-console
      console.error(error);
    }
  }, [error]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-muted/30 p-4">
      <div className="w-full max-w-md rounded-2xl border border-border bg-card p-8 shadow-apple-lg text-center">
        <div className="text-6xl">⚠️</div>
        <h1 className="mt-4 text-2xl font-bold tracking-tight">Xato yuz berdi</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Kutilmagan xato yuz berdi. Iltimos qaytadan urinib ko'ring.
        </p>
        {error.digest && (
          <p className="mt-4 font-mono text-xs text-muted-foreground">
            ID: {error.digest}
          </p>
        )}
        <div className="mt-6 flex gap-2 justify-center">
          <button
            type="button"
            onClick={reset}
            className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground shadow-apple-sm hover:shadow-apple-md transition-all"
          >
            Qayta urinish
          </button>
          <Link
            href="/dashboard"
            className="rounded-lg border border-border px-4 py-2 text-sm font-medium hover:bg-accent transition-all"
          >
            Bosh sahifaga
          </Link>
        </div>
      </div>
    </main>
  );
}
