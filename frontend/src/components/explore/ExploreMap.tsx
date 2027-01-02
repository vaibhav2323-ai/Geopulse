"use client";
// The map workspace. Events come as vector tiles from the backend, satellite pictures as images placed on their exact corners.
import * as maplibregl from "maplibre-gl";
import type { FilterSpecification, GeoJSONSource, ImageSource, Map as MlMap, MapLayerMouseEvent, MapMouseEvent, VectorTileSource } from "maplibre-gl";
import { useEffect, useRef, useState } from "react";
import { apiUrl } from "@/lib/api";
import { FAMILIES, LEVEL, MapPictures, Site } from "@/lib/explore";
import Icon from "@/components/Icon";
import { fmt } from "@/lib/format";
import type { Bbox, Geometry } from "@/lib/types";

if (typeof window !== "undefined") maplibregl.setWorkerUrl(new URL("/maplibre/maplibre-gl-worker.mjs", window.location.origin).href);

/** Width of the panel beside the map on a wide screen. */
export const PANEL_WIDTH = 440;
const SITE_LAYERS = ["site-fill", "site-case", "site-line", "pins-shade", "pins-ring", "pins", "pins-n", "pins-text"];
export type DrawMode = "none" | "rectangle" | "polygon";
export type View = { bbox: Bbox; zoom: number; lon: number; lat: number };
export type Prediction = { url: string; coordinates: [number, number][] };
/** Moves the map to a box, or back to an exact position. */
export type Fit = { bbox: Bbox; key: number; at?: { lon: number; lat: number; zoom: number } };
export type Swipe = "swipe" | "before" | "after";
type Corners = [[number, number], [number, number], [number, number], [number, number]];
type Props = {
  query: string; version: number; basemap: "map" | "satellite"; /** Place names and borders over the satellite picture. */ names?: boolean; draw: DrawMode; onDrawn: (g: Geometry) => void; onEvent: (id: string) => void; onView: (v: View) => void; onEmpty: () => void;
  start: { lon: number; lat: number; zoom: number }; fit: Fit | null; area: Geometry | null; selected: { id: string; geometry: Geometry | null } | null;
  pictures: MapPictures | null; swipe: Swipe; predictions: Prediction[]; boxes: { name: string; bbox: Bbox }[]; /** The part of the chosen area that was not scanned. It is greyed, so that it does not look like ground without change. */ missing?: Geometry | null; panel: boolean; hideEvents: boolean;
  /** The numbered places. Null shows every change instead. */ sites: Site[] | null; hovered: string | null; /** One step of zoom. */ nudge?: { by: number; key: number } | null;
  /** The map stands alone, without search, tools and year bar on it. */ bare?: boolean;
};

const color = ["match", ["get", "family"], ...FAMILIES.flatMap((f) => [f.key, f.color]), "#66717f"] as unknown as maplibregl.ExpressionSpecification;
/** From this zoom on the numbered places are shown. Further out they would lie on top of each other, so counts are shown there. */
const SITES_FROM = 10.5;
const none: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
const fc = (g: Geometry | null): GeoJSON.FeatureCollection => (g ? { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: g as GeoJSON.Geometry }] } : none);

function style(): maplibregl.StyleSpecification {
  return {
    version: 8,
    sources: {
      world: { type: "geojson", data: "/world.json", attribution: "Outlines: Natural Earth" },
      osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 19, attribution: "© OpenStreetMap contributors" },
      imagery: { type: "raster", tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"], tileSize: 256, maxzoom: 19, attribution: "Reference imagery © Esri, Maxar, Earthstar Geographics (date unknown)" },
      names: { type: "raster", tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"], tileSize: 256, maxzoom: 19 },
    },
    layers: [
      { id: "bg", type: "background", paint: { "background-color": ["interpolate", ["linear"], ["zoom"], 7, "#dbe4ea", 9, "#eef0ef"] } },
      { id: "land", type: "fill", source: "world", maxzoom: 9, paint: { "fill-color": "#f3f3ef", "fill-opacity": ["interpolate", ["linear"], ["zoom"], 7, 1, 9, 0] } },
      { id: "borders", type: "line", source: "world", maxzoom: 9, paint: { "line-color": "#b9c1c9", "line-width": 0.7, "line-opacity": ["interpolate", ["linear"], ["zoom"], 7, 1, 9, 0] } },
      { id: "osm", type: "raster", source: "osm", minzoom: 3, paint: { "raster-saturation": -0.65, "raster-opacity": 0.9 } },
      { id: "imagery", type: "raster", source: "imagery", layout: { visibility: "none" }, paint: { "raster-contrast": 0.06, "raster-saturation": 0.04, "raster-fade-duration": 200 } },
      { id: "names", type: "raster", source: "names", layout: { visibility: "none" } },
    ],
  };
}

export default function ExploreMap(p: Props) {
  const box = useRef<HTMLDivElement>(null);
  const over = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const top = useRef<MlMap | null>(null);
  const pos = useRef<HTMLSpanElement>(null), bar = useRef<HTMLSpanElement>(null), words = useRef<HTMLSpanElement>(null), level = useRef<HTMLSpanElement>(null);
  const pts = useRef<[number, number][]>([]);
  const now = useRef(p);
  const [ready, setReady] = useState(false);
  const [split, setSplit] = useState(50);
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null);
  const [count, setCount] = useState(0);
  const [noBase, setNoBase] = useState(false);      // the changes are still right without the background
  useEffect(() => { now.current = p; });

  const finish = () => {
    // a double click adds its point twice, so equal neighbours are dropped
    const r = pts.current.filter((c, i, a) => i === 0 || Math.abs(c[0] - a[i - 1][0]) + Math.abs(c[1] - a[i - 1][1]) > 1e-7);
    if (r.length < 3) return;
    pts.current = [];
    setCount(0);
    (map.current?.getSource("draw") as GeoJSONSource | undefined)?.setData(none);
    now.current.onDrawn({ type: "Polygon", coordinates: [[...r, r[0]]] });
  };

  useEffect(() => {
    if (!box.current) return;
    const s = now.current.start;
    const m = new maplibregl.Map({ container: box.current, style: style(), center: [s.lon, s.lat], zoom: s.zoom, minZoom: 1, maxZoom: 18, attributionControl: false, dragRotate: false, renderWorldCopies: true });
    // the bar below the map: written straight into the page, because the pointer moves far too often to draw everything again
    const where = (lng: number, lat: number) => { if (pos.current) pos.current.textContent = `${Math.abs(lat).toFixed(5)}° ${lat >= 0 ? "N" : "S"}  ${Math.abs(lng).toFixed(5)}° ${lng >= 0 ? "E" : "W"}`; };
    const measure = () => {
      const per = (40075016.686 * Math.cos((m.getCenter().lat * Math.PI) / 180)) / (512 * 2 ** m.getZoom()), most = per * 110, ten = 10 ** Math.floor(Math.log10(most));
      const len = [5, 2, 1].map((f) => f * ten).find((v) => v <= most)!;
      if (bar.current) bar.current.style.width = `${len / per}px`;
      if (words.current) words.current.textContent = len >= 1000 ? `${fmt(len / 1000, 0)} km` : `${fmt(len, 0)} m`;
      if (level.current) level.current.textContent = `Zoom ${m.getZoom().toFixed(1)}`;
    };
    m.on("move", measure);
    m.on("mousemove", (e) => { const c = e.lngLat.wrap(); where(c.lng, c.lat); });
    m.on("mouseout", () => { const c = m.getCenter().wrap(); where(c.lng, c.lat); });
    m.on("moveend", () => { const c = m.getCenter().wrap(); where(c.lng, c.lat); });
    measure(); where(s.lon, s.lat);
    m.touchZoomRotate.disableRotation();
    const tell = () => {
      const b = m.getBounds(), c = m.getCenter();
      const w = Math.max(-180, b.getWest()), e = Math.min(180, b.getEast());
      now.current.onView({ bbox: w < e ? [w, Math.max(-85, b.getSouth()), e, Math.min(85, b.getNorth())] : [-180, -85, 180, 85], zoom: m.getZoom(), lon: c.lng, lat: c.lat });
    };
    const drawing = () => {
      const f: GeoJSON.Feature[] = pts.current.map((c) => ({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: c } }));
      if (pts.current.length > 1) f.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: pts.current } });
      (m.getSource("draw") as GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features: f });
      setCount(pts.current.length);
    };
    m.on("load", () => {
      const tiles = [tileUrl(now.current.query, now.current.version)];
      m.addSource("events", { type: "vector", tiles, minzoom: 0, maxzoom: 16 });
      m.addSource("area", { type: "geojson", data: none });
      m.addLayer({ id: "area-fill", type: "fill", source: "area", paint: { "fill-color": "#0e6178", "fill-opacity": 0.05 } });
      m.addSource("missing", { type: "geojson", data: none });
      m.addLayer({ id: "missing-fill", type: "fill", source: "missing", paint: { "fill-color": "#5b6673", "fill-opacity": 0.3 } });
      m.addLayer({ id: "missing-line", type: "line", source: "missing", paint: { "line-color": "#5b6673", "line-width": 1, "line-dasharray": [3, 2] } });
      m.addLayer({ id: "area-halo", type: "line", source: "area", paint: { "line-color": "#fff", "line-width": 4.5 } });
      m.addLayer({ id: "area-line", type: "line", source: "area", paint: { "line-color": "#0e6178", "line-width": 2 } });
      m.addLayer({ id: "outline-fill", type: "fill", source: "events", "source-layer": "outlines", minzoom: 13, paint: { "fill-color": color, "fill-opacity": 0.14 } });
      m.addLayer({ id: "outline-case", type: "line", source: "events", "source-layer": "outlines", minzoom: 13, layout: { "line-join": "round" }, paint: { "line-color": "#fff", "line-width": ["interpolate", ["linear"], ["zoom"], 13, 1.8, 16, 4.2], "line-opacity": 0.55 } });
      m.addLayer({ id: "outline-line", type: "line", source: "events", "source-layer": "outlines", minzoom: 13, layout: { "line-join": "round" }, paint: { "line-color": color, "line-width": ["interpolate", ["linear"], ["zoom"], 13, 1, 16, 2.2] } });
      const weak = ["==", ["get", "level"], 0];      // a single change with weak evidence is a ring, as on the numbered places
      const r = ["interpolate", ["linear"], ["ln", ["max", 1, ["get", "n"]]], 0, 4.5, 3, 10, 7, 20] as unknown as maplibregl.ExpressionSpecification;
      m.addLayer({ id: "dots", type: "circle", source: "events", "source-layer": "events", maxzoom: 14.5, paint: { "circle-color": ["case", weak, "#ffffff", color] as unknown as string, "circle-radius": r, "circle-opacity": 0.88, "circle-stroke-color": ["case", weak, color, "#ffffff"] as unknown as string, "circle-stroke-width": ["case", weak, 1.8, 1.4] as unknown as number } });
      m.addLayer({ id: "dots-n", type: "symbol", source: "events", "source-layer": "events", maxzoom: 14.5, filter: [">", ["get", "n"], 9] as FilterSpecification, layout: { "text-field": ["to-string", ["get", "n"]], "text-size": 11, "text-font": ["Inter", "Segoe UI", "Arial", "sans-serif"], "text-allow-overlap": true }, paint: { "text-color": "#fff" } });
      m.addSource("sites", { type: "geojson", data: none });
      m.addSource("site-pins", { type: "geojson", data: none });
      const low = ["==", ["get", "level"], "low"], hot = ["get", "hot"], font = ["Inter", "Segoe UI", "Arial", "sans-serif"];
      const wide = (x: number) => ["interpolate", ["linear"], ["zoom"], 10.5, 0.5 * x, 13, 1.7 * x, 16, 2.6 * x] as unknown as number;
      m.addLayer({ id: "site-fill", type: "fill", source: "sites", minzoom: SITES_FROM, paint: { "fill-color": color, "fill-opacity": ["case", hot, 0.34, 0.16] as unknown as number } });
      m.addLayer({ id: "site-case", type: "line", source: "sites", minzoom: 11.5, layout: { "line-join": "round" }, paint: { "line-color": "#fff", "line-width": wide(2.1), "line-opacity": 0.7 } });
      m.addLayer({ id: "site-line", type: "line", source: "sites", minzoom: SITES_FROM, layout: { "line-join": "round" }, paint: { "line-color": color, "line-width": wide(1) } });
      const key = { "circle-sort-key": ["-", 0, ["get", "rank"]] } as unknown as maplibregl.CircleLayerSpecification["layout"];
      m.addLayer({ id: "pins-shade", type: "circle", source: "site-pins", minzoom: SITES_FROM, layout: key, paint: { "circle-radius": ["case", hot, 23, 18] as unknown as number, "circle-color": "#0b1420", "circle-blur": 0.75, "circle-opacity": 0.5, "circle-translate": [0, 2] } });
      m.addLayer({ id: "pins-ring", type: "circle", source: "site-pins", minzoom: SITES_FROM, filter: ["get", "hot"] as unknown as FilterSpecification, paint: { "circle-radius": 21, "circle-color": color, "circle-opacity": 0.28, "circle-stroke-color": "#fff", "circle-stroke-width": 1.6 } });
      m.addLayer({ id: "pins", type: "circle", source: "site-pins", minzoom: SITES_FROM, layout: key, paint: { "circle-radius": ["case", hot, 15, 12.5] as unknown as number, "circle-radius-transition": { duration: 140, delay: 0 }, "circle-color": ["case", low, "#ffffff", color] as unknown as string, "circle-stroke-color": ["case", low, color, "#ffffff"] as unknown as string, "circle-stroke-width": 2.2 } });
      m.addLayer({ id: "pins-n", type: "symbol", source: "site-pins", minzoom: SITES_FROM, layout: { "text-field": ["to-string", ["get", "rank"]], "text-size": 13, "text-font": font, "text-allow-overlap": true, "text-ignore-placement": true }, paint: { "text-color": ["case", low, "#16212e", "#ffffff"] as unknown as string } });
      // the size beside each number; what it is stands only at the place somebody points at, so that words never cover the picture
      m.addLayer({ id: "pins-text", type: "symbol", source: "site-pins", minzoom: 11.5, layout: { "text-field": ["get", "text"], "text-size": 13, "text-font": font, "text-variable-anchor": ["left", "right", "top", "bottom"], "text-radial-offset": 1.75, "text-justify": "auto", "text-max-width": 18, "symbol-sort-key": ["case", hot, -1, ["get", "rank"]] as unknown as number }, paint: { "text-color": "#fff", "text-halo-color": "rgba(11,20,32,.82)", "text-halo-width": 1.6, "text-halo-blur": 0.4 } });
      m.addSource("selected", { type: "geojson", data: none });
      m.addLayer({ id: "sel-halo", type: "line", source: "selected", paint: { "line-color": "#fff", "line-width": 6, "line-opacity": 0.95 }, layout: { "line-join": "round" } });
      m.addLayer({ id: "sel-line", type: "line", source: "selected", layout: { "line-join": "round" }, paint: { "line-color": "#16212e", "line-width": 2.6 } });
      m.addSource("boxes", { type: "geojson", data: none });
      m.addLayer({ id: "boxes-line", type: "line", source: "boxes", paint: { "line-color": "#16212e", "line-width": 1.6, "line-dasharray": [3, 2] } });
      m.addLayer({ id: "boxes-n", type: "symbol", source: "boxes", layout: { "text-field": ["get", "n"], "text-size": 18, "text-font": ["Inter", "Segoe UI", "Arial", "sans-serif"], "text-allow-overlap": true }, paint: { "text-color": "#16212e", "text-halo-color": "#fff", "text-halo-width": 2.5 } });
      m.addSource("draw", { type: "geojson", data: none });
      m.addLayer({ id: "draw-line", type: "line", source: "draw", paint: { "line-color": "#0e6178", "line-width": 2, "line-dasharray": [2, 1] } });
      m.addLayer({ id: "draw-pts", type: "circle", source: "draw", filter: ["==", "$type", "Point"], paint: { "circle-radius": 4.5, "circle-color": "#0e6178", "circle-stroke-color": "#fff", "circle-stroke-width": 1.5 } });
      setReady(true);
      tell();
    });
    m.on("moveend", tell);
    const base = (e: { sourceId?: string }) => e.sourceId === "osm" || e.sourceId === "imagery";
    m.on("error", (e) => { if (base(e as { sourceId?: string })) setNoBase(true); });
    m.on("sourcedata", (e) => { if (base(e) && e.tile) setNoBase(false); });
    m.on("move", () => { top.current?.jumpTo({ center: m.getCenter(), zoom: m.getZoom() }); setTip(null); });
    const hover = (e: MapLayerMouseEvent) => {
      if (now.current.draw !== "none") return;
      const q = e.features?.[0]?.properties as { n?: number; family?: string; area?: number; priority?: number; level?: number } | undefined;
      if (!q) return;
      m.getCanvas().style.cursor = "pointer";
      const kind = FAMILIES.find((f) => f.key === q.family)?.label || "Change";
      const n = q.n ?? 1;
      setTip({ x: e.point.x, y: e.point.y, text: n > 1 ? `${n} changes, ${q.family === "mixed" ? "of several kinds" : `mostly ${kind.toLowerCase()}`}. Click to zoom in.` : `${kind}${q.area ? `, ${Number(q.area).toFixed(1)} ha` : ""}${q.priority ? `, priority ${Math.round(q.priority)}` : ""}${q.level === 0 ? ". Possible change, weak evidence" : ""}` });
    };
    m.on("mousemove", "pins", (e) => {
      if (now.current.draw !== "none") return;
      const s = now.current.sites?.find((x) => x.event_id === e.features?.[0]?.properties.id);
      if (!s) return;
      m.getCanvas().style.cursor = "pointer";
      setTip({ x: e.point.x, y: e.point.y, text: `${s.headline}, ${fmt(s.area_ha, 1)} ha. ${LEVEL[s.confidence.level]}.` });
    });
    m.on("mouseleave", "pins", () => { m.getCanvas().style.cursor = now.current.draw === "none" ? "" : "crosshair"; setTip(null); });
    for (const l of ["dots", "outline-fill"]) {
      m.on("mousemove", l, hover);
      m.on("mouseleave", l, () => { m.getCanvas().style.cursor = now.current.draw === "none" ? "" : "crosshair"; setTip(null); });
    }
    m.on("click", (e: MapMouseEvent) => {
      const h = now.current;
      if (h.draw !== "none") {
        pts.current = [...pts.current, [e.lngLat.lng, e.lngLat.lat]];
        if (h.draw === "rectangle" && pts.current.length === 2) {
          const [[a, b], [c, d]] = pts.current;
          pts.current = [];
          const [w, s2, e2, n] = [Math.min(a, c), Math.min(b, d), Math.max(a, c), Math.max(b, d)];
          if (e2 > w && n > s2) h.onDrawn({ type: "Polygon", coordinates: [[[w, s2], [e2, s2], [e2, n], [w, n], [w, s2]]] });
        }
        drawing();
        return;
      }
      const near = [[e.point.x - 5, e.point.y - 5], [e.point.x + 5, e.point.y + 5]] as [maplibregl.PointLike, maplibregl.PointLike];
      const pin = m.queryRenderedFeatures(near, { layers: ["pins"] })[0] || m.queryRenderedFeatures(near, { layers: ["site-fill"] })[0];
      if (pin) { h.onEvent(String(pin.properties.id)); return; }
      const f = m.queryRenderedFeatures(near, { layers: ["dots", "outline-fill"] });
      if (!f.length) { h.onEmpty(); return; }
      const best = [...f].sort((a, b) => Number(b.properties.priority || 0) - Number(a.properties.priority || 0))[0];
      if (best.properties.id) h.onEvent(String(best.properties.id));
      else m.easeTo({ center: (best.geometry as GeoJSON.Point).coordinates as [number, number], zoom: Math.min(m.getZoom() + 2.5, 14.6) });
    });
    m.on("dblclick", (e: MapMouseEvent) => {
      if (now.current.draw === "polygon") { e.preventDefault(); finish(); }
    });
    map.current = m;
    return () => { m.remove(); map.current = null; };
  }, []);

  useEffect(() => {
    const url = tileUrl(p.query, p.version);
    if (ready) (map.current?.getSource("events") as VectorTileSource | undefined)?.setTiles([url]);
  }, [p.query, p.version, ready]);
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    m.setLayoutProperty("osm", "visibility", p.basemap === "map" ? "visible" : "none");
    m.setLayoutProperty("imagery", "visibility", p.basemap === "satellite" ? "visible" : "none");
    m.setLayoutProperty("names", "visibility", p.basemap === "satellite" && p.names ? "visible" : "none");
  }, [p.basemap, p.names, ready]);
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    for (const l of ["dots", "dots-n", "outline-fill", "outline-case", "outline-line"]) m.setLayoutProperty(l, "visibility", p.hideEvents ? "none" : "visible");
    for (const l of SITE_LAYERS) m.setLayoutProperty(l, "visibility", p.hideEvents ? "none" : "visible");
  }, [p.hideEvents, ready]);
  // numbered places replace the dots where they can be told apart, and the counts stay further out
  const some = !!p.sites;
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    m.setLayerZoomRange("dots", 0, some ? SITES_FROM : 14.5);
    m.setLayerZoomRange("dots-n", 0, some ? SITES_FROM : 14.5);
    m.setLayerZoomRange("outline-fill", some ? 24 : 13, 24);
    m.setLayerZoomRange("outline-line", some ? 24 : 13, 24);
    m.setLayerZoomRange("outline-case", some ? 24 : 13, 24);
  }, [some, ready]);
  const selId = p.selected?.id || null;
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const f = (shape: (s: Site) => GeoJSON.Geometry): GeoJSON.FeatureCollection => ({ type: "FeatureCollection", features: (p.sites || []).map((s) => ({ type: "Feature", properties: { id: s.event_id, rank: s.rank, family: s.family, level: s.confidence.level, hot: s.event_id === p.hovered || s.event_id === selId, text: s.event_id === selId ? "" : `${s.event_id === p.hovered ? `${s.headline}\n` : ""}${fmt(s.area_ha, s.area_ha < 10 ? 1 : 0)} ha` }, geometry: shape(s) })) });
    (m.getSource("sites") as GeoJSONSource).setData(f((s) => s.outline as GeoJSON.Geometry));
    (m.getSource("site-pins") as GeoJSONSource).setData(f((s) => ({ type: "Point", coordinates: [s.lon, s.lat] })));
  }, [p.sites, p.hovered, selId, ready]);
  // while one change is open the others step back
  const dim = !!p.selected;
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    m.setPaintProperty("outline-fill", "fill-opacity", dim ? 0.04 : 0.14);
    m.setPaintProperty("outline-line", "line-opacity", dim ? 0.3 : 0.95);
    m.setPaintProperty("outline-case", "line-opacity", dim ? 0.1 : 0.55);
    m.setPaintProperty("dots", "circle-opacity", dim ? 0.35 : 0.88);
    m.setPaintProperty("dots", "circle-stroke-opacity", dim ? 0.35 : 1);
    const quiet = (on: number, off: number) => (dim ? ["case", ["get", "hot"], on, off] : on) as unknown as number;
    m.setPaintProperty("site-line", "line-opacity", quiet(1, 0.45));
    m.setPaintProperty("site-case", "line-opacity", quiet(0.7, 0.2));
    m.setPaintProperty("pins-shade", "circle-opacity", quiet(0.5, 0.2));
    m.setPaintProperty("pins-ring", "circle-opacity", dim ? 0 : 0.28);
    m.setPaintProperty("pins-ring", "circle-stroke-opacity", dim ? 0 : 1);
    m.setPaintProperty("pins", "circle-opacity", quiet(1, 0.5));
    m.setPaintProperty("pins", "circle-stroke-opacity", quiet(1, 0.5));
    m.setPaintProperty("pins-text", "text-opacity", quiet(1, 0));
    m.setPaintProperty("site-fill", "fill-opacity", dim ? 0.06 : (["case", ["get", "hot"], 0.34, 0.16] as unknown as number));
  }, [dim, ready]);
  // + and - beside the map, and back to the whole picture
  const nudge = p.nudge?.key;
  useEffect(() => { const m = map.current, n = now.current.nudge; if (m && ready && n) m.easeTo({ zoom: m.getZoom() + n.by, duration: 220, offset: [0, 0] }); }, [nudge, ready]);
  const gap = p.missing || null;
  useEffect(() => { if (ready) (map.current?.getSource("missing") as GeoJSONSource).setData(fc(gap)); }, [gap, ready]);
  useEffect(() => { if (ready) (map.current?.getSource("area") as GeoJSONSource).setData(fc(p.area)); }, [p.area, ready]);
  useEffect(() => {
    if (!ready) return;
    const features: GeoJSON.Feature[] = p.boxes.map(({ bbox: [w, s, e, n] }, i) => ({ type: "Feature", properties: { n: String(i + 1) }, geometry: { type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } }));
    (map.current?.getSource("boxes") as GeoJSONSource).setData({ type: "FeatureCollection", features });
  }, [p.boxes, ready]);
  const sel = p.selected?.geometry || null;
  useEffect(() => { if (ready) (map.current?.getSource("selected") as GeoJSONSource).setData(fc(sel)); }, [sel, ready]);
  const fitKey = p.fit?.key;
  useEffect(() => {
    const m = map.current, f = now.current.fit;
    if (!m || !ready || !f) return;
    if (f.at) { m.jumpTo({ center: [f.at.lon, f.at.lat], zoom: f.at.zoom }); return; }
    const box = m.getContainer(), small = box.clientWidth < 760, panel = now.current.panel;
    // on a wide screen the panel covers the right side of the map, on a phone it stands below it
    const padding = small ? { top: 100, left: 16, right: 16, bottom: panel ? 16 : 90 } : { top: 130, left: 60, right: 76 + (panel ? PANEL_WIDTH : 0), bottom: 170 };
    m.fitBounds([[f.bbox[0], f.bbox[1]], [f.bbox[2], f.bbox[3]]], { padding, maxZoom: 15.5, duration: f.key === 1 && m.getZoom() < 3 ? 0 : 700 });      // straight to the place on the first visit: a flight across the world loads every level on the way
  }, [fitKey, ready]);

  useEffect(() => {
    pts.current = [];
    const m = map.current;
    if (!m || !ready) return;
    (m.getSource("draw") as GeoJSONSource).setData(none);
    m.getCanvas().style.cursor = p.draw === "none" ? "" : "crosshair";
    if (p.draw === "none") m.doubleClickZoom.enable();
    else m.doubleClickZoom.disable();
  }, [p.draw, ready]);

  // pictures and prediction layers lie under the events
  const after = p.pictures ? (p.swipe === "before" ? p.pictures.before.url : p.pictures.after.url) : null;
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    place(m, "picture", after && now.current.pictures ? { url: apiUrl(after), coordinates: now.current.pictures.frame.coordinates } : null, 1, "area-fill");
  }, [after, ready]);
  const predKey = p.predictions.map((x) => x.url).join("|");
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    [0, 1].forEach((i) => place(m, `prediction-${i}`, now.current.predictions[i] || null, i ? 0.9 : 0.5, "area-fill"));
  }, [predKey, ready]);

  // the earlier picture sits on a second map that follows the first one and is cut at the divider
  const before = p.pictures && p.swipe === "swipe" ? p.pictures.before.url : null;
  useEffect(() => {
    if (!before || !over.current || !map.current) return;
    const m = map.current, pic = now.current.pictures!;
    const t = new maplibregl.Map({ container: over.current, interactive: false, attributionControl: false, center: m.getCenter(), zoom: m.getZoom(), style: { version: 8, sources: {}, layers: [] } });
    t.on("load", () => {
      place(t, "picture", { url: apiUrl(before), coordinates: pic.frame.coordinates }, 1);
      t.addSource("selected", { type: "geojson", data: fc(now.current.selected?.geometry || null) });
      t.addLayer({ id: "a", type: "line", source: "selected", paint: { "line-color": "#fff", "line-width": 5 } });
      t.addLayer({ id: "b", type: "line", source: "selected", paint: { "line-color": "#16212e", "line-width": 2.2 } });
      t.jumpTo({ center: m.getCenter(), zoom: m.getZoom() });
    });
    top.current = t;
    return () => { top.current = null; t.remove(); };
  }, [before]);

  const drag = (e: React.PointerEvent) => {
    const el = box.current;
    if (!el) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const r = el.getBoundingClientRect();
    if (e.type === "pointerdown" || e.buttons) setSplit(Math.min(97, Math.max(3, (100 * (e.clientX - r.left)) / r.width)));
  };
  return (
    <div className={`absolute inset-x-0 top-0 ${p.panel ? "h-[48%] md:h-full" : "h-full"}`} role="region" aria-label="Map of changes">
      <div ref={box} className="h-full w-full" />
      {before && <>
        <div ref={over} className="pointer-events-none !absolute inset-0" style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }} />
        <div className="absolute inset-y-0 z-10 w-8 -translate-x-1/2 cursor-ew-resize touch-none" style={{ left: `${split}%` }} onPointerDown={drag} onPointerMove={drag}
          role="slider" tabIndex={0} aria-label="Divider between the earlier and the later picture" aria-valuenow={Math.round(split)} aria-valuemin={0} aria-valuemax={100}
          onKeyDown={(e) => { if (e.key === "ArrowLeft") setSplit((v) => Math.max(3, v - 3)); if (e.key === "ArrowRight") setSplit((v) => Math.min(97, v + 3)); }}>
          <div className="mx-auto h-full w-[3px] bg-white shadow-[0_0_0_1px_rgba(22,33,46,.35)]" />
          <div className="absolute left-1/2 top-1/2 flex h-10 w-10 -translate-x-1/2 -translate-y-1/2 items-center justify-center gap-0 rounded-full bg-white text-ink shadow-float" aria-hidden><Icon name="left" size={15} /><Icon name="right" size={15} /></div>
        </div>
      </>}
      {noBase && <div role="status" className={`float pointer-events-none absolute left-3 z-10 ${p.bare ? "bottom-[38px]" : "top-[104px]"} px-3 py-1.5 text-[13.5px] text-ink-2 max-md:hidden`}>The background map cannot be reached. Changes are shown without it.</div>}
      <div className={`absolute bottom-0 left-0 z-10 flex h-7 items-center gap-4 overflow-hidden whitespace-nowrap bg-white/92 px-3 text-[12.5px] text-ink-2 ${p.panel && !p.bare ? "right-0 md:right-[440px]" : "right-0"}`}>
        <span className="flex items-center gap-2 max-md:hidden"><span ref={bar} aria-hidden className="h-[5px] border border-t-0 border-ink" /><span ref={words} className="num font-medium text-ink" /></span>
        <span ref={pos} className="num whitespace-pre max-md:hidden" aria-label="Position" />
        {!p.bare && <span ref={level} className="num max-lg:hidden" />}
        <span className="ml-auto min-w-0 truncate text-[12px] text-muted">{p.basemap === "satellite" ? <>Imagery © Esri, Maxar, Earthstar Geographics<span className="max-xl:hidden">, date unknown</span></> : <>© <a className="text-muted" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors, Natural Earth</>}</span>
      </div>
      {tip && <div className="appears pointer-events-none absolute z-20 max-w-72 rounded-[8px] bg-ink/95 px-3 py-1.5 text-[13.5px] leading-snug text-white shadow-float" style={{ left: tip.x + 12, top: tip.y + 12 }}>{tip.text}</div>}
      {p.draw !== "none" && <div className="absolute left-1/2 top-28 z-20 flex -translate-x-1/2 items-center gap-2 rounded-[6px] bg-ink px-3 py-1.5 text-[14px] text-white md:top-4">
        {p.draw === "rectangle" ? (count ? "Click the opposite corner" : "Click one corner of the area") : count < 3 ? "Click the corners of the area" : <><span>Click more corners, or</span><button className="rounded-[5px] bg-white px-2 py-0.5 text-ink" onClick={finish}>Finish</button></>}
      </div>}
    </div>
  );
}

function tileUrl(query: string, version: number) {
  const base = apiUrl("/api/map/events/{z}/{x}/{y}");
  const q = [query, version ? `v=${version}` : ""].filter(Boolean).join("&");
  return `${/^https?:/.test(base) ? base : window.location.origin + base}${q ? `?${q}` : ""}`;
}

function place(m: MlMap, id: string, img: { url: string; coordinates: [number, number][] } | null, opacity: number, below?: string) {
  if (!img) {
    if (m.getLayer(id)) m.removeLayer(id);
    if (m.getSource(id)) m.removeSource(id);
    return;
  }
  const s = m.getSource(id) as ImageSource | undefined;
  if (s) { s.updateImage({ url: img.url, coordinates: img.coordinates as Corners }); return; }
  m.addSource(id, { type: "image", url: img.url, coordinates: img.coordinates as Corners });
  m.addLayer({ id, type: "raster", source: id, paint: { "raster-opacity": opacity, "raster-fade-duration": 0 } }, below && m.getLayer(below) ? below : undefined);
}
