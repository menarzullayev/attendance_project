"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";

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

type UserList = {
  items: User[];
  total: number;
  limit: number;
  offset: number;
};

type Faculty = { id: number; name_uz: string };
type FacultyList = { items: Faculty[] };

export default function UsersPage(): JSX.Element {
  const [search, setSearch] = useState("");
  const [role, setRole] = useState<string>("");
  const [offset, setOffset] = useState(0);
  const limit = 50;

  const { data, isLoading } = useQuery({
    queryKey: ["users", { search, role, offset }],
    queryFn: () => {
      const params = new URLSearchParams({
        limit: String(limit),
        offset: String(offset),
      });
      if (search) params.set("search", search);
      if (role) params.set("role", role);
      return api.get<UserList>(`/api/v1/users?${params.toString()}`);
    },
  });

  const { data: faculties } = useQuery({
    queryKey: ["faculties"],
    queryFn: () => api.get<FacultyList>("/api/v1/faculties"),
    staleTime: 10 * 60_000,
  });

  const facultyMap = new Map(faculties?.items.map((f) => [f.id, f.name_uz]));

  const totalPages = data ? Math.ceil(data.total / limit) : 0;
  const currentPage = Math.floor(offset / limit) + 1;

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Foydalanuvchilar</h1>
        <p className="mt-2 text-muted-foreground">
          {data?.total ?? 0} talaba va o'qituvchi
        </p>
      </div>

      {/* Filters */}
      <div className="flex gap-4">
        <input
          type="text"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setOffset(0);
          }}
          placeholder="Qidirish..."
          className="flex-1 rounded-lg border border-input bg-background px-4 py-2 text-sm"
        />
        <select
          value={role}
          onChange={(e) => {
            setRole(e.target.value);
            setOffset(0);
          }}
          className="rounded-lg border border-input bg-background px-4 py-2 text-sm"
        >
          <option value="">Barcha rollar</option>
          <option value="student">Talaba</option>
          <option value="teacher">O'qituvchi</option>
          <option value="admin">Admin</option>
        </select>
      </div>

      {isLoading && <p className="text-muted-foreground">Yuklanyapti...</p>}

      <div className="rounded-2xl border border-border bg-card shadow-apple-sm overflow-hidden">
        <table className="w-full text-sm">
          <thead className="border-b border-border bg-muted/50">
            <tr>
              <th className="px-4 py-3 text-left font-medium">Ism</th>
              <th className="px-4 py-3 text-left font-medium">Rol</th>
              <th className="px-4 py-3 text-left font-medium">Fakultet</th>
              <th className="px-4 py-3 text-left font-medium">Guruh</th>
              <th className="px-4 py-3 text-left font-medium">Status</th>
            </tr>
          </thead>
          <tbody>
            {data?.items.map((u) => (
              <tr
                key={u.id}
                className="border-b border-border last:border-0 hover:bg-muted/30 transition-colors"
              >
                <td className="px-4 py-3">
                  <Link
                    href={`/person/${u.id}` as never}
                    className="font-medium hover:underline"
                  >
                    {u.full_name}
                  </Link>
                </td>
                <td className="px-4 py-3 capitalize text-muted-foreground">
                  {u.role}
                </td>
                <td className="px-4 py-3 text-muted-foreground">
                  {u.faculty_id ? (facultyMap.get(u.faculty_id) ?? `Faculty #${u.faculty_id}`) : "—"}
                </td>
                <td className="px-4 py-3 text-muted-foreground">
                  {u.group_id ?? "—"}
                </td>
                <td className="px-4 py-3">
                  <span
                    className={
                      "inline-block h-2 w-2 rounded-full " +
                      (u.is_active ? "bg-green-500" : "bg-red-500")
                    }
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      {data && data.total > limit && (
        <div className="flex items-center justify-between">
          <span className="text-sm text-muted-foreground">
            Sahifa {currentPage} / {totalPages} ({data.total} jami)
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setOffset(Math.max(0, offset - limit))}
              disabled={offset === 0}
              className="rounded-lg border border-border px-4 py-2 text-sm disabled:opacity-50"
            >
              Oldingi
            </button>
            <button
              type="button"
              onClick={() => setOffset(offset + limit)}
              disabled={offset + limit >= data.total}
              className="rounded-lg border border-border px-4 py-2 text-sm disabled:opacity-50"
            >
              Keyingi
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
