# Changelog

## 0.4.1 — 2026-12-04

Fixes from the v0.4.0 laptop check (results unchanged: Akurdi PC and CDSE numbers matched v0.3.4 exactly).
- **"Read failed" on every image when the analysis ran more than ~1 hour after the search.** Search results store asset
  links already signed by Planetary Computer; `planetary_computer.sign()` skips links that carry a token, so expired
  tokens were never renewed. Stored links are now stripped of the old token before signing
  (`stac_service._strip_sas`); regression tests in `tests/test_resign_expired_links.py`.
- Compare Dates side-by-side maps re-fit to the area once their final size is known (they opened at zoom 11).
- Statistics table shows "–" instead of "None"; legend tables drop empty or repeated Period / Unit columns.
- Parts of the Copernicus, Settings & Status and Data Sources & Methods tabs ran while closed; they are now lazy too.
- `.streamlit/config.toml` silences the harmless widget-state duplication log warning.
- Known, not changed: a repeat run on the same area spends longer associating with the events stored by earlier runs.

## 0.4.0 — 2026-12-04

Interface refinement, removal of the ISRO Bhoonidhi connector, and faster reruns. Search, analysis, masking, indices,
comparison and change algorithms, statistics, Change Events, reports and storage are unchanged: the same run gives the
same numbers.

### Removed
- The Bhoonidhi / LISS-IV connector, completely: `terramind/bhoonidhi_service.py`, `terramind/liss4_product.py`,
  `scripts/check_bhoonidhi.py`, their tests and fixture, the LISS-IV sensor profile, the dashboard tab and status row,
  the `BHOONIDHI_*` settings in `config.py` and `.env.example`, and the live test. The app makes no Bhoonidhi requests.
  A test (`test_removed_provider_has_no_traces_in_code`) fails if any code reference comes back. Nothing replaces it;
  Planetary Computer and Copernicus Data Space are untouched.

### Changed (interface only)
- Compact dark theme: smaller headings, metric cards, tabs and padding.
- Plain labels, with the scientific terms kept and explained in tooltips (NDVI, NDWI, MNDWI, NDBI, cloud coverage,
  resolution): ROI → Selected area, Observations → Satellite images, Change events → Detected changes, Temporal
  comparison → Compare dates, Regional analysis → Area-wise insights, Data & methodology → Data sources & methods,
  thresholds → Significant / Moderate change level.
- Header cards: Total area, Observation period, Satellite images available, Changes detected, Changes to review.
- Main tabs: Area & Map, Satellite Images, Analysis & Comparison, Detected Changes, Context, Copernicus, Reports,
  Settings & Status.
- Results view: seven sections (Overview, Map, Compare Dates, Statistics, Area-wise Insights, Data Sources & Methods,
  Image Pairs). Earlier date (A) and later date (B) are labelled on the maps (EARLIER / LATER, SHOWING · date).
- **Key findings**: short statements built only from computed results (`comparison.key_insights`).
- **Legend tables** on every map and chart (`terramind/legends.py`): colour, meaning, explanation and area; they follow
  the selected index, dates, change levels and colour scheme. Chart colours are set explicitly so the legend matches.
- Satellite images timeline: selected images are large orange diamonds, others small blue circles. The images table
  has friendly column names, 25 rows per page, and all original columns in an *Advanced image details* expander.
- Detected changes table: friendly columns and a score bar; the timeline chart is capped at 60 rows with a legend.

### Performance
- Lazy tabs (Streamlit `st.tabs(..., on_change="rerun")`): only the open main tab and the open results section run.
  Widget values in closed tabs are kept.
- Map overlays are cached by image content, so switching sections, dates or views does not re-warp the same layer.
- The area map draws only Change Events that overlap the selected area.
- Measured with Streamlit AppTest on the synthetic 5-image test run (same machine): rerun with results open
  ~720–870 ms in v0.3.4 → ~130–220 ms in v0.4.0; first load ~3.3 s → ~1.0 s. Real Sentinel-2 grids are larger, so the
  absolute times on the laptop differ.

## 0.3.4 — 2026-12-04

Fixes from the v0.3.3 live test on the team's laptop (all seven dashboard checks had passed):
- Prev / Next in the Interactive map jumped back to the Overview section: the open section is now kept across reruns.
- Regional analysis: the per-period chart for the selected region was drawn without bars; it is now a stacked bar chart
  with a table of the same numbers underneath.
- ROI area: the Overview card now shows the analysis-grid area used by every statistic, with the polygon area beside it.
- Change boundaries are drawn as outlines only and are off by default, so they no longer hide the imagery or heatmaps.
- 5 × 5 regions have readable names, e.g. "R1C1 (north, west)".
- `scripts/check_comparison.py` loads `.env`, so the Copernicus check works without extra steps.

## 0.3.3 — 2026-12-04

Search and analysis (catalogue search, loading, masking, indices, pairwise change, detections, Change Events) are
unchanged; everything below reads the output of a completed run.

### Added
- **Detailed results view in six sections** (`terramind/results_view.py`), with shared comparison settings (period A,
  period B, index, strong and moderate thresholds, colour scheme, 3 × 3 / 5 × 5 regions, minimum boundary size):
  1. **Overview**: ROI area, dates processed vs catalogued, comparable area, affected area, decrease / increase / moderate /
     unchanged / unavailable hectares, key findings from computed numbers (largest period, repeated change, largest patch),
     before / after / change thumbnails, index time series.
  2. **Interactive map**: date slider with Prev / Next, true colour / false colour / index / basemap only, change since the
     previous date or since period A, change boundaries with tooltips, OSM or Esri basemap, **click-to-inspect** panel
     (place name, coordinates, grid cell and CRS, region, values of every index before / after, absolute and % change,
     class, unavailable reason, the pixel's index history), coordinate entry, **playback** (animated GIF of the real
     frames with optional change overlay, downloadable).
  3. **Temporal comparison**: side-by-side synced maps, **swipe slider**, **difference map** (signed Δ), **change-intensity
     heatmap** (|Δ|), classified change with boundaries; **timeline of all catalogue dates** (processed, excluded with
     reason, not selected, quarters with no observation); several periods at once; "when did each place change?".
  4. **Change statistics**: area table (% of ROI and of comparable area), donut, Δ histogram coloured by class, period-wise
     chart and table, region-wise % change chart, highest and most stable regions, all-index table, changed patches;
     downloads: JSON, class GeoTIFF (with moderate = 4), boundaries GeoJSON, regions CSV.
  5. **Regional analysis**: clickable region map (3 × 3 or 5 × 5), region detail (bounds, areas, medians, rank,
     per-period chart, patches), all-regions table.
  6. **Data & methodology**: sources, observations, parameters, grid / CRS, method steps, class and percentage
     definitions, limitations and uncertainty, missing periods, processing log.
- **Moderate change class** (yellow, `moderate_threshold ≤ |Δ| < threshold`, either direction) — strong decrease / increase
  are unaffected; **colour schemes** (standard red / green / yellow / grey, colour-blind safe, high contrast). Unavailable
  pixels are always darker than unchanged.
- `comparison.py`: `change_boundaries`, `inspect_point`, `pixel_at`, `classify_delta`, `intensity_rgba`, `difference_rgba`,
  `animation_gif`, `observation_timeline`, per-region per-period table in `change_timeline(sector_grid=…)`.
- `place_names.py`: OSM Nominatim reverse geocoding on click (cached, ≤1 request/s, can be switched off).
- `scripts/check_comparison.py`: real-imagery check of the new features. CLI `--no-outputs` (skip the report folder).
- API docs: evaluation of Sentinel Hub, Google Earth Engine and NASA Earthdata (HLS) against the current providers.

### Fixed (from the v0.3.2 laptop test)
- Maps in a hidden tab opened zoomed out to the whole world: maps now start at a zoom computed from the ROI and re-fit
  when their tab becomes visible.
- Metric cards had faint text in the dark theme: card style now uses translucent colours that work in both themes.
- Progress text stayed on "Searching the satellite catalogue" when the search had already been done: it now says it is
  using the search results, then shows the loading step.

## 0.3.2 — 2026-12-04

### Fixed (root causes)
- **"The selected satellite item has no 'B02_10m' asset"** (dashboard, Copernicus selected): the observations came from an
  earlier Planetary Computer search; after switching the sidebar source, Planetary Computer items were analysed with the
  Copernicus asset names. `discover()` now records the sensor; `run_investigation()` refuses observations from another
  source (`SourceMismatchError`), and the dashboard disables *Run* until the catalogue is searched again for the current
  ROI/dates/source/cloud limit.
- **"TopologyException: found non-noded intersection"** during event association (live dashboard run, Akurdi 2022–2026):
  polygons vectorised from 8-connected rasters touch themselves at vertices and reprojection WGS84↔UTM made them invalid.
  `geo.make_valid_geom` repairs geometries before every union/intersection/distance, operations retry on a snapped
  precision grid, and detections are validated when created. Regression tests added.
- **Dashboard stuck at "Associating detections with Change Events"** (8 observations, live run): every candidate test built
  new pyproj Transformers and ran full geometry tests against every stored event. Transformers are now cached per UTM
  zone and candidates are pre-filtered by bounding box (plus the adjacency margin). Benchmark in the build container:
  280 detections × 128 events took >120 s before (stopped) and 2.5 s after.
- ohsome notes corrected: v1 is shut down (verified unreachable); the v2 client was re-checked against the live v2 OpenAPI
  spec (endpoint, GeoJSON `aoi`, columnar result) — it needs a free key from account.heigit.org.

### Added
- **Map timeline** (Change analysis → 🗺️): date slider over the processed observations; true colour, false colour or a fixed-scale
  index map; optional overlay of change since the previous date (red decrease, green increase, grey not comparable).
- **"When did each place change?"** map: per-pixel most recent / first change period or number of periods with change, legend,
  area summary (changed once / repeatedly / never / never comparable) and a per-period decrease/increase bar chart.
- **Compare two dates** (Change analysis → 🔍): any two processed dates, any index and threshold; synchronised side-by-side maps
  (folium DualMap) with change overlay; decrease / increase / unchanged / not-comparable areas and percentages; median and
  % change of the median; Δ histogram; donut chart; region-wise 3 × 3 compass-sector table and choropleth; all-index table;
  plain-language findings generated only from the computed numbers; JSON and class-GeoTIFF downloads.
- `terramind/comparison.py` (`compare_two`, `change_timeline`, sector helpers, colour ramps); `visualization.index_rgba`.
- Tests: 5 comparison/timeline/source-guard tests, 2 geometry-robustness tests and an app render test with a completed run (87 offline tests).

## 0.3.1 — 2026-12-04

### Added
- **Copernicus Data Space Ecosystem as the second provider** (`terramind/copernicus_service.py`), chosen because Bhoonidhi
  registration needs an organisation email:
  - public STAC search; sensor profile `sentinel-2-l2a-cdse` runs through the unchanged workflow, dedup and Change Event Engine;
  - Sentinel-2 L2A pixel reads from the `eodata` S3 store via GDAL `/vsis3/` with the user's free S3 keys from `.env`;
  - OIDC login (`cdse-public`, optional 2FA code) and refresh; streamed full-product download with a redirect host
    allow-list, 2 GB guard, length and MD5 checks;
  - Sentinel-1 GRD catalogue search (SAR analysis pending).
- Dashboard: 🇪🇺 Copernicus tab (key status, setup steps, Sentinel-1 scenes, product download), Copernicus option in the sensor
  list with a missing-keys warning, provider-aware captions, status rows.
- `scripts/check_copernicus.py` (staged live check), CLI `--sensor sentinel-2-l2a-cdse`, three opt-in live tests.
- 23 offline Copernicus tests: real CDSE STAC/OData/401 fixtures, mocked login/download, and a local fake-S3 server
  test of the real GDAL read path (checks SigV4 signing and path-style addressing).
- `.env.example`: `CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY`, `CDSE_USERNAME`, `CDSE_PASSWORD` placeholders.
- Docs: live laptop run (Akurdi) and the Windows Smart App Control / PyPI-wheel fix recorded; README troubleshooting.

### Changed
- `item_to_observation` reads the tile from `grid:code` and the baseline from `processing:version` when the
  Planetary Computer fields are absent; the −1000 DN offset check applies to every `sentinel-2-l2a*` profile.
- `workflow.open_catalog_for(profile)` picks the catalogue by provider; saved ROIs store the sensor key (identical to the
  collection id for existing Planetary Computer profiles, so older databases keep working).
- Bhoonidhi is labelled an optional connector.

### Fixed (found in the first live Copernicus run on the team's laptop, 4 Dec 2026)
- Copernicus STAC rejected the 250-item page size (`LimitValidationError: Limit of 250 exceeds maximum of 200 for
  sentinel-2-l2a ...`); `search_items` now takes `page_limit` and Copernicus searches use 100 per page (pagination still
  fetches up to `max_items`). Regression test added.
- Copernicus pixel reads failed when scenes loaded in parallel: GDAL config options set from a worker thread are
  thread-local, so the first read came back empty (0 % clear) and later reads reported missing AWS credentials.
  `copernicus_service.configure_gdal()` now places the S3 settings in the process environment (memory only), and
  `run_investigation` calls it before the parallel load. Regression test reads from a thread pool against a local fake S3.

## 0.3.0 — 2026-12-04

### Fixed (found in the v0.2 audit)
- **Sentinel-2 reflectance offset.** v0.2 divided DNs by 10 000 without removing the `BOA_ADD_OFFSET` (−1000 DN) that ESA
  introduced with processing baseline 04.00 (Jan 2022). Every live item checked for the Akurdi ROI uses baselines 05.11–05.13, so
  v0.2 reflectances were biased by +0.1 and NDVI was compressed (e.g. true 0.78 reported as 0.54). Now corrected per item
  from `s2:processing_baseline` (`terramind/sensors.py`).
- CartoDB basemap now requires an API key in folium 1.0 → replaced by OpenStreetMap + Esri World Imagery reference layers.
- Map overlays were not used in v0.2; v0.3 overlays are reprojected to Web Mercator so they align with basemaps.
- `use_container_width` deprecations handled with a compatibility helper.

### Added
- Provider-independent `Observation` model and sensor profiles (Sentinel-2 L2A, Landsat C2 L2, LISS-IV MX70).
- Multi-observation discovery (pagination up to 500 items), ROI coverage, duplicate/reprocessed item removal (validated on
  real duplicate items), same-day granule mosaicking, temporal sampling (month/quarter/year, same-season months), gap report.
- Landsat Collection 2 Level-2 support with QA_PIXEL masking; Landsat-7 SLC-off flag.
- NDWI, MNDWI, NDBI (where bands exist); ROI polygon masks for non-rectangular ROIs; COG window reads via WarpedVRT.
- Multi-temporal change workflow: index time series, consecutive/baseline/first-last comparisons, signed loss/gain, season-gap
  flags, polygonised detections with uncalibrated evidence scores.
- **Change Event Engine**: schema 1.0, explicit association (category + IoU/overlap/adjacency + time gap), ambiguity flags,
  opposite-signal notes, lifecycle state machine, review, merge, split, hypotheses, evidence records, audit history.
- SQLite tables `tm_events`, `tm_event_history`, `tm_rois` (watchlist), `tm_runs`; v0.2 `change_events` kept.
- Land-cover context (io-lulc annual v02), OSM road-length context (ohsome API v2, key required), watchlist catalogue check.
- Bhoonidhi: RS-2 + RS-2A LISS-IV collections, pagination, logout, documented error bodies, Observation mapping; LISS-IV
  product inspector with zip-slip-safe extraction and user-confirmed band mapping for false colour.
- Redesigned 8-tab Streamlit dashboard, map drawing, GeoJSON upload, HTML report, JSON/GeoJSON/GeoTIFF exports.
- CLI `scripts/run_investigation.py`; `.env.example`; `environment.yml`; 55 offline tests + opt-in live tests.

### Not changed
- Upload image-pair fallback (moved to *Status & tools*), v0.2 public functions (`choose_observation_pair`, `load_scene`,
  `compare_scenes`, `save_event`, `list_events`) remain available.

## 0.2.0 — 2026-12-04 (baseline received)
- Sentinel-2 two-date NDVI comparison, SQLite event register, Bhoonidhi LISS-IV auth/search/download, 5 unit tests.
