# Modules

Where to find things in the code. The [architecture](ARCHITECTURE.md) explains how the parts work together, and the [API reference](../api/API_REFERENCE.md) lists every route.

## `terramind`: analysis core

This package has no web code. It can be used from scripts, for example `scripts/run_investigation.py`.

### Image sources

| Module | Task |
|---|---|
| `aws_service.py` | Sentinel-2 L2A from the AWS Open Data bucket `sentinel-cogs` (Element 84 Earth Search archive). |
| `sar_service.py` | Sentinel-1 GRD radar: scene discovery, calibration and geocoding from the public AWS bucket `sentinel-s1-l1c`. |
| `stac_service.py` | Search optical observations in the public Microsoft Planetary Computer STAC catalog. |
| `copernicus_service.py` | Copernicus Data Space Ecosystem (CDSE): the second open satellite-data provider. |
| `landcover_service.py` | Reads the yearly 10 m land-cover maps (Impact Observatory, Esri). |
| `sensors.py` | Sensor profiles: band roles, radiometric scaling, masking and supported indices. |

### Reading and comparing

| Module | Task |
|---|---|
| `workflow.py` | One complete analysis from image search to stored events. Used by the job handlers and `scripts/run_investigation.py`. |
| `raster_analysis.py` | Read, align and compare optical satellite bands for an ROI. |
| `change_analysis.py` | Loads the sequence of images, computes index time series, compares consecutive dates and outlines changed patches. |
| `comparison.py` | Detailed comparison of two dates and "when did it change" summaries. |
| `detectors.py` | Runs the network and radar detectors on the same grid and dates as the index detector. |
| `learned_change.py` | Runs the shipped building networks on two Sentinel-2 images. |
| `learned_model.py` | PyTorch definition of the Siamese U-Net, used for training only. |
| `sar_analysis.py` | Radar change between two Sentinel-1 composites of the same orbit track. |
| `mask_detections.py` | Turns a change mask of the network or radar into the common detection record. |
| `landcover_transition.py` | Which land-cover class turned into which between two years. |
| `tiling.py` | Splits large areas into tiles and skips open sea. |
| `scan.py` | Which part of an area was scanned with the needed methods, which part is missing, and how long it takes. |
| `riverbed.py` | Marks detections that lie in a river bed or on a shore, with the yearly land-cover maps. |
| `overview.py` | The short answer for an area: counted sentences, places to look at first, what belongs together, what was not scanned. No language model. |
| `geo.py` | Area geometry: validation, size, choice of projection, transformations. |

### Change Events

| Module | Task |
|---|---|
| `event_engine.py` | Links detections to events and applies create, update, merge, split, lifecycle and review operations. See [CHANGE_EVENT.md](CHANGE_EVENT.md). |
| `event_store.py` | SQLite persistence for Change Events, event history, saved ROIs (watchlist) and analysis runs. |
| `event_history.py` | Longer image history for one event, used by its forecast. |
| `intelligence.py` | Event index, priority, relations, similar events and exact questions. |
| `migrations.py` | Numbered database migrations, one transaction each. |
| `models.py` | Data classes that do not depend on the image provider. |

### Forecast and prediction

| Module | Task |
|---|---|
| `forecasting.py` | Forecast for one Change Event: how its spectral signal and its affected area may develop. |
| `growth_prediction.py` | Built-up land in coming years: how much, and where most likely. |
| `growth_job.py` | Turn `growth_prediction.predict_region` into a stored result: amounts, map layers (GeoTIFF arrays) and plain statements. |
| `landcover_forecast.py` | How much land each cover class will hold in the coming years: trees, crops, water, built-up and so on. |

### Search, AI text and agent

| Module | Task |
|---|---|
| `llm.py` | Client for the local language and embedding models (llama.cpp `llama-server`, OpenAI-compatible). |
| `rag.py` | Search over events, analyses, predictions, method notes and user documents. |
| `evidence.py` | Collects the evidence items of one Change Event or area from the database (and, on request, yearly land cover). |
| `grounding.py` | Checks each AI sentence against its numbered evidence, by rule. |
| `explain.py` | Plain-language explanation of one Change Event, written by the local language model from numbered evidence and then checked. |
| `planner.py` | Turns a sentence into steps that GeoPulse can really carry out. |
| `investigator.py` | Investigation agent: the language model picks the next check from a fixed list, never free code. |

### Monitoring, reports and accounts

| Module | Task |
|---|---|
| `monitoring.py` | Scheduled monitoring: stored areas, due-time claims, run history and notifications. |
| `automation.py` | Suggestions and alert texts, by plain rules on stored numbers. |
| `area_report.py` | Report on one area: what changed, when, how sure it is, with real pictures, and what may come next. |
| `reporting.py` | HTML report and JSON files of one analysis. |
| `accounts.py` | Users, sessions, roles, audit log. |
| `config.py` | Settings from environment variables and `.env`. |

### Maps and places

| Module | Task |
|---|---|
| `maptiles.py` | Change events as map tiles (Mapbox Vector Tile format), so that a map of the world stays quick with any number of events. |
| `imagery.py` | Real satellite pictures for the map: before and after an event, or any place near a chosen date. |
| `gazetteer.py` | Place search: offline list first, optional online search. |
| `place_names.py` | Optional place names for clicked map locations via OpenStreetMap Nominatim (reverse geocoding). |
| `ohsome_service.py` | OpenStreetMap history statistics via the ohsome API v2 (HeiGIT). |
| `visualization.py` | Rendering helpers: PNG encoding, map overlays (warped to Web Mercator) and charts. |
| `legends.py` | Compact legends, index explanations and tooltip texts for the dashboard. |

### Older dashboard

| Module | Task |
|---|---|
| `results_view.py` | Results page of the Streamlit dashboard `app.py`. |

## `terramind_api`: web service

| Module | Task |
|---|---|
| `main.py` | Creates the application; routes for areas, images, analyses, events and exports. |
| `platform.py` | Routes for sign-in, places, large areas, predictions, monitoring, AI, reports and system health. |
| `explore.py` | API of the map workspace: map tiles, exact event questions, one event with its connections, ranking weights. |
| `actions.py` | One-step actions on an area, with settings that suit most places. |
| `assistant.py` | Assistant: a sentence becomes steps, each step runs a real tool, and the reply is built from its result. |
| `auth.py` | Sign-in for the API: an HttpOnly cookie for the browser (so map images and downloads work) or a bearer token for scripts. |
| `schemas.py` | Pydantic request/response models (also the source of the OpenAPI document at /api/docs). |
| `catalog.py` | Static descriptions served by GET /api/meta: presets, analysis types, sensors, indices, enumerations. |
| `jobs.py` | Job queue in the database: claim, progress, cancel, retry. |
| `handlers.py` | What each background job kind does (the queue itself is in jobs.py). |
| `worker.py` | Background worker: runs queued jobs and starts due monitoring checks. |
| `landcover_job.py` | Job and stored outputs of a land-cover comparison. |
| `results.py` | Turn an in-memory `run_investigation()` result into stored, servable outputs. |
| `storage.py` | File storage for investigation outputs (rasters stay on disk; the API only returns metadata and URLs). |
| `report_v2.py` | Report of one analysis, second layout. |
| `errors.py` | Consistent, understandable error responses. |

## `frontend/src`: web application

| Folder | Task |
|---|---|
| `app/` | Routes. Each file only opens a view. |
| `views/` | One component per page: map workspace, analysis, event, predictions, monitoring, reports, advanced tools |
| `components/` | Shared parts: maps, charts, navigation, forms |
| `lib/` | API client, types, number and date formats, glossary, export descriptions |

## Other folders

| Folder | Task |
|---|---|
| `experiments/platform/` | Tests of the application's detectors, linking, forecasts, search and speed |
| `experiments/linking_study/` | The linking study, with its own networks, link models and tests |
| `scripts/` | `run_investigation.py` (analysis from the command line), `backup.py`, `generate_reference_docs.py`, provider checks |
| `deploy/` | Server set-up, model download with checksums, Caddy and llama.cpp containers |
