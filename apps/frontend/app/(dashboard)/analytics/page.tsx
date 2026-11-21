"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { api } from "@/lib/api-client";

type DailyTrend = {
  items: Array<{ date: string; distinct_users: number; total_events: number }>;
  period_days: number;
};

type HourlyDistribution = {
  date: string;
  items: Array<{ hour: number; count: number }>;
};

type RoleBreakdown = {
  date: string;
  items: Array<{ role: string; count: number }>;
  total: number;
};

export default function AnalyticsPage(): JSX.Element {
  const { data: trends, isLoading: trendsLoading } = useQuery({
    queryKey: ["analytics-trends"],
    queryFn: () => api.get<DailyTrend>("/api/v1/analytics/trends/daily?days=30"),
  });

  const { data: hourly } = useQuery({
    queryKey: ["analytics-hourly"],
    queryFn: () =>
      api.get<HourlyDistribution>("/api/v1/analytics/distribution/hourly"),
  });

  const { data: roles } = useQuery({
    queryKey: ["analytics-roles"],
    queryFn: () =>
      api.get<RoleBreakdown>("/api/v1/analytics/breakdown/role"),
  });

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Analitika</h1>
        <p className="mt-2 text-muted-foreground">
          Davomat trendlari va statistika
        </p>
      </div>

      {/* Daily Trends */}
      <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
        <h2 className="text-lg font-semibold mb-4">
          Kunlik trendlar (30 kun)
        </h2>
        {trendsLoading ? (
          <p className="text-muted-foreground">Yuklanyapti...</p>
        ) : trends && trends.items.length > 0 ? (
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={trends.items}>
              <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
              <XAxis dataKey="date" stroke="hsl(var(--muted-foreground))" />
              <YAxis stroke="hsl(var(--muted-foreground))" />
              <Tooltip
                contentStyle={{
                  background: "hsl(var(--card))",
                  border: "1px solid hsl(var(--border))",
                  borderRadius: "0.5rem",
                }}
              />
              <Line
                type="monotone"
                dataKey="distinct_users"
                stroke="hsl(var(--primary))"
                strokeWidth={2}
                name="Talabalar"
              />
              <Line
                type="monotone"
                dataKey="total_events"
                stroke="hsl(var(--muted-foreground))"
                strokeWidth={2}
                name="Eventlar"
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <p className="text-muted-foreground">Ma'lumot yo'q</p>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Hourly distribution */}
        <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
          <h2 className="text-lg font-semibold mb-4">Bugungi soatlar</h2>
          {hourly && hourly.items.length > 0 ? (
            <ResponsiveContainer width="100%" height={250}>
              <BarChart data={hourly.items}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="hour" stroke="hsl(var(--muted-foreground))" />
                <YAxis stroke="hsl(var(--muted-foreground))" />
                <Tooltip
                  contentStyle={{
                    background: "hsl(var(--card))",
                    border: "1px solid hsl(var(--border))",
                    borderRadius: "0.5rem",
                  }}
                />
                <Bar dataKey="count" fill="hsl(var(--primary))" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <p className="text-muted-foreground">Ma'lumot yo'q</p>
          )}
        </div>

        {/* Role breakdown */}
        <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
          <h2 className="text-lg font-semibold mb-4">Bugungi rol bo'yicha</h2>
          {roles && roles.items.length > 0 ? (
            <div className="space-y-3">
              {roles.items.map((item) => (
                <div key={item.role}>
                  <div className="flex justify-between text-sm mb-1">
                    <span className="capitalize">{item.role}</span>
                    <span className="font-medium">{item.count}</span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                    <div
                      className="h-full bg-primary transition-all duration-500 ease-apple-spring"
                      style={{
                        width: `${roles.total > 0 ? (item.count / roles.total) * 100 : 0}%`,
                      }}
                    />
                  </div>
                </div>
              ))}
              <div className="pt-3 border-t border-border text-sm">
                Jami: <span className="font-bold">{roles.total}</span>
              </div>
            </div>
          ) : (
            <p className="text-muted-foreground">Ma'lumot yo'q</p>
          )}
        </div>
      </div>
    </div>
  );
}
