# GeoPulse API reference (version 1.7.0)

Generated from the FastAPI OpenAPI schema (`python scripts/generate_reference_docs.py`). The live, interactive version is served by the backend at **`/api/docs`** (Swagger UI) and the raw schema at `/api/openapi.json`.

## Conventions

- Base URL: the backend origin, e.g. `http://localhost:8000`. All paths start with `/api/`.
- JSON in, JSON out, UTF-8. Dates are ISO `YYYY-MM-DD` (acquisition dates, UTC). Coordinates are WGS84 longitude, latitude.
- Geometry inputs accept either `geometry` (GeoJSON Polygon / MultiPolygon / Feature / FeatureCollection) **or** `bbox` `[west, south, east, north]`.
- Raster results are never returned as JSON: maps are PNG layers (`/layers/{file}`) with their WGS84 corner coordinates, and data rasters are GeoTIFF exports (`/exports/{file}`).
- Long work runs as a **job**: `POST /api/investigations` answers `202` with a job; poll `GET /api/investigations/{id}` until `status` is `succeeded` or `failed` (`queued → running → succeeded | failed`; `interrupted` if the backend restarted).
- Every path except `/api/health` and sign-in needs a session: `POST /api/auth/login` with `username` and `password` sets a cookie. Viewers can read; analysts can start jobs and edit; admins can manage users.
- Lists are paginated with `page` (from 1) and `page_size`, and return `{items, total, page, page_size}`.
- Every error has the same shape and an HTTP status that matches it:

```json
{"error": {"code": "insufficient_clear_imagery", "message": "Plain-language explanation.",
           "hint": "What to change and try again.", "detail": "Technical detail for diagnostics."}}
```

| Code | HTTP | Meaning |
|---|---|---|
| `invalid_input` | 400 (422 for schema validation) | Some of the investigation settings are not valid. |
| `not_found` | 404 | The requested item does not exist. |
| `insufficient_observations` | job error | Not enough satellite images were found for this area and period. |
| `insufficient_clear_imagery` | job error | The images found were too cloudy over this area to compare. |
| `no_observations` | 404 | The catalogue returned no images for this area and period. |
| `source_mismatch` | job error | The selected images come from a different data source than the one chosen for analysis. |
| `authentication` | 400/502 | The data source refused access. |
| `provider_unreachable` | 502 | The satellite data service could not be reached. |
| `processing_failed` | 500 | The analysis stopped because of an unexpected processing error. |
| `disk_full` | job error | The server has too little free disk space, so the work was stopped to protect what is stored. |
| `database_away` | job error | The database did not answer. |
| `unsupported_provider` | 400 | This data source is not supported for this action. |
| `conflict` | 409 | This action is not allowed in the event's current state. |
| `landcover_unavailable` | job error | The land-cover maps needed for this comparison are not available for this area or period. |
| `sign_in_required` | job error | Sign in to use GeoPulse. |
| `sign_in_failed` | job error | The user name or password is wrong. |
| `forbidden` | job error | Your account is not allowed to do this. |
| `ai_offline` | job error | The AI model is not running on this server. |
| `no_project` | job error | You have no project yet. |
| `rate_limited` | job error | Too many requests in a short time. |
| `method_not_allowed` | job error | This address does not support this action. |
| `busy` | 429 | The backend is already running the maximum number of analyses. |

Errors inside a job (e.g. not enough clear images) are stored on the job (`error`) instead of being returned as an HTTP error, because the request that started the job has already been answered.

## System

### `GET /api/health`

Public liveness check; paths and job ids are only shown to signed-in users.

Responses: `200`

### `GET /api/health/ready`

Readiness: the database takes writes and the data folder can be written. 503 when one of them fails.

Responses: `200`

### `GET /api/meta`

Everything the frontend needs to build forms: presets, analysis types, data sources, indices, defaults, enums.

Responses: `200`

### `GET /api/providers/status`

Providers Status

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `check` | query | boolean | no | Also probe each catalogue over the network (≈5 s timeout each). Default `False`. |

Responses: `200`, `422`

### `GET /api/activity`

One small answer for the frame of the app, asked again every few seconds: work in progress, news, and checks that wait for a person.

Responses: `200`

### `GET /api/search`

Looks in the open project for changes, areas, analyses and reports, and in the offline list for places.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `q` | query | string | yes |  |
| `limit` | query | integer | no | Default `5`. (minimum 1, maximum 20) |

Responses: `200`, `422`

### `GET /api/admin/storage`

Files that belong to nothing and analyses whose files are missing. Only looks.

Responses: `200`

### `POST /api/admin/storage/clean`

Moves files that belong to nothing to the trash folder on the server, where they stay for the days named in /admin/storage.

Responses: `200`

### `GET /api/admin/errors`

Unexpected errors since the database was created (the last 500).

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `50`. (minimum 1, maximum 500) |

Responses: `200`, `422`

### `GET /api/jobs`

Jobs

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `kind` | query | string | null | no |  |
| `limit` | query | integer | no | Default `50`. (minimum 1, maximum 200) |
| `offset` | query | integer | no | Default `0`. (minimum 0) |

Responses: `200`, `422`

### `GET /api/jobs/{job_id}`

Job

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `job_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/jobs/{job_id}/cancel`

Cancel

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `job_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/admin/index`

Rebuild Index

Responses: `202`

### `GET /api/system/status`

Live state of every part. Each value is measured, not assumed: the file check of the database at most every five minutes, the rest now.

Responses: `200`

### `GET /api/admin/health`

For the administrator: what needs attention now, every server and worker, the work of the last hours, and failures by where they come from.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `hours` | query | integer | no | Default `24`. (minimum 1, maximum 720) |

Responses: `200`, `422`

### `GET /api/admin/services`

Whether the satellite archives answer this server. Asked at most once a minute.

Responses: `200`

## Rois

### `POST /api/geometry/validate`

Normalise a GeoJSON upload or bounding box into one WGS84 Polygon/MultiPolygon and describe it.

Request body (application/json): `GeometryIn`

Responses: `200`, `422`

### `GET /api/rois`

List Rois

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `watch_only` | query | boolean | no | Default `False`. |

Responses: `200`, `422`

### `POST /api/rois`

Create Roi

Request body (application/json): `RoiCreate`

Responses: `201`, `422`

### `GET /api/rois/{roi_id}`

Get Roi

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `roi_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/rois/{roi_id}/check`

Watchlist: ask the catalogue for acquisitions newer than the last one seen (one manual look; scheduled checks are under /api/monitors).

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `roi_id` | path | string | yes |  |

Responses: `200`, `422`

## Observations

### `POST /api/observations/search`

Catalogue search (synchronous, typically 2–20 s). Returns every unique observation, removed duplicates, quarters
without data and the automatic selection for the chosen strategy. The result is cached under `search_id` so an
investigation can reuse exactly these observations.

Request body (application/json): `SearchRequest`

Responses: `200`, `422`

## Investigations

### `POST /api/investigations`

Start an asynchronous investigation. Poll GET /api/investigations/{id} until status is succeeded or failed.

Request body (application/json): `InvestigationCreate`

Responses: `202`, `422`

### `GET /api/investigations`

List Investigations

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `page` | query | integer | no | Default `1`. (minimum 1) |
| `page_size` | query | integer | no | Default `20`. (minimum 1, maximum 100) |

Responses: `200`, `422`

### `GET /api/investigations/{inv_id}`

Get Investigation

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `inv_id` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/investigations/{inv_id}/observations`

Investigation Observations

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `inv_id` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/investigations/{inv_id}/results`

Full results manifest: overview, data quality, headline (first vs last) comparison with classes, sectors,
histogram and change outlines, change history, time series, pairs, events of this run, layer URLs and exports.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `inv_id` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/investigations/{inv_id}/compare`

Advanced: compare any two processed dates (labels from `scenes[].label`) with any index/threshold.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `inv_id` | path | string | yes |  |
| `before` | query | string | yes |  |
| `after` | query | string | yes |  |
| `index` | query | string | null | no |  |
| `threshold` | query | number | null | no |  |
| `moderate_threshold` | query | number | null | no |  |
| `sectors` | query | integer | no | Default `3`. (minimum 2, maximum 5) |
| `palette` | query | string | null | no |  |

Responses: `200`, `422`

### `GET /api/investigations/{inv_id}/history`

Advanced: 'when did each place change?' recomputed for any index/threshold/sector grid.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `inv_id` | path | string | yes |  |
| `index` | query | string | null | no |  |
| `threshold` | query | number | null | no |  |
| `sectors` | query | integer | no | Default `3`. (minimum 2, maximum 5) |

Responses: `200`, `422`

### `GET /api/investigations/{inv_id}/inspect`

Pixel inspection: every index on every processed date at one location (from the run's own rasters).

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `inv_id` | path | string | yes |  |
| `lat` | query | number | yes | (minimum -90, maximum 90) |
| `lon` | query | number | yes | (minimum -180, maximum 180) |
| `before` | query | string | null | no |  |
| `after` | query | string | null | no |  |
| `index` | query | string | null | no |  |
| `threshold` | query | number | null | no |  |
| `moderate_threshold` | query | number | null | no |  |

Responses: `200`, `422`

### `GET /api/investigations/{inv_id}/layers/{name}`

Layer

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `inv_id` | path | string | yes |  |
| `name` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/analyses`

Single analyses and scans of large areas in one list: what was looked at, how, how long it took and what came out. The parts of a scan are counted, not listed.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `state` | query | string | null | no |  |
| `q` | query | string | null | no |  |
| `page` | query | integer | no | Default `1`. (minimum 1) |
| `page_size` | query | integer | no | Default `20`. (minimum 1, maximum 100) |

Responses: `200`, `422`

## Reports

### `GET /api/investigations/{inv_id}/exports/{name}`

Export File

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `inv_id` | path | string | yes |  |
| `name` | path | string | yes |  |
| `download` | query | boolean | no | Default `True`. |

Responses: `200`, `422`

### `GET /api/reports/{inv_id}`

Self-contained HTML report of an investigation (images embedded). Print → Save as PDF for a PDF copy.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `inv_id` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/regions/summary`

Region dashboard: for every area name, the latest succeeded investigation of each analysis type and data source.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `500`. (minimum 1, maximum 5000) |

Responses: `200`, `422`

### `GET /api/runs`

Runs

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `50`. (minimum 1, maximum 500) |

Responses: `200`, `422`

## Events

### `GET /api/events/legacy`

v0.2 change register (table `change_events`), kept readable for backward compatibility.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `500`. (minimum 1, maximum 5000) |

Responses: `200`, `422`

### `GET /api/insights`

The places that deserve a look, most important first, each with its evidence, its reliability, other explanations and the reasons for its rank.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `show` | query | string | no | Default `open`. |
| `region` | query | string | null | no | Name of an analysed area. The tiles of a large area count as one. |
| `family` | query | array of string | null | no |  |
| `start` | query | string | null | no |  |
| `end` | query | string | null | no |  |
| `limit` | query | integer | no | Default `5`. (minimum 1, maximum 25) |
| `offset` | query | integer | no | Default `0`. (minimum 0, maximum 5000) |

Responses: `200`, `422`

### `GET /api/events/{event_id}/insight`

Insight

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/people`

People

Responses: `200`

### `PUT /api/events/{event_id}/decision`

Puts a change aside, takes that back, or asks a person to look at it. The review of the change itself is not touched.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |

Request body (application/json): `Decision`

Responses: `200`, `422`

### `GET /api/events`

List Events

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `q` | query | string | null | no |  |
| `region` | query | string | null | no | Name of an analysed area. The tiles of a large area count as one. |
| `roi_id` | query | string | null | no |  |
| `state` | query | string | null | no |  |
| `category` | query | string | null | no | One or more, separated by commas |
| `family` | query | string | null | no | building, vegetation, water or radar; one or more, separated by commas |
| `review_status` | query | string | null | no |  |
| `run_id` | query | string | null | no |  |
| `include_resolved` | query | boolean | no | Default `True`. |
| `include_rejected` | query | boolean | no | Default `True`. |
| `level` | query | string | null | no |  |
| `show` | query | string | null | no |  |
| `start` | query | string | null | no |  |
| `end` | query | string | null | no |  |
| `min_area` | query | number | null | no |  |
| `max_area` | query | number | null | no |  |
| `sort` | query | string | no | Default `newest`. |
| `page` | query | integer | no | Default `1`. (minimum 1, maximum 1000000) |
| `page_size` | query | integer | no | Default `25`. (minimum 1, maximum 500) |

Responses: `200`, `422`

### `GET /api/events/export/{kind}`

The same filters as the list. JSON includes the full history of every event.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `kind` | path | string | yes |  |
| `q` | query | string | null | no |  |
| `region` | query | string | null | no | Name of an analysed area. The tiles of a large area count as one. |
| `roi_id` | query | string | null | no |  |
| `state` | query | string | null | no |  |
| `category` | query | string | null | no |  |
| `family` | query | string | null | no |  |
| `review_status` | query | string | null | no |  |
| `include_resolved` | query | boolean | no | Default `True`. |
| `include_rejected` | query | boolean | no | Default `True`. |
| `level` | query | string | null | no |  |
| `show` | query | string | null | no |  |
| `start` | query | string | null | no |  |
| `end` | query | string | null | no |  |
| `min_area` | query | number | null | no |  |
| `max_area` | query | number | null | no |  |

Responses: `200`, `422`

### `GET /api/overview`

Totals, kinds, years, areas, recent changes, checks, analyses and predictions of the active project, counted now.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `region` | query | string | null | no | Name of an analysed area. The tiles of a large area count as one. |
| `family` | query | array of string | null | no |  |
| `start` | query | string | null | no |  |
| `end` | query | string | null | no |  |

Responses: `200`, `422`

### `GET /api/events/{event_id}`

Get Event

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |

Responses: `200`, `422`

### `PATCH /api/events/{event_id}`

Lifecycle transition, review status, note and/or hypothesis, applied through `event_engine` (logged in history).

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |

Request body (application/json): `EventPatch`

Responses: `200`, `422`

### `POST /api/events/{event_id}/merge`

Merge Event

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |

Request body (application/json): `MergeRequest`

Responses: `200`, `422`

### `POST /api/events/{event_id}/split`

Split Event

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |

Request body (application/json): `SplitRequest`

Responses: `200`, `422`

### `POST /api/events/{event_id}/evidence/landcover`

Attach Impact Observatory land-cover composition (context, not ground truth) for the event's first and last year.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |
| `actor` | query | string | no | Default `analyst`. |

Responses: `200`, `422`

### `POST /api/events/find`

Events within a distance, an outline or a box, in a period, by kind and rank, with totals and the count per year.

Request body (application/json): `Find`

Responses: `200`, `422`

### `POST /api/events/overview`

What matters in an area: what changed, why it matters, how sure this is and what to do next. Counted from stored changes, without the AI model.

Request body (application/json): `Overview`

Responses: `200`, `422`

### `POST /api/events/sites`

The most important sites: nearby events read as one place, with a headline, the confidence and its reasons, and a hint what to do next.

Request body (application/json): `FindSites`

Responses: `200`, `422`

### `GET /api/events/{event_id}/profile`

Rank with its parts, course over time, connected and similar events, reports that name the event.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/events/{event_id}/images`

The dates an event can be looked at, with the picture frame. `sensor` switches between optical and radar.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |
| `sensor` | query | string | null | no |  |

Responses: `200`, `422`

### `GET /api/events/{event_id}/image`

Event Image

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |
| `sensor` | query | string | yes |  |
| `date` | query | string | yes |  |
| `small` | query | boolean | no | Default `False`. |

Responses: `200`, `422`

### `GET /api/settings/priority`

Get Weights

Responses: `200`

### `PUT /api/admin/priority`

Changes how events are ranked, for everybody. The priority of all events is calculated again.

Request body (application/json): `Weights`

Responses: `200`, `422`

## Places

### `GET /api/areas`

Names of the scanned areas, for lists to choose from. The tiles of a large area count as one. With `name`, that area with its exact outline.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `name` | query | string | null | no |  |

Responses: `200`, `422`

### `GET /api/places/search`

Places

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `q` | query | string | yes |  |
| `limit` | query | integer | no | Default `8`. (minimum 1, maximum 30) |

Responses: `200`, `422`

### `GET /api/places/reverse`

Place Reverse

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `lat` | query | number | yes | (minimum -90, maximum 90) |
| `lon` | query | number | yes | (minimum -180, maximum 180) |

Responses: `200`, `422`

### `GET /api/places/{place_id}`

Place

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `place_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/large-areas/plan`

How many tiles an area needs, before anything is started.

Request body (application/json): `TilePlan`

Responses: `200`, `422`

### `POST /api/large-areas`

Start Large

Request body (application/json): `LargeArea`

Responses: `202`, `422`

### `GET /api/large-areas`

List Large

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `50`. (minimum 1, maximum 200) |

Responses: `200`, `422`

### `GET /api/large-areas/{job_id}`

Get Large

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `job_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/large-areas/{job_id}/retry`

Runs only the parts that ended without a result. Finished parts and their pictures on disk are used again.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `job_id` | path | string | yes |  |

Responses: `202`, `422`

## Map

### `GET /api/map/outlines`

Outlines of the most important changes in a view, to draw over a picture. `total` says how many there are.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `bbox` | query | string | yes |  |
| `start` | query | string | null | no |  |
| `end` | query | string | null | no |  |
| `limit` | query | integer | no | Default `200`. (minimum 1, maximum 400) |

Responses: `200`, `422`

### `GET /api/map/events/{z}/{x}/{y}`

Mapbox Vector Tile. Layer `events` holds points (`n` events each), layer `outlines` the shapes from zoom 13 on.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `z` | path | integer | yes |  |
| `x` | path | integer | yes |  |
| `y` | path | integer | yes |  |
| `family` | query | array of string | null | no |  |
| `start` | query | string | null | no |  |
| `end` | query | string | null | no |  |
| `min_priority` | query | number | null | no |  |
| `min_detectors` | query | integer | null | no |  |
| `repeated` | query | boolean | no | Default `False`. |
| `sure` | query | boolean | no | Default `False`. |
| `run_id` | query | string | null | no |  |

Responses: `200`, `422`

### `GET /api/map/picture`

The clearest Sentinel-2 image of any view up to 60 km wide near a date. No analysis is needed.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `bbox` | query | string | yes |  |
| `date` | query | string | yes |  |

Responses: `200`, `422`

### `GET /api/map/picture.jpg`

Picture File

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `bbox` | query | string | yes |  |
| `date` | query | string | yes |  |

Responses: `200`, `422`

## Context

### `POST /api/context/landcover`

Context Landcover

Request body (application/json): `LandcoverRequest`

Responses: `200`, `422`

### `POST /api/context/osm-roads`

Context Osm

Request body (application/json): `OsmRequest`

Responses: `200`, `422`

## Copernicus

### `GET /api/copernicus/status`

Copernicus Status

Responses: `200`

### `POST /api/copernicus/sentinel1/search`

Sentinel-1 GRD radar catalogue search (catalogue listing).

Request body (application/json): `S1SearchRequest`

Responses: `200`, `422`

## Tools

### `POST /api/tools/compare-images`

Non-geospatial fallback: pixel difference of two ordinary images. No georeferencing, index or area.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `threshold` | query | number | no | Default `0.18`. (minimum 0.05, maximum 0.5) |

Request body (multipart/form-data): `Body_compare_images_api_tools_compare_images_post`

Responses: `200`, `422`

## Projects

### `GET /api/projects`

My Projects

Responses: `200`

### `POST /api/projects`

A new private project. Only its members can see its areas, events, analyses and reports.

Request body (application/json): `ProjectIn`

Responses: `201`, `422`

### `POST /api/projects/{pid}/select`

Every following request of this sign-in works in this project. Scripts can send the header X-GeoPulse-Project instead.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/projects/{pid}`

Get Project

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Responses: `200`, `422`

### `PATCH /api/projects/{pid}`

Patch Project

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Request body (application/json): `ProjectPatch`

Responses: `200`, `422`

### `DELETE /api/projects/{pid}`

Moves the project to the trash. An owner can restore it until the day in the answer; after that the worker removes it with all its files.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/projects-closed`

Archived projects, and projects in the trash, that you own.

Responses: `200`

### `POST /api/projects/{pid}/archive`

Closes the project: nobody can open it and its checks stop. Nothing is removed, and an owner can restore it at any time.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/projects/{pid}/restore`

Brings an archived or deleted project back with everything in it.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/projects/{pid}/remove`

Removes a project in the trash now. It cannot be brought back, so its exact name must be sent.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Request body (application/json): `terramind_api__projects_api__Confirm`

Responses: `200`, `422`

### `GET /api/projects/{pid}/usage`

Space used, by kind of result and by person.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/projects/{pid}/areas`

The areas of a project with the number of their analyses and changes, to choose one for a copy or a move.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/projects/{pid}/export`

Everything the project stores as one ZIP file with open formats (JSON lines, GeoJSON, GeoTIFF, PNG, HTML).

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |
| `files` | query | boolean | no | Also the pictures, maps and reports of every analysis Default `True`. |

Responses: `200`, `422`

### `POST /api/projects/{pid}/areas/{roi_id}/transfer`

Copies or moves an area with its analyses, changes, history, reports and files to another project. Editors may copy; moving needs an owner here.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |
| `roi_id` | path | string | yes |  |

Request body (application/json): `Transfer`

Responses: `200`, `422`

### `PUT /api/projects/{pid}/members`

Put Member

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Request body (application/json): `Member`

Responses: `200`, `422`

### `DELETE /api/projects/{pid}/members/{username}`

An owner removes anybody; a member can remove themselves.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |
| `username` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/admin/projects`

Names, owners and sizes. An administrator does not see what is inside a private project without being added to it.

Responses: `200`

### `POST /api/admin/projects/{pid}/restore`

For a project whose owner cannot do it. The administrator still does not see its contents.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `pid` | path | string | yes |  |

Responses: `200`, `422`

## Accounts

### `POST /api/auth/register`

Create an account with an invitation (or without one where the server allows open registration) and sign in.

Request body (application/json): `Register`

Responses: `201`, `422`

### `POST /api/auth/sign-out-elsewhere`

Sign Out Elsewhere

Responses: `200`

### `GET /api/admin/invites`

All Invites

Responses: `200`

### `POST /api/admin/invites`

A code that creates one account. It is shown once and works for seven days.

Request body (application/json): `InviteIn`

Responses: `201`, `422`

### `DELETE /api/admin/invites/{invite_id}`

Makes an invitation that nobody has used worthless.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `invite_id` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/auth/state`

Auth State

Responses: `200`

### `POST /api/auth/setup`

Create the first admin. The one-time code is in the server log and in <data folder>/setup_code.txt.

Request body (application/json): `Setup`

Responses: `200`, `422`

### `POST /api/auth/login`

Auth Login

Request body (application/json): `Login`

Responses: `200`, `422`

### `POST /api/auth/logout`

Auth Logout

Responses: `200`

### `POST /api/auth/password`

Change Password

Request body (application/json): `PasswordChange`

Responses: `200`, `422`

### `GET /api/auth/sessions`

Where this account is signed in.

Responses: `200`

### `DELETE /api/auth/sessions/{session_id}`

End My Session

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `session_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/admin/users/{user_id}/sign-out`

Ends every sign-in of an account, for example after a lost laptop.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `user_id` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/admin/users`

Users

Responses: `200`

### `POST /api/admin/users`

Add User

Request body (application/json): `UserIn`

Responses: `201`, `422`

### `PATCH /api/admin/users/{user_id}`

Patch User

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `user_id` | path | string | yes |  |

Request body (application/json): `UserPatch`

Responses: `200`, `422`

### `GET /api/admin/audit`

Audit

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `100`. (minimum 1, maximum 1000) |
| `offset` | query | integer | no | Default `0`. (minimum 0) |
| `group` | query | string | null | no |  |
| `username` | query | string | null | no |  |

Responses: `200`, `422`

## Prediction

### `POST /api/predictions`

Start Prediction

Request body (application/json): `PredictionIn`

Responses: `202`, `422`

### `GET /api/predictions`

List Predictions

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `50`. (minimum 1, maximum 200) |

Responses: `200`, `422`

### `GET /api/predictions/{job_id}`

Get Prediction

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `job_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/events/{event_id}/forecast`

Read the monthly images of the last four years for this event and calculate its forecast again.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |

Responses: `202`, `422`

## Monitoring

### `GET /api/monitors`

List Monitors

Responses: `200`

### `POST /api/monitors`

Create Monitor

Request body (application/json): `MonitorIn`

Responses: `201`, `422`

### `GET /api/monitors/runs`

Monitor Runs

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `50`. (minimum 1, maximum 500) |

Responses: `200`, `422`

### `GET /api/monitors/{mid}`

Get Monitor

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `mid` | path | string | yes |  |

Responses: `200`, `422`

### `PATCH /api/monitors/{mid}`

Patch Monitor

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `mid` | path | string | yes |  |

Request body (application/json): `MonitorPatch`

Responses: `200`, `422`

### `DELETE /api/monitors/{mid}`

Delete Monitor

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `mid` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/monitors/{mid}/run`

Run Monitor

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `mid` | path | string | yes |  |

Responses: `202`, `422`

### `GET /api/suggestions`

Areas and changes that deserve attention, with the numbers behind each one. Kept up to date by the scheduler.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `20`. (minimum 1, maximum 100) |

Responses: `200`, `422`

### `POST /api/suggestions/{sid}/dismiss`

Dismiss Suggestion

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `sid` | path | string | yes |  |

Responses: `200`, `422`

### `GET /api/notifications`

Notifications

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `unread` | query | boolean | no | Default `False`. |
| `limit` | query | integer | no | Default `50`. (minimum 1, maximum 200) |

Responses: `200`, `422`

### `POST /api/notifications/read`

Notifications Read

Request body (application/json): `ReadIn`

Responses: `200`, `422`

## Ai

### `POST /api/events/{event_id}/explain`

Queue an explanation; it is stored on the event (`explanation`).

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |

Responses: `202`, `422`

### `GET /api/ai/status`

Whether a language model answers, and whether it runs here or at an outside service. Says nothing about keys.

Responses: `200`

### `POST /api/ask`

Answer a question from stored evidence, with sources (retrieval-augmented generation).

Request body (application/json): `Ask`

Responses: `200`, `422`

### `GET /api/ask/search`

Only the retrieval step: which stored records match.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `q` | query | string | yes |  |
| `k` | query | integer | no | Default `10`. (minimum 1, maximum 50) |

Responses: `200`, `422`

### `POST /api/documents`

Add an outside document (news, plan, report) so that questions and the agent can cite it.

Request body (application/json): `DocumentIn`

Responses: `201`, `422`

### `GET /api/documents`

List Documents

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `kind` | query | string | no | Default `document`. |
| `limit` | query | integer | no | Default `100`. (minimum 1, maximum 500) |

Responses: `200`, `422`

### `DELETE /api/documents/{doc_id}`

Delete Document

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `doc_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/agent/investigations`

Start Agent

Request body (application/json): `AgentIn`

Responses: `202`, `422`

### `GET /api/agent/investigations`

List Agent

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `50`. (minimum 1, maximum 200) |

Responses: `200`, `422`

### `GET /api/agent/investigations/{report_id}`

Get Agent

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `report_id` | path | string | yes |  |

Responses: `200`, `422`

### `DELETE /api/agent/investigations/{report_id}`

Delete Agent

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `report_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/agent/investigations/{report_id}/again`

The same question with the evidence of today. The old report stays.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `report_id` | path | string | yes |  |

Responses: `202`, `422`

### `POST /api/ask/start`

Counted answers are complete at once. For all others the reply names the question, and its state is read with GET /api/ask/{id}.

Request body (application/json): `Ask`

Responses: `202`, `422`

### `GET /api/ask/history`

Your own earlier questions, the newest first.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `20`. (minimum 1, maximum 100) |

Responses: `200`, `422`

### `GET /api/ask/{ask_id}`

Ask State

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `ask_id` | path | string | yes |  |

Responses: `200`, `422`

### `DELETE /api/ask/{ask_id}`

Ask Delete

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `ask_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/ask/{ask_id}/cancel`

Ask Cancel

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `ask_id` | path | string | yes |  |

Responses: `200`, `422`

## Actions

### `POST /api/scan/status`

How much of an area was scanned for a period, which part is missing, how long that takes, and whether a scan is at work.

Request body (application/json): `ScanStatus`

Responses: `200`, `422`

### `POST /api/actions/changes`

Look for change in an area. Images, season, detectors and tiles are chosen automatically and returned in `settings`.

Request body (application/json): `Changes`

Responses: `202`, `422`

### `POST /api/actions/report`

A report on an area as a web page, PDF and data file, made from stored records and real pictures.

Request body (application/json): `ReportIn`

Responses: `202`, `422`

### `POST /api/events/{event_id}/report`

An investigation report on one change, with its pictures, measurements and doubts.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `event_id` | path | string | yes |  |

Request body (application/json): `EventReportIn`

Responses: `202`, `422`

### `GET /api/area-reports`

Area Reports

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `limit` | query | integer | no | Default `50`. |

Responses: `200`, `422`

### `GET /api/area-reports/{report_id}/{name}`

Area Report File

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `report_id` | path | string | yes |  |
| `name` | path | string | yes |  |
| `download` | query | boolean | no | Default `False`. |

Responses: `200`, `422`

## Assistant

### `POST /api/assistant/messages`

Send a request in plain language. The reply is filled in step by step; read it with GET /api/assistant/threads/{id}.

Request body (application/json): `Say`

Responses: `202`, `422`

### `POST /api/assistant/threads/{thread_id}/stop`

Stop reading the last request. What was found until now stays. Work that runs in the background is stopped on its own page.

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |

Responses: `200`, `422`

### `POST /api/assistant/threads/{thread_id}/confirm`

Confirm

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |

Request body (application/json): `terramind_api__assistant__Confirm`

Responses: `202`, `422`

### `GET /api/assistant/threads`

Threads

Responses: `200`

### `GET /api/assistant/threads/{thread_id}`

Thread

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |

Responses: `200`, `422`

### `DELETE /api/assistant/threads/{thread_id}`

Forget

| Parameter | In | Type | Required | Notes |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |

Responses: `200`, `422`

## Request and response models

### AgentIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `question` | string | yes | minLength 5 maxLength 500 |  |
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `event_id` | string | null | no |  |  |
| `name` | string | null | no |  |  |
| `max_steps` | integer | no | `8` minimum 2.0 maximum 12.0 |  |

### Ask

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `question` | string | yes | minLength 3 maxLength 500 |  |
| `bbox` | array of number | null | no |  |  |
| `start` | string | null | no |  |  |
| `end` | string | null | no |  |  |

### AssociationIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `min_iou` | number | no | `0.1` minimum 0.0 maximum 1.0 |  |
| `min_overlap_of_smaller` | number | no | `0.5` minimum 0.0 maximum 1.0 |  |
| `max_gap_days` | integer | null | no |  |  |
| `ambiguity_margin` | number | no | `0.1` minimum 0.0 maximum 1.0 |  |
| `adjacency_m` | number | no | `25.0` minimum 0.0 maximum 1000.0 |  |
| `simplify_m` | number | no | `0.0` minimum 0.0 maximum 100.0 |  |
| `method` | string | no | `"distance"` |  |
| `place` | string | no | `"building"` |  |
| `distance_m` | object | null | no |  |  |
| `min_geometry_score` | number | no | `0.3` minimum 0.0 maximum 1.0 |  |
| `min_link_confidence` | number | no | `0.94` minimum 0.0 maximum 1.0 |  |
| `search_m` | number | no | `60` minimum 0.0 maximum 1000.0 |  |
| `auto_merge` | boolean | null | no |  |  |
| `merge_confidence` | number | no | `0.99` minimum 0.0 maximum 1.0 |  |
| `max_extent_m` | number | no | `1500` minimum 50.0 maximum 20000.0 |  |
| `auto_demerge` | boolean | no | `true` |  |

### Changes

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `name` | string | yes | minLength 1 maxLength 100 |  |
| `start` | string | yes |  |  |
| `end` | string | null | no |  |  |
| `kinds` | array of string | no | `[]` |  |
| `place` | string | no | `"building"` |  |
| `only_missing` | boolean | no | `false` |  |

### Decision

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `dismissed` | boolean | null | no |  |  |
| `reason` | string | no | `""` maxLength 500 |  |
| `assign_to` | string | null | no |  | User name, or an empty text to take the task away |

### DocumentIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `title` | string | yes | minLength 3 maxLength 200 |  |
| `text` | string | yes | minLength 20 maxLength 20000 |  |
| `source` | string | yes | minLength 3 maxLength 300 |  |
| `url` | string | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `start` | string | null | no |  |  |
| `end` | string | null | no |  |  |

### EventPatch

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `actor` | string | no | `"analyst"` minLength 1 maxLength 60 |  |
| `lifecycle_state` | string | null | no |  |  |
| `review_status` | string | null | no |  |  |
| `note` | string | null | no |  |  |
| `hypothesis` | string | null | no |  |  |

### EventReportIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `ai` | boolean | no | `false` |  |

### Find

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `lon` | number | null | no |  |  |
| `lat` | number | null | no |  |  |
| `km` | number | no | `5` maximum 500.0 exclusiveMinimum 0.0 |  |
| `families` | array of string | null | no |  |  |
| `start` | string | null | no |  |  |
| `end` | string | null | no |  |  |
| `min_priority` | number | null | no |  |  |
| `min_detectors` | integer | null | no |  |  |
| `repeated` | boolean | no | `false` |  |
| `sure` | boolean | no | `false` |  |
| `run_id` | string | null | no |  |  |
| `sort` | string | no | `"priority"` |  |
| `limit` | integer | no | `20` minimum 1.0 maximum 200.0 |  |

### FindSites

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `lon` | number | null | no |  |  |
| `lat` | number | null | no |  |  |
| `km` | number | no | `5` maximum 500.0 exclusiveMinimum 0.0 |  |
| `families` | array of string | null | no |  |  |
| `start` | string | null | no |  |  |
| `end` | string | null | no |  |  |
| `min_priority` | number | null | no |  |  |
| `min_detectors` | integer | null | no |  |  |
| `repeated` | boolean | no | `false` |  |
| `sure` | boolean | no | `false` |  |
| `run_id` | string | null | no |  |  |
| `sort` | string | no | `"priority"` |  |
| `limit` | integer | no | `10` minimum 1.0 maximum 50.0 |  |

### GeometryIn

Either a GeoJSON geometry/Feature/FeatureCollection (WGS84) or a bounding box [west, south, east, north].

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |

### GeometryInfo

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | yes |  |  |
| `area_km2` | number | yes |  |  |
| `bbox` | array of number | yes |  |  |
| `centroid` | array of number | yes |  |  |
| `utm_epsg` | integer | yes |  |  |
| `warnings` | array of string | no | `[]` |  |

### InvestigationCreate

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `roi_name` | string | no | `"Unnamed area"` minLength 1 maxLength 120 |  |
| `start` | string | yes |  |  |
| `end` | string | yes |  |  |
| `sensor` | string | no | `"sentinel-2-l2a-aws"` |  |
| `max_cloud` | number | no | `30.0` minimum 0.0 maximum 100.0 |  |
| `strategy` | string | no | `"best_per_quarter"` |  |
| `max_observations` | integer | no | `8` minimum 2.0 maximum 40.0 |  |
| `season_months` | array of integer | no | `[]` |  |
| `auto_season` | boolean | no | `false` | Find the three clearest months of the year here and compare only those |
| `index` | string | no | `"ndvi"` |  |
| `extra_indices` | array of string | no | `[]` |  |
| `threshold` | number | no | `0.2` maximum 2.0 exclusiveMinimum 0.0 |  |
| `moderate_threshold` | number | null | no |  |  |
| `resolution_m` | number | null | no |  |  |
| `pair_mode` | string | no | `"consecutive"` |  |
| `min_pixels` | integer | no | `6` minimum 1.0 maximum 10000.0 |  |
| `min_clear_fraction` | number | no | `0.3` minimum 0.0 maximum 1.0 |  |
| `max_grid_dimension` | integer | no | `1000` minimum 100.0 maximum 4000.0 |  |
| `search_id` | string | null | no |  |  |
| `selected_ids` | array of string | null | no |  |  |
| `association` | AssociationIn | null | no |  |  |
| `palette` | string | null | no |  |  |
| `analysis_type` | string | null | no |  |  |
| `detectors` | array of string | no | `["index"]` |  |

### InviteIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `role` | string | no | `"viewer"` |  |
| `shared_access` | boolean | no | `true` |  |

### Job

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `investigation_id` | string | yes |  |  |
| `status` | string | yes |  |  |
| `progress` | number | yes |  |  |
| `message` | string | null | no |  |  |
| `run_id` | string | null | no |  |  |
| `roi_id` | string | null | no |  |  |
| `roi_name` | string | null | no |  |  |
| `created_at` | string | yes |  |  |
| `updated_at` | string | yes |  |  |
| `finished_at` | string | null | no |  |  |
| `error` | object | null | no |  |  |
| `attempts` | integer | no | `0` |  |
| `next_try_at` | string | null | no |  |  |
| `params` | object | no | `{}` |  |
| `results_available` | boolean | no | `false` |  |

### LandcoverRequest

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `years` | array of integer | yes |  |  |

### LargeArea

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `tile_km` | number | no | `20.0` minimum 5.0 maximum 45.0 |  |
| `name` | string | yes | minLength 1 maxLength 100 |  |
| `analysis` | object | yes |  |  |
| `keep` | string | no | `"all"` |  |
| `only_missing` | boolean | no | `false` |  |

### Login

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `username` | string | yes | maxLength 60 |  |
| `password` | string | yes | maxLength 200 |  |

### Member

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `username` | string | yes | minLength 1 maxLength 60 |  |
| `role` | string | no | `"viewer"` |  |

### MergeRequest

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `other_event_id` | string | yes |  |  |
| `actor` | string | no | `"analyst"` |  |
| `note` | string | no | `""` |  |

### MonitorIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `name` | string | yes | minLength 1 maxLength 120 |  |
| `interval_minutes` | integer | no | `1440` minimum 15.0 maximum 525600.0 |  |
| `params` | MonitorParams | no | `{"rules": {"min_priority": 20.0, "report": false}, "sensor": "sentinel-2-l2a-aws", "index": "ndvi", "threshold": 0.2, "max_cloud": 40.0, "min_pixels": 6, "min_clear_fraction": 0.3, "max_grid_dimension": 1000, "detectors": ["index"]}` |  |
| `notify` | Notify | no | `{}` |  |

### MonitorParams

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `rules` | Rules | no | `{"min_priority": 20.0, "report": false}` |  |
| `sensor` | string | no | `"sentinel-2-l2a-aws"` |  |
| `index` | string | no | `"ndvi"` |  |
| `threshold` | number | no | `0.2` maximum 2.0 exclusiveMinimum 0.0 |  |
| `max_cloud` | number | no | `40` minimum 0.0 maximum 100.0 |  |
| `min_pixels` | integer | no | `6` minimum 1.0 maximum 10000.0 |  |
| `min_clear_fraction` | number | no | `0.3` minimum 0.0 maximum 1.0 |  |
| `max_grid_dimension` | integer | no | `1000` minimum 100.0 maximum 2000.0 |  |
| `resolution_m` | number | null | no |  |  |
| `detectors` | array of string | no | `["index"]` |  |

### MonitorPatch

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `name` | string | null | no |  |  |
| `interval_minutes` | integer | null | no |  |  |
| `enabled` | boolean | null | no |  |  |
| `params` | MonitorParams | null | no |  |  |
| `notify` | Notify | null | no |  |  |

### Notify

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `email` | string | null | no |  |  |
| `webhook` | string | null | no |  |  |

### OsmRequest

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `start` | string | yes |  |  |
| `end` | string | yes |  |  |

### Overview

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `name` | string | no | `"this area"` minLength 1 maxLength 100 |  |
| `start` | string | null | no |  |  |
| `end` | string | null | no |  |  |
| `families` | array of string | null | no |  |  |

### PasswordChange

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `current` | string | yes | maxLength 200 |  |
| `new` | string | yes | maxLength 200 |  |

### PredictionIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `name` | string | yes | minLength 1 maxLength 120 |  |
| `horizons` | array of integer | no | `[1, 3, 5]` |  |

### ProjectIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `name` | string | yes | minLength 1 maxLength 80 |  |
| `description` | string | no | `""` maxLength 500 |  |

### ProjectPatch

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `name` | string | null | no |  |  |
| `description` | string | null | no |  |  |

### ReadIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `ids` | array of integer | null | no |  |  |

### Register

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `username` | string | yes | maxLength 60 |  |
| `password` | string | yes | maxLength 200 |  |
| `invite` | string | null | no |  |  |

### ReportIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `name` | string | yes | minLength 1 maxLength 100 |  |
| `start` | string | null | no |  |  |
| `end` | string | null | no |  |  |
| `kinds` | array of string | no | `[]` |  |
| `type` | string | no | `"short"` |  |
| `ai` | boolean | no | `false` |  |

### RoiCreate

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `name` | string | yes | minLength 1 maxLength 120 |  |
| `watch` | boolean | no | `false` |  |
| `sensor` | string | null | no |  |  |
| `max_cloud` | number | null | no |  |  |

### Rules

When a check sends an alert and what else it starts. Priority runs from 0 to 100.

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `min_priority` | number | no | `20` minimum 0.0 maximum 100.0 |  |
| `investigate_from` | number | null | no |  |  |
| `report` | boolean | no | `false` |  |

### S1SearchRequest

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `start` | string | yes |  |  |
| `end` | string | yes |  |  |
| `max_items` | integer | no | `50` minimum 1.0 maximum 200.0 |  |

### Say

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `text` | string | yes | minLength 1 maxLength 500 |  |
| `thread_id` | string | null | no |  |  |
| `area` | GeometryIn | null | no |  |  |
| `area_name` | string | null | no |  |  |
| `event_id` | string | null | no |  |  |
| `view` | array of number | null | no |  |  |
| `years` | array of integer | null | no |  |  |

### ScanStatus

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `start` | string | yes |  |  |
| `end` | string | null | no |  |  |
| `kinds` | array of string | no | `[]` |  |

### SearchRequest

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `start` | string | yes |  |  |
| `end` | string | yes |  |  |
| `sensor` | string | no | `"sentinel-2-l2a-aws"` |  |
| `max_cloud` | number | no | `30.0` minimum 0.0 maximum 100.0 |  |
| `strategy` | string | no | `"best_per_quarter"` |  |
| `max_observations` | integer | no | `8` minimum 2.0 maximum 40.0 |  |
| `season_months` | array of integer | no | `[]` |  |
| `max_items` | integer | no | `500` minimum 10.0 maximum 1000.0 |  |

### Setup

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `username` | string | yes | maxLength 60 |  |
| `password` | string | yes | maxLength 200 |  |
| `code` | string | yes | maxLength 40 |  |

### SplitRequest

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `detection_ids` | array of string | yes |  |  |
| `actor` | string | no | `"analyst"` |  |
| `note` | string | no | `""` |  |

### TilePlan

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `geometry` | object | null | no |  |  |
| `bbox` | array of number | null | no |  |  |
| `tile_km` | number | no | `20.0` minimum 5.0 maximum 45.0 |  |

### Transfer

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `to` | string | yes | maxLength 40 |  |
| `move` | boolean | no | `false` |  |

### UserIn

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `username` | string | yes | maxLength 60 |  |
| `password` | string | yes | maxLength 200 |  |
| `role` | string | no | `"viewer"` |  |
| `email` | string | null | no |  |  |

### UserPatch

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `role` | string | null | no |  |  |
| `disabled` | boolean | null | no |  |  |
| `shared_access` | boolean | null | no |  |  |
| `password` | string | null | no |  |  |
| `email` | string | null | no |  |  |

### Weights

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `size` | number | null | no |  |  |
| `lasting` | number | null | no |  |  |
| `independent` | number | null | no |  |  |
| `evidence` | number | null | no |  |  |

### terramind_api__assistant__Confirm

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `message_id` | integer | yes |  |  |
| `step` | integer | yes | minimum 0.0 maximum 2.0 |  |
| `yes` | boolean | yes |  |  |

### terramind_api__projects_api__Confirm

| Field | Type | Required | Default / limits | Notes |
|---|---|---|---|---|
| `name` | string | yes | maxLength 80 |  |
