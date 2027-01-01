// Sharp pictures of one spot from Esri's World Imagery Wayback archive, with the day on which each was taken.
// They are only for looking. The browser loads them straight from Esri after a click, and nothing is stored on the server.
import type { Bbox } from "./types";

const TILES = "https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery";
const CONFIG = "https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/waybackconfig.json";
export const WAYBACK_CREDIT = "Imagery © Esri, Maxar, Earthstar Geographics and the GIS user community (World Imagery Wayback)";
const MAX_STEPS = 14;       // versions of one spot that are looked at. Most places have fewer than ten

export type Release = { id: number; published: string; url: string; meta: string };
/** One picture of the spot. `taken` is missing when the archive does not say when it was made. */
export type Sharp = Release & { taken: string | null; source: string | null; metres: number | null };
export type Window = { z: number; x: number; y: number; n: number; bbox: Bbox };

const lonOf = (x: number, z: number) => (x / 2 ** z) * 360 - 180;
const latOf = (y: number, z: number) => (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / 2 ** z))) * 180) / Math.PI;
export const tileOf = (lon: number, lat: number, z: number): [number, number] => {
  const r = (lat * Math.PI) / 180;
  return [Math.floor(((lon + 180) / 360) * 2 ** z), Math.floor(((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2) * 2 ** z)];
};
/** Three by three map tiles around a change, as close as the change still fits in. */
export function windowOf([w, s, e, n]: Bbox): Window {
  const lon = (w + e) / 2, lat = (s + n) / 2;
  let z = 18;
  while (z > 14 && (e - w > lonOf(2, z) - lonOf(0, z) || n - s > latOf(tileOf(lon, lat, z)[1], z) - latOf(tileOf(lon, lat, z)[1] + 2, z))) z--;
  const [cx, cy] = tileOf(lon, lat, z), x = cx - 1, y = cy - 1;
  return { z, x, y, n: 3, bbox: [lonOf(x, z), latOf(y + 3, z), lonOf(x + 3, z), latOf(y, z)] };
}
export const tileUrl = (r: Release, z: number, x: number, y: number) => r.url.replace("{level}", String(z)).replace("{row}", String(y)).replace("{col}", String(x));

async function json<T>(url: string, signal?: AbortSignal): Promise<T> {
  const r = await fetch(url, { signal });
  if (!r.ok) throw new Error(`The picture archive answered ${r.status}.`);
  return r.json() as Promise<T>;
}

let releases: Promise<Release[]> | null = null;
export function listReleases(): Promise<Release[]> {
  releases ??= json<Record<string, { itemTitle: string; itemURL: string; metadataLayerUrl: string }>>(CONFIG)
    .then((c) => Object.entries(c).map(([id, v]) => ({ id: +id, published: v.itemTitle.match(/\d{4}-\d\d-\d\d/)?.[0] || "", url: v.itemURL, meta: v.metadataLayerUrl })).sort((a, b) => b.published.localeCompare(a.published)))
    .catch((e) => { releases = null; throw e; });
  return releases;
}

/** The versions in which a tile really changed, newest first. The archive names the version that a tile comes from, and the search goes on before it. */
export async function versionsOf(z: number, x: number, y: number, signal?: AbortSignal): Promise<Release[]> {
  const all = await listReleases(), out: Release[] = [];
  let i = 0;
  while (i < all.length && out.length < MAX_STEPS) {
    const t: { data?: number[]; select?: number[] } = await json(`${TILES}/MapServer/tilemap/${all[i].id}/${z}/${y}/${x}`, signal);
    if (!t.data?.[0]) break;
    const real = t.select?.[0] ? all.findIndex((r) => r.id === t.select![0]) : i;
    if (real < i) break;
    out.push(all[real]);
    i = real + 1;
  }
  return out;
}

/** The day on which the picture was taken. The date of a version is only the day on which it was published, often years later. */
async function taken(r: Release, lon: number, lat: number, z: number, signal?: AbortSignal): Promise<Sharp> {
  const q = new URLSearchParams({ f: "json", where: "1=1", outFields: "SRC_DATE2,NICE_DESC,SAMP_RES", geometry: JSON.stringify({ spatialReference: { wkid: 4326 }, x: lon, y: lat }), returnGeometry: "false", geometryType: "esriGeometryPoint", spatialRel: "esriSpatialRelIntersects" });
  try {
    const d = await json<{ features?: { attributes: { SRC_DATE2: number | null; NICE_DESC: string | null; SAMP_RES: number | null } }[] }>(`${r.meta}/${Math.min(13, Math.max(0, 23 - z))}/query?${q}`, signal);
    const a = d.features?.[0]?.attributes;
    return { ...r, taken: a?.SRC_DATE2 ? new Date(a.SRC_DATE2).toISOString().slice(0, 10) : null, source: a?.NICE_DESC || null, metres: a?.SAMP_RES ?? null };
  } catch (e) {
    if (signal?.aborted) throw e;
    return { ...r, taken: null, source: null, metres: null };
  }
}

function inOrder(all: Sharp[]): Sharp[] {
  const seen = new Set<string>();
  return [...all].sort((a, b) => (a.taken || a.published).localeCompare(b.taken || b.published) || b.published.localeCompare(a.published)).filter((p) => { const k = p.taken || `published ${p.published}`; if (seen.has(k)) return false; seen.add(k); return true; });
}

/** All sharp pictures of a spot, oldest first, each day once. When the closest view has none, a wider one is tried. The archive tells each day slowly, so `onPart` gets the pictures whose day is known already. */
export async function sharpPictures(bbox: Bbox, signal?: AbortSignal, onPart?: (g: { window: Window; pictures: Sharp[] }) => void): Promise<{ window: Window; pictures: Sharp[] }> {
  let w = windowOf(bbox);
  const lon = (bbox[0] + bbox[2]) / 2, lat = (bbox[1] + bbox[3]) / 2;
  for (; ; ) {
    const v = await versionsOf(w.z, w.x + 1, w.y + 1, signal);
    if (!v.length && w.z > 15) { const z = w.z - 1, [cx, cy] = tileOf(lon, lat, z); w = { z, x: cx - 1, y: cy - 1, n: 3, bbox: [lonOf(cx - 1, z), latOf(cy + 2, z), lonOf(cx + 2, z), latOf(cy - 1, z)] }; continue; }
    const known: Sharp[] = [], here = w;
    const all = await Promise.all(v.map((r) => taken(r, lon, lat, here.z, signal).then((p) => {
      if (p.taken) { known.push(p); if (known.length > 1 && known.length < v.length) onPart?.({ window: here, pictures: inOrder(known) }); }
      return p;
    })));
    return { window: here, pictures: inOrder(all) };
  }
}

/** The pair that shows a change best: the last picture before it began and the newest one. */
export function bestPair(p: Sharp[], began?: string | null): [number, number] {
  const last = p.length - 1;
  if (!began) return [0, last];
  let a = 0;
  p.forEach((x, i) => { if (i < last && x.taken && x.taken <= began) a = i; });
  return [a, last];
}
