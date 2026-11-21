import Link from "next/link";

export default function NotFound(): JSX.Element {
  return (
    <main className="flex min-h-screen items-center justify-center bg-muted/30 p-4">
      <div className="w-full max-w-md rounded-2xl border border-border bg-card p-8 shadow-apple-lg text-center">
        <div className="text-6xl">🔍</div>
        <h1 className="mt-4 text-2xl font-bold tracking-tight">
          Sahifa topilmadi
        </h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Siz qidirgan sahifa mavjud emas yoki ko'chirilgan.
        </p>
        <Link
          href="/dashboard"
          className="mt-6 inline-block rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground shadow-apple-sm hover:shadow-apple-md transition-all"
        >
          Bosh sahifaga
        </Link>
      </div>
    </main>
  );
}
