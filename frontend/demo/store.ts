// The saved data, and the few searches of the server that the map needs, done in the browser on the same numbers.
import { fromGeojsonVt } from "@maplibre/vt-pbf";
import type { Family, Found, FoundEvent } from "@/lib/explore";
import type { Bbox, Geometry } from "@/lib/types";

export const file = (p: string) => new URL(p, document.baseURI).href;
const loads = new Map<string, Promise<unknown>>();
async function get(p: string): Promise<unknown> {
  for (let n = 0; ; n++) {
    try { const r = await fetch(file(p)); if (!r.ok) throw new Error(`${p}: ${r.status}`); return await r.json(); }
    catch (e) { if (n === 2) throw e; await new Promise((go) => setTimeout(go, 700 * (n + 1))); }
  }
}
export function load<T>(p: string): Promise<T> {
  if (!loads.has(p)) loads.set(p, get(p).catch((e) => { loads.delete(p); window.dispatchEvent(new Event("saved-data-failed")); throw e; }));
  return loads.get(p) as Promise<T>;
}
export const slug = (n: string) => n.replace(/ watch$/, "").split(" · ")[0].toLowerCase().replace(/\W+/g, "_").replace(/^_|_$/g, "");

// Pictures come in packs, one for each area or prediction, so that a page loads only the ones it shows.
const urls = new Map<string, string>(), bytes = new Map<string, Blob>();
export const pack = (name: string) => load<Record<string, [string, string]>>(`data/pack_${name}.json`).then((p) => {
  for (const [k, [type, b64]] of Object.entries(p)) if (!urls.has(k)) {
    const b = new Blob([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], { type }), u = URL.createObjectURL(b);
    urls.set(k, u); bytes.set(u, b);
  }
}).catch(() => undefined);
export const packed = (key: string) => urls.get(key);
export const packedBytes = (url: string) => bytes.get(url);

type Col = { v?: unknown[]; d?: unknown[]; i?: number[] };
type Row = FoundEvent & { mx: number; my: number; seen: [number, number][] };       // seen: year and hectares of its comparisons
let rows: Promise<Row[]> | null = null;
export function events(): Promise<Row[]> {
  rows ??= load<{ cols: Record<string, Col>; seen: [number, number][][] }>("data/events.json").then(({ cols, seen }) => seen.map((s, n) => {
    const e = Object.fromEntries(Object.entries(cols).map(([k, c]) => [k, c.v ? c.v[n] : c.d![c.i![n]]])) as unknown as Row;
    const s1 = Math.sin((e.lat * Math.PI) / 180);
    return { ...e, seen: s, mx: (e.lon + 180) / 360, my: 0.5 - Math.log((1 + s1) / (1 - s1)) / (4 * Math.PI) };
  }));
  return rows;
}

export type Ask = { families?: Family[]; start?: string; end?: string; min_priority?: number; min_detectors?: number; repeated?: boolean; bbox?: Bbox; geometry?: Geometry; limit?: number };
const passes = (a: Ask) => (e: Row) => (!a.families?.length || a.families.includes(e.family)) && (!a.start || e.last >= a.start) && (!a.end || e.first <= a.end) && e.priority >= (a.min_priority || 0) && e.detectors >= (a.min_detectors || 1) && (!a.repeated || e.episodes > 1);
const inRing = (x: number, y: number, r: number[][]) => { let c = false; for (let i = 0, j = r.length - 1; i < r.length; j = i++) if (r[i][1] > y !== r[j][1] > y && x < ((r[j][0] - r[i][0]) * (y - r[i][1])) / (r[j][1] - r[i][1]) + r[i][0]) c = !c; return c; };
const inside = (g: Geometry) => { const polys = (g.type === "Polygon" ? [g.coordinates] : g.coordinates) as number[][][][]; return (e: Row) => polys.some((p) => inRing(e.lon, e.lat, p[0]) && !p.slice(1).some((h) => inRing(e.lon, e.lat, h))); };

export async function find(a: Ask): Promise<Found> {
  const at = a.geometry ? inside(a.geometry) : a.bbox ? (e: Row) => e.lon >= a.bbox![0] && e.lon <= a.bbox![2] && e.lat >= a.bbox![1] && e.lat <= a.bbox![3] : () => true;
  const hit = (await events()).filter(passes(a)).filter(at), cat = new Map<string, { category: string; label: string; events: number; area_ha: number }>(), years = new Map<number, { events: number; by_category: Record<string, { events: number; area_ha: number }> }>();
  let ha = 0, first: string | null = null, last: string | null = null;
  for (const e of hit) {
    ha += e.area_ha; if (!first || e.first < first) first = e.first; if (!last || e.last > last) last = e.last;
    const c = cat.get(e.category) || { category: e.category, label: e.label, events: 0, area_ha: 0 };
    c.events++; c.area_ha += e.area_ha; cat.set(e.category, c);
    for (const [y, h] of e.seen) { const t = years.get(y) || { events: 0, by_category: {} }, k = (t.by_category[e.category] ??= { events: 0, area_ha: 0 }); t.events++; k.events++; k.area_ha += h; years.set(y, t); }
  }
  return { events: hit.slice(0, a.limit || 20), total: hit.length, area_ha: ha, first, last, repeated: hit.filter((e) => e.episodes > 1).length, by_category: [...cat.values()].sort((x, y) => y.events - x.events), years: [...years].sort((x, y) => x[0] - y[0]).map(([year, t]) => ({ year, ...t })) };
}

// ------------------------------------------------ map tiles, grouped like terramind/maptiles.py
type Feature = { type: 1 | 3; geometry: unknown; tags: Record<string, string | number> };
const CELLS = 12;
export async function tile(z: number, x: number, y: number, q: URLSearchParams): Promise<ArrayBuffer> {
  const n = 2 ** z, all = (await events()).filter(passes({ families: q.getAll("family") as Family[], start: q.get("start") || undefined, end: q.get("end") || undefined, min_priority: +(q.get("min_priority") || 0), min_detectors: +(q.get("min_detectors") || 1), repeated: q.get("repeated") === "true" }));
  const px = (mx: number, my: number) => [Math.round((mx * n - x) * 4096), Math.round((my * n - y) * 4096)];
  const tags = (e: Row, k = 1) => ({ n: k, priority: Math.round(e.priority), family: e.family, category: e.category, ...(k === 1 && { id: e.event_id, area: Math.round(e.area_ha * 100) / 100 }) });
  const here = all.filter((e) => e.mx * n >= x && e.mx * n < x + 1 && e.my * n >= y && e.my * n < y + 1), points: Feature[] = [], shapes: Feature[] = [];
  if (z < 13) {
    const groups = new Map<string, Row[]>();
    for (const e of here) { const k = `${Math.floor(e.mx * n * CELLS)},${Math.floor(e.my * n * CELLS)}`; groups.set(k, [...(groups.get(k) || []), e]); }
    for (const g of groups.values()) points.push({ type: 1, geometry: [px(g.reduce((s, e) => s + e.mx, 0) / g.length, g.reduce((s, e) => s + e.my, 0) / g.length)], tags: tags(g[0], g.length) });   // rows are sorted by priority
  } else {
    for (const e of here) points.push({ type: 1, geometry: [px(e.mx, e.my)], tags: tags(e) });
    const near = all.filter((e) => Math.abs(e.mx * n - x - 0.5) < 2 && Math.abs(e.my * n - y - 0.5) < 2).slice(0, 700);
    const files = [...new Set(near.map((e) => slug(e.place || "")))];
    const outlines = Object.assign({}, ...(await Promise.all(files.map((f) => load<Record<string, [string, number[][][] | number[][][][]]>>(`data/outlines_${f}.json`).catch(() => ({})))))) as Record<string, [string, number[][][] | number[][][][]]>;
    for (const e of near) {
      const o = outlines[e.event_id];
      if (!o) continue;
      const rings = ((o[0] === "Polygon" ? [o[1]] : o[1]) as number[][][][]).flat().map((r) => r.map(([lon, lat]) => { const s = Math.sin((lat * Math.PI) / 180); return px((lon + 180) / 360, 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)); }));
      if (rings.some((r) => r.some(([a, b]) => a > -128 && a < 4224 && b > -128 && b < 4224))) shapes.push({ type: 3, geometry: rings, tags: tags(e) });
    }
  }
  const layers: Record<string, { features: Feature[] }> = { events: { features: points } };
  if (shapes.length) layers.outlines = { features: shapes };
  const b = fromGeojsonVt(layers as never, { version: 2, extent: 4096 } as never);
  return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer;
}
