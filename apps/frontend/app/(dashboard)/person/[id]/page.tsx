"use client";

import { use } from "react";
import { useQuery } from "@tanstack/react-query";

import { ManualOverrideButton } from "@/components/manual-override-button";
import { api } from "@/lib/api-client";
import { formatTime } from "@/lib/utils";

type User = {
  id: number;
  full_name: string;
  role: string;
  group_id: number | null;
  department_id: number | null;
  faculty_id: number | null;
  photo_url: string | null;
  is_active: boolean;
};

type AttendanceHistory = {
  user_id: number;
  full_name: string;
  days_present: number;
  items: Array<{
    date: string;
    first_seen: string;
    last_seen: string;
    event_count: number;
  }>;
};

export default function PersonPage({
  params,
}: {
  params: Promise<{ id: string }>;
}): JSX.Element {
  const { id } = use(params);
  const userId = parseInt(id, 10);

  const { data: user, isLoading: userLoading } = useQuery({
    queryKey: ["user", userId],
    queryFn: () => api.get<User>(`/api/v1/users/${userId}`),
  });

  const { data: history } = useQuery({
    queryKey: ["user-attendance", userId],
    queryFn: () =>
      api.get<AttendanceHistory>(`/api/v1/users/${userId}/attendance?days=30`),
  });

  if (userLoading) {
    return <p className="text-muted-foreground">Yuklanyapti...</p>;
  }

  if (!user) {
    return <p className="text-destructive">Foydalanuvchi topilmadi</p>;
  }

  return (
    <div className="space-y-8">
      {/* Profile header */}
      <div className="flex items-center gap-6 rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
        {user.photo_url ? (
          <img
            src={user.photo_url}
            alt={user.full_name}
            className="h-24 w-24 rounded-2xl object-cover shadow-apple-sm"
          />
        ) : (
          <div className="h-24 w-24 rounded-2xl bg-muted flex items-center justify-center text-3xl font-bold text-muted-foreground">
            {user.full_name.charAt(0)}
          </div>
        )}
        <div className="flex-1">
          <h1 className="text-3xl font-bold tracking-tight">
            {user.full_name}
          </h1>
          <p className="mt-1 text-muted-foreground capitalize">{user.role}</p>
          <div className="mt-3 flex gap-4 text-xs text-muted-foreground">
            <span>ID: {user.id}</span>
            {user.group_id && <span>Group: {user.group_id}</span>}
            {user.department_id && <span>Dept: {user.department_id}</span>}
            {user.faculty_id && <span>Faculty: {user.faculty_id}</span>}
          </div>
        </div>
        <div className="flex flex-col items-end gap-3">
          <div
            className={
              "px-3 py-1 rounded-full text-xs font-medium " +
              (user.is_active
                ? "bg-green-100 text-green-700"
                : "bg-red-100 text-red-700")
            }
          >
            {user.is_active ? "Aktiv" : "Noaktiv"}
          </div>
          <ManualOverrideButton userId={user.id} />
        </div>
      </div>

      {/* Stats */}
      {history && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <StatCard
            label="Oxirgi 30 kunda"
            value={`${history.days_present} kun`}
          />
          <StatCard
            label="Jami eventlar"
            value={history.items.reduce((sum, i) => sum + i.event_count, 0)}
          />
          <StatCard
            label="O'rtacha kelish"
            value={
              history.items.length > 0
                ? formatTime(
                    new Date(
                      history.items.reduce(
                        (sum, i) => sum + new Date(i.first_seen).getTime(),
                        0,
                      ) / history.items.length,
                    ),
                  )
                : "—"
            }
          />
        </div>
      )}

      {/* Timeline */}
      <div className="rounded-2xl border border-border bg-card shadow-apple-sm overflow-hidden">
        <div className="border-b border-border p-4">
          <h2 className="font-semibold">Oxirgi 30 kun davomati</h2>
        </div>
        {history && history.items.length > 0 ? (
          <table className="w-full text-sm">
            <thead className="border-b border-border bg-muted/50">
              <tr>
                <th className="px-4 py-3 text-left font-medium">Sana</th>
                <th className="px-4 py-3 text-left font-medium">Birinchi</th>
                <th className="px-4 py-3 text-left font-medium">Oxirgi</th>
                <th className="px-4 py-3 text-right font-medium">Soni</th>
              </tr>
            </thead>
            <tbody>
              {history.items.map((item) => (
                <tr
                  key={item.date}
                  className="border-b border-border last:border-0"
                >
                  <td className="px-4 py-3 font-mono text-xs">{item.date}</td>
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
        ) : (
          <p className="p-6 text-muted-foreground text-sm">
            Davomat ma'lumotlari yo'q
          </p>
        )}
      </div>
    </div>
  );
}

function StatCard({
  label,
  value,
}: {
  label: string;
  value: string | number;
}): JSX.Element {
  return (
    <div className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm">
      <p className="text-sm font-medium text-muted-foreground">{label}</p>
      <p className="mt-2 text-3xl font-bold tracking-tight">{value}</p>
    </div>
  );
}
