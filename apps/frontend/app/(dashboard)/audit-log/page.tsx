"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import { formatDateTime } from "@/lib/utils";

type AuditEntry = {
  id: number;
  actor_id: number | null;
  actor_email: string | null;
  action: string;
  resource: string | null;
  ip_address: string | null;
  timestamp: string;
};

type AuditList = {
  items: AuditEntry[];
  total: number;
  limit: number;
  offset: number;
};

export default function AuditPage(): JSX.Element {
  const { data, isLoading } = useQuery({
    queryKey: ["audit"],
    queryFn: () => api.get<AuditList>("/api/v1/audit?limit=100"),
    refetchInterval: 60_000,
  });

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Audit Log</h1>
        <p className="mt-2 text-muted-foreground">
          Tizimdagi barcha mutatsiyalar ro'yxati (faqat admin)
        </p>
      </div>

      {isLoading && <p className="text-muted-foreground">Yuklanyapti...</p>}

      <div className="rounded-2xl border border-border bg-card shadow-apple-sm overflow-hidden">
        <table className="w-full text-sm">
          <thead className="border-b border-border bg-muted/50">
            <tr>
              <th className="px-4 py-3 text-left font-medium">Vaqt</th>
              <th className="px-4 py-3 text-left font-medium">Kim</th>
              <th className="px-4 py-3 text-left font-medium">Amal</th>
              <th className="px-4 py-3 text-left font-medium">IP</th>
            </tr>
          </thead>
          <tbody>
            {data?.items.map((entry) => (
              <tr
                key={entry.id}
                className="border-b border-border last:border-0 hover:bg-muted/30 transition-colors"
              >
                <td className="px-4 py-3 font-mono text-xs text-muted-foreground">
                  {formatDateTime(entry.timestamp)}
                </td>
                <td className="px-4 py-3">
                  {entry.actor_email ?? `#${entry.actor_id ?? "anonymous"}`}
                </td>
                <td className="px-4 py-3 font-mono text-xs">
                  {entry.action}
                </td>
                <td className="px-4 py-3 font-mono text-xs text-muted-foreground">
                  {entry.ip_address ?? "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && data.items.length === 0 && (
          <p className="p-6 text-center text-muted-foreground text-sm">
            Audit yozuvlari yo'q
          </p>
        )}
      </div>
    </div>
  );
}
