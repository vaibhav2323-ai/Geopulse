// Explanations used by tooltips, "What does this mean?" sections, the Help page and the Glossary.
// Every definition describes what the Python code actually computes (see docs/guide/GLOSSARY.md for formulas
// and source locations). Keep this file and the docs in step.

export type HelpEntry = { term: string; short: string; long?: string; formula?: string; unit?: string; notProof?: string; source?: string };

export const HELP: Record<string, HelpEntry> = {
  roi: {
    term: "Region of Interest (ROI)",
    short: "The area on the ground you want to analyse, drawn or uploaded as a polygon in longitude/latitude (WGS84).",
    long: "Only pixels inside the ROI are analysed and counted. One analysis accepts areas up to 2,500 km². Larger areas are analysed on a coarser grid so the computer can hold them in memory.",
    source: "terramind/geo.py · normalize_geometry, area_km2",
  },
  period: {
    term: "Search period",
    short: "The start and end dates used to search the satellite catalogue. It is a search window, not a promise of daily images.",
    long: "Sentinel-2 revisits a place about every 5 days and Landsat every 8–16 days, but clouds hide many of those passes. GeoPulse lists every acquisition the catalogue holds for the period and then selects a few clear ones.",
  },
  acquisition_date: {
    term: "Acquisition date",
    short: "The date the satellite actually imaged the area. It is different from the date the product was published in the catalogue or reprocessed.",
  },
  sensor: {
    term: "Data source (sensor)",
    short: "Which satellite archive is searched. Each source has its own bands, pixel size, masking method and scaling.",
  },
  native_resolution: {
    term: "Native resolution",
    short: "The ground size of one pixel as delivered by the satellite (10 m for Sentinel-2 visible/NIR bands, 30 m for Landsat).",
    long: "Objects smaller than a few pixels (single buildings, narrow roads) cannot be measured reliably.",
    unit: "metres",
  },
  analysis_cell: {
    term: "Analysis cell size",
    short: "The pixel size actually used in the analysis grid. It equals the native resolution unless the ROI is large, in which case cells are enlarged.",
    unit: "metres",
    source: "terramind/raster_analysis.py · make_grid",
  },
  max_cloud: {
    term: "Maximum cloud cover",
    short: "Scenes whose provider-reported cloud cover (for the whole scene, not just your ROI) is above this value are not returned by the search.",
    long: "Clouds inside your ROI are additionally removed pixel by pixel using the Sentinel-2 Scene Classification Layer (SCL) or the Landsat QA_PIXEL band.",
    unit: "% of the scene",
  },
  clear_fraction: {
    term: "Clear-pixel fraction",
    short: "Share of ROI pixels that are valid (not cloud, shadow, cirrus, snow, saturated or nodata) on one date.",
    formula: "clear fraction = valid pixels inside ROI ÷ all pixels inside ROI",
    long: "Dates below the minimum clear fraction (default 0.30) are loaded but excluded from comparisons.",
    source: "terramind/raster_analysis.py · load_scene",
  },
  roi_coverage: {
    term: "ROI coverage",
    short: "Share of the ROI inside the image footprint reported by the catalogue.",
    formula: "coverage = area(ROI ∩ footprint) ÷ area(ROI) × 100",
    unit: "%",
  },
  strategy: {
    term: "Observation sampling strategy",
    short: "How GeoPulse reduces the full catalogue list to a few images: the least cloudy image per month, quarter or year, or all images.",
    long: "Within each period the image with the lowest scene cloud cover (then highest ROI coverage) is kept. If more than the maximum count remain, images are thinned evenly while keeping the first and last.",
    source: "terramind/stac_service.py · select_observations",
  },
  season_months: {
    term: "Season months",
    short: "Optional months to keep (for example Nov–Feb). Comparing the same season each year reduces changes caused by crop cycles and monsoon greening.",
  },
  max_observations: { term: "Maximum observations", short: "Upper limit on the number of images analysed. More images give a more detailed history but take longer." },
  index: {
    term: "Spectral index",
    short: "A number computed per pixel from two reflectance bands that highlights one kind of surface (vegetation, water or built-up/bare surface).",
  },
  ndvi: {
    term: "NDVI (Normalized Difference Vegetation Index)",
    short: "High (≈0.5–0.9) for dense green vegetation, near 0.1–0.2 for bare soil and built-up areas, negative for water.",
    formula: "NDVI = (NIR − Red) ÷ (NIR + Red)",
    notProof: "A change counts only where there were plants (NDVI of at least 0.2) on one of the two dates, because water changes its NDVI from day to day. A falling NDVI says vegetation signal became weaker. It does not say why: clearing, construction, harvest and drought all lower NDVI.",
    unit: "unitless, −1 to 1",
  },
  ndwi: {
    term: "NDWI (McFeeters)",
    short: "High for open water, low for land and vegetation.",
    formula: "NDWI = (Green − NIR) ÷ (Green + NIR)",
    notProof: "Built-up surfaces can also produce positive NDWI; MNDWI separates them better.",
    unit: "unitless, −1 to 1",
  },
  mndwi: {
    term: "MNDWI (Modified NDWI)",
    short: "Uses shortwave infrared instead of NIR, which separates water from built-up areas better than NDWI.",
    formula: "MNDWI = (Green − SWIR1) ÷ (Green + SWIR1)",
    notProof: "Shadows and very dark surfaces can look water-like. It does not measure depth or volume.",
    unit: "unitless, −1 to 1",
  },
  ndbi: {
    term: "NDBI (Normalized Difference Built-up Index)",
    short: "Higher for roofs, roads and bare soil, lower for vegetation and water.",
    formula: "NDBI = (SWIR1 − NIR) ÷ (SWIR1 + NIR)",
    notProof: "NDBI is not a building detector. Bare soil, dry fields, quarries and construction sites also increase it.",
    unit: "unitless, −1 to 1",
  },
  threshold: {
    term: "Change threshold",
    short: "The minimum change in index value between two dates for a pixel to count as significant change (default 0.20).",
    formula: "decrease if Δ ≤ −threshold; increase if Δ ≥ +threshold; Δ = index(later) − index(earlier)",
    long: "Lower thresholds find more, weaker changes and more noise. Higher thresholds keep only strong changes.",
    source: "terramind/raster_analysis.py · compare_scenes",
  },
  moderate_threshold: {
    term: "Moderate level",
    short: "Optional smaller level (must be below the threshold). Pixels with moderate ≤ |Δ| < threshold are shown as moderate change.",
  },
  delta: {
    term: "Δ (index difference)",
    short: "The later date's index value minus the earlier date's value, for the same pixel.",
    formula: "Δ = index(later) − index(earlier)",
  },
  decrease_area: {
    term: "Decrease area",
    short: "Area of comparable pixels where the index fell by at least the threshold.",
    formula: "decrease area (ha) = number of pixels with Δ ≤ −threshold × cell area (m²) ÷ 10,000",
    unit: "hectares (1 ha = 10,000 m²)",
  },
  increase_area: {
    term: "Increase area",
    short: "Area of comparable pixels where the index rose by at least the threshold.",
    formula: "increase area (ha) = pixels with Δ ≥ +threshold × cell area ÷ 10,000",
    unit: "hectares",
  },
  unchanged_area: { term: "No significant change", short: "Comparable pixels whose |Δ| stayed below the threshold (or below the moderate level if one is set). For NDVI also pixels without plants on both dates, such as water.", unit: "hectares" },
  not_comparable: {
    term: "Not comparable",
    short: "ROI pixels that were masked (cloud, shadow, nodata) on either date. They are never counted as unchanged.",
    unit: "hectares and % of ROI",
  },
  comparable_area: {
    term: "Comparable area",
    short: "Part of the ROI that was clear on both dates, so it could be compared.",
    formula: "comparable % = valid pixels on both dates ÷ ROI pixels × 100",
  },
  changed_pct: {
    term: "Changed share",
    short: "Share of the comparable area that changed significantly (decrease + increase).",
    formula: "changed % = (decrease pixels + increase pixels) ÷ comparable pixels × 100",
    notProof: "It measures spectral change, not verified land-use change.",
  },
  median_index: {
    term: "Median index",
    short: "The middle value of the index over all comparable pixels. Less sensitive to a few extreme pixels than the mean.",
  },
  net_change: { term: "Net change", short: "Increase area minus decrease area.", formula: "net = increase ha − decrease ha", unit: "hectares" },
  detection: {
    term: "Detection (changed patch)",
    short: "One connected patch of significant change between one pair of dates, converted to a polygon.",
    long: "Patches smaller than the minimum pixel count are removed. At most 40 detections are kept per pair (largest first).",
    source: "terramind/change_analysis.py · extract_detections",
  },
  event: {
    term: "Change Event",
    short: "A persistent record that links detections seen in the same place on several dates into one evolving change, with its full history.",
    long: "A new detection is attached to the nearest event with the same signal, within a distance limit that depends on the kind of change (5 m for a building, 45 m for a building site, one or two pixels for other kinds), if the event was seen in the last 400 days (1,200 for building sites). Otherwise a new event is created. Every decision is logged.",
    source: "terramind/event_engine.py · associate, process_detections",
  },
  evidence_score: {
    term: "Evidence score",
    short: "A transparent 0–1 heuristic combining change magnitude, patch size and cloud-free share. It is not a probability and has not been calibrated.",
    formula: "score = 0.4 × min(1, |mean Δ| ÷ 2·threshold) + 0.3 × min(1, pixels ÷ 4·min_pixels) + 0.3 × min(clear before, clear after); × 0.8 if the dates are > 60 days apart in the year. Event score = max detection score + 0.05 per extra supporting date (max +0.15).",
    notProof: "A high score means a large, strong, cloud-free spectral change. It does not mean the change is real land-use change.",
    source: "terramind/change_analysis.py · evidence_score; event_engine.py · _refresh_confidence",
  },
  lifecycle: {
    term: "Lifecycle state",
    short: "Where an event is in the analyst workflow: candidate → analyzing → verified → monitoring → escalated → resolved. Only allowed transitions are offered.",
  },
  review_status: { term: "Review status", short: "The analyst's judgement: pending, confirmed, rejected or needs more evidence." },
  onset_window: {
    term: "Onset window",
    short: "The change happened after the earlier image and on or before the later image of its first detection. Satellites bound the date; they do not pin it exactly.",
  },
  first_observed: { term: "First observed", short: "The later image date of the event's earliest detection." },
  last_observed: { term: "Last observed", short: "The later image date of the event's most recent detection." },
  affected_area: { term: "Affected area", short: "Area of the union of all detection polygons in the event.", unit: "hectares" },
  uncertainty_flags: {
    term: "Uncertainty flags",
    short: "Automatic warnings: season_mismatch (images > 60 days apart in the year), low_clear_fraction (< 70 % clear), cross_platform_pair, small_relative_to_pixel_size, single_pair_support, same_in_an_earlier_year (radar: the same month of an earlier year looked alike, so it is probably the season), river_bed (most of the ground was water or a sand bank in the years before).",
  },
  natural_colour: { term: "Natural colour", short: "Red, green and blue bands shown as red, green and blue, contrast-stretched (2–98 %) per date. Close to what the eye would see." },
  false_colour: {
    term: "False colour (NIR-R-G)",
    short: "Near-infrared shown as red, red as green, green as blue. Healthy vegetation appears bright red. It is not what the eye would see.",
  },
  data_quality: {
    term: "Data quality",
    short: "good: ≥ 80 % of the area comparable on the first and last date and no failed image reads; limited: 50–80 %; poor: < 50 %.",
  },
  sector: {
    term: "Area-wise sectors",
    short: "The ROI's bounding grid split into 3 × 3 (or 5 × 5) equal parts named by compass direction. Statistics are computed separately for each part.",
  },
  min_pixels: { term: "Minimum patch size", short: "Changed patches with fewer pixels than this are removed before they become detections (default 6 pixels ≈ 600 m² at 10 m)." },
  pair_mode: { term: "Comparison strategy", short: "Which image pairs produce detections: consecutive (1→2, 2→3…), against the first image, or first vs last only." },
  association: {
    term: "Linking detections to changes",
    short: "A new detection joins a stored change when both are of a fitting kind and lie close enough together. The distance depends on the kind and on whether single buildings or whole sites are followed. Each link stores its reason in words.",
  },
  iou: { term: "IoU (Intersection over Union)", short: "Overlap of two polygons: shared area ÷ combined area. 1 = identical, 0 = no overlap.", formula: "IoU = area(A ∩ B) ÷ area(A ∪ B)" },
  sentinel2: { term: "Sentinel-2", short: "European Copernicus optical satellites (2A/2B/2C). 13 bands, 10 m visible/NIR, 20 m SWIR, ~5-day revisit." },
  landsat: { term: "Landsat", short: "USGS/NASA optical satellites since 1982. 30 m pixels; Collection 2 Level-2 surface reflectance is used." },
  l2a: { term: "Level-2A / surface reflectance", short: "Imagery corrected for the atmosphere, so values represent ground reflectance rather than top-of-atmosphere light." },
  scl: { term: "SCL (Scene Classification Layer)", short: "Sentinel-2 L2A per-pixel class map used to mask nodata, saturated, shadow, cloud, cirrus and snow pixels." },
  baseline: { term: "Processing baseline", short: "ESA processing version. From baseline 04.00 (25 Jan 2022) a −1000 offset must be applied to digital numbers; GeoPulse applies it automatically." },
  stac: { term: "STAC catalogue", short: "SpatioTemporal Asset Catalog: the standard web API used to search satellite archives by area, date and cloud cover." },
  duplicate: { term: "Duplicate observation", short: "The same acquisition published twice (different orbit numbering or reprocessing). Duplicates are removed before analysis." },
  gap: { term: "Missing period", short: "A calendar quarter (or month) in which the catalogue has no image matching the filters." },
  data_origin: {
    term: "Data origin (provenance label)",
    short: "Whether a result was computed from real satellite data read live from the provider ('live'), from synthetic test rasters ('test'), or was created before v0.6.0 and is not labelled.",
    long: "Set by the backend when the result is written: 'test' whenever the automated-test loaders were active, otherwise 'live'. Results and reports show it in their header; test results are marked in amber.",
    source: "terramind_api/jobs.py · JobRunner._run; results.py · build_outputs; landcover_job.py · run_landcover",
  },
  landcover_transition: {
    term: "Land-cover transition",
    short: "Comparison of two annual 10 m land-cover maps (Impact Observatory / Esri): for every pixel, which class it had in the earlier and in the later year.",
    long: "Pixels mapped as 'clouds' or nodata in either year are not comparable. The result is a from→to table in hectares and percent of the comparable area, a class-area table per year and a map of transition groups. The maps are a third-party model output; GeoPulse does not classify land cover itself.",
    formula: "changed area = Σ pixels with class(year A) ≠ class(year B), both classified × pixel area",
    unit: "ha, % of comparable area",
    notProof: "A different class can be a classification error in either year, and an annual map cannot date a change within the year.",
    source: "terramind/landcover_transition.py · transition_matrix, group_raster",
  },
  transition_group: {
    term: "Transition group",
    short: "A family of class-to-class changes used to colour the land-cover transition map: became built area, water → land, land → water, vegetation → bare ground, bare ground → vegetation, built area → other class, other class change.",
    long: "Each changed pixel belongs to exactly one group; the first matching rule wins (see GROUPS in the source).",
    source: "terramind/landcover_transition.py · GROUPS, _group_of",
  },
  region_dashboard: {
    term: "Region dashboard",
    short: "The latest finished result of each analysis type and data source for every area, with a side-by-side table only for results that use the same analysis and the same source.",
    long: "Regions are listed alphabetically, never ranked. Shares use each region's own compared area; sizes, seasons and image counts differ between regions, so a larger share does not mean 'more development'.",
    source: "terramind_api/main.py · regions_summary",
  },
  auto_min_coverage: {
    term: "Minimum area coverage for automatic selection",
    short: "Scenes that cover less than 80 % of the area are never chosen automatically (they can still be ticked by hand in Advanced Workspace).",
    long: "Added in v0.6.0 after the four-region validation found cloud-free scenes on a neighbouring tile covering 0.18 % of the Navi Mumbai area being chosen over full-coverage scenes. Within a period, scenes covering at least 95 % are preferred over lower cloud cover.",
    source: "terramind/stac_service.py · AUTO_MIN_COVERAGE_PCT, select_observations",
  },
};

export function help(key: string): HelpEntry | undefined {
  return HELP[key];
}
