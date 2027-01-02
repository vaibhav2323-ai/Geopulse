"use client";
// Interactive map (MapLibre GL JS). Satellite-derived layers are PNG images produced by the backend from the run's own
// rasters and warped to Web Mercator, placed with their exact WGS84 corners. The basemap is only a locator.
import * as maplibregl from "maplibre-gl";
import type { GeoJSONSource, ImageSource, Map as MlMap, MapMouseEvent } from "maplibre-gl";
import { useEffect, useRef, useState } from "react";
import type { Bbox, Geometry } from "@/lib/types";

// Worker bundle copied to public/ by scripts/copy-maplibre-worker.mjs (see that file for why).
if (typeof window !== "undefined") maplibregl.setWorkerUrl(new URL("/maplibre/maplibre-gl-worker.mjs", window.location.origin).href);

export type ImageOverlay = { id: string; url: string; coordinates: [number, number][]; opacity?: number };
export type VectorLayer = {
  id: string;
  data: GeoJSON.FeatureCollection;
  colorProp?: string;            // feature property holding a hex colour
  color?: string;
  fill?: boolean;
  width?: number;
  labelProp?: string;
};
export type DrawMode = "none" | "rectangle" | "polygon";
export type Basemap = "osm" | "imagery" | "none";

type Props = {
  height?: number | string;
  bbox?: Bbox | null;
  roi?: Geometry | null;
  overlays?: ImageOverlay[];
  vectors?: VectorLayer[];
  onMapClick?: (lng: number, lat: number) => void;
  onFeatureClick?: (layerId: string, props: Record<string, unknown>) => void;
  drawMode?: DrawMode;
  onDrawn?: (g: Geometry) => void;
  marker?: [number, number] | null;
  basemap?: Basemap;
  ariaLabel?: string;
  syncKey?: string;               // maps with the same key share pan/zoom
};

const STYLE: maplibregl.StyleSpecification = {
  version: 8,
  sources: {
    osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 19,
      attribution: "© OpenStreetMap contributors" },
    imagery: { type: "raster", tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"], tileSize: 256, maxzoom: 19,
      attribution: "Reference imagery © Esri, Maxar, Earthstar Geographics (date unknown, display only)" },
    names: { type: "raster", tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"], tileSize: 256, maxzoom: 19 },
  },
  layers: [
    { id: "bg", type: "background", paint: { "background-color": "#eef0f2" } },
    { id: "osm", type: "raster", source: "osm", paint: { "raster-saturation": -0.6, "raster-opacity": 0.85 } },
    { id: "imagery", type: "raster", source: "imagery", layout: { visibility: "none" } },
    { id: "names", type: "raster", source: "names", layout: { visibility: "none" } },
  ],
};

const syncGroups: Record<string, Set<MlMap>> = {};

function ringCoords(g: Geometry): number[][][] {
  if (g.type === "Polygon") return g.coordinates as number[][][];
  if (g.type === "MultiPolygon") return (g.coordinates as number[][][][]).flat();
  return [];
}

export default function MapView({ height = 480, bbox, roi, overlays = [], vectors = [], onMapClick, onFeatureClick, drawMode = "none", onDrawn, marker, basemap = "osm", ariaLabel = "Map", syncKey }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const [ready, setReady] = useState(false);
  const drawPts = useRef<[number, number][]>([]);
  const handlers = useRef({ onMapClick, onFeatureClick, onDrawn, drawMode });
  useEffect(() => {
    handlers.current = { onMapClick, onFeatureClick, onDrawn, drawMode };
  });
  const markerRef = useRef<maplibregl.Marker | null>(null);

  // create map once
  useEffect(() => {
    if (!el.current) return;
    const m = new maplibregl.Map({ container: el.current, style: STYLE, center: [73.775, 18.655], zoom: 11, attributionControl: { compact: true }, dragRotate: false });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    m.on("load", () => {
      m.addSource("draw", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      m.addLayer({ id: "draw-fill", type: "fill", source: "draw", paint: { "fill-color": "#0e6178", "fill-opacity": 0.12 } });
      m.addLayer({ id: "draw-line", type: "line", source: "draw", paint: { "line-color": "#0e6178", "line-width": 2, "line-dasharray": [2, 1] } });
      m.addLayer({ id: "draw-pts", type: "circle", source: "draw", filter: ["==", "$type", "Point"], paint: { "circle-radius": 4, "circle-color": "#0e6178" } });
      setReady(true);
    });
    m.on("click", (e: MapMouseEvent) => {
      const h = handlers.current;
      if (h.drawMode !== "none") {
        const p: [number, number] = [e.lngLat.lng, e.lngLat.lat];
        drawPts.current = [...drawPts.current, p];
        const pts = drawPts.current;
        if (h.drawMode === "rectangle" && pts.length === 2) {
          const [[x1, y1], [x2, y2]] = pts;
          const w = Math.min(x1, x2), e2 = Math.max(x1, x2), s = Math.min(y1, y2), n = Math.max(y1, y2);
          drawPts.current = [];
          h.onDrawn?.({ type: "Polygon", coordinates: [[[w, s], [e2, s], [e2, n], [w, n], [w, s]]] });
        }
        updateDraw();
        return;
      }
      const layerIds = (m.getStyle().layers || []).filter((l: { id: string }) => l.id.startsWith("vec-") && l.id.endsWith("-fill")).map((l: { id: string }) => l.id);
      const feats = layerIds.length ? m.queryRenderedFeatures(e.point, { layers: layerIds }) : [];
      if (feats.length && h.onFeatureClick) {
        h.onFeatureClick(feats[0].layer.id.replace(/^vec-|-fill$/g, ""), feats[0].properties as Record<string, unknown>);
      }
      h.onMapClick?.(e.lngLat.lng, e.lngLat.lat);
    });
    m.on("dblclick", (e: MapMouseEvent) => {
      const h = handlers.current;
      if (h.drawMode === "polygon" && drawPts.current.length >= 3) {
        e.preventDefault();
        const pts = drawPts.current;
        drawPts.current = [];
        h.onDrawn?.({ type: "Polygon", coordinates: [[...pts, pts[0]]] });
        updateDraw();
      }
    });
    function updateDraw() {
      const src = m.getSource("draw") as GeoJSONSource | undefined;
      if (!src) return;
      const pts = drawPts.current;
      const feats: GeoJSON.Feature[] = pts.map((p) => ({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: p } }));
      if (pts.length >= 2) feats.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: pts } });
      src.setData({ type: "FeatureCollection", features: feats });
    }
    map.current = m;
    if (syncKey) {
      const g = (syncGroups[syncKey] ||= new Set());
      g.add(m);
      // Only user-driven moves are mirrored (programmatic jumps carry no originalEvent), so maps cannot ping-pong.
      m.on("move", (e: { originalEvent?: unknown }) => {
        if (!e.originalEvent) return;
        g.forEach((o) => {
          if (o !== m) o.jumpTo({ center: m.getCenter(), zoom: m.getZoom(), bearing: m.getBearing() });
        });
      });
    }
    return () => {
      if (syncKey) syncGroups[syncKey]?.delete(m);
      m.remove();
      map.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // basemap
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    m.setLayoutProperty("osm", "visibility", basemap === "osm" ? "visible" : "none");
    m.setLayoutProperty("imagery", "visibility", basemap === "imagery" ? "visible" : "none");
    m.setLayoutProperty("names", "visibility", basemap === "imagery" ? "visible" : "none");
  }, [basemap, ready]);

  // fit
  const bboxKey = bbox ? bbox.join(",") : "";
  useEffect(() => {
    const m = map.current;
    if (!m || !ready || !bbox) return;
    m.fitBounds([[bbox[0], bbox[1]], [bbox[2], bbox[3]]], { padding: 30, duration: 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bboxKey, ready]);

  // image overlays (keyed by id; url change updates the image)
  const ovKey = overlays.map((o) => `${o.id}|${o.url}|${o.opacity ?? 1}`).join(";");
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const wanted = new Set(overlays.map((o) => `ov-${o.id}`));
    for (const l of m.getStyle().layers || []) {
      if (l.id.startsWith("ov-") && !wanted.has(l.id)) {
        m.removeLayer(l.id);
        m.removeSource(l.id);
      }
    }
    const firstVec = (m.getStyle().layers || []).find((l) => l.id.startsWith("vec-") || l.id === "roi-line" || l.id.startsWith("draw-"))?.id;
    overlays.forEach((o) => {
      const id = `ov-${o.id}`;
      const coords = o.coordinates as [[number, number], [number, number], [number, number], [number, number]];
      const src = m.getSource(id) as ImageSource | undefined;
      if (src) {
        src.updateImage({ url: o.url, coordinates: coords });
        m.setPaintProperty(id, "raster-opacity", o.opacity ?? 1);
      } else {
        m.addSource(id, { type: "image", url: o.url, coordinates: coords });
        m.addLayer({ id, type: "raster", source: id, paint: { "raster-opacity": o.opacity ?? 1, "raster-fade-duration": 0, "raster-resampling": "nearest" } }, firstVec);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ovKey, ready]);

  // ROI outline
  const roiKey = roi ? JSON.stringify(roi).length + ":" + JSON.stringify(roi).slice(0, 80) : "";
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const data: GeoJSON.FeatureCollection = roi
      ? { type: "FeatureCollection", features: ringCoords(roi).map((ring) => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: ring } })) }
      : { type: "FeatureCollection", features: [] };
    const src = m.getSource("roi") as GeoJSONSource | undefined;
    if (src) src.setData(data);
    else {
      m.addSource("roi", { type: "geojson", data });
      m.addLayer({ id: "roi-halo", type: "line", source: "roi", paint: { "line-color": "#ffffff", "line-width": 4 } });
      m.addLayer({ id: "roi-line", type: "line", source: "roi", paint: { "line-color": "#16212e", "line-width": 1.8 } });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [roiKey, ready]);

  // vector layers
  const vecKey = vectors.map((v) => `${v.id}:${v.data.features.length}:${v.color}:${v.data.features[0]?.id ?? ""}`).join(";");
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const wanted = new Set(vectors.map((v) => v.id));
    for (const l of [...(m.getStyle().layers || [])]) {
      const mm = l.id.match(/^vec-(.+)-(fill|line)$/);
      if (mm && !wanted.has(mm[1])) m.removeLayer(l.id);
    }
    for (const s of Object.keys(m.getStyle().sources || {})) if (s.startsWith("vec-") && !wanted.has(s.slice(4))) m.removeSource(s);
    vectors.forEach((v) => {
      const id = `vec-${v.id}`;
      const color: maplibregl.ExpressionSpecification | string = v.colorProp ? ["coalesce", ["get", v.colorProp], v.color || "#16212e"] : v.color || "#16212e";
      const src = m.getSource(id) as GeoJSONSource | undefined;
      if (src) src.setData(v.data);
      else {
        m.addSource(id, { type: "geojson", data: v.data });
        m.addLayer({ id: `${id}-fill`, type: "fill", source: id, paint: { "fill-color": color as string, "fill-opacity": v.fill ? 0.25 : 0.01 } }, "roi-halo");
        m.addLayer({ id: `${id}-line`, type: "line", source: id, paint: { "line-color": color as string, "line-width": v.width ?? 1.6 } }, "roi-halo");
        m.on("mouseenter", `${id}-fill`, () => (m.getCanvas().style.cursor = "pointer"));
        m.on("mouseleave", `${id}-fill`, () => (m.getCanvas().style.cursor = ""));
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vecKey, ready]);

  // marker
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    markerRef.current?.remove();
    if (marker) markerRef.current = new maplibregl.Marker({ color: "#16212e", scale: 0.7 }).setLngLat(marker).addTo(m);
  }, [marker, ready]);

  // reset partial drawing when mode changes
  useEffect(() => {
    drawPts.current = [];
    const m = map.current;
    if (!m || !ready) return;
    (m.getSource("draw") as GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features: [] });
    m.getCanvas().style.cursor = drawMode === "none" ? "" : "crosshair";
    if (drawMode === "polygon") m.doubleClickZoom.disable();
    else m.doubleClickZoom.enable();
  }, [drawMode, ready]);

  return (
    <div role="region" aria-label={ariaLabel} className="w-full">
      <div ref={el} style={{ height }} className="w-full overflow-hidden rounded-[6px] border border-line bg-[#eef0f2]" />
    </div>
  );
}
