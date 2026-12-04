# API Integration Guide

Every external API has: (1) mocked unit tests, (2) contract tests from real responses where available, (3) an optional
live test in `tests/live` (opt-in), and (4) explicit handling of authentication, rate-limit and missing-data errors.

## API audit (4 Dec 2026, v0.3.2)

Every external call was tested live from the team's network (browser `fetch`, and the scripts/live tests on the team's
laptop). Status codes are the real responses.

| API | Used for | Live result | Status | Action |
|---|---|---|---|---|
| Planetary Computer STAC `POST /api/stac/v1/search` (sentinel-2-l2a, landsat-c2-l2, io-lulc-annual-v02) | catalogue, land cover | HTTP 200 (~0.2–0.5 s) | **Working, retained** | – |
| Planetary Computer SAS `GET /api/sas/v1/token/{collection}` + COG range reads | pixel access | HTTP 200; COG window read OK on laptop | **Working, retained** | – |
| Copernicus STAC `POST /v1/search` | catalogue (S2 L2A, S1 GRD) | HTTP 200 with `limit` ≤ 100; **HTTP 400 `LimitValidationError` with 250** | **Fixed** (v0.3.1: 100 per page for CDSE) | regression test |
| Copernicus `eodata` S3 (GDAL `/vsis3/`) | pixel access | read OK with the team's keys; parallel reads failed before the fix | **Fixed** (v0.3.1: keys in process env) | regression test |
| Copernicus OData catalogue / OIDC config | product size/MD5, login discovery | HTTP 200 / 200 | **Working, retained** | – |
| Copernicus download `…/Products(id)/$value` | full product | HTTP 401 `DAT-ZIP-604` without token (expected) | Working, **needs account** (`CDSE_USERNAME/PASSWORD`) | – |
| ohsome API v2 `/stats/features/{measure}.json` | OSM road-length context | `/metadata` 200 (API 2.1.3); data endpoints **HTTP 401 "Authorization field missing"** without key | Client matches the live OpenAPI spec; **needs free key** (`OHSOME_API_KEY`, https://account.heigit.org/) | recommended, optional |
| ohsome API v1 `api.ohsome.org/v1` | – | unreachable (shut down 30 Nov 2026) | **Removed/not used** | – |
| Bhoonidhi `bhoonidhi-api.nrsc.gov.in` | LISS-IV (optional) | HTTP 401 `{"ErrorCode":"401",…}` without session (expected) | **Needs approved account** (organisation email) | kept optional; Copernicus replaces it as the second provider |
| OSM tiles / Esri World Imagery tiles | basemaps | reachable | **Working, retained** | CartoDB removed in v0.3.0 (needs key in folium 1.0) |

Dashboard-level failure fixed in v0.3.2: analysing Planetary Computer observations with the Copernicus profile after switching
the source ("item has no 'B02_10m' asset") — not an API fault; now refused with a clear message (see CHANGELOG).

Alternatives considered for the second optical provider (Bhoonidhi needs an organisation email):

| Option | Data / history | Free tier & limits | Reliability | Integration | Decision |
|---|---|---|---|---|---|
| **Copernicus Data Space** | S2 L2A 2015–, S1 GRD, S3; same ESA products as PC | free account (any email); S3 keys; quotas per account | official EU service; verified live | STAC + S3 (GDAL) — no new dependencies | **Implemented** |
| USGS EarthExplorer / M2M API | Landsat 1972– | free account; M2M access must be requested | stable | separate API + bulk download; Landsat already available via PC | not needed now |
| Sentinel Hub (Process API) | S2/S1/Landsat on demand | trial / paid; processing units | high | OAuth + evalscripts; new dependency | not chosen (cost, lock-in) |
| Google Earth Engine | everything | free for research with approval | high | separate Python API and auth; server-side processing model | not chosen (different architecture) |
| ISRO Bhuvan open data | LISS-III/AWiFS | free download portal (no documented REST API) | variable | manual download | recommended only for manual reference |

## Provider evaluation for v0.3.3 (4 Dec 2026)

The v0.3.3 brief asked to evaluate Sentinel Hub, Copernicus Data Space Ecosystem (CDSE), Google Earth Engine and NASA
Earthdata and choose the best combination. Search and analysis already work on Planetary Computer and CDSE, so the bar
for adding a provider is: new data the project needs, no extra credentials for the team, and no change to the pipeline.

| Option | What it adds | Access / limits (check the linked page; quotas change) | Fit with TerraMind | Decision |
|---|---|---|---|---|
| **Planetary Computer** | S2 L2A 2017–, Landsat C2 L2 1982–, io-lulc, **HLS** | anonymous STAC + short-lived SAS tokens | in use, verified live on the laptop | **Primary, retained** |
| **CDSE (STAC + eodata S3)** | the same ESA S2 L2A, S1 GRD, official EU source | free account; S3 keys; per-account quotas ([quotas](https://documentation.dataspace.copernicus.eu/Quotas.html)) | in use, verified live with the team's keys | **Secondary / fallback, retained** |
| Sentinel Hub APIs on CDSE | server-side rendering, statistics (Process / Statistical API) | free CDSE account, monthly processing-unit and request quotas ([Sentinel Hub on CDSE](https://dataspace.copernicus.eu/node/561), [rate limits](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Overview/RateLimiting.html)) | duplicates our own pixel pipeline; evalscripts would replace tested code | not added; documented as an option for very large ROIs |
| Google Earth Engine | huge catalogue, server-side processing | non-commercial use needs a registered Cloud project and falls into quota tiers ([noncommercial tiers](https://developers.google.com/earth-engine/guides/noncommercial_tiers)) | different architecture (server-side `ee` objects), separate auth | not added |
| NASA Earthdata (LP DAAC HLS) | Harmonized Landsat–Sentinel-2, 30 m, consistent radiometry | free Earthdata Login for downloads ([HLS data access](https://www.earthdata.nasa.gov/data/projects/hls)); HLS is also on Planetary Computer ([announcement](https://www.earthdata.nasa.gov/news/blog/harmonized-landsat-sentinel-2-hls-data-now-available-microsofts-planetary-computer)) | could be read through the existing PC STAC path without new credentials | recommended next step (not yet a sensor profile) |

**Selected combination:** Planetary Computer (primary) + CDSE (secondary, same Sentinel-2 product, verified to give
identical NDVI on the Akurdi test) behind the existing service layer (`stac_service`, `copernicus_service`,
`workflow.open_catalog_for`). Optional context services: ohsome v2 (needs a free key), Impact Observatory land cover on PC.

### Place names (OpenStreetMap Nominatim) — new in v0.3.3
`terramind/place_names.py` reverse-geocodes a point **only when the user clicks the map** (one request per click, cached,
≥1 s between requests, software-only User-Agent, OSM attribution shown), following the
[Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/). It can be switched off in the map
section. A failure returns no name; coordinates are always shown.

## Microsoft Planetary Computer (STAC + signed COGs)
- Client: `pystac-client` + `planetary-computer` (`Client.open(url, modifier=pc.sign_inplace)`); re-signing on load
  through `observation_to_item()` because SAS tokens expire (~1 h, observed `msft:expiry`).
- Search: `collections`, `intersects` (ROI GeoJSON), `datetime` (`YYYY-MM-DDT00:00:00Z/…T23:59:59Z`), `query`
  `{"eo:cloud_cover": {"lte": N}}`, `limit` ≤250 per page, `max_items` ≤500 total (pystac-client follows `next` links).
- Reads: GDAL `/vsicurl/` range requests through `rasterio` + `WarpedVRT` (only the needed blocks).
- Contract tests: `tests/fixtures/pc_sentinel2_items_akurdi.json` (5 real items incl. a duplicate publication and a split
  granule).
- Live test: `tests/live/test_live_apis.py::test_planetary_computer_search_and_read`.
- Failure handling: per-observation errors are recorded in the processing log (`status=failed`), the run continues.

## Copernicus Data Space Ecosystem (`terramind/copernicus_service.py`)

Verified 2026-12-04 against the live services (team browser) and the official documentation.

| Function | Endpoint | Auth |
|---|---|---|
| STAC search (S2 L2A `sentinel-2-l2a`, S1 `sentinel-1-grd`) | `POST https://stac.dataspace.copernicus.eu/v1/search` (pystac-client; `next` link is POST + token) | none |
| Product metadata (size, online, MD5, S3 path) | `GET https://catalogue.dataspace.copernicus.eu/odata/v1/Products(<uuid>)` | none |
| Band pixels (JP2) | `s3://eodata/Sentinel-2/MSI/L2A/...` read by GDAL as `/vsis3/eodata/...`, endpoint `eodata.dataspace.copernicus.eu`, path-style, region `default` | S3 keys (`CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY`) from https://eodata-s3keysmanager.dataspace.copernicus.eu/ |
| Access token | `POST https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token`, form `grant_type=password`, `client_id=cdse-public`, optional `totp`; refresh with `grant_type=refresh_token` | account (`CDSE_USERNAME`, `CDSE_PASSWORD`) |
| Full product download | `GET https://download.dataspace.copernicus.eu/odata/v1/Products(<uuid>)/$value` with `Authorization: Bearer` | token |

Implementation notes
- Items map to the common `Observation` model; tile from `grid:code` (`MGRS-43QCA` → `43QCA`), baseline from
  `processing:version`, so the −1000 DN offset is applied exactly as for Planetary Computer items.
- rasterio refuses AWS keys as `Env` options, and GDAL config options set from a worker thread are thread-local (found in
  the first live run), so `configure_gdal()` puts the S3 settings in the process environment (memory only) before parallel
  reads, and the href is opened as a raw `/vsis3/` path (prevents rasterio from substituting a boto3 session). A local fake-S3 test checks SigV4 signing and
  path-style requests.
- Download follows redirects manually and only sends the token to `download.`/`zipper.dataspace.copernicus.eu`; writes
  `<name>.part`, enforces a 2 GB guard, checks length and the catalogue MD5, then renames.
- Errors: Keycloak `{error, error_description}` and OData/zipper `{code, message, trace-id}` (real 401 body
  `DAT-ZIP-604 Token not found` kept as a fixture) become `CDSEError` with status, code and trace id; passwords never appear.
- The STAC asset `alternate.https` hrefs (zipper `Nodes(...)/$value`) need a bearer token; window reads over that path are not
  used or verified here; S3 is the supported pixel path.

### What the team must do to verify Copernicus live (credentials stay on your machine)
1. Register at https://dataspace.copernicus.eu/ and create S3 keys in the key manager.
2. Put `CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY` (and `CDSE_USERNAME`, `CDSE_PASSWORD` for downloads) in `.env`.
3. `python scripts\check_copernicus.py` (add `--totp` if two-factor login is on; `--download data\copernicus` for one full product).
4. `set TERRAMIND_LIVE_TESTS=1` then `python -m pytest tests\live -v -k copernicus`.
5. Record the output in `docs/IMPLEMENTATION_STATUS.md` §5 (no keys, tokens or passwords).

## ISRO Bhoonidhi (`terramind/bhoonidhi_service.py`) — optional connector
| Operation | Request | Handled responses |
|---|---|---|
| Token | `POST /auth/token` `{"userId","password","grant_type":"password"}` | 200 → access (expires_in ≈1200 s) + refresh; 401 bad credentials; 403 max sessions; 429 rate-limited |
| Refresh | `POST /auth/token` `{"userId","refresh_token","grant_type":"refresh_token"}` | auto-refresh when token expired (`token_from_session_state`) |
| Logout | `POST /auth/logout` with `Authorization: Bearer <refresh_token>` | `logout()` |
| Search | `POST /data/search` STAC body: `collections`, `datetime`, `intersects`, optional CQL2 `Online = Y`, `limit` ≤500 | 401 session expired, 429, 5xx; `rel=next` pagination (POST body merge or GET) with 0.4 s spacing (limit 3/s) |
| Download | `GET /download?id=…&collection=…` | 401, 404 (not online), 412 (concurrency), 429 (2/min), JSON-instead-of-file detection, 1 GB guard |
| Errors | body `{"ErrorCode","Description","Action"}` | surfaced verbatim (real 401 body stored as fixture) |

Collections searched by default: `ResourceSat-2A_LISS4-MX70_L2` (UI can add `ResourceSat-2_LISS4-MX70_L2`).

### What the team must do to verify Bhoonidhi live (credentials never leave your machine)
1. Register / log in at https://bhoonidhi.nrsc.gov.in/bhoonidhi/login.html and confirm API access is enabled for the account.
2. In Anaconda Prompt: `python scripts\check_bhoonidhi.py` → type user ID and hidden password. Record: token success,
   item counts (online / all), first 10 product IDs, dates, collections, coverage. **Do not paste the password or tokens anywhere.**
3. In the app, *Bhoonidhi LISS-IV* tab: search, download one `Online = Y` product, then *Inspect product*.
4. Append the redacted results to `docs/IMPLEMENTATION_STATUS.md` → *Team verification log* (rasters, CRS, pixel size, dtype,
   nodata, band descriptions, metadata file names).
5. Share only the inspector table (no credentials) with the next development session so LISS-IV radiometric decoding
   can be implemented against the real structure.
6. Optional automated live test: put `BHOONIDHI_USER_ID` / `BHOONIDHI_PASSWORD` in your local `.env`, then
   `set TERRAMIND_LIVE_TESTS=1` and `python -m pytest tests\live -v`.

## ohsome API v2 (`terramind/ohsome_service.py`)
- `POST https://api.heigit.org/ohsome-api/v2/stats/features/length.json` (and `count.json`), header `Authorization: <key>`,
  JSON body `{"aoi": <Polygon>, "filter": "...", "clip": true, "time": {"start","end","interval":"P1Y"}}`.
- Response: columnar `{"result": {"timestamp": [...], "value": [...]}}` (v1 list form also parsed).
- Errors: missing key, 401/403, 422 validation, 429 quota.
- Status: mocked tests only (no key in this session).

## Impact Observatory LULC (`terramind/landcover_service.py`)
- STAC `io-lulc-annual-v02`, one item per UTM zone-band and year (e.g. `43Q-2023`), asset `data` (uint8 classes).
- Class codes: 1 Water, 2 Trees, 4 Flooded vegetation, 5 Crops, 7 Built area, 8 Bare ground, 9 Snow/ice, 10 Clouds, 11 Rangeland.
