// Same functions as src/lib/api.ts, answered from saved files.
import type { Bbox, Geometry } from "@/lib/types";
import { Ask, events, file, find, load, pack, packed, slug } from "./store";

export type ApiErrorBody = { code: string; message: string; hint?: string | null; detail?: string | null };
export class ApiError extends Error {
  code: string; hint?: string | null; detail?: string | null; status: number;
  constructor(status: number, body: ApiErrorBody) { super(body.message); this.status = status; this.code = body.code; this.hint = body.hint; this.detail = body.detail; }
}
export const apiBase = () => "";
export const setApiBase = () => undefined;

type Picture = { date: string; file: string; frame: { bbox: Bbox; side_km: number; coordinates: [number, number][] }; image: { date: string } };
type Area = { bbox: Bbox; pics: Picture[]; geometry?: Geometry };
type Saved = { gets: Record<string, string>; files: Record<string, string>; areas: Record<string, Area> };
let saved: Saved = { gets: {}, files: {}, areas: {} };
export const start = async () => { const [i, areas] = await Promise.all([load<Omit<Saved, "areas">>("data/index.json"), load<Saved["areas"]>("data/areas.json"), events()]); saved = { ...i, areas }; };
/** Loads what the map needs right away (about 5 MB), so that it does not depend on the connection later. */
export async function ahead() {
  const names = [...new Set((await events()).map((e) => slug(e.place || "")))], quiet = (p: Promise<unknown>) => p.catch(() => undefined);
  await pack("base");
  await Promise.all(names.map((n) => quiet(load(`data/outlines_${n}.json`))));
  for (const n of names) await quiet(load(`data/details_${n}.json`));
}

const ONLY_LIVE = "This is a saved copy to look around in. Starting or changing something needs the running server.";
const no = (message: string, code = "saved_copy") => new ApiError(409, { code, message });
const missing = (p: string) => { console.log("MISSING " + p); return no("This part is not saved in this copy."); };

function picture(p: string): Picture {
  const q = new URLSearchParams(p.split("?")[1]), [w, s, e, n] = q.get("bbox")!.split(",").map(Number), day = Date.parse(q.get("date")!);
  const x = (w + e) / 2, y = (s + n) / 2, a = Object.values(saved.areas).find(({ bbox: b }) => x >= b[0] && x <= b[2] && y >= b[1] && y <= b[3]) || Object.values(saved.areas).find(({ bbox: b }) => b[0] < e && b[2] > w && b[1] < n && b[3] > s);
  if (!a) throw no("In this copy, pictures are saved only for the six analysed areas. Move the map to one of them.");
  return [...a.pics].sort((i, j) => Math.abs(Date.parse(i.image.date) - day) - Math.abs(Date.parse(j.image.date) - day))[0];
}

export function apiUrl(path: string): string {
  if (/^(https?|blob|data):/.test(path)) return path;
  if (path.startsWith("/api/map/events/")) return "https://tiles.invalid" + path.slice(15);
  if (path.startsWith("/api/map/picture.jpg")) { try { return packed(picture(path).file)!; } catch { return "saved-copy:" + path; } }
  const m = path.match(/^\/api\/events\/([^/]+)\/image\?sensor=(\w+)&date=([\d-]+)/);
  if (m) return packed(`${m[1]}_${m[2]}_${m[3]}.jpg`) || "saved-copy:" + path;
  const f = packed(path) || (saved.files[path] && file(saved.files[path]));
  if (f) return f;
  console.log("MISSING " + path);
  return "saved-copy:" + path;
}

type Details = Record<string, { e: object | null; p: object | null; i: { sensor: string } | null }>;
async function event(id: string, part: string, q: string) {
  const row = (await events()).find((e) => e.event_id === id);
  const d = row && (await load<Details>(`data/details_${slug(row.place || "")}.json`))[id];
  if (!d) throw no("The details of this smaller change are not saved in this copy. The changes at the top of each list open completely.");
  if (part === "/profile") return d.p;
  if (part !== "/images") return d.e;
  const s = new URLSearchParams(q).get("sensor");
  if (s && d.i && s !== d.i.sensor) throw no(`Only the ${d.i.sensor} pictures of this change are saved in this copy.`);
  await pack("events_" + slug(row!.place || ""));
  return d.i;
}

// ------------------------------------------------ assistant: answers that the real assistant gave to these sentences
type Message = { id: number; role: string; text: string; status: string; doc: { steps?: { tool: string; status: string }[] } };
const threads = new Map<string, { thread_id: string; title: string; messages: Message[]; busy: boolean; updated_at: string }>();
let count = 0;
async function say(b: { text: string; thread_id?: string; area_name?: string }) {
  const all = await load<Record<string, Message>>("data/chat.json"), norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\d]+/gu, " ").trim();
  const mine = Object.keys(all).filter((k) => k.startsWith((b.area_name || "") + "|")), free = Object.keys(all).filter((k) => k.startsWith("|"));
  const k = [...mine, ...free].find((x) => norm(x.split("|")[1]) === norm(b.text));
  if (!k) throw no(`New requests need the running server. Saved here are the real answers to: ${(b.area_name && mine.length ? mine : free).map((x) => `“${x.split("|")[1]}”`).join(", ")}.${b.area_name ? "" : " Choose an area first for more examples."}`);
  const id = b.thread_id && threads.has(b.thread_id) ? b.thread_id : `T${++count}`, t = threads.get(id) || { thread_id: id, title: b.text, messages: [], busy: false, updated_at: new Date().toISOString() };
  threads.set(id, { ...t, messages: [...t.messages, { id: ++count, role: "user", text: b.text, status: "done", doc: {} }, { ...all[k], id: ++count }] });
  return { thread_id: id };
}

function outline(b: { geometry?: Geometry; bbox?: Bbox }) {
  const g = b.geometry || { type: "Polygon", coordinates: [[[b.bbox![0], b.bbox![1]], [b.bbox![2], b.bbox![1]], [b.bbox![2], b.bbox![3]], [b.bbox![0], b.bbox![3]], [b.bbox![0], b.bbox![1]]]] };
  const rings = ((g.type === "Polygon" ? [g.coordinates] : g.coordinates) as number[][][][]).map((p) => p[0]), pts = rings.flat(), xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const km = rings.reduce((s, r) => s + Math.abs(r.slice(1).reduce((a, p, i) => a + (p[0] - r[i][0]) * (Math.sin((p[1] * Math.PI) / 180) + Math.sin((r[i][1] * Math.PI) / 180)), 0)) * (Math.PI / 180) * 6371.007 ** 2 / 2, 0);
  return { geometry: g, bbox: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], area_km2: km, centroid: [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2], utm_epsg: (ys[0] < 0 ? 32700 : 32600) + Math.floor((xs[0] + 180) / 6) + 1, warnings: [] };
}

export async function api<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const how = init?.method || "GET", body = init?.json ?? (typeof init?.body === "string" ? JSON.parse(init.body) : {}), [p, q = ""] = path.split("?");
  const answer = async (): Promise<unknown> => {
    if (path === "/api/events/find") return find(body as Ask);
    if (p === "/api/geometry/validate") return outline(body as { geometry?: Geometry });
    if (path === "/api/assistant/messages") return say(body as { text: string });
    if (how === "DELETE" && p.startsWith("/api/assistant/threads/")) return void threads.delete(p.slice(23));
    if (how !== "GET") throw no(ONLY_LIVE);
    if (p === "/api/map/picture") { const x = picture(path); await pack("area_" + slug(Object.entries(saved.areas).find(([, a]) => a.pics.includes(x))![0])); return x; }
    if (p === "/api/assistant/threads") return [...threads.values()].reverse();
    if (p.startsWith("/api/assistant/threads/")) { const t = threads.get(p.slice(23)); if (!t) throw no("This conversation is not here."); return t; }
    if (p === "/api/places/reverse") return { place: null };
    if (p === "/api/places/search") {
      const s = decodeURIComponent(q.slice(2).replace(/\+/g, " ")).toLowerCase(), hit = Object.entries(saved.areas).filter(([n, a]) => a.geometry && n.toLowerCase().includes(s));
      if (!hit.length) throw no(`This copy can open ${Object.entries(saved.areas).filter(([, a]) => a.geometry).map(([n]) => n).join(", ")}. The running server finds every place on Earth.`);
      return { items: hit.map(([n, a]) => ({ id: n, name: n, label: n, kind: "analysed area", country: null, lat: 0, lon: 0, bbox: a.bbox, population: null, source: "GeoPulse", geometry: a.geometry })) };
    }
    const f = saved.gets[path];
    const layers = p.match(/^\/api\/(?:predictions|investigations)\/((?:PRED|INV)-\w+)/);
    if (f && layers) await pack(layers[1]);
    if (f) return f === "small" ? structuredClone((await load<Record<string, unknown>>("data/small.json"))[path]) : load(f);
    const e = p.match(/^\/api\/events\/([A-Z]+-\w+)(\/profile|\/images)?$/);
    if (e) return event(e[1], e[2] || "", q);
    if (p.startsWith("/api/investigations/INV-")) throw no("The full results of this analysis are not saved in this copy. The analysis “Hinjawadi test” is, and the map shows the changes of all of them.");
    throw missing(path);
  };
  try { return (await answer()) as T; } catch (e) { throw e instanceof ApiError ? e : new ApiError(0, { code: "not_loaded", message: "This part of the saved copy did not load. Check the connection and load the page again." }); }
}
