# TerraMind — ROI Change Intelligence Prototype (v0.4.1)

**TerraMind: An Evidence-Grounded Agentic Platform for Continuous Multi-Temporal Geospatial Change Intelligence.**

This repository is the runnable prototype. It turns repeated satellite observations of a Region of Interest (ROI) into
**persistent, provenance-linked Change Events**:

```
ROI + period ─► catalogue search (every observation) ─► de-duplication & quality ─► temporal sampling
            ─► cloud-masked index stack on a common grid ─► index time series ─► pairwise change
            ─► vector detections ─► Change Event association (create / update / merge / split) ─► report
```

It is a research prototype. Change categories are **spectral signals** (e.g. *vegetation-loss signal*), not verified
land-use classes or causes, and the evidence score is an **uncalibrated heuristic**, not an accuracy.

## What works in v0.4.0

| Area | Capability |
|---|---|
| ROI | Presets, bounding box, **draw polygon/rectangle on the map**, **GeoJSON upload**, saved ROIs, watchlist |
| Imagery | Microsoft Planetary Computer STAC: **Sentinel-2 L2A** (10 m) and **Landsat C2 L2** (30 m); all observations in the period (pagination, ≤500) |
| Second provider | **Copernicus Data Space Ecosystem** (official EU service, free account with any email): Sentinel-2 L2A search (public) and analysis (with your free S3 keys), full original product download (with your account), **Sentinel-1 GRD radar catalogue search** |
| Quality | Scene cloud filter, pixel masks (S2 SCL / Landsat QA_PIXEL), ROI coverage, duplicate/reprocessed item removal, same-day tile mosaicking, gap report |
| Radiometry | Sentinel-2 processing-baseline ≥04.00 **−1000 DN offset corrected** (v0.2 bug), Landsat scale/offset |
| Indices | NDVI, NDWI, MNDWI, NDBI — only where the sensor has the bands |
| Change | Consecutive / baseline / first-vs-last comparisons, signed loss/gain maps, season-gap warnings, polygonised detections |
| Detailed results view (v0.4.0) | Seven sections after every run: **Overview** (five headline numbers, short *key findings* computed from the results, time series), **Map** (image capture date with Prev/Next, natural / false colour / index layers, change since previous image or earlier date A, change outlines, **click-to-inspect** location details, **animated playback**), **Compare Dates** (side by side with EARLIER/LATER labels, swipe, difference map, change strength, change classes; image timeline showing used / skipped / not-selected images and empty quarters; several dates at once; *when did each place change?*), **Statistics**, **Area-wise Insights** (3 × 3 or 5 × 5 parts) , **Data Sources & Methods** and **Image Pairs**. Every map and chart has a legend table that follows the index, dates, change levels and colour scheme; tooltips explain NDVI/NDWI, cloud coverage and resolution |
| Multi-temporal maps | **Map timeline** with date slider (true/false colour, index maps, change since previous date) and a **"when did each place change?"** map (most recent / first change period, number of changes) with per-period charts |
| Comparison | **Any two dates side by side** on synchronised maps; decrease / increase / unchanged / not-comparable areas and %, median change, Δ histogram, **3 × 3 sector (region-wise) statistics and map**, all-index table, plain-language findings, JSON / GeoTIFF export |
| Events | Versioned schema (1.0), explicit spatial/temporal/category association, ambiguity flags, lifecycle, review, merge, split, hypotheses, evidence, audit history, SQLite storage |
| Context | Impact Observatory 10 m annual land cover (2017–2023) for ROI / event polygons; OSM road length via ohsome API v2 (needs free key) |
| Outputs | Map overlays, timelines, self-contained HTML report, run JSON, GeoJSON, GeoTIFF change mask |

See [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) for the exact implemented / partial / pending list and test log.

## Windows + Anaconda installation (exact steps)

1. Extract `TerraMind_MVP_v0.4.1.zip`, e.g. to `C:\Users\<you>\Documents\TerraMind_MVP`.
2. Open **Anaconda Prompt** (Start menu → Anaconda Prompt). Do not use PowerShell for the first setup.
3. Go to the folder:
   ```bat
   cd /d C:\Users\<you>\Documents\TerraMind_MVP
   ```
4. Create the environment (geospatial binaries from conda-forge, the rest from pip):
   ```bat
   conda env create -f environment.yml
   conda activate terramind
   ```
   If `environment.yml` fails on your network, or Windows **Smart App Control** blocks the conda-forge DLLs
   (`ImportError: DLL load failed ... An Application Control policy has blocked this file`), see the troubleshooting table.
   Manual alternative:
   ```bat
   conda create -n terramind -c conda-forge python=3.11 rasterio pyproj shapely -y
   conda activate terramind
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```
5. (Optional) copy the config template and fill only what you need:
   ```bat
   copy .env.example .env
   notepad .env
   ```
6. Run the tests (offline, about 10 s):
   ```bat
   python -m pytest -q
   ```
   Expected: `86 passed, 5 skipped` (the 5 skipped are opt-in live API tests).
7. Check live connectivity to Planetary Computer (needs internet):
   ```bat
   python scripts\check_stac.py
   ```
8. Start the dashboard:
   ```bat
   streamlit run app.py
   ```
   Your browser opens `http://localhost:8501`.

### Demo walkthrough (real imagery, ~5 minutes)

1. Sidebar: area = *Preset → Akurdi / Pimpri*, period 2022-01-01 → today, Sentinel-2 L2A, cloud ≤ 20 %.
2. **🛰️ Satellite Images** tab → *Search catalogue*. You see every acquisition date, cloud cover, ROI coverage, duplicates and data gaps.
3. Choose *Least cloudy per year* and restrict months to **Nov–Feb** (dry season) to reduce phenology effects; 4–6 observations.
4. **📈 Analysis & Comparison** → NDVI, threshold 0.20 → *Run multi-temporal analysis*. Then:
   - **📊 Overview**: the five headline numbers, *Key findings* and the change legend.
   - **🗺️ Map**: Prev / Next or pick an image capture date; switch natural / false colour / NDVI map; click a place for its values.
   - **🔀 Compare Dates**: earlier date (A) vs later date (B) side by side, swipe, difference map; *When did each place change?*
   - **📈 Statistics**, **🧭 Area-wise Insights**, **📚 Data Sources & Methods**, **📋 Image Pairs**.
5. **🧭 Detected Changes** → inspect events, timeline and association decisions; move one to *analyzing*, add a hypothesis, attach land-cover context.
6. **Reports** → download the HTML report (Print → Save as PDF if needed), run JSON and GeoJSON.

Command-line alternative (writes `outputs/<run_id>/report.html`):
```bat
python scripts\run_investigation.py --preset akurdi --start 2022-01-01 --end 2026-11-30 --strategy best_per_year --months 11 12 1 2 --max-obs 5
```

### Copernicus Data Space (second provider, free)

Catalogue search works immediately with no account. To analyse Copernicus pixels or download full products:

1. Register at <https://dataspace.copernicus.eu/> (any email, including a personal one).
2. Create S3 keys at <https://eodata-s3keysmanager.dataspace.copernicus.eu/> → *Add credentials* (the secret is shown once).
3. Put them in your local `.env` (never in a chat, email or commit):
   ```
   CDSE_S3_ACCESS_KEY=...
   CDSE_S3_SECRET_KEY=...
   CDSE_USERNAME=...        (only for full product downloads)
   CDSE_PASSWORD=...
   ```
4. Check, stage by stage (tells you exactly what is missing):
   ```bat
   python scripts\check_copernicus.py
   ```
5. In the dashboard choose *Sentinel-2 L2A via Copernicus Data Space* under **Satellite images** and use the normal
   workflow. The **🇪🇺 Copernicus** tab shows key status, Sentinel-1 radar scenes and product downloads.
   CLI: `python scripts\run_investigation.py --preset akurdi --sensor sentinel-2-l2a-cdse ...`

### Optional live API tests
```bat
set TERRAMIND_LIVE_TESTS=1
python -m pytest tests\live -v
```
ohsome live tests need `OHSOME_API_KEY`; Copernicus pixel/login tests need the `CDSE_*` values (public search runs without them).

### Troubleshooting

| Symptom | Fix |
|---|---|
| `conda activate` fails in PowerShell | Use Anaconda Prompt, or run `conda init powershell` once and reopen. |
| `DLL load failed ... Application Control policy has blocked this file` (Windows 11 Smart App Control) | Do not turn Smart App Control off. Inside the env, replace the blocked conda-forge builds with signed PyPI wheels: `pip install --force-reinstall rasterio==1.4.4 shapely==2.2.0 pyproj==3.7.2 pandas==2.2.3 matplotlib==3.9.4 numpy==2.2.6 Pillow==12.3.0` then `pip install -r requirements.txt`. Verified on a Windows 11 laptop on 4 Dec 2026. |
| `ImportError: DLL load failed` for rasterio/pyproj | Recreate the env; install rasterio/pyproj/shapely from **conda-forge** before `pip install -r requirements.txt`; never mix `pip install rasterio` into a conda env that already has GDAL. |
| `Catalogue search failed` / SSL / timeout | Check internet/proxy/firewall to `planetarycomputer.microsoft.com` and `*.blob.core.windows.net`. Corporate proxies may need `set HTTPS_PROXY=...`. |
| Analysis is slow | Use a smaller ROI, fewer observations, or a 20/30 m analysis cell. Each observation reads 5–7 COG windows. |
| `Fewer than two observations had enough clear pixels` | Raise the cloud limit, lower *Min clear fraction*, change months. |
| Map overlays look misplaced | Overlays are reprojected to Web Mercator; if the basemap is missing, check internet access to OSM/Esri tiles. |
| *Run multi-temporal analysis* is disabled with a "search again" warning | The ROI, dates, source or cloud limit changed after the last catalogue search. Search again in **🛰️ Satellite Images** (observations from one source cannot be analysed with another). |
| ohsome: `requires an API key` | Create a free key at https://account.heigit.org/ and set `OHSOME_API_KEY` in `.env`. |
| Copernicus: `needs free S3 keys` | Add `CDSE_S3_ACCESS_KEY` / `CDSE_S3_SECRET_KEY` to `.env` and restart. HTTP 403 on reads: keys expired (set a longer expiry in the key manager) or quota reached. |
| Copernicus login HTTP 401 `invalid_grant` | Wrong `CDSE_USERNAME`/`CDSE_PASSWORD`, or two-factor login is on: use `check_copernicus.py --totp` / the 2FA field in the app. |

## Repository map

```
app.py                         Streamlit dashboard (8 tabs, rendered lazily; results view has 7 sections)
terramind/
  config.py                    typed settings from env/.env (no secrets stored)
  models.py                    provider-independent Observation / ROI
  geo.py                       ROI validation, area, IoU, distances, CRS
  sensors.py                   sensor profiles: bands, scaling, masks, indices
  stac_service.py              STAC search (any provider), dedup, sampling, gaps
  copernicus_service.py        Copernicus Data Space: STAC, S3 pixel access, login, product download, Sentinel-1 search
  raster_analysis.py           grid, COG window reads, masks, indices, comparisons
  change_analysis.py           sequence loading, time series, pairs, detections
  comparison.py                two-date comparison (classes, sectors, findings) and per-pixel change timeline
  event_engine.py              Change Event Engine (association, lifecycle, merge/split)
  event_store.py               SQLite persistence (events, history, ROIs, runs; v0.2 table kept)
  workflow.py                  end-to-end investigation used by app + CLI
  landcover_service.py         io-lulc annual land-cover context
  ohsome_service.py            OSM history statistics (ohsome API v2)
  results_view.py              detailed results view (overview, map, compare dates, statistics, area-wise, methods, pairs)
  legends.py                   dynamic legend tables, index explanations and tooltips
  visualization.py, reporting.py
scripts/                       check_stac.py, check_copernicus.py, run_investigation.py
tests/                         86 offline tests + tests/live (opt-in)
docs/                          architecture, data sources, API integration, status, roadmap, evaluation, security, handbook PDF
```

## Documentation

`docs/PROJECT_BRIEF.md` · `docs/ARCHITECTURE.md` · `docs/DATA_SOURCES.md` · `docs/API_INTEGRATION.md` ·
`docs/IMPLEMENTATION_STATUS.md` · `docs/ROADMAP.md` · `docs/EVALUATION_PLAN.md` · `docs/SECURITY.md` ·
`docs/AI_EXTENSION_PROTOCOL.md` · `AI_HANDOFF.md` · `CHANGELOG.md` · `docs/TerraMind_Implementation_Handbook_v0.4.pdf`

## Attribution

Sentinel-2: contains modified Copernicus Sentinel data. Landsat: courtesy of the U.S. Geological Survey.
Land cover: Impact Observatory, Microsoft and Esri, CC-BY-4.0. OSM: © OpenStreetMap contributors (ODbL).
Catalogue and access via Microsoft Planetary Computer and the Copernicus Data Space Ecosystem.
