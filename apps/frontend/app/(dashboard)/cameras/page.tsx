"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import { formatDateTime } from "@/lib/utils";

type Camera = {
  id: number;
  name: string;
  location: string;
  rtsp_url: string;
  status: "active" | "offline" | "maintenance" | "disabled";
  last_seen: string | null;
  created_at: string;
};

type CameraList = { items: Camera[]; total: number };

export default function CamerasPage(): JSX.Element {
  const { data, isLoading } = useQuery({
    queryKey: ["cameras"],
    queryFn: () => api.get<CameraList>("/api/v1/cameras"),
    refetchInterval: 30_000,
  });

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Kameralar</h1>
        <p className="mt-2 text-muted-foreground">
          {data?.total ?? 0} ta kamera ulangan
        </p>
      </div>

      {isLoading && <p className="text-muted-foreground">Yuklanyapti...</p>}

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {data?.items.map((cam) => (
          <div
            key={cam.id}
            className="rounded-2xl border border-border bg-card p-6 shadow-apple-sm transition-all hover:shadow-apple-md"
          >
            <div className="flex items-start justify-between">
              <div>
                <h3 className="font-semibold">{cam.name}</h3>
                <p className="mt-1 text-sm text-muted-foreground">
                  {cam.location}
                </p>
              </div>
              <span
                className={
                  "inline-flex h-2 w-2 rounded-full " +
                  (cam.status === "active"
                    ? "bg-green-500"
                    : cam.status === "offline"
                      ? "bg-red-500"
                      : "bg-yellow-500")
                }
              />
            </div>
            <div className="mt-4 space-y-1 text-xs text-muted-foreground">
              <p className="font-mono truncate">{cam.rtsp_url}</p>
              <p>Status: <span className="capitalize">{cam.status}</span></p>
              {cam.last_seen && (
                <p>Oxirgi ko'rilgan: {formatDateTime(cam.last_seen)}</p>
              )}
            </div>
          </div>
        ))}
      </div>

      {data && data.items.length === 0 && (
        <div className="rounded-2xl border border-border bg-card p-12 text-center shadow-apple-sm">
          <p className="text-muted-foreground">
            Hozircha kameralar qo'shilmagan
          </p>
        </div>
      )}
    </div>
  );
}
