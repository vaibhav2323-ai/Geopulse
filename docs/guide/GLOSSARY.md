# GeoPulse glossary (version 1.5.0)

Generated from `frontend/src/lib/help.ts`: the same definitions appear in the interface tooltips (ⓘ) and on the Help page. Every entry describes what the code computes; *Source* names the function.

## Acquisition date
<a id="acquisition_date"></a>

The date the satellite actually imaged the area. It is different from the date the product was published in the catalogue or reprocessed.

## Affected area
<a id="affected_area"></a>

Area of the union of all detection polygons in the event.

**Unit:** hectares

## Analysis cell size
<a id="analysis_cell"></a>

The pixel size actually used in the analysis grid. It equals the native resolution unless the ROI is large, in which case cells are enlarged.

**Unit:** metres

*Source:* `terramind/raster_analysis.py · make_grid`

## Area-wise sectors
<a id="sector"></a>

The ROI's bounding grid split into 3 × 3 (or 5 × 5) equal parts named by compass direction. Statistics are computed separately for each part.

## Change Event
<a id="event"></a>

A persistent record that links detections seen in the same place on several dates into one evolving change, with its full history.

A new detection is attached to the nearest event with the same signal, within a distance limit that depends on the kind of change (5 m for a building, 45 m for a building site, one or two pixels for other kinds), if the event was seen in the last 400 days (1,200 for building sites). Otherwise a new event is created. Every decision is logged.

*Source:* `terramind/event_engine.py · associate, process_detections`

## Change threshold
<a id="threshold"></a>

The minimum change in index value between two dates for a pixel to count as significant change (default 0.20).

Lower thresholds find more, weaker changes and more noise. Higher thresholds keep only strong changes.

**Formula:** `decrease if Δ ≤ −threshold; increase if Δ ≥ +threshold; Δ = index(later) − index(earlier)`

*Source:* `terramind/raster_analysis.py · compare_scenes`

## Changed share
<a id="changed_pct"></a>

Share of the comparable area that changed significantly (decrease + increase).

**Formula:** `changed % = (decrease pixels + increase pixels) ÷ comparable pixels × 100`

**What it does not prove:** It measures spectral change, not verified land-use change.

## Clear-pixel fraction
<a id="clear_fraction"></a>

Share of ROI pixels that are valid (not cloud, shadow, cirrus, snow, saturated or nodata) on one date.

Dates below the minimum clear fraction (default 0.30) are loaded but excluded from comparisons.

**Formula:** `clear fraction = valid pixels inside ROI ÷ all pixels inside ROI`

*Source:* `terramind/raster_analysis.py · load_scene`

## Comparable area
<a id="comparable_area"></a>

Part of the ROI that was clear on both dates, so it could be compared.

**Formula:** `comparable % = valid pixels on both dates ÷ ROI pixels × 100`

## Comparison strategy
<a id="pair_mode"></a>

Which image pairs produce detections: consecutive (1→2, 2→3…), against the first image, or first vs last only.

## Data origin (provenance label)
<a id="data_origin"></a>

Whether a result was computed from real satellite data read live from the provider ('live'), from synthetic test rasters ('test'), or was created before v0.6.0 and is not labelled.

Set by the backend when the result is written: 'test' whenever the automated-test loaders were active, otherwise 'live'. Results and reports show it in their header; test results are marked in amber.

*Source:* `terramind_api/jobs.py · JobRunner._run; results.py · build_outputs; landcover_job.py · run_landcover`

## Data quality
<a id="data_quality"></a>

good: ≥ 80 % of the area comparable on the first and last date and no failed image reads; limited: 50–80 %; poor: < 50 %.

## Data source (sensor)
<a id="sensor"></a>

Which satellite archive is searched. Each source has its own bands, pixel size, masking method and scaling.

## Decrease area
<a id="decrease_area"></a>

Area of comparable pixels where the index fell by at least the threshold.

**Formula:** `decrease area (ha) = number of pixels with Δ ≤ −threshold × cell area (m²) ÷ 10,000`

**Unit:** hectares (1 ha = 10,000 m²)

## Detection (changed patch)
<a id="detection"></a>

One connected patch of significant change between one pair of dates, converted to a polygon.

Patches smaller than the minimum pixel count are removed. At most 40 detections are kept per pair (largest first).

*Source:* `terramind/change_analysis.py · extract_detections`

## Duplicate observation
<a id="duplicate"></a>

The same acquisition published twice (different orbit numbering or reprocessing). Duplicates are removed before analysis.

## Evidence score
<a id="evidence_score"></a>

A transparent 0–1 heuristic combining change magnitude, patch size and cloud-free share. It is not a probability and has not been calibrated.

**Formula:** `score = 0.4 × min(1, |mean Δ| ÷ 2·threshold) + 0.3 × min(1, pixels ÷ 4·min_pixels) + 0.3 × min(clear before, clear after); × 0.8 if the dates are > 60 days apart in the year. Event score = max detection score + 0.05 per extra supporting date (max +0.15).`

**What it does not prove:** A high score means a large, strong, cloud-free spectral change. It does not mean the change is real land-use change.

*Source:* `terramind/change_analysis.py · evidence_score; event_engine.py · _refresh_confidence`

## False colour (NIR-R-G)
<a id="false_colour"></a>

Near-infrared shown as red, red as green, green as blue. Healthy vegetation appears bright red. It is not what the eye would see.

## First observed
<a id="first_observed"></a>

The later image date of the event's earliest detection.

## Increase area
<a id="increase_area"></a>

Area of comparable pixels where the index rose by at least the threshold.

**Formula:** `increase area (ha) = pixels with Δ ≥ +threshold × cell area ÷ 10,000`

**Unit:** hectares

## IoU (Intersection over Union)
<a id="iou"></a>

Overlap of two polygons: shared area ÷ combined area. 1 = identical, 0 = no overlap.

**Formula:** `IoU = area(A ∩ B) ÷ area(A ∪ B)`

## Land-cover transition
<a id="landcover_transition"></a>

Comparison of two annual 10 m land-cover maps (Impact Observatory / Esri): for every pixel, which class it had in the earlier and in the later year.

Pixels mapped as 'clouds' or nodata in either year are not comparable. The result is a from→to table in hectares and percent of the comparable area, a class-area table per year and a map of transition groups. The maps are a third-party model output; GeoPulse does not classify land cover itself.

**Formula:** `changed area = Σ pixels with class(year A) ≠ class(year B), both classified × pixel area`

**Unit:** ha, % of comparable area

**What it does not prove:** A different class can be a classification error in either year, and an annual map cannot date a change within the year.

*Source:* `terramind/landcover_transition.py · transition_matrix, group_raster`

## Landsat
<a id="landsat"></a>

USGS/NASA optical satellites since 1982. 30 m pixels; Collection 2 Level-2 surface reflectance is used.

## Last observed
<a id="last_observed"></a>

The later image date of the event's most recent detection.

## Level-2A / surface reflectance
<a id="l2a"></a>

Imagery corrected for the atmosphere, so values represent ground reflectance rather than top-of-atmosphere light.

## Lifecycle state
<a id="lifecycle"></a>

Where an event is in the analyst workflow: candidate → analyzing → verified → monitoring → escalated → resolved. Only allowed transitions are offered.

## Linking detections to changes
<a id="association"></a>

A new detection joins a stored change when both are of a fitting kind and lie close enough together. The distance depends on the kind and on whether single buildings or whole sites are followed. Each link stores its reason in words.

## Maximum cloud cover
<a id="max_cloud"></a>

Scenes whose provider-reported cloud cover (for the whole scene, not just your ROI) is above this value are not returned by the search.

Clouds inside your ROI are additionally removed pixel by pixel using the Sentinel-2 Scene Classification Layer (SCL) or the Landsat QA_PIXEL band.

**Unit:** % of the scene

## Maximum observations
<a id="max_observations"></a>

Upper limit on the number of images analysed. More images give a more detailed history but take longer.

## Median index
<a id="median_index"></a>

The middle value of the index over all comparable pixels. Less sensitive to a few extreme pixels than the mean.

## Minimum area coverage for automatic selection
<a id="auto_min_coverage"></a>

Scenes that cover less than 80 % of the area are never chosen automatically (they can still be ticked by hand in Advanced Workspace).

Added in v0.6.0 after the four-region validation found cloud-free scenes on a neighbouring tile covering 0.18 % of the Navi Mumbai area being chosen over full-coverage scenes. Within a period, scenes covering at least 95 % are preferred over lower cloud cover.

*Source:* `terramind/stac_service.py · AUTO_MIN_COVERAGE_PCT, select_observations`

## Minimum patch size
<a id="min_pixels"></a>

Changed patches with fewer pixels than this are removed before they become detections (default 6 pixels ≈ 600 m² at 10 m).

## Missing period
<a id="gap"></a>

A calendar quarter (or month) in which the catalogue has no image matching the filters.

## MNDWI (Modified NDWI)
<a id="mndwi"></a>

Uses shortwave infrared instead of NIR, which separates water from built-up areas better than NDWI.

**Formula:** `MNDWI = (Green − SWIR1) ÷ (Green + SWIR1)`

**Unit:** unitless, −1 to 1

**What it does not prove:** Shadows and very dark surfaces can look water-like. It does not measure depth or volume.

## Moderate level
<a id="moderate_threshold"></a>

Optional smaller level (must be below the threshold). Pixels with moderate ≤ |Δ| < threshold are shown as moderate change.

## Native resolution
<a id="native_resolution"></a>

The ground size of one pixel as delivered by the satellite (10 m for Sentinel-2 visible/NIR bands, 30 m for Landsat).

Objects smaller than a few pixels (single buildings, narrow roads) cannot be measured reliably.

**Unit:** metres

## Natural colour
<a id="natural_colour"></a>

Red, green and blue bands shown as red, green and blue, contrast-stretched (2–98 %) per date. Close to what the eye would see.

## NDBI (Normalized Difference Built-up Index)
<a id="ndbi"></a>

Higher for roofs, roads and bare soil, lower for vegetation and water.

**Formula:** `NDBI = (SWIR1 − NIR) ÷ (SWIR1 + NIR)`

**Unit:** unitless, −1 to 1

**What it does not prove:** NDBI is not a building detector. Bare soil, dry fields, quarries and construction sites also increase it.

## NDVI (Normalized Difference Vegetation Index)
<a id="ndvi"></a>

High (≈0.5–0.9) for dense green vegetation, near 0.1–0.2 for bare soil and built-up areas, negative for water.

**Formula:** `NDVI = (NIR − Red) ÷ (NIR + Red)`

**Unit:** unitless, −1 to 1

**What it does not prove:** A change counts only where there were plants (NDVI of at least 0.2) on one of the two dates, because water changes its NDVI from day to day. A falling NDVI says vegetation signal became weaker. It does not say why: clearing, construction, harvest and drought all lower NDVI.

## NDWI (McFeeters)
<a id="ndwi"></a>

High for open water, low for land and vegetation.

**Formula:** `NDWI = (Green − NIR) ÷ (Green + NIR)`

**Unit:** unitless, −1 to 1

**What it does not prove:** Built-up surfaces can also produce positive NDWI; MNDWI separates them better.

## Net change
<a id="net_change"></a>

Increase area minus decrease area.

**Formula:** `net = increase ha − decrease ha`

**Unit:** hectares

## No significant change
<a id="unchanged_area"></a>

Comparable pixels whose |Δ| stayed below the threshold (or below the moderate level if one is set). For NDVI also pixels without plants on both dates, such as water.

**Unit:** hectares

## Not comparable
<a id="not_comparable"></a>

ROI pixels that were masked (cloud, shadow, nodata) on either date. They are never counted as unchanged.

**Unit:** hectares and % of ROI

## Observation sampling strategy
<a id="strategy"></a>

How GeoPulse reduces the full catalogue list to a few images: the least cloudy image per month, quarter or year, or all images.

Within each period the image with the lowest scene cloud cover (then highest ROI coverage) is kept. If more than the maximum count remain, images are thinned evenly while keeping the first and last.

*Source:* `terramind/stac_service.py · select_observations`

## Onset window
<a id="onset_window"></a>

The change happened after the earlier image and on or before the later image of its first detection. Satellites bound the date; they do not pin it exactly.

## Processing baseline
<a id="baseline"></a>

ESA processing version. From baseline 04.00 (25 Jan 2022) a −1000 offset must be applied to digital numbers; GeoPulse applies it automatically.

## Region dashboard
<a id="region_dashboard"></a>

The latest finished result of each analysis type and data source for every area, with a side-by-side table only for results that use the same analysis and the same source.

Regions are listed alphabetically, never ranked. Shares use each region's own compared area; sizes, seasons and image counts differ between regions, so a larger share does not mean 'more development'.

*Source:* `terramind_api/main.py · regions_summary`

## Region of Interest (ROI)
<a id="roi"></a>

The area on the ground you want to analyse, drawn or uploaded as a polygon in longitude/latitude (WGS84).

Only pixels inside the ROI are analysed and counted. One analysis accepts areas up to 2,500 km². Larger areas are analysed on a coarser grid so the computer can hold them in memory.

*Source:* `terramind/geo.py · normalize_geometry, area_km2`

## Review status
<a id="review_status"></a>

The analyst's judgement: pending, confirmed, rejected or needs more evidence.

## ROI coverage
<a id="roi_coverage"></a>

Share of the ROI inside the image footprint reported by the catalogue.

**Formula:** `coverage = area(ROI ∩ footprint) ÷ area(ROI) × 100`

**Unit:** %

## SCL (Scene Classification Layer)
<a id="scl"></a>

Sentinel-2 L2A per-pixel class map used to mask nodata, saturated, shadow, cloud, cirrus and snow pixels.

## Search period
<a id="period"></a>

The start and end dates used to search the satellite catalogue. It is a search window, not a promise of daily images.

Sentinel-2 revisits a place about every 5 days and Landsat every 8–16 days, but clouds hide many of those passes. GeoPulse lists every acquisition the catalogue holds for the period and then selects a few clear ones.

## Season months
<a id="season_months"></a>

Optional months to keep (for example Nov–Feb). Comparing the same season each year reduces changes caused by crop cycles and monsoon greening.

## Sentinel-2
<a id="sentinel2"></a>

European Copernicus optical satellites (2A/2B/2C). 13 bands, 10 m visible/NIR, 20 m SWIR, ~5-day revisit.

## Spectral index
<a id="index"></a>

A number computed per pixel from two reflectance bands that highlights one kind of surface (vegetation, water or built-up/bare surface).

## STAC catalogue
<a id="stac"></a>

SpatioTemporal Asset Catalog: the standard web API used to search satellite archives by area, date and cloud cover.

## Transition group
<a id="transition_group"></a>

A family of class-to-class changes used to colour the land-cover transition map: became built area, water → land, land → water, vegetation → bare ground, bare ground → vegetation, built area → other class, other class change.

Each changed pixel belongs to exactly one group; the first matching rule wins (see GROUPS in the source).

*Source:* `terramind/landcover_transition.py · GROUPS, _group_of`

## Uncertainty flags
<a id="uncertainty_flags"></a>

Automatic warnings: season_mismatch (images > 60 days apart in the year), low_clear_fraction (< 70 % clear), cross_platform_pair, small_relative_to_pixel_size, single_pair_support, same_in_an_earlier_year (radar: the same month of an earlier year looked alike, so it is probably the season), river_bed (most of the ground was water or a sand bank in the years before).

## Δ (index difference)
<a id="delta"></a>

The later date's index value minus the earlier date's value, for the same pixel.

**Formula:** `Δ = index(later) − index(earlier)`
