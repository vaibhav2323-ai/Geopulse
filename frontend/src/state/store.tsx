import { createContext, useContext, useMemo, useReducer } from "react";
import type { Bbox, Geometry, SearchResult } from "@/api/types";

export type NavId = "area" | "images" | "analysis" | "changes" | "context" | "copernicus" | "reports" | "settings";
export type AreaSource = "study" | "drawn" | "upload" | "bbox" | "saved";
export type BaseLayer = "true_color" | "false_color" | "index" | "none";
export type Overlay = "none" | "change_since_previous" | "classes" | "difference" | "intensity" | "when_last" | "when_first" | "change_count";
export type CompareView = "map" | "swipe" | "side";
export type DrawMode = "none" | "polygon" | "rectangle" | "inspect";

export interface Area { name: string; geometry: Geometry; bbox: Bbox; source: AreaSource; studyAreaId?: string; areaKm2?: number; analysed: boolean }

export interface State {
  nav: NavId;
  area: Area | null;
  start: string; end: string; sensor: string; maxCloud: number;
  search: SearchResult | null; searchKey: string | null;
  strategy: "best_per_quarter" | "best_per_month" | "best_per_year" | "all"; maxObs: number; season: number[]; selectedIds: string[];
  index: string; extraIndices: string[]; threshold: number; pairMode: "consecutive" | "baseline" | "first_last";
  resolution: number | null; minPixels: number; minClear: number;
  runId: string | null;
  cmpA: string | null; cmpB: string | null; cmpIndex: string | null; cmpThreshold: number | null; moderateOn: boolean; moderate: number;
  palette: string; grid: "3x3" | "5x5"; showUnchanged: boolean; minPatch: number; compareView: CompareView;
  mapDate: string | null; baseLayer: BaseLayer; overlay: Overlay; overlayOpacity: number;
  showBoundaries: boolean; showRegions: boolean; showEvents: boolean; selectedRegion: string | null;
  inspect: { lat: number; lon: number } | null; drawMode: DrawMode; flyTo: { bbox: Bbox; seq: number } | null;
  drawing: [number, number][];
  selectedEvent: string | null; playing: boolean; basemap: "default" | "osm" | "esri";
}

const today = new Date().toISOString().slice(0, 10);

export const initialState: State = {
  nav: "area", area: null, start: "2022-01-01", end: today, sensor: "sentinel-2-l2a", maxCloud: 20,
  search: null, searchKey: null, strategy: "best_per_year", maxObs: 6, season: [11, 12, 1, 2], selectedIds: [],
  index: "ndvi", extraIndices: ["ndwi", "ndbi"], threshold: 0.2, pairMode: "consecutive", resolution: null, minPixels: 6, minClear: 0.3,
  runId: null, cmpA: null, cmpB: null, cmpIndex: null, cmpThreshold: null, moderateOn: true, moderate: 0.1,
  palette: "Standard (red / green / yellow / grey)", grid: "3x3", showUnchanged: false, minPatch: 6, compareView: "map",
  mapDate: null, baseLayer: "true_color", overlay: "none", overlayOpacity: 0.85,
  showBoundaries: false, showRegions: false, showEvents: true, selectedRegion: null,
  inspect: null, drawMode: "none", flyTo: null, drawing: [], selectedEvent: null, playing: false, basemap: "default",
};

export type Action =
  | { type: "set"; patch: Partial<State> }
  | { type: "setArea"; area: Area; fly?: boolean }
  | { type: "searchDone"; search: SearchResult; key: string }
  | { type: "runStarted"; runId: string }
  | { type: "runReady"; dates: string[]; index: string; threshold: number }
  | { type: "fly"; bbox: Bbox };

let flySeq = 0;

function reducer(s: State, a: Action): State {
  switch (a.type) {
    case "set":
      return { ...s, ...a.patch };
    case "setArea":
      return { ...s, area: a.area, search: null, searchKey: null, selectedIds: [], runId: null, mapDate: null, inspect: null,
        cmpA: null, cmpB: null, overlay: "none", drawing: [], drawMode: "none",
        flyTo: a.fly === false ? s.flyTo : { bbox: a.area.bbox, seq: ++flySeq } };
    case "searchDone":
      return { ...s, search: a.search, searchKey: a.key, runId: null, selectedIds: [] };
    case "runStarted":
      return { ...s, runId: a.runId, mapDate: null, inspect: null, cmpA: null, cmpB: null, overlay: "none" };
    case "runReady":
      return { ...s, mapDate: a.dates[a.dates.length - 1] ?? null, cmpA: a.dates[0] ?? null, cmpB: a.dates[a.dates.length - 1] ?? null,
        cmpIndex: a.index, cmpThreshold: a.threshold, overlay: a.dates.length > 1 ? "change_since_previous" : "none" };
    case "fly":
      return { ...s, flyTo: { bbox: a.bbox, seq: ++flySeq } };
  }
}

const Ctx = createContext<{ s: State; d: React.Dispatch<Action> } | null>(null);

export function StoreProvider({ children, initial }: { children: React.ReactNode; initial?: Partial<State> }) {
  const [s, d] = useReducer(reducer, { ...initialState, ...initial });
  const value = useMemo(() => ({ s, d }), [s]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useStore() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useStore outside StoreProvider");
  return v;
}

/** Key of the current search inputs: a run is only allowed when the last search used exactly these inputs
 * (same guard as the Streamlit app: images from one source are never analysed with another). */
export function searchInputsKey(s: Pick<State, "area" | "start" | "end" | "sensor" | "maxCloud">): string | null {
  return s.area ? JSON.stringify([s.area.geometry, s.start, s.end, s.sensor, s.maxCloud]) : null;
}

/** Comparison parameters derived from the state (falls back to the run's own index/threshold). */
export function compareParams(s: State) {
  if (!s.cmpA || !s.cmpB || !s.cmpIndex || s.cmpThreshold === null) return null;
  const moderate = s.moderateOn && s.moderate < s.cmpThreshold ? s.moderate : null;
  return { a: s.cmpA, b: s.cmpB, index: s.cmpIndex, threshold: s.cmpThreshold, moderate, grid: s.grid, palette: s.palette,
    show_unchanged: s.showUnchanged, min_patch: s.minPatch };
}
