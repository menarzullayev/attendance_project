"use client";

import { useEffect, useState } from "react";

import { RealtimeClient, type RealtimeEvent } from "@/lib/realtime";
import { formatDateTime } from "@/lib/utils";

type Notification = {
  id: string;
  type: string;
  message: string;
  timestamp: string;
  read: boolean;
};

export default function NotificationsPage(): JSX.Element {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [filter, setFilter] = useState<"all" | "unread">("all");

  useEffect(() => {
    const client = new RealtimeClient();
    void client.connect().catch(() => undefined);

    const unsub = client.onMessage((ev: RealtimeEvent) => {
      const notif: Notification = {
        id: Math.random().toString(36).slice(2),
        type: ev.type,
        message: formatEventMessage(ev),
        timestamp: ev.timestamp,
        read: false,
      };
      setNotifications((prev) => [notif, ...prev].slice(0, 200));
    });

    return () => {
      unsub();
      client.disconnect();
    };
  }, []);

  const filtered =
    filter === "unread" ? notifications.filter((n) => !n.read) : notifications;

  function markAsRead(id: string): void {
    setNotifications((prev) =>
      prev.map((n) => (n.id === id ? { ...n, read: true } : n)),
    );
  }

  function markAllRead(): void {
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })));
  }

  function clearAll(): void {
    setNotifications([]);
  }

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Bildirishnomalar</h1>
          <p className="mt-2 text-muted-foreground">
            Real-time tizim eventlari · {notifications.filter((n) => !n.read).length}{" "}
            o'qilmagan
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={markAllRead}
            disabled={notifications.length === 0}
            className="rounded-lg border border-border px-3 py-2 text-sm disabled:opacity-50"
          >
            Barchasini o'qildi
          </button>
          <button
            type="button"
            onClick={clearAll}
            disabled={notifications.length === 0}
            className="rounded-lg border border-border px-3 py-2 text-sm disabled:opacity-50"
          >
            Tozalash
          </button>
        </div>
      </div>

      <div className="flex gap-2">
        <FilterChip
          active={filter === "all"}
          onClick={() => setFilter("all")}
          label={`Hammasi (${notifications.length})`}
        />
        <FilterChip
          active={filter === "unread"}
          onClick={() => setFilter("unread")}
          label={`O'qilmagan (${notifications.filter((n) => !n.read).length})`}
        />
      </div>

      <div className="space-y-2">
        {filtered.length === 0 ? (
          <div className="rounded-2xl border border-border bg-card p-12 text-center shadow-apple-sm">
            <p className="text-muted-foreground">Bildirishnoma yo'q</p>
          </div>
        ) : (
          filtered.map((n) => (
            <button
              key={n.id}
              type="button"
              onClick={() => markAsRead(n.id)}
              className={
                "w-full text-left rounded-xl border bg-card p-4 transition-all hover:shadow-apple-sm " +
                (n.read
                  ? "border-border opacity-60"
                  : "border-primary/50 shadow-apple-sm")
              }
            >
              <div className="flex items-start justify-between gap-4">
                <div className="flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-mono bg-primary/10 text-primary px-2 py-0.5 rounded">
                      {n.type}
                    </span>
                    {!n.read && (
                      <span className="inline-block h-2 w-2 rounded-full bg-primary" />
                    )}
                  </div>
                  <p className="mt-2 text-sm">{n.message}</p>
                </div>
                <span className="text-xs text-muted-foreground font-mono whitespace-nowrap">
                  {formatDateTime(n.timestamp)}
                </span>
              </div>
            </button>
          ))
        )}
      </div>
    </div>
  );
}

function FilterChip({
  active,
  onClick,
  label,
}: {
  active: boolean;
  onClick: () => void;
  label: string;
}): JSX.Element {
  return (
    <button
      type="button"
      onClick={onClick}
      className={
        "rounded-full px-4 py-1.5 text-sm font-medium transition-colors " +
        (active
          ? "bg-primary text-primary-foreground"
          : "bg-muted text-muted-foreground hover:bg-accent")
      }
    >
      {label}
    </button>
  );
}

function formatEventMessage(ev: RealtimeEvent): string {
  if (ev.type === "face.recognized" && ev.data && typeof ev.data === "object") {
    const data = ev.data as { full_name?: string; confidence?: number };
    return `${data.full_name ?? "Unknown"} tanildi (${
      data.confidence !== undefined ? Math.round(data.confidence * 100) : "?"
    }%)`;
  }
  if (ev.type === "hello") {
    return "Real-time ulanish o'rnatildi";
  }
  return JSON.stringify(ev.data);
}
