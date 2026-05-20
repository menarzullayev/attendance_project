"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";

type Health = {
  status: string;
  service: string;
  version: string;
  environment: string;
  timestamp: string;
};

export default function DashboardPage(): JSX.Element {
  const { data: health, isLoading } = useQuery({
    queryKey: ["health"],
    queryFn: () => api.get<Health>("/api/v1/health"),
    refetchInterval: 30_000,
  });

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Dashboard</h1>
        <p className="mt-2 text-muted-foreground">
          Real-time attendance overview
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <KpiCard
          label="System Status"
          value={isLoading ? "..." : (health?.status ?? "unknown")}
          subtitle={health?.environment}
        />
        <KpiCard label="Today's Presence" value="—" subtitle="loading" />
        <KpiCard label="Camera Status" value="—" subtitle="loading" />
      </div>
    </div>
  );
}

type KpiCardProps = {
  label: string;
  value: string;
  subtitle?: string;
};

function KpiCard({ label, value, subtitle }: KpiCardProps): JSX.Element {
  return (
    <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
      <p className="text-sm font-medium text-muted-foreground">{label}</p>
      <p className="mt-2 text-3xl font-bold tracking-tight">{value}</p>
      {subtitle && (
        <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>
      )}
    </div>
  );
}
