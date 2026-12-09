import { describe, expect, it } from "vitest";
import { clamp, formatBytes, formatDuration, hasKhmer, relativeTime } from "@/lib/format";

describe("formatDuration", () => {
  it("handles missing and invalid values", () => {
    expect(formatDuration(null)).toBe("–");
    expect(formatDuration(undefined)).toBe("–");
    expect(formatDuration(Number.NaN)).toBe("–");
  });
  it("formats seconds, minutes and hours", () => {
    expect(formatDuration(3.26)).toBe("3.3 s");
    expect(formatDuration(75.5)).toBe("1:15.5");
    expect(formatDuration(3725)).toBe("1:02:05");
  });
  it("never goes negative", () => expect(formatDuration(-4)).toBe("0.0 s"));
});

describe("formatBytes", () => {
  it("scales units", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(5 * 1024 ** 3)).toBe("5.0 GB");
  });
  it("handles missing values", () => expect(formatBytes(null)).toBe("–"));
});

describe("relativeTime", () => {
  const now = Date.parse("2026-01-10T12:00:00Z");
  it("describes recent times", () => {
    expect(relativeTime("2026-01-10T11:59:50Z", now)).toBe("just now");
    expect(relativeTime("2026-01-10T11:30:00Z", now)).toBe("30 min ago");
    expect(relativeTime("2026-01-10T09:00:00Z", now)).toBe("3 h ago");
    expect(relativeTime("2026-01-08T12:00:00Z", now)).toBe("2 d ago");
  });
  it("tolerates bad input", () => {
    expect(relativeTime("not a date", now)).toBe("–");
    expect(relativeTime(null, now)).toBe("–");
  });
});

describe("hasKhmer / clamp", () => {
  it("detects Khmer script", () => {
    expect(hasKhmer("សួស្តី")).toBe(true);
    expect(hasKhmer("Hello, world")).toBe(false);
    expect(hasKhmer("Mixed ភាសាខ្មែរ text")).toBe(true);
  });
  it("clamps", () => {
    expect(clamp(5, 0, 3)).toBe(3);
    expect(clamp(-1, 0, 3)).toBe(0);
    expect(clamp(2, 0, 3)).toBe(2);
  });
});
