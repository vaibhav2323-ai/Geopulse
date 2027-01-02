// Shared shapes, colours and helpers of the map workspace.
import type { Bbox, Geometry } from "./types";

export type Family = "building" | "vegetation" | "water" | "radar" | "other";
/** Validated for colour-blind readers; every list and panel also names the kind in words. */
export const FAMILIES: { key: Exclude<Family, "other">; label: string; color: string }[] = [
  { key: "building", label: "Buildings", color: "#f06418" },
  { key: "vegetation", label: "Vegetation", color: "#1f9d6b" },
  { key: "water", label: "Water", color: "#3d86f5" },
  { key: "radar", label: "Radar", color: "#c94aa6" },
];
export const familyColor = (f: string) => FAMILIES.find((x) => x.key === f)?.color || "#66717f";

export type FoundEvent = {
  event_id: string; category: string; label: string; name: string; place: string | null; family: Family; lon: number; lat: number; first: string; last: string; area_ha: number; dates: number;
  span_days: number; detectors: number; episodes: number; priority: number; review: string; state: string; open_water: boolean;
  level?: Confidence["level"]; distance_m?: number; one_site?: number | null; likeness?: number; relations?: { kind: string; text: string; days: number; overlap: number }[];
};
export type YearCount = { year: number; events: number; by_category: Record<string, { events: number; area_ha: number }> };
/** The kind of a change in plain words, the same as `PLAIN` on the server. The technical name stands on the page of the change. */
const KIND: Record<string, string> = {
  new_construction_signal: "New construction", vegetation_loss_signal: "Vegetation loss", vegetation_gain_signal: "Vegetation gain", water_decrease_signal: "Less water", water_increase_signal: "More water",
  builtup_or_bare_increase_signal: "More built-up or bare ground", builtup_or_bare_decrease_signal: "Less built-up or bare ground",
  radar_backscatter_increase_signal: "New structures or rougher ground (radar)", radar_backscatter_decrease_signal: "Structures gone or smoother ground (radar)",
};
export const kindOf = (category: string, label?: string | null) => KIND[category] || label?.replace(/ \(.*\)$/, "") || "Change";
export const familyOf = (category: string): Family => (/construction|builtup/.test(category) ? "building" : /vegetation/.test(category) ? "vegetation" : /water/.test(category) ? "water" : /radar/.test(category) ? "radar" : "other");
/** Changes of one year by kind, always in the same order. */
export const yearKinds = (y?: YearCount) => FAMILIES.map((f) => ({ ...f, n: Object.entries(y?.by_category || {}).reduce((s, [c, v]) => s + (familyOf(c) === f.key ? v.events : 0), 0) })).filter((f) => f.n);
export type Found = { events: FoundEvent[]; total: number; area_ha: number; first: string | null; last: string | null; repeated: number; by_category: { category: string; label: string; events: number; area_ha: number }[]; years: YearCount[] };
export type Confidence = { level: "low" | "medium" | "high"; for: string[]; against: string[]; methods: string[]; times: number; seasonal: boolean };
export const LEVEL = { low: "Weak evidence", medium: "Some evidence", high: "Strong evidence" };
/** One change with everything that agrees with it, told in plain words. */
export type SiteCard = {
  event_id: string; headline: string; category: string; family: Family; meaning: string; confidence: Confidence; also: string[]; began_after: string | null; first: string; last: string; still_changing: boolean;
  next: string; lon: number; lat: number; place: string | null; where: string | null; area_ha: number; review: string;
};
/** A site groups the changes close to its main change. */
export type Site = SiteCard & { rank: number; score: number; events: number; together_ha: number; outline: Geometry };
export type SitesFound = { sites: Site[]; total_sites: number; total_events: number; partial: boolean; kinds: { category: string; family: Family; name: string; sites: number }[]; levels: Record<Confidence["level"], number> };
const month = (d: string) => new Date(`${d.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
/** The start is a range between two images, because nobody looked in between. */
export const began = (s: Pick<SiteCard, "began_after" | "first">) => (s.began_after && month(s.began_after) !== month(s.first) ? `began between ${month(s.began_after)} and ${month(s.first)}` : `first seen ${month(s.first)}`);

export type Profile = FoundEvent & {
  site?: SiteCard | null;
  priority_parts: { part: string; text: string; points: number; of: number }[]; rank_in_area: number | null; events_in_area: number; course: string;
  related: FoundEvent[]; similar: FoundEvent[]; reports: { report_id: string; title: string }[]; outline: Geometry;
};
/** A place that the overview puts first, with the four answers a planner or a buyer needs. */
export type LookAt = { event_id: string; rank: number; headline: string; category: string; family: Family; confidence: Confidence; where: string | null; what: string; why: string; sure: string; next: string; lon: number; lat: number; area_ha: number; review: string; events: number };
export type AreaOverview = {
  name: string; headline: string; said: string[]; look_first: LookAt[]; important: boolean; together: { text: string; why: string; event_ids: string[] }[];
  counts: { changes: number; places: number; real: number; sure: number; possible: number; passing: number; partial: boolean }; sure: { level: Confidence["level"]; text: string };
  checked: { share: number; seen_share: number; complete: boolean; missing_km2: number | null; minutes: number | null; text: string; since: number }; limits: string; next: { do: "look" | "scan" | "watch"; text: string; event_id?: string }[];
};
/** How much of an area was scanned for a period. */
export type ScanStatus = { share: number; seen_share: number; km2: number; missing_km2: number | null; parts: number | null; missing_parts: number | null; missing_geometry: Geometry | null; minutes: number | null; complete: boolean; too_large: boolean; max_km2: number; job: { job_id: string; kind: string } | null };
export type Filters = { families: Family[]; from: number | null; to: number | null; minPriority: number; minDetectors: number; repeated: boolean; /** Leaves out changes with weak evidence. */ sure: boolean };
export const NO_FILTER: Filters = { families: [], from: null, to: null, minPriority: 0, minDetectors: 1, repeated: false, sure: false };

export const filterBody = (f: Filters) => ({
  families: f.families.length ? f.families : undefined, start: f.from ? `${f.from}-01-01` : undefined, end: f.to ? `${f.to}-12-31` : undefined,
  min_priority: f.minPriority || undefined, min_detectors: f.minDetectors > 1 ? f.minDetectors : undefined, repeated: f.repeated, sure: f.sure,
});
export function filterQuery(f: Filters): string {
  const q = new URLSearchParams();
  const b = filterBody(f);
  b.families?.forEach((x) => q.append("family", x));
  for (const k of ["start", "end", "min_priority", "min_detectors"] as const) if (b[k]) q.set(k, String(b[k]));
  if (f.repeated) q.set("repeated", "true");
  if (f.sure) q.set("sure", "true");
  return q.toString();
}
export const filterCount = (f: Filters) => (f.minPriority > 0 ? 1 : 0) + (f.minDetectors > 1 ? 1 : 0) + (f.repeated ? 1 : 0);

export type PictureImage = { sensor: "optical" | "radar"; date: string; items: string[]; platform?: string | null; cloud_pct?: number | null; days_from_request?: number };
export type PictureFrame = { bbox: Bbox; side_km: number; coordinates: [number, number][] };
export type EventImages = { event_id: string; sensor: "optical" | "radar"; frame: PictureFrame; geometry?: Geometry; images: PictureImage[]; note: string | null; /** High-resolution pictures of the spot may be offered. */ sharp?: boolean };
/** Two pictures of the same frame laid on the map. */
export type MapPictures = { frame: PictureFrame; before: { url: string; date: string }; after: { url: string; date: string }; label: string };

export type PickedArea = { name: string; geometry: Geometry; bbox: Bbox; km2: number; country?: boolean };

const KEY = "geopulse.area";
/** Hands an area over to another page (new analysis, prediction, monitoring). It is used once. */
export function handOver(a: { name: string; geometry: Geometry }) {
  window.sessionStorage.setItem(KEY, JSON.stringify({ name: a.name, geometry: a.geometry }));
}
/** Whether an area chosen elsewhere waits to be taken over. */
export const waiting = () => typeof window !== "undefined" && !!window.sessionStorage.getItem(KEY);
export function takeOver(): { name: string; geometry: Geometry } | null {
  if (typeof window === "undefined") return null;
  const s = window.sessionStorage.getItem(KEY);
  if (!s) return null;
  window.sessionStorage.removeItem(KEY);
  try { return JSON.parse(s); } catch { return null; }
}

export const span = (days: number) => (days < 1 ? "one date" : days < 60 ? `${days} days` : days < 700 ? `${Math.round(days / 30.4)} months` : `${(days / 365.25).toFixed(1)} years`);

/** Shows an area on the map, from any page. The map listens when it is open already. */
export function openOnMap(a: { name: string; geometry?: Geometry; bbox?: Bbox }, go: (to: string) => void) {
  const [w, s, e, n] = a.bbox || [0, 0, 0, 0];
  const geometry = a.geometry || ({ type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } as Geometry);
  if (window.location.pathname === "/") { window.dispatchEvent(new CustomEvent("geopulse:area", { detail: { name: a.name, geometry } })); return; }
  handOver({ name: a.name, geometry });
  go("/");
}
