import Link from "next/link";

export default function HomePage(): JSX.Element {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center p-12">
      <div className="max-w-2xl text-center">
        <h1 className="text-5xl font-bold tracking-tight">
          Sammu Attendance System
        </h1>
        <p className="mt-4 text-lg text-muted-foreground">
          AI-powered face recognition attendance platform for Samarqand Davlat
          Universiteti
        </p>
        <div className="mt-8 flex gap-4 justify-center">
          <Link
            href="/dashboard"
            className="rounded-lg bg-primary px-6 py-3 text-primary-foreground font-medium shadow-apple-md hover:shadow-apple-lg transition-all duration-200 ease-apple-spring"
          >
            Dashboard
          </Link>
          <Link
            href="/login"
            className="rounded-lg border border-border px-6 py-3 font-medium hover:bg-accent transition-all duration-200"
          >
            Login
          </Link>
        </div>
      </div>
    </main>
  );
}
