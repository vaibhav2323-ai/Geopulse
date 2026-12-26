// MapLibre with two changes: the tiles of changes are made in the browser, and saved satellite pictures replace the online background.
import * as real from "../node_modules/maplibre-gl/dist/maplibre-gl.mjs";
import type { MapOptions, StyleSpecification } from "maplibre-gl";
import { load, pack, packed, packedBytes, tile } from "./store";

export * from "../node_modules/maplibre-gl/dist/maplibre-gl.mjs";
type Area = { base: { file: string; coordinates: [[number, number], [number, number], [number, number], [number, number]] }[] };

real.addProtocol("saved", async ({ url }: { url: string }) => {
  if (url.startsWith("saved://picture/")) return { data: await packedBytes(url.slice(16))!.arrayBuffer() };
  const u = new URL(url.replace("saved://", "https://")), [z, x, y] = u.pathname.split("/").slice(1).map(Number);
  return { data: await tile(z, x, y, u.searchParams) };
});

export class Map extends real.Map {
  constructor(o: MapOptions) {
    const s = structuredClone(o.style) as StyleSpecification, background = s.layers?.some((l) => l.id === "osm");
    s.layers?.forEach((l) => { if (l.id === "osm" || l.id === "imagery") l.minzoom = 24; });       // online backgrounds are not reachable from this page
    super({ ...o, style: s, transformRequest: (url: string) => ({ url: url.startsWith("blob:") ? "saved://picture/" + url : url.replace(/^https:\/\/tiles\.invalid/, "saved://events") }) });
    if (background) this.on("load", async () => {
      const [all] = await Promise.all([load<Record<string, Area>>("data/areas.json"), pack("base")]), areas = Object.values(all);
      if (!this.style) return;       // the page was left while the pictures were loading
      const above = this.getStyle().layers.map((l) => l.id).filter((i) => !["bg", "land", "borders", "osm", "imagery"].includes(i))[0];
      areas.flatMap((a) => a.base || []).forEach((b, i) => { this.addSource(`base-${i}`, { type: "image", url: packed(b.file)!, coordinates: b.coordinates }); this.addLayer({ id: `base-${i}`, type: "raster", source: `base-${i}`, minzoom: 7, paint: { "raster-opacity": 0.8, "raster-saturation": -0.25, "raster-fade-duration": 0 } }, above); });
    });
  }
}
