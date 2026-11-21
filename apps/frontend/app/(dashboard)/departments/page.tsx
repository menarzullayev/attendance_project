"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";

type Faculty = {
  id: number;
  name_uz: string;
  name_ru: string | null;
  code: string | null;
};

type Department = {
  id: number;
  faculty_id: number;
  name_uz: string;
  code: string | null;
};

export default function DepartmentsPage(): JSX.Element {
  const { data: faculties } = useQuery({
    queryKey: ["faculties"],
    queryFn: () => api.get<Faculty[]>("/api/v1/faculties"),
  });

  const { data: departments } = useQuery({
    queryKey: ["departments"],
    queryFn: () => api.get<Department[]>("/api/v1/departments"),
  });

  const byFaculty: Record<number, Department[]> = {};
  for (const dept of departments ?? []) {
    if (!byFaculty[dept.faculty_id]) byFaculty[dept.faculty_id] = [];
    byFaculty[dept.faculty_id]!.push(dept);
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Fakultetlar</h1>
        <p className="mt-2 text-muted-foreground">
          Universitet strukturasi (sammu.uz dan sync)
        </p>
      </div>

      <div className="space-y-4">
        {faculties?.map((f) => (
          <div
            key={f.id}
            className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm"
          >
            <div className="flex items-start justify-between">
              <div>
                <h2 className="text-xl font-semibold">{f.name_uz}</h2>
                {f.name_ru && (
                  <p className="mt-1 text-sm text-muted-foreground">
                    {f.name_ru}
                  </p>
                )}
              </div>
              {f.code && (
                <span className="rounded-md bg-primary/10 px-2 py-1 text-xs font-mono text-primary">
                  {f.code}
                </span>
              )}
            </div>

            <div className="mt-4 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
              {byFaculty[f.id]?.map((d) => (
                <div
                  key={d.id}
                  className="rounded-lg border border-border bg-background p-3"
                >
                  <p className="text-sm font-medium">{d.name_uz}</p>
                  {d.code && (
                    <p className="mt-1 text-xs font-mono text-muted-foreground">
                      {d.code}
                    </p>
                  )}
                </div>
              )) ?? (
                <p className="text-sm text-muted-foreground italic col-span-3">
                  Kafedralar yo'q
                </p>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
