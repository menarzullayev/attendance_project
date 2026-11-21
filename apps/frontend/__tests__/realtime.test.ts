import { describe, expect, it } from "vitest";

import { RealtimeClient } from "@/lib/realtime";

describe("RealtimeClient", () => {
  it("instantiates without throwing", () => {
    const c = new RealtimeClient();
    expect(c).toBeDefined();
    expect(typeof c.connect).toBe("function");
    expect(typeof c.disconnect).toBe("function");
    expect(typeof c.onMessage).toBe("function");
  });

  it("onMessage returns unsubscribe function", () => {
    const c = new RealtimeClient();
    const unsub = c.onMessage(() => undefined);
    expect(typeof unsub).toBe("function");
    unsub();
  });

  it("disconnect is idempotent on unconnected client", () => {
    const c = new RealtimeClient();
    expect(() => c.disconnect()).not.toThrow();
  });
});
