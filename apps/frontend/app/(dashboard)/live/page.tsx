"use client";

import { useEffect, useState } from "react";

import { RealtimeClient, type RealtimeEvent } from "@/lib/realtime";
import { formatDateTime } from "@/lib/utils";

export default function LivePage(): JSX.Element {
  const [events, setEvents] = useState<RealtimeEvent[]>([]);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    const client = new RealtimeClient();

    void client
      .connect()
      .then(() => setConnected(true))
      .catch(() => setConnected(false));

    const unsubscribe = client.onMessage((ev) => {
      setEvents((prev) => [ev, ...prev].slice(0, 100));
    });

    return () => {
      unsubscribe();
      client.disconnect();
    };
  }, []);

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Live Feed</h1>
          <p className="mt-2 text-muted-foreground">
            Real-time recognition events
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div
            className={
              "h-2 w-2 rounded-full " +
              (connected ? "bg-green-500 animate-pulse" : "bg-red-500")
            }
          />
          <span className="text-sm text-muted-foreground">
            {connected ? "Connected" : "Disconnected"}
          </span>
        </div>
      </div>

      <div className="space-y-2">
        {events.length === 0 ? (
          <div className="rounded-2xl border border-border bg-card p-12 text-center shadow-apple-sm">
            <p className="text-muted-foreground">
              Hozircha hech qanday event yo'q. Kameralarda harakat kutmoqda...
            </p>
          </div>
        ) : (
          events.map((ev, idx) => (
            <div
              key={idx}
              className="rounded-xl border border-border bg-card p-4 shadow-apple-sm"
            >
              <div className="flex items-center justify-between">
                <span className="font-medium">{ev.type}</span>
                <span className="text-xs text-muted-foreground font-mono">
                  {formatDateTime(ev.timestamp)}
                </span>
              </div>
              <pre className="mt-2 overflow-x-auto text-xs text-muted-foreground">
                {JSON.stringify(ev.data, null, 2)}
              </pre>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
