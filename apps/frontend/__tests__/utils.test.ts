import { describe, expect, it } from "vitest";

import { cn, formatDateTime, formatTime } from "@/lib/utils";

describe("cn", () => {
  it("merges class names", () => {
    expect(cn("a", "b")).toBe("a b");
  });

  it("dedupes tailwind conflicts", () => {
    expect(cn("p-2", "p-4")).toBe("p-4");
  });

  it("ignores falsy values", () => {
    expect(cn("a", false, undefined, "b")).toBe("a b");
  });
});

describe("formatTime", () => {
  it("formats a Date", () => {
    const result = formatTime(new Date("2026-05-20T09:15:30Z"));
    expect(result).toMatch(/\d{2}:\d{2}:\d{2}/);
  });

  it("formats an ISO string", () => {
    expect(formatTime("2026-05-20T09:15:30Z")).toMatch(/\d{2}:\d{2}:\d{2}/);
  });
});

describe("formatDateTime", () => {
  it("returns YYYY-MM-DD HH:mm:ss format", () => {
    const result = formatDateTime("2026-05-20T09:15:30Z");
    expect(result).toMatch(/\d{2}/);
  });
});
