import fs from "node:fs";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "@/lib/api";
import { began, yearKinds } from "@/lib/explore";
import { EXPORT_INFO } from "@/lib/exports";
import { fmt, fmtBytes, fmtDate, fmtSigned, humanize } from "@/lib/format";
import { HELP } from "@/lib/help";

describe("format", () => {
  it("formats missing values as a dash, never as 0", () => {
    expect(fmt(null)).toBe("—");
    expect(fmt(undefined)).toBe("—");
    expect(fmt(NaN)).toBe("—");
    expect(fmtSigned(null)).toBe("—");
  });
  it("uses a true minus sign and explicit plus", () => {
    expect(fmtSigned(-0.1234)).toBe("−0.123");
    expect(fmtSigned(0.2)).toBe("+0.200");
    expect(fmtSigned(0)).toBe("0.000");
  });
  it("formats dates in UTC so acquisition dates do not shift by time zone", () => {
    expect(fmtDate("2024-01-12")).toBe("12 Jan 2024");
    expect(fmtDate("2024-01-12T23:30:00Z")).toBe("12 Jan 2024");
    expect(fmtDate(null)).toBe("—");
  });
  it("formats sizes and labels", () => {
    expect(fmtBytes(512)).toBe("512 B");
    expect(fmtBytes(2048)).toBe("2 KB");
    expect(fmtBytes(5 * 1024 * 1024)).toBe("5.0 MB");
    expect(humanize("needs_more_evidence")).toBe("Needs more evidence");
  });
});

describe("api client", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("maps the backend error shape to ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ error: { code: "not_found", message: "Missing", hint: "Check the ID" } }), { status: 404 })));
    const e = (await api("/api/x").catch((x) => x)) as ApiError;
    expect(e).toBeInstanceOf(ApiError);
    expect(e.status).toBe(404);
    expect(e.code).toBe("not_found");
  });
  it("reports an unreachable backend with a specific code and hint", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    const e = (await api("/api/health").catch((x) => x)) as ApiError;
    expect(e.code).toBe("backend_unreachable");
    expect(e.status).toBe(0);
  });
  it("handles a non-JSON error body", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("Bad gateway", { status: 502 })));
    const e = (await api("/api/health").catch((x) => x)) as ApiError;
    expect(e.code).toBe("http_502");
  });
});

describe("explanations coverage", () => {
  const src = path.resolve(__dirname, "../../src");
  const files: string[] = [];
  const walk = (d: string) => fs.readdirSync(d, { withFileTypes: true }).forEach((f) => (f.isDirectory() ? walk(path.join(d, f.name)) : /\.tsx?$/.test(f.name) && files.push(path.join(d, f.name))));
  walk(src);
  const terms = new Set(files.flatMap((f) => [...fs.readFileSync(f, "utf8").matchAll(/term="([a-z_]+)"/g)].map((m) => m[1])));
  it("every tooltip term used in the UI has a glossary entry", () => {
    const missing = [...terms].filter((t) => !HELP[t]);
    expect(missing).toEqual([]);
  });
  it("every glossary entry has a plain-language short explanation", () => {
    for (const [k, v] of Object.entries(HELP)) expect(v.short.length, k).toBeGreaterThan(20);
  });
  it("every export file produced by the backend is described", () => {
    const results = fs.readFileSync(path.resolve(__dirname, "../../../terramind_api/results.py"), "utf8");
    const produced = [...results.matchAll(/"([a-z_]+\.(?:html|json|geojson|tif|csv|gif))"/g)].map((m) => m[1]);
    const missing = [...new Set(produced)].filter((f) => !EXPORT_INFO[f] && f !== "manifest.json" && f !== "grid.json");
    expect(missing).toEqual([]);
  });
});

describe("numbered places", () => {
  it("tells the start as a range between two images", () => {
    expect(began({ began_after: "2023-01-19", first: "2024-11-19" })).toBe("began between Jan 2023 and Nov 2024");
    expect(began({ began_after: "2024-11-02", first: "2024-11-19" })).toBe("first seen Nov 2024");
    expect(began({ began_after: null, first: "2024-11-19" })).toBe("first seen Nov 2024");
  });
  it("divides a year by kind in a fixed order", () => {
    const c = (events: number) => ({ events, area_ha: 1 });
    const y = { year: 2024, events: 6, by_category: { radar_backscatter_increase_signal: c(1), vegetation_loss_signal: c(2), new_construction_signal: c(2), builtup_or_bare_increase_signal: c(1) } };
    expect(yearKinds(y).map((k) => [k.key, k.n])).toEqual([["building", 3], ["vegetation", 2], ["radar", 1]]);
    expect(yearKinds(undefined)).toEqual([]);
  });
});
