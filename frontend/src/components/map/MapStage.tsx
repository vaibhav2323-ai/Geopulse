import { useMemo, useRef, useState } from "react";
import { layerUrl, type LayerReq, useCompare, useEvents, useIndices, useLayerMeta, useLegends, useRunJob, useTimeline } from "@/api/hooks";
import { bboxPolygon, geometryBbox } from "@/lib/geo";
import { fmtDate } from "@/lib/utils";
import { compareParams, type State, useStore } from "@/state/store";
import { type CameraLink, Globe, type OverlaySpec, type VectorSpec } from "./Globe";
import { LayerControl } from "./LayerControl";
import { MapLegend } from "./Legend";

type Params = LayerReq["params"];

function baseReq(s: State, date: string | null): LayerReq | null {
  if (!date || s.baseLayer === "none") return null;
  return { kind: s.baseLayer, params: { date, index: s.baseLayer === "index" ? s.cmpIndex ?? s.index : undefined } };
}

function overlayReq(s: State): LayerReq | null {
  const p = compareParams(s);
  if (s.overlay === "none" || !p) return null;
  const common: Params = { index: p.index, threshold: p.threshold, palette: s.palette };
  switch (s.overlay) {
    case "change_since_previous": return s.mapDate ? { kind: s.overlay, params: { ...common, date: s.mapDate, moderate: p.moderate, show_unchanged: s.showUnchanged || undefined } } : null;
    case "classes": return { kind: s.overlay, params: { ...common, a: p.a, b: p.b, moderate: p.moderate, grid: s.grid, show_unchanged: s.showUnchanged || undefined } };
    case "difference": case "intensity": return { kind: s.overlay, params: { ...common, a: p.a, b: p.b, moderate: p.moderate, grid: s.grid } };
    default: return { kind: s.overlay, params: { index: p.index, threshold: p.threshold } };
  }
}

/** Resolves a layer request to an overlay spec. Bounds come from the API (WGS84 bounds of the warped raster). */
function useOverlay(runId: string | null, req: LayerReq | null, opacity: number, split: OverlaySpec["split"], label: string): OverlaySpec | null {
  const meta = useLayerMeta(runId, req);
  if (!runId || !req || !meta.data) return null;
  return { key: `${req.kind}|${JSON.stringify(req.params)}|${split}`, url: layerUrl(runId, req), bounds: meta.data.bounds, opacity, split, label };
}

export function MapStage() {
  const { s, d } = useStore();
  const job = useRunJob(s.runId);
  const hasRun = job.data?.status === "completed";
  const runId = hasRun ? s.runId : null;
  const legends = useLegends();
  const indices = useIndices();
  const p = hasRun ? compareParams(s) : null;
  const cmp = useCompare(runId, (s.showBoundaries || s.showRegions) ? p : null);
  const tl = useTimeline(runId && ["when_last", "when_first", "change_count"].includes(s.overlay) ? runId : null, p?.index ?? s.index, p?.threshold ?? s.threshold, "3x3");
  const events = useEvents({ bbox: s.area ? s.area.bbox.join(",") : undefined });
  const [swipe, setSwipe] = useState(0.5);
  const link = useRef<CameraLink>({ listeners: new Set(), leader: null }).current;

  const view = hasRun ? s.compareView : "map";
  const ovReq = overlayReq(s);
  const leftDate = view === "map" ? s.mapDate : s.cmpA;
  const rightDate = view === "map" ? null : s.cmpB;
  const baseL = useOverlay(runId, baseReq(s, leftDate), 1, view === "swipe" ? "left" : "none", `Image ${fmtDate(leftDate)}`);
  const baseR = useOverlay(runId, view === "map" ? null : baseReq(s, rightDate), 1, view === "swipe" ? "right" : "none", `Image ${fmtDate(rightDate)}`);
  const over = useOverlay(runId, ovReq, s.overlayOpacity, view === "swipe" ? "right" : "none", s.overlay);

  const vectors = useMemo<VectorSpec[]>(() => {
    const out: VectorSpec[] = [];
    const cc = legends.data?.category_colours ?? {};
    if (s.showEvents && events.data?.events.length) {
      out.push({ key: `events|${events.data.events.map((e) => e.event_id + e.lifecycle_state).join()}`, stroke: "#e8eef2", fill: "#888", fillAlpha: 0.35, width: 1.2,
        geojson: { type: "FeatureCollection", features: events.data.events.filter((e) => e.geometry).map((e) => ({ type: "Feature", geometry: e.geometry,
          properties: { event_id: e.event_id, __fill: cc[e.change_category] ?? "#777", __stroke: s.selectedEvent === e.event_id ? "#ffffff" : cc[e.change_category] ?? "#999", __alpha: s.selectedEvent === e.event_id ? 0.6 : 0.35 } })) },
        pickId: (pr) => (pr.event_id as string) ?? null });
    }
    if (s.showBoundaries && cmp.data) {
      const pal = legends.data?.palettes[s.palette] ?? {};
      out.push({ key: `bounds|${JSON.stringify(p)}`, stroke: "#fff", fill: "#fff", fillAlpha: 0, width: 1.6,
        geojson: { type: "FeatureCollection", features: cmp.data.boundaries.map((b) => ({ type: "Feature", geometry: b.geometry, properties: { __stroke: pal[b.class] ?? "#fff", __fill: pal[b.class] ?? "#fff", __alpha: 0.05 } })) } });
    }
    if (s.showRegions && cmp.data) {
      out.push({ key: `regions|${JSON.stringify(p)}|${s.selectedRegion}`, stroke: "#c9ced4", fill: "#7fb5c2", fillAlpha: 0, width: 1,
        geojson: { type: "FeatureCollection", features: cmp.data.sectors.map((r) => ({ type: "Feature", geometry: r.geometry, properties: { sector: r.sector, __alpha: r.sector === s.selectedRegion ? 0.25 : 0.01, __stroke: r.sector === s.selectedRegion ? "#7fb5c2" : "#c9ced4" } })) },
        pickId: (pr) => (pr.sector as string) ?? null });
    }
    return out;
  }, [s.showEvents, s.showBoundaries, s.showRegions, s.selectedEvent, s.selectedRegion, s.palette, events.data, cmp.data, legends.data, p]);

  const drawingArea = s.area?.geometry ?? null;
  const onDrawPoint = (ll: [number, number]) => {
    const pts = [...s.drawing, ll];
    if (s.drawMode === "rectangle" && pts.length === 2) {
      const bb: [number, number, number, number] = [Math.min(pts[0][0], pts[1][0]), Math.min(pts[0][1], pts[1][1]), Math.max(pts[0][0], pts[1][0]), Math.max(pts[0][1], pts[1][1])];
      d({ type: "setArea", area: { name: "Drawn rectangle", geometry: bboxPolygon(bb), bbox: bb, source: "drawn", analysed: false }, fly: false });
      return;
    }
    d({ type: "set", patch: { drawing: pts } });
  };
  const onDrawFinish = () => {
    if (s.drawing.length < 3) return;
    const ring = [...s.drawing, s.drawing[0]];
    const g = { type: "Polygon" as const, coordinates: [ring] };
    d({ type: "setArea", area: { name: "Drawn polygon", geometry: g, bbox: geometryBbox(g), source: "drawn", analysed: false }, fly: false });
  };
  const common = {
    area: drawingArea, vectors, basemap: s.basemap, drawing: s.drawing, drawMode: s.drawMode, inspect: s.inspect, onDrawPoint, onDrawFinish,
    onPick: (lat: number, lon: number) => d({ type: "set", patch: { inspect: { lat, lon } } }),
    onPickFeature: (layer: string, id: string) => {
      if (layer.startsWith("events")) d({ type: "set", patch: { selectedEvent: id, nav: "changes" } });
      if (layer.startsWith("regions")) d({ type: "set", patch: { selectedRegion: id === s.selectedRegion ? null : id } });
    },
  };
  const legend = (
    <MapLegend base={hasRun && view === "map" ? s.baseLayer : "none"} overlay={hasRun ? s.overlay : "none"} index={p?.index ?? s.index} legends={legends.data} indices={indices.data}
      palette={s.palette} threshold={p?.threshold ?? s.threshold} moderate={p?.moderate ?? null} showUnchanged={s.showUnchanged}
      period={s.overlay === "change_since_previous" ? `${fmtDate(prevDate(job.data?.summary?.dates ?? [], s.mapDate))} → ${fmtDate(s.mapDate)}` : p ? `${fmtDate(p.a)} → ${fmtDate(p.b)}` : undefined}
      date={leftDate} tl={tl.data} vmax={p ? Math.round(Math.max(0.3, p.threshold * 2.5) * 100) / 100 : undefined} />
  );

  if (view === "side") {
    return (
      <div className="grid h-full grid-cols-2 gap-px bg-line">
        <div className="relative"><Globe {...common} overlays={baseL ? [baseL] : []} flyTo={s.flyTo} cameraLink={link} />
          <Tag>A · {fmtDate(s.cmpA)}</Tag></div>
        <div className="relative"><Globe {...common} overlays={[baseR, over].filter(Boolean) as OverlaySpec[]} flyTo={s.flyTo} cameraLink={link} />
          <Tag>B · {fmtDate(s.cmpB)}</Tag>
          <div className="absolute right-2 top-2 z-10 space-y-2"><LayerControl hasRun={hasRun} />{legend}</div></div>
      </div>
    );
  }
  return (
    <div className="relative h-full">
      <Globe {...common} overlays={[baseL, baseR, over].filter(Boolean) as OverlaySpec[]} flyTo={s.flyTo} swipe={view === "swipe" ? swipe : null} />
      {view === "swipe" && (
        <>
          <div className="pointer-events-none absolute bottom-0 top-0 z-10 w-px bg-fg" style={{ left: `${swipe * 100}%` }} />
          <input aria-label="Swipe position" type="range" min={0.02} max={0.98} step={0.005} value={swipe} onChange={(e) => setSwipe(Number(e.target.value))}
            className="absolute bottom-9 left-1/2 z-10 w-1/2 -translate-x-1/2" />
          <div className="tm-num pointer-events-none absolute bottom-16 z-10 -translate-x-[calc(100%+8px)] rounded-sm border border-line bg-surface/90 px-2 py-0.5 text-[11px]" style={{ left: `${swipe * 100}%` }}>A · {fmtDate(s.cmpA)}</div>
          <div className="tm-num pointer-events-none absolute bottom-16 z-10 translate-x-2 rounded-sm border border-line bg-surface/90 px-2 py-0.5 text-[11px]" style={{ left: `${swipe * 100}%` }}>B · {fmtDate(s.cmpB)}</div>
        </>
      )}
      <div className="absolute right-2 top-2 z-10 space-y-2"><LayerControl hasRun={hasRun} />{legend}</div>
      {!s.area && (
        <div className="pointer-events-none absolute left-1/2 top-3 z-10 -translate-x-1/2 rounded-sm border border-line bg-surface/90 px-3 py-1.5 text-[11.5px] text-fg-muted">
          Choose a study area, search a place or draw an area to begin.
        </div>
      )}
    </div>
  );
}

function prevDate(dates: string[], d: string | null): string | null {
  if (!d) return null;
  const i = dates.indexOf(d);
  return i > 0 ? dates[i - 1] : null;
}

function Tag({ children, className = "left-2" }: { children: React.ReactNode; className?: string }) {
  return <div className={`tm-num absolute top-2 z-10 rounded-sm border border-line bg-surface/90 px-2 py-0.5 text-[11px] ${className}`}>{children}</div>;
}
