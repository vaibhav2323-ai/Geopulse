// Response shapes of the TerraMind API (api/). Values are produced by the Python backend; the UI only displays them.
export type Bbox = [number, number, number, number];
export interface Geometry { type: "Polygon" | "MultiPolygon"; coordinates: unknown }

export interface StudyArea {
  id: string; name: string; region: string; bbox: Bbox; default: boolean; status: "analysed" | "preset" | string;
  status_note: string; default_period: { start: string; months: number[] }; default_sensor: string; geometry: Geometry; area_km2: number;
}
export interface Sensor { key: string; name: string; provider: string; collection: string; native_resolution_m: number; supported_indices: string[]; mask_method: string; notes: string[] }
export interface IndexDef {
  key: string; label: string; description: string; bands: string[]; decrease_label: string; increase_label: string;
  help: { name?: string; what?: string; high?: string; low?: string; increase?: string; decrease?: string }; help_text: string;
  series_colour: string | null; display: { min: number; max: number; colormap: string; stops: string[]; unit: string };
}
export interface Legends {
  palettes: Record<string, Record<string, string>>; default_palette: string; intensity_stops: string[]; difference_stops: string[];
  category_colours: Record<string, string>; tips: Record<string, string>; signal_labels: Record<string, string>; class_names: Record<string, string>;
}
export interface Observation {
  item_id: string; date: string; acquired_at: string; provider: string; collection: string; platform: string; sensor: string;
  native_resolution_m: number; cloud_cover_pct: number | null; roi_coverage_pct: number | null; tile_id: string | null;
  processing_baseline: string | null; quality_flags: string[]; bands: string[]; crs: string | null; access: string; license: string;
  processing_status: string; footprint?: unknown; preview_href?: string | null;
}
export interface AreaRef { name?: string; geometry?: Geometry | null; bbox?: Bbox | null; study_area_id?: string | null }
export interface SearchResult {
  search_id: string; area: { name: string; geometry: Geometry; bbox: Bbox; area_km2: number };
  request: { start: string; end: string; sensor: string; max_cloud: number };
  catalogue_count: number; unique: number; truncated: boolean; removed: { item_id: string; reason: string }[];
  gaps_quarter: string[]; sensor: string; provider: string; observations: Observation[];
}
export interface Job {
  job_id: string; run_id?: string; kind: string; status: "queued" | "running" | "completed" | "failed" | "evicted";
  message: string; progress: number | null; error: string | null; created_at: number; started_at: number | null; finished_at: number | null;
  summary: RunSummary | null; created?: boolean; area_name?: string;
}
export interface RunSummary {
  run_id: string; roi_id: string | null; sensor: string; sensor_name: string; provider: string; dates: string[]; chosen: number;
  processed: number; pairs: number; detections: number; events_created: number; events_updated: number;
  grid: { crs: string; width: number; height: number; cell_m: number; wgs84_bounds: Bbox };
}
export interface RunResult extends Omit<RunSummary, "chosen" | "pairs"> {
  workflow_run_id: string; params: Record<string, unknown> & { index: string; threshold: number; geometry: Geometry; roi_name: string; extra_indices: string[] };
  chosen: Observation[]; usable: Observation[]; time_series: Record<string, number | string | null>[];
  pairs: Record<string, unknown>[]; processing_log: Record<string, unknown>[];
  observation_timeline: Record<string, unknown>[]; events: ChangeEvent[];
  association: { created: string[]; updated: string[] }; search_summary: { catalogue_count: number; unique: number; gaps_quarter: string[] };
}
export interface ClassRow { class: string; label: string; pixels: number; area_ha: number; pct_of_comparable: number | null; pct_of_roi: number }
export interface Sector { sector: string; row: number; col: number; roi_area_ha: number; comparable_pct: number; decrease_ha: number; increase_ha: number;
  decrease_pct: number; increase_pct: number; changed_pct: number; moderate_ha: number; moderate_pct: number; unchanged_pct: number; geometry: Geometry; [k: string]: unknown }
export interface Compare {
  summary: Record<string, number | string | null>; classes: ClassRow[]; histogram: { delta_from: number; delta_to: number; pixels: number; area_ha: number }[];
  per_index: Record<string, number | string | null>[]; findings: string[]; sectors: Sector[]; key_insights: string[];
  boundaries: { class: string; area_ha: number; mean_delta: number; geometry: Geometry; [k: string]: unknown }[];
  legend: { palette: Record<string, string>; html: string }; vmax: number;
}
export interface LayerMeta { bounds: Bbox; width: number; height: number; source_crs: string; source_cell_m: number; crs: string }
export interface Timeline {
  labels: string[]; periods: Record<string, number | string>[]; n_periods: number; summary: Record<string, number>;
  sector_periods: Record<string, number | string | null>[]; period_colours: string[]; max_change_count: number; observation_timeline: Record<string, unknown>[];
}
export interface ChangeEvent {
  event_id: string; change_category: string; category_label?: string; lifecycle_state: string; review_status: string;
  first_observed_at: string; last_observed_at: string; onset_window?: { after?: string; before?: string };
  affected_area_ha: number; confidence?: { evidence_score?: number }; detection_records: Record<string, any>[]; observations: Record<string, any>[];
  geometry: Geometry; bbox?: Bbox; roi_name?: string; roi_id?: string; history?: Record<string, any>[]; hypotheses?: Record<string, any>[];
  evidence_records?: Record<string, any>[]; uncertainty?: { flags: string[]; notes?: string[] };
}
export interface StatusInfo {
  software_version: string; database: { path: string; separate_from_original: boolean };
  providers: { id: string; name: string; status: string; detail: string }[]; copernicus_credentials: { s3_keys: boolean; account: boolean };
  run_cache: { size: number; in_memory: string[]; note: string };
}
