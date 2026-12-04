# Feature parity: Streamlit app (v0.4.1) → redesigned app

Every function of the Streamlit app and where it lives in the redesigned app (React + Cesium frontend over the FastAPI adapter).
The Streamlit app is unchanged and still runs. "Test" names the automated check; "live" means verified on the laptop with real
Sentinel-2 data for Akurdi (4 Dec 2026). All analysis runs in Python (`terramind/`); the frontend only displays API output.

| Streamlit | Redesigned app | API | Test |
|---|---|---|---|
| **Area & Map** | | | |
| Preset areas | Area & Map › Study areas (from `config/study_areas.json`; status from the database) | `GET /study-areas` | test_meta_endpoints, e2e step 2 |
| Bounding box | Area & Map › Custom area › Bounding box | `POST /search` (`area.bbox` / geometry) | e2e step 3 |
| Draw on map | Rectangle / Polygon drawing on the globe | – (geometry sent with search) | manual |
| Upload GeoJSON | Area & Map › GeoJSON | – | units (geometryFromGeoJSON) |
| Saved area | Area & Map › Saved areas | `GET /rois` | test_rois |
| Satellite basemap toggle (Esri) | Map layers › Basemap (OSM default, Esri imagery, Cesium ion if a token is set) | – | manual |
| Download area (GeoJSON) | Selected Area › GeoJSON | – | manual |
| Save area / watchlist | Save area / Save + watch | `POST /rois` | test_rois |
| Check watchlist | Saved areas › Check watched areas | `POST /rois/watchlist/check` | – (network) |
| Place search (new, Nominatim) | Top bar search; says when a place is not analysed | `GET /geocode/search` | manual (low volume) |
| **Satellite Images** | | | |
| Dates, data source, max cloud | Satellite Images › Search the catalogue | `GET /sensors`, `POST /search` | test_search_and_selection, live |
| Duplicates removed, gaps per quarter | Images summary, removed list | `POST /search` | test_search_and_selection, live |
| Selection strategy, season months, max images | Choose dates | `POST /search/{sid}/select` | test_search_and_selection, live |
| Override chosen images | Image list checkboxes / chart click | – | e2e step 5–6 |
| Image detail | Expandable image row (all metadata, provider preview) | `POST /search` | manual |
| Stale-search guard | Search settings changed → analyse disabled | – | units (store guards) |
| **Analysis & Comparison** | | | |
| Run multi-temporal analysis with progress | Analyse N images (background job, real progress, dedup) | `POST /runs`, `GET /runs/{id}` | test_run_job_progress_dedup_and_eviction, e2e 7, live |
| Failed run explained | Run status | `GET /runs/{id}` | test_failed_run_is_reported |
| Overview metrics | Results panel | `GET /runs/{id}/compare` | test_compare_inspect_timeline_regions_parity, live parity |
| Key findings | Results › Key Findings | `compare.key_insights`, `findings` | same |
| Map: natural / false colour / index map | Map layers › Satellite image | `GET /runs/{id}/layers/{kind}.png` | test_layers_are_backend_rasters_with_correct_bounds, test_scene_image_matches_streamlit_choice |
| Change since previous / classes / difference / intensity | Map layers › Change layer | same | same, e2e 12 |
| Inspect a point (+ place name) | Map layers › Read values at a point → Point details | `GET /runs/{id}/inspect` | test_compare_inspect_timeline_regions_parity |
| Timeline playback, animation GIF | Bottom timeline (play/step); Reports › Animation | `GET /runs/{id}/animation.gif` | test_exports |
| Compare two dates (A/B, index, thresholds, moderate, palette, show stable) | Analysis › Compare Dates | `GET /runs/{id}/compare` | parity tests |
| Swipe / side-by-side | Map view › Swipe / Side by side | layers | e2e 13 |
| Compare several dates | Analysis › Compare several dates | layers + compare | e2e |
| When did each place change / change count | Change layer › When it last/first changed, How often | `GET /runs/{id}/timeline` | parity tests |
| Statistics (classes, per period, all indices, patches) | Results › Statistics | compare, timeline | parity tests |
| Area-wise insights (3×3 / 5×5, metric, region detail) | Results › Regions | `GET /runs/{id}/regions`, compare | parity tests |
| Change outlines | Map layers › Change outlines | `compare.boundaries` | parity tests |
| Data sources & methods | Results › Data sources & methods | `GET /runs/{id}/methods` | test_methods_section |
| Image pairs (before/after/Δ, detections, mask GeoTIFF, detections GeoJSON) | Analysis › Image pairs used for detection | `/runs/{id}/pairs/{i}/…` | test_pair_inspection_endpoints, e2e |
| **Detected Changes** | | | |
| Change register (filters, map) | Detected Changes table + events on the globe (category colours from results_view.py) | `GET /events`, `GET /legends` | test_event_actions |
| Lifecycle transition, review, explanation, merge, split | Event detail (with reviewer name) | `POST /events/{id}/…` | test_event_actions |
| Land-cover evidence | Attach land-cover evidence | `POST /events/{id}/evidence/landcover` | – (network) |
| History | Event › History | `GET /events/{id}/history` | test_event_actions |
| **Context** | | | |
| Land-cover comparison | Context › Land cover | `POST /context/landcover` | – (network) |
| Road length series (ohsome, needs key) | Context › Mapped roads (412 with explanation if no key) | `POST /context/roads` | test_ohsome_without_key_is_explained |
| **Copernicus** | | | |
| Credential status, registration links | Copernicus › Connection (never shows values) | `GET /copernicus/status` | – |
| Sentinel-1 search | Copernicus › Sentinel-1 | `POST /copernicus/s1-search` | – (network) |
| Product size, download with 2FA | Copernicus › Download | `GET /copernicus/product`, `POST /copernicus/download` | – (needs account) |
| **Reports** | | | |
| HTML report, run JSON, events GeoJSON, classes GeoTIFF, regions CSV, outlines, statistics JSON | Reports | `/runs/{id}/export/…` | test_exports, e2e 15, live |
| Legacy register CSV, all events | Reports › All stored change events | `/events/export/…` | test_event_actions |
| **Settings & Status** | | | |
| Provider status table (Bhoonidhi removed) | Settings & Status › Data sources | `GET /status` | test_meta_endpoints, guard test |
| Image-pair fallback (with warning) | Settings & Status › Image pair tool | `POST /tools/image-pair` | test_image_pair_fallback |

Known differences: the Streamlit map uses Folium (Web Mercator overlays); the new globe uses Cesium with overlays warped to
WGS84 by the API (nearest resampling, same colours). Completed runs live in API memory (LRU, size `TERRAMIND_RUN_CACHE_SIZE`);
an API restart requires re-running, exactly as a Streamlit session restart does. Stored events and runs persist in the
redesign database copy.
