# Implementation Status and Verification Log — v0.3.4 (2026-12-04)

> v0.3.3 reorganises the results into six sections (overview, interactive map with click inspection and playback, temporal comparison with swipe / difference / intensity views, statistics, clickable regional analysis, methodology), adds the moderate class, colour schemes and change boundaries, and fixes three UI issues from the laptop test. Search and analysis are unchanged. v0.3.2 adds the map timeline, two-date comparison with region-wise statistics, the source-mismatch fix and a live API audit (see API_INTEGRATION.md). v0.3.1 added the Copernicus Data Space Ecosystem as the second provider and records the first full live run on the team's Windows laptop. Section 1 is the v0.3.0 audit of the original v0.2 code.

## 1. Audit of the received v0.2.0 repository

| Component | Actual implementation (v0.2) | Tests performed in audit | Known limitations / mismatches found | v0.3 action |
|---|---|---|---|---|
| `app.py` Streamlit | Single page; 3 modes (S2 two-date, Bhoonidhi, upload) | Headless `streamlit.testing` render: no exceptions | Never smoke-tested before (docs said so); CartoDB tiles need an API key with folium 1.0; deprecated `use_container_width` | Rebuilt as 8-tab dashboard; OSM/Esri basemaps; compat helper; render test added |
| `stac_service.py` | S2 search; picks one scene near start and one near end | Compile + mocked review | Two dates only; no dedup; no coverage; no Landsat | Multi-observation search, dedup, coverage, sampling, gaps, Landsat (v0.2 functions kept) |
| `raster_analysis.py` | B02/B03/B04/B08 + SCL, NDVI, RGB; `reproject` per band | `test_compare_scenes_reports_changed_pixels_and_area` passed | **Bug:** DN/10000 without the −1000 offset of baseline ≥04.00 → biased reflectance/NDVI; rectangular ROI only | Offset fixed per item; sensor profiles; ROI polygon mask; NDWI/MNDWI/NDBI; WarpedVRT window reads; signed loss/gain |
| `event_store.py` | One flat SQLite table, two dates + stats | Round-trip test passed | No event association, history, lifecycle or geometry queries | Versioned event documents, history, ROIs/watchlist, runs; legacy table kept |
| `bhoonidhi_service.py` | Auth, refresh, search (RS-2A LISS-IV, Online=Y), download | 3 mocked tests passed | No pagination; RS-2 collection not offered; no logout; error bodies use `ErrorCode/Description/Action` but only Description was read | Pagination, multi-collection, logout, full error text, Observation mapping, more error tests |
| LISS-IV processing | Not implemented (correctly documented) | – | No product inspection tooling | Product inspector + confirmed-band false colour; radiometric analysis still pending a real product |
| `scripts/` | STAC + Bhoonidhi checks | Not runnable here (no network in container) | – | Extended; new `run_investigation.py` CLI |
| Tests | 5 tests | `5 passed` | – | 55 offline + 3 opt-in live |
| Docs | README, AI_HANDOFF, 5 docs, PDF | Read in full | PDF/README consistent with code; no GeoPulse references found (`grep -ri geopulse` → none) | All docs updated; new ARCHITECTURE, API_INTEGRATION, EVALUATION_PLAN, SECURITY, CHANGELOG |

## 2. Feature status (v0.3.4)

### Live-verified on the team's laptop (v0.3.3, 4 Dec 2026)
- `check_comparison.py` on Planetary Computer, Akurdi, 2022-01-29 → 2026-01-08: comparable 2,928.7 ha; decrease 189.2 ha,
  increase 12.4 ha, moderate 495.1 ha, unchanged 2,232.0 ha; changed 6.885 %; median NDVI 0.257 → 0.203; most changed
  sector South-west (15.2 %), most stable North (1.9 %); 400 boundary patches. Copernicus (different dates chosen:
  2022-01-19 → 2026-01-05): decrease 310.2 ha, increase 5.7 ha, changed 10.79 %.
- Dashboard walkthrough (5 dates, run 36 s): all seven sections passed in a desktop browser; click-inspection example
  NDVI 0.3703 → 0.1327 (Δ −0.2376, −64.16 %, Decrease) at 18.666575, 73.791083 with an OSM place name; swipe, synced
  side-by-side, difference and intensity views opened on the ROI; region click selection; playback GIF.

### Implemented and tested offline
- ROI: presets, bbox, map drawing (UI), GeoJSON upload, validation (Polygon/MultiPolygon, area limit), saved ROIs, watchlist.
- Planetary Computer STAC discovery for Sentinel-2 L2A and Landsat C2 L2; pagination; server + local cloud filter.
- Observation model; ROI coverage; duplicate removal; same-day granule mosaicking; temporal sampling; season filter; gap report.
- Radiometric scaling (S2 baseline offset, Landsat scale/offset); SCL and QA_PIXEL masks; ROI polygon mask.
- NDVI / NDWI / MNDWI / NDBI per sensor capability; per-observation clear fraction and index medians.
- Pairwise comparisons (consecutive / baseline / first-last); signed loss/gain; diverging maps; season-gap flag.
- Polygonised detections with area, mean/max Δ, uncertainty flags, uncalibrated evidence score.
- Map timeline (date slider, true/false colour/index maps, change since previous date) and per-pixel change timeline
  (most recent / first change period, change count) with per-period charts.
- Two-date comparison: decrease/increase/unchanged/not-comparable areas and %, median change, Δ histogram, 3 × 3 sector
  statistics and map, all-index table, number-based findings, synchronised side-by-side maps, JSON/GeoTIFF export.
- v0.3.3 results view: moderate class (configurable, either direction), three colour schemes (standard, colour-blind safe,
  high contrast), change boundaries with exact per-patch Δ statistics, point inspection (values on all dates, absolute and
  % change, class, unavailable reason), difference and intensity maps, swipe map, observation timeline with excluded dates
  and empty quarters, per-region per-period statistics (3 × 3 / 5 × 5), animated GIF of real frames, OSM place names on click.
- Source guard: observations from one provider are never analysed with another provider's profile.
- Change Event Engine: create, attach (overlap or adjacent expansion), ambiguity, opposite-signal relation, lifecycle,
  review, merge, split, hypotheses, evidence, history; persistence across runs (tested: second run UPDATEs the same event).
- SQLite storage with history; GeoJSON/JSON/CSV/GeoTIFF exports; self-contained HTML report; CLI.
- Copernicus Data Space connector: STAC mapping (real-response contract tests), `processing:version` baseline offset, S3 pixel reads
  through GDAL `/vsis3/` (tested against a local fake S3 server that checks AWS SigV4 signing and path-style addressing),
  OIDC login/refresh, streamed product download with redirect host allow-list, size guard and MD5 check (mocked), Sentinel-1 GRD search.
- Bhoonidhi client (mock + contract tested) and LISS-IV product inspector (synthetic structure test).
- ohsome v2 client (mocked), land-cover composition (unit tested).

### Implemented, live-verified
- Planetary Computer STAC search (Sentinel-2 L2A, Landsat C2 L2, io-lulc) — via the team's browser network, 2026-12-04.
- Planetary Computer SAS token issuance and signed COG HTTP range read (valid TIFF header) — same session.
- Bhoonidhi API host reachability and documented 401 error body (unauthenticated GET `/data/collections`).

- **Full end-to-end real-imagery run on the team's Windows 11 laptop (4 Dec 2026)**: Planetary Computer search → dedup →
  COG reads → NDVI/NDBI series → pairwise change → detections → Change Events → HTML report, and the dashboard. See §4.
- Copernicus Data Space public STAC search (Sentinel-2 L2A, Sentinel-1 GRD), public OData product metadata, and the
  documented 401 body of the download service without a token — via the team's browser network, 2026-12-04.

- **Copernicus S3 pixel reads and full analysis on the team's laptop with their own keys (4 Dec 2026)**: CLI and dashboard,
  Akurdi Jan–Feb 2025; results identical to Planetary Computer for the same two ESA products. See §5.

### Implemented, NOT yet live-verified (needs the team's machine / accounts)
- Copernicus login and full product download (needs CDSE_USERNAME / CDSE_PASSWORD in `.env`).
- Land-cover raster reads (io-lulc) and same-day mosaics with real granules.
- Bhoonidhi login, search, download (needs registered credentials; never requested in chat).
- ohsome API v2 (needs free API key).

### Partially implemented
- Sentinel-1 GRD (Copernicus): catalogue search and listing only; no SAR calibration, speckle filtering or change analysis.
- LISS-IV: catalogue/download/inspection/false-colour preview only. Radiometric calibration, co-registration and change
  analysis are **pending a real product**.
- Watchlist: manual catalogue poll; no scheduler or notifications.
- Hypotheses/evidence: records and statuses exist; no automatic support/contradiction assessment.
- Semantic states (before/after land cover) are reserved fields; land-cover composition is attached as context only.

### Pending (by design for this phase)
- Sentinel-1 SAR backscatter analysis (catalogue search exists), NISAR, Dynamic World.
- Deep-learning change detection (Siamese/U-Net/SegFormer), road/building extraction, model benchmarks.
- PostGIS, Neo4j, Qdrant/RAG, agents, forecasting, scheduled monitoring/alerts, multi-user auth/RBAC, FastAPI service.

## 3. Test report (build container, Python 3.13, 2026-12-04, v0.3.3)

| Command | Result |
|---|---|
| `python -m compileall -q .` | passed |
| `python -m pytest -q` | **94 passed, 6 skipped** (skipped = live tests, opt-in). v0.3.3 adds 5 comparison tests, 2 place-name tests and an extended dashboard test that clicks through every section, view, colour scheme, region grid, inspection, playback and Prev/Next |
| Headless Streamlit render (`AppTest`) with empty DB | no exceptions, 9 tabs; Copernicus sensor selected → key warning, no exceptions |
| Headless render with a completed run injected | Map timeline, Compare two dates and Pair details render; layer/mode switches re-render without errors; Run disabled for a stale search |
| Headless render with a completed synthetic run injected | no exceptions; report/exports rendered (8 download buttons) |

Test files: geo (6), sensors (5), stac_service incl. real-item contract tests (6), raster/change (6), event engine (10),
event store (2), workflow end-to-end (2), Bhoonidhi (8 incl. 3 original), context services (3), LISS-IV inspector (3),
visualization + app render (3), original core tests (2), Copernicus connector (23), comparison/timeline/source guard (5), app render with a run (1).

On the team's Windows laptop (v0.3.0 code, 4 Dec 2026): `55 passed, 3 skipped` in 5.4 s.

Synthetic rasters are generated inside the tests to exercise software logic. **They are not evidence of real-world
performance**, and no accuracy figures exist for this prototype.

## 4. Live API verification log

| Date | API | From | Result |
|---|---|---|---|
| 2026-12-04 | PC STAC `/search` sentinel-2-l2a, Akurdi bbox, 2025-10-01..2026-11-30, cloud<20 | team browser | HTTP 200, 57 items, tile 43QCA, baselines 05.11/05.12/05.13; duplicates observed (20260306 R105/R062; 20251124 split granules) |
| 2026-12-04 | PC SAS token + COG range read (B04) | team browser | token issued; HTTP 206, TIFF magic `II*\0` |
| 2026-12-04 | PC STAC landsat-c2-l2 | team browser | HTTP 200; Landsat 8/9 items (e.g. LC09_L2SP_147047_20261108_02_T1) |
| 2026-12-04 | PC STAC io-lulc-annual-v02 | team browser | items 43Q-2017 … 43Q-2023 |
| 2026-12-04 | Bhoonidhi `GET /data/collections` without token | team browser | `{"ErrorCode":"401","Description":"UNAUTHORIZED",…}` (documented behaviour) |
| 2026-12-04 | ohsome v1 | team browser | redirects to v2 migration guide (v1 shut down 30 Nov 2026; v2 needs API key) |
| 2026-12-04 | CDSE STAC `POST /v1/search` sentinel-2-l2a, Akurdi bbox, Jan–Feb 2025 | team browser | HTTP 200; items on tile MGRS-43QCA, `processing:version` 05.11, JP2 assets on `s3://eodata/…` with HTTPS alternates on zipper.dataspace.copernicus.eu; `next` link uses POST + token (fixture saved) |
| 2026-12-04 | CDSE STAC sentinel-1-grd, same bbox, Jan 2025 | team browser | HTTP 200; e.g. S1A_IW_GRDH_1SDV_20250126T005522_…_COG (IW, VV+VH, descending) |
| 2026-12-04 | CDSE OData `GET /Products(ed0ecaba-…)` | team browser | HTTP 200; 1.21 GB, Online=true, MD5 published |
| 2026-12-04 | CDSE download `…/Products(ed0ecaba-…)/$value` without token | team browser | HTTP 401 `{"code":"DAT-ZIP-604","message":"Token not found"}` (expected) |
| 2026-12-04 | All of the above | build container | blocked by the container's network policy (not a provider failure) |

## 5. Team verification log (append here)

### 2026-12-04 · Windows 11 laptop, Anaconda, Python 3.11, TerraMind v0.3.0
- Setup: Smart App Control blocked conda-forge DLLs (rasterio, pandas, shapely, pyproj, matplotlib). Fixed inside the env with
  PyPI wheels: rasterio 1.4.4, shapely 2.2.0, pyproj 3.7.2, pandas 2.2.3, matplotlib 3.9.4, numpy 2.2.6, Pillow 12.3.0. Smart App
  Control left on.
- `python -m pytest -q` → 55 passed, 3 skipped (5.4 s).
- `python scripts\check_stac.py` → Sentinel-2: 100 items, 98 unique, 2 merged; Landsat: 84 items; signed COG read OK
  (557×532 window, DN median 2103).
- `python scripts\run_investigation.py --preset akurdi --start 2022-01-01 --end 2026-11-30 --max-cloud 20 --strategy best_per_year
  --months 11 12 1 2 --max-obs 5` → 57 s; 206 catalogue items, 179 unique, 27 removed/merged; 5 observations processed.
  - NDVI medians: 2022-01-29 0.257 · 2023-01-19 0.227 · 2024-02-03 0.225 · 2025-01-18 0.200 · 2026-01-08 0.203.
  - NDBI medians: 0.032 · 0.038 · 0.050 · 0.044 · 0.032.
  - Pairs (changed % / loss ha / gain ha): 22→23 2.87 / 63.5 / 20.5 · 23→24 2.52 / 54.4 / 19.3 · 24→25 2.01 / 40.4 / 18.4 ·
    25→26 1.81 / 41.7 / 11.4.
  - 160 detections → 128 Change Events created, 0 updated. Output `outputs\RUN-E38AEF18D0\report.html`.
- Observations: every pair hit the 40-detections-per-pair cap (detections truncated); many small fragmented polygons did not
  associate across years. Next: tune `min_pixels`, threshold, cap and adjacency, and evaluate on reference data (EVALUATION_PLAN).
- Dashboard `streamlit run app.py` served at http://localhost:8501 with the stored events.
For each check record: date, machine/OS/Python, command, ROI/period (public geography only), HTTP status, counts, item IDs,
dates, file structure (for LISS-IV: rasters, CRS, pixel size, dtype, nodata, band descriptions), errors, next action.
Never record passwords, tokens or private boundaries.

### 2026-12-04 · same laptop, TerraMind v0.3.1, team's own CDSE S3 keys in `.env` (values never displayed)
- `python scripts\check_copernicus.py`: S2 L2A 100 catalogue items / 100 unique; Sentinel-1 GRD IW Jan–Mar 2025: 8 scenes;
  OData: S2B_MSIL2A_20261124T053149_N0513_R105_T43QCA_20261124T073301.SAFE, 1.21 GB, online; **S3 read OK** (557×532 window,
  296,324 finite pixels, DN median 2103, identical to the Planetary Computer COG read of the same product); login skipped
  (no account in `.env`).
- Two bugs found and fixed live: (1) CDSE STAC rejects page size 250 (`LimitValidationError`, max 100 without the fields
  extension) → page size 100 for CDSE; (2) GDAL options set from worker threads are thread-local → keys now in the process
  environment, configured before the parallel load. Regression tests added for both.
- `run_investigation.py --preset akurdi --start 2025-01-01 --end 2025-02-28 --strategy all --max-obs 2 --max-cloud 5 --no-persist`:

  | | `--sensor sentinel-2-l2a-cdse` | `--sensor sentinel-2-l2a` (PC) |
  |---|---|---|
  | Observations found / processed | 9 / 2 (100 % clear) | 8 / 2 (100 % clear) |
  | NDVI median 2025-01-03 → 2025-02-27 | 0.2352 → 0.1894 | 0.2352 → 0.1894 |
  | NDWI / NDBI | −0.3076 → −0.2974 / 0.0199 → 0.0617 | identical |
  | Changed / loss / gain | 3.675 % / 67.6 ha / 40.035 ha | identical |
  | Detections → events | 40 → 37 | 40 → 37 |
  | Run time | 119 s (JPEG2000 from S3) | 30 s (COGs) |
- Dashboard (port 8502), Copernicus source, same parameters: run RUN-9789DFA62A completed with the same numbers.
  Known cosmetic issue: the progress bar stays on "Searching the satellite catalogue" during loading (updates from loader
  threads are not shown by Streamlit).
