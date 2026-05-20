"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Camera as CameraIcon,
  CheckCircle2,
  Users,
} from "lucide-react";

import { api } from "@/lib/api-client";

type Health = { status: string; environment: string; version: string };
type TodayResponse = { date: string; total_present: number };
type CameraList = {
  items: Array<{ id: number; status: string }>;
  total: number;
};
type UserList = { total: number };

export default function DashboardPage(): JSX.Element {
  const { data: health } = useQuery({
    queryKey: ["health"],
    queryFn: () => api.get<Health>("/api/v1/health"),
    refetchInterval: 30_000,
  });

  const { data: today } = useQuery({
    queryKey: ["today-summary"],
    queryFn: () => api.get<TodayResponse>("/api/v1/attendance/today"),
    refetchInterval: 60_000,
  });

  const { data: cameras } = useQuery({
    queryKey: ["cameras-summary"],
    queryFn: () => api.get<CameraList>("/api/v1/cameras"),
    refetchInterval: 60_000,
  });

  const { data: users } = useQuery({
    queryKey: ["users-summary"],
    queryFn: () => api.get<UserList>("/api/v1/users?limit=1"),
  });

  const activeCameras =
    cameras?.items.filter((c) => c.status === "active").length ?? 0;

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Dashboard</h1>
        <p className="mt-2 text-muted-foreground">
          Real-time davomat statistikasi · {health?.environment ?? "loading"}
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard
          Icon={CheckCircle2}
          label="Tizim holati"
          value={health?.status ?? "..."}
          subtitle={`v${health?.version ?? "?"}`}
          accent="green"
        />
        <KpiCard
          Icon={Users}
          label="Bugun keldi"
          value={today?.total_present ?? 0}
          subtitle="kishi"
          href="/today"
          accent="blue"
        />
        <KpiCard
          Icon={CameraIcon}
          label="Aktiv kameralar"
          value={`${activeCameras}/${cameras?.total ?? 0}`}
          subtitle="ulangan"
          href="/cameras"
          accent="purple"
        />
        <KpiCard
          Icon={Activity}
          label="Foydalanuvchilar"
          value={users?.total ?? 0}
          subtitle="ro'yxatda"
          href="/users"
          accent="orange"
        />
      </div>

      <div className="rounded-2xl border border-border bg-card p-8 shadow-apple-sm">
        <h2 className="text-lg font-semibold mb-2">Tezkor harakatlar</h2>
        <p className="text-sm text-muted-foreground mb-6">
          Eng ko'p ishlatiladigan funksiyalar
        </p>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <QuickLink
            href="/live"
            title="Live Feed"
            desc="Real-time davomat eventlari"
          />
          <QuickLink
            href="/today"
            title="Bugungi davomat"
            desc="Bugun kelganlar ro'yxati"
          />
          <QuickLink
            href="/reports"
            title="Hisobotlar"
            desc="PDF/Excel export"
          />
          <QuickLink
            href="/analytics"
            title="Analitika"
            desc="Grafiklar va trendlar"
          />
          <QuickLink
            href="/users"
            title="Foydalanuvchilar"
            desc="Talabalar/o'qituvchilar"
          />
          <QuickLink href="/cameras" title="Kameralar" desc="Camera mgmt" />
        </div>
      </div>
    </div>
  );
}

type KpiCardProps = {
  Icon: typeof CheckCircle2;
  label: string;
  value: string | number;
  subtitle?: string;
  href?: string;
  accent?: "green" | "blue" | "purple" | "orange";
};

function KpiCard({
  Icon,
  label,
  value,
  subtitle,
  href,
  accent = "blue",
}: KpiCardProps): JSX.Element {
  const accentClass = {
    green: "text-green-600",
    blue: "text-blue-600",
    purple: "text-purple-600",
    orange: "text-orange-600",
  }[accent];

  const content = (
    <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm transition-all hover:shadow-apple-md">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-muted-foreground">{label}</p>
        <Icon className={`h-5 w-5 ${accentClass}`} />
      </div>
      <p className="mt-2 text-3xl font-bold tracking-tight">{value}</p>
      {subtitle && (
        <p className="mt-1 text-xs text-muted-foreground">{subtitle}</p>
      )}
    </div>
  );

  if (href) {
    return (
      <Link href={href as never} className="block">
        {content}
      </Link>
    );
  }
  return content;
}

function QuickLink({
  href,
  title,
  desc,
}: {
  href: string;
  title: string;
  desc: string;
}): JSX.Element {
  return (
    <Link
      href={href as never}
      className="block rounded-xl border border-border bg-background p-4 transition-all hover:bg-accent hover:shadow-apple-sm ease-apple-spring"
    >
      <p className="font-medium">{title}</p>
      <p className="mt-1 text-xs text-muted-foreground">{desc}</p>
    </Link>
  );
}
