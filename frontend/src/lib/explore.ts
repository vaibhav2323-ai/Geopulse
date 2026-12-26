// Shared shapes, colours and helpers of the map workspace.
import type { Bbox, Geometry } from "./types";

export type Family = "building" | "vegetation" | "water" | "radar" | "other";
/** Validated for colour-blind readers; every list and panel also names the kind in words. */
export const FAMILIES: { key: Exclude<Family, "other">; label: string; color: string }[] = [
  { key: "building", label: "Buildings", color: "#d9480f" },
  { key: "vegetation", label: "Vegetation", color: "#0b7a55" },
  { key: "water", label: "Water", color: "#2f6fed" },
  { key: "radar", label: "Radar", color: "#9b2c86" },
];
export const familyColor = (f: string) => FAMILIES.find((x) => x.key === f)?.color || "#66717f";

export type FoundEvent = {
  event_id: string; category: string; label: string; name: string; place: string | null; family: Family; lon: number; lat: number; first: string; last: string; area_ha: number; dates: number;
  span_days: number; detectors: number; episodes: number; priority: number; review: string; state: string; open_water: boolean;
  distance_m?: number; likeness?: number; relations?: { kind: string; text: string; days: number; overlap: number }[];
};
export type YearCount = { year: number; events: number; by_category: Record<string, { events: number; area_ha: number }> };
export type Found = { events: FoundEvent[]; total: number; area_ha: number; first: string | null; last: string | null; repeated: number; by_category: { category: string; label: string; events: number; area_ha: number }[]; years: YearCount[] };
export type Profile = FoundEvent & {
  priority_parts: { part: string; text: string; points: number; of: number }[]; rank_in_area: number | null; events_in_area: number; course: string;
  related: FoundEvent[]; similar: FoundEvent[]; reports: { report_id: string; title: string }[]; outline: Geometry;
};
export type Filters = { families: Family[]; from: number | null; to: number | null; minPriority: number; minDetectors: number; repeated: boolean };
export const NO_FILTER: Filters = { families: [], from: null, to: null, minPriority: 0, minDetectors: 1, repeated: false };

export const filterBody = (f: Filters) => ({
  families: f.families.length ? f.families : undefined, start: f.from ? `${f.from}-01-01` : undefined, end: f.to ? `${f.to}-12-31` : undefined,
  min_priority: f.minPriority || undefined, min_detectors: f.minDetectors > 1 ? f.minDetectors : undefined, repeated: f.repeated,
});
export function filterQuery(f: Filters): string {
  const q = new URLSearchParams();
  const b = filterBody(f);
  b.families?.forEach((x) => q.append("family", x));
  for (const k of ["start", "end", "min_priority", "min_detectors"] as const) if (b[k]) q.set(k, String(b[k]));
  if (f.repeated) q.set("repeated", "true");
  return q.toString();
}
export const filterCount = (f: Filters) => (f.minPriority > 0 ? 1 : 0) + (f.minDetectors > 1 ? 1 : 0) + (f.repeated ? 1 : 0);

export type PictureImage = { sensor: "optical" | "radar"; date: string; items: string[]; platform?: string | null; cloud_pct?: number | null; days_from_request?: number };
export type PictureFrame = { bbox: Bbox; side_km: number; coordinates: [number, number][] };
export type EventImages = { event_id: string; sensor: "optical" | "radar"; frame: PictureFrame; images: PictureImage[]; note: string | null };
/** Two pictures of the same frame laid on the map. */
export type MapPictures = { frame: PictureFrame; before: { url: string; date: string }; after: { url: string; date: string }; label: string };

export type PickedArea = { name: string; geometry: Geometry; bbox: Bbox; km2: number; country?: boolean };

const KEY = "geopulse.area";
/** Hands an area over to another page (new analysis, prediction, monitoring). It is used once. */
export function handOver(a: { name: string; geometry: Geometry }) {
  window.sessionStorage.setItem(KEY, JSON.stringify({ name: a.name, geometry: a.geometry }));
}
export function takeOver(): { name: string; geometry: Geometry } | null {
  if (typeof window === "undefined") return null;
  const s = window.sessionStorage.getItem(KEY);
  if (!s) return null;
  window.sessionStorage.removeItem(KEY);
  try { return JSON.parse(s); } catch { return null; }
}

export const span = (days: number) => (days < 1 ? "one date" : days < 60 ? `${days} days` : days < 700 ? `${Math.round(days / 30.4)} months` : `${(days / 365.25).toFixed(1)} years`);
