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

type Ready = {
  status: string;
  database: boolean;
  timestamp: string;
};

export default function SettingsPage(): JSX.Element {
  const { data: health } = useQuery({
    queryKey: ["system-health"],
    queryFn: () => api.get<Health>("/api/v1/health"),
    refetchInterval: 30_000,
  });

  const { data: ready } = useQuery({
    queryKey: ["system-ready"],
    queryFn: () => api.get<Ready>("/api/v1/ready"),
    refetchInterval: 30_000,
  });

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Sozlamalar</h1>
        <p className="mt-2 text-muted-foreground">
          Tizim holati va konfiguratsiya
        </p>
      </div>

      <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
        <h2 className="text-lg font-semibold mb-4">Tizim ma'lumotlari</h2>
        <div className="space-y-3 text-sm">
          <InfoRow
            label="Servis"
            value={health?.service ?? "..."}
          />
          <InfoRow label="Versiya" value={health?.version ?? "..."} />
          <InfoRow
            label="Muhit"
            value={health?.environment ?? "..."}
          />
          <InfoRow
            label="Database"
            value={
              ready?.database === true
                ? "Ulangan"
                : ready?.database === false
                  ? "Uzilgan"
                  : "..."
            }
            status={ready?.database ? "ok" : "warn"}
          />
          <InfoRow
            label="API holati"
            value={health?.status ?? "..."}
            status={health?.status === "ok" ? "ok" : "warn"}
          />
        </div>
      </div>

      <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
        <h2 className="text-lg font-semibold mb-2">AI sozlamalari</h2>
        <p className="text-sm text-muted-foreground mb-4">
          AI parametrlari .env faylida sozlanadi. Production'da admin kerak.
        </p>
        <div className="space-y-2 text-xs font-mono text-muted-foreground">
          <div>AI_MODEL_NAME = buffalo_l</div>
          <div>AI_DEVICE = cuda (prod) / cpu (dev)</div>
          <div>AI_CONFIDENCE_THRESHOLD = 0.50</div>
          <div>AI_DEDUPE_WINDOW_SECONDS = 10</div>
        </div>
      </div>

      <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
        <h2 className="text-lg font-semibold mb-2">Sync sozlamalari</h2>
        <div className="space-y-2 text-xs font-mono text-muted-foreground">
          <div>SYNC_BATCH_SIZE = 100</div>
          <div>SYNC_INTERVAL_SECONDS = 60</div>
          <div>SYNC_MAX_RETRY = 6</div>
        </div>
      </div>
    </div>
  );
}

function InfoRow({
  label,
  value,
  status,
}: {
  label: string;
  value: string;
  status?: "ok" | "warn" | "err";
}): JSX.Element {
  const statusColor = {
    ok: "text-green-600",
    warn: "text-yellow-600",
    err: "text-red-600",
  };
  return (
    <div className="flex items-center justify-between border-b border-border pb-2 last:border-0 last:pb-0">
      <span className="text-muted-foreground">{label}</span>
      <span
        className={
          "font-medium " + (status ? statusColor[status] : "")
        }
      >
        {value}
      </span>
    </div>
  );
}
