"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import { formatTime } from "@/lib/utils";

type TodayItem = {
  user_id: number;
  full_name: string;
  role: string;
  first_seen: string;
  last_seen: string;
  event_count: number;
};

type TodayResponse = {
  date: string;
  items: TodayItem[];
  total_present: number;
};

export default function TodayPage(): JSX.Element {
  const { data, isLoading, error } = useQuery({
    queryKey: ["attendance-today"],
    queryFn: () => api.get<TodayResponse>("/api/v1/attendance/today"),
    refetchInterval: 30_000,
  });

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Bugungi davomat</h1>
        <p className="mt-2 text-muted-foreground">
          {data?.date ?? "—"} · {data?.total_present ?? 0} kishi keldi
        </p>
      </div>

      {isLoading && <p className="text-muted-foreground">Yuklanyapti...</p>}
      {error && (
        <p className="text-destructive">Xato: {(error as Error).message}</p>
      )}

      {data && data.items.length === 0 && (
        <div className="rounded-2xl border border-border bg-card p-12 text-center shadow-apple-sm">
          <p className="text-muted-foreground">
            Hozircha hech kim kirgani aniqlanmadi.
          </p>
        </div>
      )}

      {data && data.items.length > 0 && (
        <div className="overflow-hidden rounded-2xl border border-border bg-card shadow-apple-sm">
          <table className="w-full text-sm">
            <thead className="border-b border-border bg-muted/50">
              <tr>
                <th className="px-4 py-3 text-left font-medium">Ism</th>
                <th className="px-4 py-3 text-left font-medium">Rol</th>
                <th className="px-4 py-3 text-left font-medium">Birinchi</th>
                <th className="px-4 py-3 text-left font-medium">Oxirgi</th>
                <th className="px-4 py-3 text-right font-medium">Soni</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((item) => (
                <tr key={item.user_id} className="border-b border-border last:border-0">
                  <td className="px-4 py-3 font-medium">{item.full_name}</td>
                  <td className="px-4 py-3 text-muted-foreground">{item.role}</td>
                  <td className="px-4 py-3 font-mono text-xs">
                    {formatTime(item.first_seen)}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">
                    {formatTime(item.last_seen)}
                  </td>
                  <td className="px-4 py-3 text-right">{item.event_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
