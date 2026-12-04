# TerraMind — Self-Contained AI Handoff (v0.3.3, 2026-12-04)

Read this file first. It is written so a new AI development session can continue **without the earlier conversation**.

## 1. Project in one paragraph
TerraMind ("An Evidence-Grounded Agentic Platform for Continuous Multi-Temporal Geospatial Change Intelligence") is a
final-year AI & Data Science project. Long-term goal: OBSERVE → DETECT → REMEMBER → INVESTIGATE → VERIFY → PREDICT → INFORM
→ UPDATE. The core original direction is the **Change Event Engine**: persistent, provenance-linked, uncertainty-aware
spatiotemporal event records that are updated as new observations arrive, later enriched with evidence, hypotheses,
forecasts and monitoring. Change-Agent (Liu et al., 2024) and Change-LISA (Jia et al., 2026) are anchor prior work: do
**not** claim LLM-based change interpretation or language-guided change masks as novel.

## 2. Current scope rule (from the team)
Prototype first. Improve and extend the runnable MVP; do **not** build the full platform (Neo4j, production RAG, multi-agent
LangGraph, forecasting, Kubernetes, enterprise RBAC, React frontend) until the underlying services are reliable. Never
fabricate imagery, API responses, results or accuracy. Never ask for credentials in chat.

## 3. What exists and works (v0.3.4)
- Streamlit dashboard `app.py` with 9 tabs: ROI & Map (draw/upload/saved/watchlist), Observations (all catalogue items,
  timeline, dedup, gaps, sampling), Change analysis (multi-temporal NDVI/NDWI/MNDWI/NDBI; after a run, `terramind/results_view.py::render_results`
  shows shared comparison settings and seven sub-tabs: **Overview**, **Interactive map** (date slider, change overlay,
  boundaries, click-to-inspect with OSM place name, playback GIF), **Temporal comparison** (side-by-side, swipe, difference,
  intensity, classified; observation timeline with gaps; multi-period view; "when did it change"), **Change statistics**,
  **Regional analysis** (clickable 3 × 3 / 5 × 5 regions), **Data & methodology**, and **Pair details** (detections,
  GeoTIFF/GeoJSON)), Change Events (register, timeline, map, lifecycle/review/merge/split/hypothesis/land-cover
  evidence, history), Context (land cover 2017–2023, OSM roads via ohsome v2 with key), Bhoonidhi LISS-IV (search/download
  + product inspector), Copernicus (key status, Sentinel-1 GRD scene search, full product download), Reports (HTML/JSON/GeoJSON), Status & tools (provider status, upload fallback).
- Pipeline: `terramind/workflow.py::run_investigation()` — the single entry point for UI and CLI.
- Providers: Planetary Computer STAC (Sentinel-2 L2A, Landsat C2 L2, io-lulc); **Copernicus Data Space Ecosystem**
  (`copernicus_service.py`; sensor profile `sentinel-2-l2a-cdse`; Sentinel-1 GRD catalogue search); Bhoonidhi (optional:
  the team has no approved Bhoonidhi account because registration needs an organisation email); ohsome v2.
- Storage: SQLite (`data/events.sqlite` by default; `TERRAMIND_DB_PATH` overrides) with `tm_events` (JSON doc + indexed
  columns), `tm_event_history`, `tm_rois`, `tm_runs`, and the legacy v0.2 `change_events`.
- Tests: `python -m pytest -q` → 94 passed, 6 skipped (live, opt-in via `TERRAMIND_LIVE_TESTS=1`).

## 4. Verified facts you can rely on (checked 2026-12-04)
- Planetary Computer STAC search for Akurdi (73.75,18.63,73.80,18.68) returns Sentinel-2 tile 43QCA items with processing
  baselines 05.11–05.13 → the −1000 DN offset applies (fixed in `sensors.py`; this was a v0.2 bug).
- The catalogue contains duplicates: the same acquisition published under two relative orbits (R105/R062) and datatakes
  split into granules with different footprints. `deduplicate_observations()` handles both (contract-tested with real items).
- Signed COG range reads from `sentinel2l2a01.blob.core.windows.net` work from the team's network.
- Landsat C2 L2 scale 0.0000275, offset −0.2 (from live `raster:bands`); io-lulc annual v02 covers 2017–2023.
- Bhoonidhi API spec (https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/): `/auth/token`, `/auth/logout`, `/data/search` (STAC,
  CQL2 `Online=Y`, `limit` ≤500, `rel=next` pagination), `/download?id=&collection=`; limits auth 20/h, search 3/s,
  download 2/min, 5 concurrent; errors `{"ErrorCode","Description","Action"}`. Collections include
  `ResourceSat-2A_LISS4-MX70_L2` and `ResourceSat-2_LISS4-MX70_L2`.
- ohsome API v1 was shut down 30 Nov 2026; v2 (`https://api.heigit.org/ohsome-api/v2`) requires a free API key.
- The AI build container could **not** reach these hosts (network policy). Live checks above were done through the team's
  browser.
- **Full real-imagery run on the team's Windows 11 laptop (4 Dec 2026, v0.3.0)**: Akurdi, 2022–2026, Nov–Feb, best per year,
  5 observations, 57 s; 206 catalogue items → 179 unique; NDVI median 0.257 (2022-01-29) → 0.203 (2026-01-08); per-pair
  vegetation loss 40–64 ha and gain 11–21 ha; 160 detections → 128 events. Every pair hit the 40-detection cap and most
  small patches did not link across years (tuning needed). Details: `docs/IMPLEMENTATION_STATUS.md` §5.
- Windows 11 Smart App Control blocks conda-forge DLLs on that laptop; signed PyPI wheels inside the conda env work (README troubleshooting).
- CDSE (checked live 2026-12-04): STAC `https://stac.dataspace.copernicus.eu/v1` is public; S2 L2A assets are JP2 at
  `s3://eodata/...` (keys `B04_10m`, `SCL_20m`, ...), baseline in `processing:version`, tile in `grid:code`; the download
  service returns `{"code":"DAT-ZIP-604","message":"Token not found"}` without a token. **S3 pixel reads and the full
  analysis ran live on the team's laptop with their own keys** (Akurdi Jan–Feb 2025: NDVI 0.2352 → 0.1894, 3.675 % changed,
  identical to Planetary Computer; ~4× slower because JP2 files are read from S3). CDSE STAC limits pages to 100 items;
  GDAL options are thread-local, so keys go in the process environment. Login/download not yet run live (no account in `.env`).

## 5. Not done / known limitations
- LISS-IV radiometric decoding and analysis: needs one real product (inspect with the app's product inspector first).
- No radar analysis (Sentinel-1 is catalogue-only; NISAR not started), no learned change models, no co-registration QA, no semantic road/building extraction.
- Evidence score is an uncalibrated heuristic; no accuracy assessed. Categories are spectral signals.
- Watchlist is a manual poll; no scheduler or alerts. No authentication; single-user local app.
- Very large ROIs are coarsened (grid ≤1400 px per side); ROI limit 2500 km².

## 6. Key code contracts (keep stable)
- `Observation` (`models.py`): provider, collection, item_id, acquired_at, platform, sensor, native_resolution_m,
  cloud_cover_pct, bands, crs, footprint, roi_coverage_pct, tile_id, processing_baseline, access, license,
  processing_status, quality_flags, raw.
- `SensorProfile` (`sensors.py`): band roles → asset keys, `scale_offset()`, mask method, `supported_indices`.
- Detection dict (`change_analysis.extract_detections`) and Event document schema 1.0 (`event_engine.new_event`) — see
  `docs/ARCHITECTURE.md` §3. Bump `EVENT_SCHEMA_VERSION` and add a migration if you change fields.
- `event_store` is the only module that touches SQL (PostGIS migration point).

## 7. How to continue (recommended order)
1. Tune detection fragmentation (min_pixels, threshold, per-pair cap, adjacency); fix the dashboard progress bar during
   loading (progress callbacks run in loader threads).
2. LISS-IV (only if a Bhoonidhi account becomes available): ask for the inspector table of one downloaded product (no credentials) → implement a LISS-IV loader that
   returns the same scene dict as `raster_analysis.load_scene()` so the rest of the pipeline works unchanged.
3. Sentinel-1 GRD/RTC detector (VV/VH log-ratio) as a second detector for monsoon gaps; the CDSE search already lists scenes.
4. Co-registration QA; labelled event set; evaluation per `docs/EVALUATION_PLAN.md`.
5. Then PostGIS migration and FastAPI wrapper. Agents/RAG only after these are reliable.

## 8. Working rules
Inspect before editing; preserve v0.2/v0.3 public functions; provider logic in its own module; add mocked + contract tests
for every API; run `python -m compileall -q .` and `python -m pytest -q`; update `docs/IMPLEMENTATION_STATUS.md`,
`CHANGELOG.md` and this file; label unverified things as unverified; keep observations, hypotheses and forecasts separate;
never present an LLM explanation as ground truth.

## 9. Copy-paste prompt for the next AI session
```text
You are continuing TerraMind (multi-temporal geospatial change intelligence; final-year project). Read AI_HANDOFF.md,
README.md, docs/ARCHITECTURE.md and docs/IMPLEMENTATION_STATUS.md in the attached TerraMind_MVP v0.3.4 repository before
changing anything. Scope: prototype first — extend the working Streamlit + Python MVP; do not build Neo4j/RAG/agents/
forecasting/Kubernetes yet. v0.3.3 has: Planetary Computer Sentinel-2 L2A + Landsat C2 L2 and Copernicus Data Space
Sentinel-2 L2A (S3 pixel reads with the team's keys; Sentinel-1 GRD search) multi-date discovery with
dedup/mosaic/gaps, baseline-offset-correct reflectance, NDVI/NDWI/MNDWI/NDBI, multi-temporal pairwise change with
polygon detections, a Change Event Engine (schema 1.0: association, lifecycle, merge/split, history) in SQLite, land-cover
and OSM context, an optional Bhoonidhi LISS-IV client + product inspector, HTML reports, a six-section results view (results_view.py: overview, interactive map with click inspection and playback, swipe/difference/intensity comparison, statistics, clickable regions, methodology) built on comparison.py (moderate class, colour schemes, boundaries, point inspection), 94 offline tests, and one
verified live Akurdi run on the team's laptop. Not done: LISS-IV radiometric analysis (needs a real product), radar analysis, learned change models, co-registration QA, evaluation, PostGIS.
Run the tests first and report actual results. Do not fabricate imagery, API responses or accuracy. Never ask for
passwords or tokens; use .env placeholders and mocked tests, and ask the team to run live checks locally. Implement one
tested vertical slice at a time and update the docs and CHANGELOG.
```
