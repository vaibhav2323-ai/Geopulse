"use client";
// The map workspace. Events come as vector tiles from the backend, satellite pictures as images placed on their exact corners.
import * as maplibregl from "maplibre-gl";
import type { FilterSpecification, GeoJSONSource, ImageSource, Map as MlMap, MapLayerMouseEvent, MapMouseEvent, VectorTileSource } from "maplibre-gl";
import { useEffect, useRef, useState } from "react";
import { apiUrl } from "@/lib/api";
import { FAMILIES, LEVEL, MapPictures, Site } from "@/lib/explore";
import { fmt } from "@/lib/format";
import { areaM2, lengthM } from "@/lib/measure";
import { getSpeed } from "@/lib/prefs";
import type { Bbox, Geometry } from "@/lib/types";

if (typeof window !== "undefined") maplibregl.setWorkerUrl(new URL("/maplibre/maplibre-gl-worker.mjs", window.location.origin).href);

const SITE_LAYERS = ["site-casing", "site-weak", "site-fill", "site-line", "pins", "pins-n", "pins-text"];
export type DrawMode = "none" | "rectangle" | "polygon" | "measure";
export type View = { bbox: Bbox; zoom: number; lon: number; lat: number };
export type Prediction = { url: string; coordinates: [number, number][] };
/** Moves the map to a box, or back to an exact position. */
export type Fit = { bbox: Bbox; key: number; at?: { lon: number; lat: number; zoom: number } };
export type Swipe = "swipe" | "before" | "after";
type Corners = [[number, number], [number, number], [number, number], [number, number]];
type Props = {
  query: string; version: number; basemap: "map" | "satellite"; draw: DrawMode; onDrawn: (g: Geometry) => void; onEvent: (id: string) => void; onView: (v: View) => void; onEmpty: () => void;
  start: { lon: number; lat: number; zoom: number }; fit: Fit | null; area: Geometry | null; selected: { id: string; geometry: Geometry | null } | null;
  pictures: MapPictures | null; swipe: Swipe; predictions: Prediction[]; boxes: { name: string; bbox: Bbox }[]; /** The part of the chosen area that was not scanned. It is greyed, so that it does not look like ground without change. */ missing?: Geometry | null; hideEvents: boolean; /** How strong the areas are filled, 0 to 1. */ strength: number; /** Where the pointer is, for the status bar. */ onPointer?: (p: { lon: number; lat: number } | null) => void; onMeasureEnd?: () => void;
  /** The numbered places. Null shows every change instead. */ sites: Site[] | null; hovered: string | null;
};

const color = ["match", ["get", "family"], ...FAMILIES.flatMap((f) => [f.key, f.color]), "#66717f"] as unknown as maplibregl.ExpressionSpecification;
/** From this zoom on the numbered places are shown. Further out they would lie on top of each other, so counts are shown there. */
const SITES_FROM = 10.5;
const none: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
const fc = (g: Geometry | null): GeoJSON.FeatureCollection => (g ? { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: g as GeoJSON.Geometry }] } : none);

function style(base: "map" | "satellite"): maplibregl.StyleSpecification {
  return {
    version: 8,
    sources: {
      world: { type: "geojson", data: "/world.json", attribution: "Outlines: Natural Earth" },
      osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 19, attribution: "© OpenStreetMap contributors" },
      imagery: { type: "raster", tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"], tileSize: 256, maxzoom: 19, attribution: "Reference imagery © Esri, Maxar, Earthstar Geographics (date unknown)" },
    },
    layers: [
      { id: "bg", type: "background", paint: { "background-color": ["interpolate", ["linear"], ["zoom"], 7, "#dbe4ea", 9, "#eef0ef"] } },
      { id: "land", type: "fill", source: "world", maxzoom: 9, paint: { "fill-color": "#f3f3ef", "fill-opacity": ["interpolate", ["linear"], ["zoom"], 7, 1, 9, 0] } },
      { id: "borders", type: "line", source: "world", maxzoom: 9, paint: { "line-color": "#b9c1c9", "line-width": 0.7, "line-opacity": ["interpolate", ["linear"], ["zoom"], 7, 1, 9, 0] } },
      { id: "osm", type: "raster", source: "osm", minzoom: 3, layout: { visibility: base === "map" ? "visible" : "none" }, paint: { "raster-saturation": -0.65, "raster-opacity": 0.9 } },
      { id: "imagery", type: "raster", source: "imagery", layout: { visibility: base === "satellite" ? "visible" : "none" } },
    ],
  };
}

export default function ExploreMap(p: Props) {
  const box = useRef<HTMLDivElement>(null);
  const over = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const top = useRef<MlMap | null>(null);
  const pts = useRef<[number, number][]>([]);
  const now = useRef(p);
  const [ready, setReady] = useState(false);
  const [split, setSplit] = useState(50);
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null);
  const [count, setCount] = useState(0);
  const [line, setLine] = useState<[number, number][]>([]);      // what is being measured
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
    const m = new maplibregl.Map({ container: box.current, style: style(now.current.basemap), center: [s.lon, s.lat], zoom: s.zoom, minZoom: 1, maxZoom: 18, attributionControl: false, dragRotate: false, renderWorldCopies: true,
      ...(getSpeed() === "light" ? { pixelRatio: 0.75, fadeDuration: 0, maxTileCacheSize: 40, canvasContextAttributes: { antialias: false } } : getSpeed() === "high" ? { canvasContextAttributes: { antialias: true } } : {}) });
    m.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
    m.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    m.touchZoomRotate.disableRotation();
    const tell = () => {
      const b = m.getBounds(), c = m.getCenter();
      const w = Math.max(-180, b.getWest()), e = Math.min(180, b.getEast());
      now.current.onView({ bbox: w < e ? [w, Math.max(-85, b.getSouth()), e, Math.min(85, b.getNorth())] : [-180, -85, 180, 85], zoom: m.getZoom(), lon: c.lng, lat: c.lat });
    };
    const drawing = () => {
      if (now.current.draw === "measure") setLine([...pts.current]);
      const f: GeoJSON.Feature[] = pts.current.map((c) => ({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: c } }));
      if (pts.current.length > 1) f.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: now.current.draw === "measure" && pts.current.length > 2 ? [...pts.current, pts.current[0]] : pts.current } });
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
      m.addLayer({ id: "area-halo", type: "line", source: "area", paint: { "line-color": "#0d1010", "line-width": 4.5, "line-opacity": 0.55 } });
      m.addLayer({ id: "area-line", type: "line", source: "area", paint: { "line-color": "#f2f4f2", "line-width": 1.8, "line-dasharray": [4, 2] } });
      m.addLayer({ id: "outline-fill", type: "fill", source: "events", "source-layer": "outlines", minzoom: 13, paint: { "fill-color": color, "fill-opacity": 0.14 } });
      m.addLayer({ id: "outline-casing", type: "line", source: "events", "source-layer": "outlines", minzoom: 13, layout: { "line-join": "round" }, paint: { "line-color": "#0d1317", "line-width": 4, "line-opacity": 0.5 } });
      m.addLayer({ id: "outline-line", type: "line", source: "events", "source-layer": "outlines", minzoom: 13, layout: { "line-join": "round" }, paint: { "line-color": color, "line-width": 1.8 } });
      const weak = ["==", ["get", "level"], 0];      // a single change with weak evidence is a ring, as on the numbered places
      const r = ["interpolate", ["linear"], ["ln", ["max", 1, ["get", "n"]]], 0, 5.5, 3, 12, 7, 23] as unknown as maplibregl.ExpressionSpecification;
      m.addLayer({ id: "dots", type: "circle", source: "events", "source-layer": "events", maxzoom: 14.5, paint: { "circle-color": ["case", weak, "#ffffff", color] as unknown as string, "circle-radius": r, "circle-opacity": 0.88, "circle-stroke-color": ["case", weak, color, "#ffffff"] as unknown as string, "circle-stroke-width": ["case", weak, 1.8, 1.4] as unknown as number } });
      m.addLayer({ id: "dots-n", type: "symbol", source: "events", "source-layer": "events", maxzoom: 14.5, filter: [">", ["get", "n"], 9] as FilterSpecification, layout: { "text-field": ["to-string", ["get", "n"]], "text-size": 13, "text-font": ["Inter", "Segoe UI", "Arial", "sans-serif"], "text-allow-overlap": true }, paint: { "text-color": "#fff" } });
      m.addSource("sites", { type: "geojson", data: none });
      m.addSource("site-pins", { type: "geojson", data: none });
      const low = ["==", ["get", "level"], "low"], hot = ["get", "hot"], font = ["Inter", "Segoe UI", "Arial", "sans-serif"];
      m.addLayer({ id: "site-fill", type: "fill", source: "sites", minzoom: SITES_FROM, paint: { "fill-color": color, "fill-opacity": ["case", hot, 0.4, 0.22] as unknown as number } });
      m.addLayer({ id: "site-casing", type: "line", source: "sites", minzoom: SITES_FROM, layout: { "line-join": "round" }, paint: { "line-color": "#0d1317", "line-width": ["case", hot, 6, 4] as unknown as number, "line-opacity": 0.5 } });
      m.addLayer({ id: "site-line", type: "line", source: "sites", minzoom: SITES_FROM, filter: ["!=", ["get", "level"], "low"] as FilterSpecification, layout: { "line-join": "round" }, paint: { "line-color": color, "line-width": ["case", hot, 3.2, 2] as unknown as number } });
      m.addLayer({ id: "site-weak", type: "line", source: "sites", minzoom: SITES_FROM, filter: low as FilterSpecification, paint: { "line-color": color, "line-width": ["case", hot, 3.2, 2] as unknown as number, "line-dasharray": [2, 1.2] } });
      m.addLayer({ id: "pins", type: "circle", source: "site-pins", minzoom: SITES_FROM, layout: { "circle-sort-key": ["-", 0, ["get", "rank"]] }, paint: { "circle-radius": ["case", hot, 17, 14] as unknown as number, "circle-color": ["case", low, "#ffffff", color] as unknown as string, "circle-stroke-color": ["case", low, color, "#ffffff"] as unknown as string, "circle-stroke-width": 2.2 } });
      m.addLayer({ id: "pins-n", type: "symbol", source: "site-pins", minzoom: SITES_FROM, layout: { "text-field": ["to-string", ["get", "rank"]], "text-size": 14, "text-font": font, "text-allow-overlap": true, "text-ignore-placement": true }, paint: { "text-color": ["case", low, "#16212e", "#ffffff"] as unknown as string } });
      m.addLayer({ id: "pins-text", type: "symbol", source: "site-pins", minzoom: 12, layout: { "text-field": ["get", "text"], "text-size": 14, "text-font": font, "text-variable-anchor": ["left", "right", "top", "bottom"], "text-radial-offset": 1.5, "text-justify": "auto", "text-max-width": 16, "symbol-sort-key": ["get", "rank"] }, paint: { "text-color": "#16212e", "text-halo-color": "#fff", "text-halo-width": 2.2 } });
      m.addSource("selected", { type: "geojson", data: none });
      m.addLayer({ id: "sel-halo", type: "line", source: "selected", paint: { "line-color": "#0d1010", "line-width": 7, "line-opacity": 0.65 } });
      m.addLayer({ id: "sel-line", type: "line", source: "selected", paint: { "line-color": "#ffd23f", "line-width": 3.2 } });
      m.addSource("boxes", { type: "geojson", data: none });
      m.addLayer({ id: "boxes-line", type: "line", source: "boxes", paint: { "line-color": "#16212e", "line-width": 1.6, "line-dasharray": [3, 2] } });
      m.addLayer({ id: "boxes-n", type: "symbol", source: "boxes", layout: { "text-field": ["get", "n"], "text-size": 18, "text-font": ["Inter", "Segoe UI", "Arial", "sans-serif"], "text-allow-overlap": true }, paint: { "text-color": "#16212e", "text-halo-color": "#fff", "text-halo-width": 2.5 } });
      m.addSource("draw", { type: "geojson", data: none });
      m.addLayer({ id: "draw-line", type: "line", source: "draw", paint: { "line-color": "#ffd23f", "line-width": 2.4 } });
      m.addLayer({ id: "draw-pts", type: "circle", source: "draw", filter: ["==", "$type", "Point"], paint: { "circle-radius": 4.5, "circle-color": "#ffd23f", "circle-stroke-color": "#0d1010", "circle-stroke-width": 1.5 } });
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
    m.on("mousemove", (e: MapMouseEvent) => now.current.onPointer?.({ lon: e.lngLat.lng, lat: e.lngLat.lat }));
    m.on("mouseout", () => now.current.onPointer?.(null));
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
    // names of places stand in light letters on the picture and in dark ones on the street map
    m.setPaintProperty("pins-text", "text-color", p.basemap === "satellite" ? "#ffffff" : "#16212e");
    m.setPaintProperty("pins-text", "text-halo-color", p.basemap === "satellite" ? "rgba(13,16,16,.85)" : "#fff");
  }, [p.basemap, ready]);
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    for (const l of ["dots", "dots-n", "outline-fill", "outline-casing", "outline-line"]) m.setLayoutProperty(l, "visibility", p.hideEvents ? "none" : "visible");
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
    m.setLayerZoomRange("outline-casing", some ? 24 : 13, 24);
  }, [some, ready]);
  const selId = p.selected?.id || null;
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const f = (shape: (s: Site) => GeoJSON.Geometry): GeoJSON.FeatureCollection => ({ type: "FeatureCollection", features: (p.sites || []).map((s) => ({ type: "Feature", properties: { id: s.event_id, rank: s.rank, family: s.family, level: s.confidence.level, hot: s.event_id === p.hovered || s.event_id === selId, text: `${s.headline}\n${fmt(s.area_ha, s.area_ha < 10 ? 1 : 0)} ha` }, geometry: shape(s) })) });
    (m.getSource("sites") as GeoJSONSource).setData(f((s) => s.outline as GeoJSON.Geometry));
    (m.getSource("site-pins") as GeoJSONSource).setData(f((s) => ({ type: "Point", coordinates: [s.lon, s.lat] })));
  }, [p.sites, p.hovered, selId, ready]);
  // Close to the ground the number of the open place would cover its own outline, so it goes.
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const f = (selId ? ["any", ["!=", ["get", "id"], selId], ["<", ["zoom"], 13.5]] : null) as FilterSpecification | null;
    for (const l of ["pins", "pins-n", "pins-text"]) m.setFilter(l, f);
  }, [selId, ready]);
  // while one change is open the others step back
  const dim = !!p.selected, full = p.strength;
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    m.setPaintProperty("outline-fill", "fill-opacity", full * (dim ? 0.3 : 0.8));
    for (const l of ["site-casing", "outline-casing"]) m.setPaintProperty(l, "line-opacity", dim ? 0.15 : 0.5);
    m.setPaintProperty("outline-line", "line-opacity", dim ? 0.3 : 0.9);
    m.setPaintProperty("dots", "circle-opacity", dim ? 0.35 : 0.88);
    m.setPaintProperty("dots", "circle-stroke-opacity", dim ? 0.35 : 1);
    const quiet = (on: number, off: number) => (dim ? ["case", ["get", "hot"], on, off] : on) as unknown as number;
    for (const l of ["site-line", "site-weak"]) m.setPaintProperty(l, "line-opacity", quiet(1, 0.5));
    m.setPaintProperty("pins", "circle-opacity", quiet(1, 0.5));
    m.setPaintProperty("pins", "circle-stroke-opacity", quiet(1, 0.5));
    m.setPaintProperty("pins-text", "text-opacity", quiet(1, 0));
    m.setPaintProperty("site-fill", "fill-opacity", (["case", ["get", "hot"], dim ? 0 : Math.min(1, full * 1.6), dim ? full * 0.4 : full] as unknown as number));
  }, [dim, full, ready]);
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
    const box = m.getContainer(), small = box.clientWidth < 760;
    const padding = small ? { top: 24, left: 16, right: 16, bottom: 24 } : { top: 50, left: 50, right: 50, bottom: 50 };
    m.fitBounds([[f.bbox[0], f.bbox[1]], [f.bbox[2], f.bbox[3]]], { padding, maxZoom: 15.5, duration: f.key === 1 && m.getZoom() < 3 ? 0 : 700 });      // straight to the place on the first visit: a flight across the world loads every level on the way
  }, [fitKey, ready]);

  const [lastDraw, setLastDraw] = useState(p.draw);
  if (lastDraw !== p.draw) { setLastDraw(p.draw); setLine([]); setCount(0); }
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
      t.addLayer({ id: "a", type: "line", source: "selected", paint: { "line-color": "#0d1010", "line-width": 5.5, "line-opacity": 0.7 } });
      t.addLayer({ id: "b", type: "line", source: "selected", paint: { "line-color": "#ffd23f", "line-width": 2.6 } });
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
    <div className="absolute inset-0" role="region" aria-label="Map of changes">
      <div ref={box} className="h-full w-full" />
      {before && <>
        <div ref={over} className="pointer-events-none !absolute inset-0" style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }} />
        <div className="absolute inset-y-0 z-10 w-8 -translate-x-1/2 cursor-ew-resize touch-none" style={{ left: `${split}%` }} onPointerDown={drag} onPointerMove={drag}
          role="slider" tabIndex={0} aria-label="Divider between the earlier and the later picture" aria-valuenow={Math.round(split)} aria-valuemin={0} aria-valuemax={100}
          onKeyDown={(e) => { if (e.key === "ArrowLeft") setSplit((v) => Math.max(3, v - 3)); if (e.key === "ArrowRight") setSplit((v) => Math.min(97, v + 3)); }}>
          <div className="mx-auto h-full w-[3px] bg-white shadow-[0_0_0_1px_rgba(13,16,16,.4)]" />
          <div className="absolute left-1/2 top-1/2 flex h-8 w-8 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-white text-note text-[#121616] shadow-[0_0_0_1px_rgba(13,16,16,.4)]" aria-hidden>⇄</div>
        </div>
      </>}
      {noBase && <div role="status" className="pointer-events-none absolute bottom-10 right-2 z-10 rounded-sm bg-paper/95 px-2 py-1 text-note text-ink-2">The background map cannot be reached. Changes are shown without it.</div>}
      {tip && <div className="pointer-events-none absolute z-20 max-w-60 rounded-md bg-shade px-2 py-1 text-note text-white" style={{ left: tip.x + 12, top: tip.y + 12 }}>{tip.text}</div>}
      {p.draw === "measure" && <div role="status" className="pop absolute left-1/2 top-3 z-20 flex w-max max-w-[calc(100%-16px)] -translate-x-1/2 flex-wrap items-center gap-x-4 gap-y-1 px-3 py-1.5 text-data">
        {line.length < 2 ? <span>{line.length ? "Click the next point" : "Click the first point on the map"}</span> : <><span>Distance <strong className="num font-semibold">{metres(lengthM(line))}</strong></span>{line.length > 2 && <><span>Area <strong className="num font-semibold">{hectares(areaM2(line))}</strong></span><span>Outline <strong className="num font-semibold">{metres(lengthM([...line, line[0]]))}</strong></span></>}</>}
        {line.length > 0 && <button className="text-accent" onClick={() => { pts.current = []; setLine([]); setCount(0); (map.current?.getSource("draw") as GeoJSONSource).setData(none); }}>Start again</button>}<button className="text-accent" onClick={() => p.onMeasureEnd?.()}>Close</button>
      </div>}
      {p.draw !== "none" && p.draw !== "measure" && <div className="pop absolute left-1/2 top-3 z-20 flex -translate-x-1/2 items-center gap-2 px-3 py-1.5 text-data">
        {p.draw === "rectangle" ? (count ? "Click the opposite corner" : "Click one corner of the area") : count < 3 ? "Click the corners of the area" : <><span>Click more corners, or</span><button className="rounded-sm bg-ink px-2 py-0.5 text-wash" onClick={finish}>Finish</button></>}
      </div>}
    </div>
  );
}

const metres = (m: number) => (m < 1000 ? `${fmt(m, 0)} m` : `${fmt(m / 1000, 2)} km`);
const hectares = (m2: number) => (m2 < 1e6 ? `${fmt(m2 / 1e4, 2)} ha` : `${fmt(m2 / 1e6, 2)} km²`);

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
