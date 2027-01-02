// Response shapes of the GeoPulse API (see docs/api/API_REFERENCE.md). Only fields used by the UI are typed.

export type Bbox = [number, number, number, number];
export type Geometry = { type: string; coordinates: unknown };

export type Sensor = {
  key: string; display_name: string; short?: string; provider: string; provider_label?: string; collection: string;
  platform: string; native_resolution_m: number; bands: { role: string; asset: string; resolution_m: number }[];
  mask_method: string; access: string; license: string; notes: string[]; supported_indices: string[];
  sensor_type?: string; coverage?: string; auth?: string; status?: string; status_note?: string;
};
export type IndexDef = {
  key: string; label: string; description: string; bands: string[]; formula: string;
  decrease_label: string; increase_label: string; display_range: [number, number]; colormap: string;
};
export type AnalysisType = {
  key: string; label: string; kind?: "spectral" | "landcover" | "context"; index: string; extra_indices: string[];
  measures: string; not: string; sources?: string; bands?: string; output?: string;
};
export type Option = { key: string; label: string; help: string };
export type Meta = {
  presets: { name: string; bbox: Bbox }[];
  analysis_types: AnalysisType[];
  context_available?: { ohsome: boolean };
  strategies: Option[];
  pair_modes: Option[];
  sensors: Sensor[];
  indices: IndexDef[];
  signal_labels: Record<string, string>;
  lifecycle_states: string[];
  review_statuses: string[];
  allowed_transitions: Record<string, string[]>;
  palettes: Record<string, Record<string, string>>;
  defaults: Record<string, unknown> & {
    threshold: number; max_cloud: number; strategy: string; max_observations: number; min_pixels: number;
    min_clear_fraction: number; max_grid_dimension: number; pair_mode: string; palette: string;
    association: Record<string, number>;
  };
};

export type GeometryInfo = { geometry: Geometry; area_km2: number; bbox: Bbox; centroid: [number, number]; utm_epsg: number; warnings: string[] };

export type ObservationSummary = {
  item_id: string; date: string; acquired_at: string; platform: string; provider: string; collection: string;
  cloud_cover_pct: number | null; roi_coverage_pct: number | null; native_resolution_m: number | null; tile_id: string | null;
  processing_baseline: string | null; quality_flags: string; processing_status: string; bands: string; access: string;
};
export type SearchResult = {
  search_id: string; sensor: string; provider: string; catalogue_count: number; unique_count: number; truncated: boolean;
  removed: { item_id: string; reason: string; kept?: string }[]; gaps_quarter: string[]; gaps_month: string[];
  observations: ObservationSummary[]; auto_selected: string[]; note: string;
};

export type JobError = { code: string; message: string; hint?: string; detail?: string; traceback?: string };
export type Job = {
  investigation_id: string; status: "queued" | "running" | "succeeded" | "failed" | "interrupted" | "cancelled"; progress: number;
  message: string | null; run_id: string | null; roi_id: string | null; roi_name: string | null; created_at: string;
  updated_at: string; finished_at: string | null; error: JobError | null; params: Record<string, unknown>; results_available: boolean;
};
export type Page<T> = { items: T[]; total: number; page: number; page_size: number };

export type Layer = { file: string; bounds: Bbox; coordinates: [number, number][] };
export type ClassRow = { class: string; label: string; pixels: number; area_ha: number; pct_of_comparable: number | null; pct_of_roi: number };
export type Sector = Record<string, number | string | null | number[]> & {
  sector: string; row: number; col: number; roi_area_ha: number; comparable_pct: number; decrease_ha: number; increase_ha: number;
  decrease_pct: number; increase_pct: number; changed_pct: number; moderate_ha: number; moderate_pct: number; unchanged_pct: number;
};
export type Boundary = { id: string; class: string; area_ha: number; n_pixels: number; lat: number; lon: number; sector: string | null;
  mean_delta?: number; min_delta?: number; max_delta?: number; geometry: Geometry };
export type ComparisonSummary = {
  index: string; index_label: string; threshold: number; before: string; after: string; roi_area_ha: number; comparable_area_ha: number;
  comparable_pct_of_roi: number; decrease_ha: number; increase_ha: number; unchanged_ha: number; moderate_threshold: number | null;
  moderate_ha: number; not_comparable_ha: number; not_comparable_pct_of_roi: number; affected_pct_of_roi: number; changed_pct: number;
  net_change_ha: number; median_before: number | null; median_after: number | null; median_change: number | null;
  pct_change_of_median: number | null; mean_signed_change: number | null; cell_m: number;
};
export type PerIndex = { index: string; key: string; median_before: number | null; median_after: number | null; median_change: number | null;
  pct_change_of_median: number | null; pct_pixels_decrease: number; pct_pixels_increase: number };
export type Comparison = {
  summary: ComparisonSummary; classes: ClassRow[]; histogram: { delta_from: number; delta_to: number; pixels: number; area_ha: number }[];
  per_index: PerIndex[]; findings: string[]; sectors: Sector[]; boundaries: Boundary[]; before: string; after: string;
  layers?: { classes: Layer; difference: Layer; intensity: Layer }; palette_hex?: Record<string, string>; insights?: string[];
  layer_base_url?: string;
};
export type EventSummary = {
  event_id: string; roi_id: string | null; roi_name: string | null; change_category: string; category_label: string; index: string;
  first_observed_at: string | null; last_observed_at: string | null; onset_window: { after: string; before: string; note: string } | null;
  affected_area_ha: number | null; lifecycle_state: string; review_status: string; evidence_score: number | null;
  supporting_detections: number | null; supporting_observation_dates: number | null; uncertainty_flags: string[]; detectors?: string[]; forecast_status?: string | null; explained?: boolean;
  name?: string; level?: "low" | "medium" | "high" | null; assigned_to?: string | null; dismissed?: boolean;
  association_ambiguity: boolean; centroid: Geometry | null; bbox: Bbox | null; updated_at: string | null;
};
export type Period = { period: number; from: string; to: string; decrease_ha?: number; increase_ha?: number; changed_pct?: number; comparable_ha?: number; error?: string };
export type SceneMeta = { n: number; label: string; date: string; item_id: string; file: string; platform: string; cloud_cover_pct: number | null; roi_clear_pct: number; true_color_available: boolean };
export type SceneLayers = { label: string; date: string; natural?: Layer; natural_is_true_colour?: boolean; false_colour?: Layer; index: Record<string, Layer> };
export type TimelineRow = { date: string; item_id: string | null; status: string; cloud_cover_pct?: number | null; platform?: string; note?: string | null };
export type Results = {
  data_origin?: "live" | "test" | string;
  investigation_id: string; run_id: string; roi_id: string | null; software: string; params: Record<string, unknown> & {
    roi_name: string; start: string; end: string; sensor: string; index: string; threshold: number; strategy: string; max_cloud: number;
    pair_mode: string; min_pixels: number; min_clear_fraction: number; max_observations: number; season_months: number[] };
  moderate_threshold: number | null; palette: string; palette_hex: Record<string, string>;
  roi: { name: string; geometry: Geometry; area_km2: number; bbox: Bbox; centroid: [number, number] };
  sensor: { key: string; display_name: string; provider: string; native_resolution_m: number };
  grid: { crs: string; width: number; height: number; cell_size_m: number };
  overview: {
    catalogue_items: number; unique_observations: number; duplicates_removed: number; selected_observations: number; processed_observations: number;
    excluded_observations: number; first_date: string; last_date: string; latest_catalogue_date: string | null; pairs: number; detections: number;
    events_created: number; events_updated: number; events_total: number; analysed_area_ha: number; comparable_pct_of_roi: number;
    gaps_quarter: string[]; truncated: boolean; data_quality: { level: "good" | "limited" | "poor"; notes: string[]; rule: string };
  };
  indices: string[]; index: string; threshold: number; index_display: Record<string, [number, number, string]>; index_labels: Record<string, string>;
  scenes: SceneMeta[];
  layers: { scenes: SceneLayers[]; overall: { classes: Layer; difference: Layer; intensity: Layer };
    history?: { last_change: Layer; first_change: Layer; change_count: Layer; period_colours: string[]; max_count: number } };
  overall: Comparison; insights: string[];
  history: { periods: Period[]; summary: Record<string, number>; labels: string[]; sector_periods: Record<string, unknown>[] } | null;
  time_series: Record<string, number | string | null>[];
  pairs: Record<string, unknown>[];
  observation_timeline: TimelineRow[];
  processing_log: { item_id: string; date: string; status: string; clear_fraction?: number; error?: string }[];
  association_decisions: Record<string, unknown>[];
  events: EventSummary[];
  exports: { key: string; file: string; bytes: number }[];
  layer_base_url: string; export_base_url: string;
  detectors?: Partial<Record<"cnn" | "sar", import("@/components/DetectorPanel").DetectorResult>>;
};

export type DetectionRecord = {
  detection_id: string; index: string; direction: string; change_category: string; category_label: string; geometry: Geometry;
  area_ha: number; n_pixels: number; analysis_resolution_m: number; mean_delta: number; max_abs_delta: number; threshold: number;
  before: { item_id: string; date: string; cloud_cover_pct?: number | null }; after: { item_id: string; date: string; cloud_cover_pct?: number | null };
  clear_fraction_before: number; clear_fraction_after: number; uncertainty_flags: string[]; evidence_score: number; score_method: string;
  association?: { action: string; reason: string; ambiguous: boolean; merge_candidates?: string[]; method?: string; evidence?: Record<string, number | string | null> };
};
export type ChangeEvent = EventSummary & {
  schema_version: string; geometry: Geometry | null; event_type: string; semantic_states: Record<string, unknown>;
  observations: { item_id: string; date: string; cloud_cover_pct?: number | null; platform?: string }[];
  detection_records: DetectionRecord[];
  evidence_records: (Record<string, unknown> & { evidence_id: string; kind: string; source: string; year?: number; composition?: Record<string, unknown>[]; caveat?: string })[];
  hypotheses: { hypothesis_id: string; statement: string; status: string; created_by: string; created_at: string }[];
  persistence?: { kind: "yearly" | "lasting" | "returned" | "new" | "unclear"; text: string } | null;
  growth?: { steps: { date: string; total_ha: number }[]; pattern: "single_date" | "growing" | "same_ground" } | null;
  related: { event_id: string; relation: string }[];
  confidence: { evidence_score?: number; method?: string; supporting_detections?: number; supporting_observation_dates?: number };
  uncertainty: { flags: string[]; notes: string[]; association_ambiguity: boolean };
  forecast: {
    status: string; reason?: string; model?: string; note?: string; quantity?: string; index?: string; coverage?: number; last_observation?: string;
    points?: { date: string; horizon_days: number; value: number; low: number; high: number; beyond_tested_horizon: boolean }[];
    backtest?: { mae: Record<string, number>; comparisons: number; method: string };
    area?: { status?: string; reason?: string; note?: string; history?: { date: string; ha: number }[]; points?: { date: string; value: number; low: number; high: number }[] };
  };
  observation_series?: Record<string, { date: string; mean: number | null }[]>;
  explanation?: import("@/components/Claims").ClaimSet & { status?: string; uncertainty?: string; reasons?: string[]; missing?: string[]; generated_at?: string; model?: { model: string; seconds: number } };
  provenance: Record<string, unknown>;
  created_at: string;
  history: { at: string; action: string; actor: string; details: Record<string, unknown> }[];
  allowed_transitions: string[];
};
export type Roi = { roi_id: string; name: string; geometry: Geometry; created_at: string; watch: boolean; collection: string | null;
  max_cloud: number | null; last_checked_at: string | null; last_seen_acquisition: string | null; area_km2?: number };

// Land-cover transition investigation (kind "landcover"): two annual third-party maps compared class by class.
export type LayerRef = { file: string; bounds: Bbox; coordinates: [number, number][] };
export type LandcoverTransition = { from_value: number; from: string; to_value: number; to: string; pixels: number; area_ha: number; pct_of_comparable: number | null; changed: boolean };
export type LandcoverGroup = { key: string; label: string; colour: string; pixels: number; area_ha: number; pct_of_comparable: number | null };
export type LandcoverResults = {
  kind: "landcover"; investigation_id: string; roi_id: string | null; software: string; created_at: string; data_origin: string;
  roi: { name: string; geometry: Geometry; area_km2: number; bbox: Bbox; centroid: [number, number] };
  source: string; collection: string; available_years: [number, number]; year_before: number; year_after: number;
  items_before: string[]; items_after: string[];
  grid: { crs: string; width: number; height: number; cell_size_m: number };
  result: {
    roi_pixels: number; roi_area_ha: number; comparable_pixels: number; comparable_area_ha: number; comparable_pct_of_roi: number;
    not_comparable_area_ha: number; changed_area_ha: number; changed_pct_of_comparable: number | null;
    transitions: LandcoverTransition[]; groups: LandcoverGroup[];
    class_area_before_ha: Record<string, number>; class_area_after_ha: Record<string, number>;
  };
  findings: string[];
  legend: { classes: { value: number; label: string; colour: string }[]; groups: { code: number; key: string; label: string; colour: string }[] };
  layers: { classes_before: LayerRef; classes_after: LayerRef; transitions: LayerRef };
  limitations: string[];
  exports: { key: string; file: string; bytes: number }[];
  layer_base_url?: string; export_base_url?: string;
};
