# Data Sources (verified 2026-12-04)

Free-first: every core workflow runs on open data. Commercial imagery remains optional and disabled.

| Source | Status in v0.3 | Resolution / bands | Access & cost | Verified how | Limits / caveats |
|---|---|---|---|---|---|
| **Sentinel-2 L2A** via Microsoft Planetary Computer STAC (`sentinel-2-l2a`) | **Implemented** (default) | 10 m B02/B03/B04/B08, 20 m B11/SCL | Free, no account; asset URLs signed with short-lived SAS tokens by `planetary-computer` | Live STAC search from the team's network: 57 items for Akurdi Oct 2025–Nov 2026 at <20 % cloud; signed COG range read returned a valid TIFF header | Cloud gaps (e.g. none between Jun and Oct 2026 at <20 % cloud – monsoon); baseline ≥04.00 offset handled; duplicates exist in the catalogue |
| **Landsat C2 L2** via Planetary Computer (`landsat-c2-l2`) | **Implemented** | 30 m blue/green/red/nir08/swir16, QA_PIXEL | Free (USGS public domain) | Live search returned Landsat 8/9 items for Akurdi; scale 0.0000275 / offset −0.2 read from live `raster:bands` | 30 m only; Landsat-7 SLC-off stripes after 31 May 2003; sensor differences TM/ETM+/OLI |
| **Impact Observatory annual LULC** (`io-lulc-annual-v02`) | **Implemented** (context) | 10 m, 9 classes, annual 2017–2023 | Free, CC-BY-4.0 | Live search returned items 43Q-2017 … 43Q-2023 for Akurdi | Model output (has errors); ends 2023 |
| **ISRO Bhoonidhi** Resourcesat-2/2A LISS-IV MX70 L2 | **Partial**: auth, search (+pagination), download, product inspector | 5.8 m, 3 bands: B2 green, B3 red, B4 NIR (no blue) | Registration required; NRSC policy: GSD ≥5 m free/open (verify per product) | Official API spec re-read 2026-12-04 (collections incl. `ResourceSat-2_LISS4-MX70_L2` and `ResourceSat-2A_LISS4-MX70_L2`); live host answered an unauthenticated request with the documented 401 error body | Live login/search/download **not run** (no credentials in this session); real product structure still uninspected |
| **OpenStreetMap history** via ohsome API **v2** | **Implemented, needs key** | Vector (roads, buildings) | Free API key from HeiGIT; ODbL | Migration guide checked 2026-12-04: v2 at `api.heigit.org/ohsome-api/v2` needs `Authorization: <key>`; v1 shut down 30 Nov 2026 | Edit timestamps ≠ construction dates; mocked tests only |
| **Copernicus Data Space Ecosystem** Sentinel-2 L2A | **Implemented** (second provider): public STAC search; pixel reads from the `eodata` S3 store; full product download | 10/20 m, same ESA L2A products as PC (JP2 files) | Free account with any email; S3 keys from the key manager for pixel reads | Live STAC search, OData metadata and the unauthenticated 401 body verified 2026-12-04 (team browser); S3 reads tested offline against a local fake S3 | S3 pixel reads and download need the team's own keys/account; run `scripts/check_copernicus.py` |
| **Copernicus Data Space** Sentinel-1 GRD | **Partial**: catalogue search only | C-band SAR, ~10 m GRD, VV+VH (IW) | Same free account | Live search verified 2026-12-04 | SAR calibration, speckle filtering and change analysis pending |
| Sentinel-1 RTC (Planetary Computer `sentinel-1-rtc`) | Planned (next) | 10 m C-band SAR | Free | Not integrated | Radar ≠ optical; needs separate change methods (log-ratio) |
| Dynamic World | Not integrated | 10 m class probabilities | Earth Engine account | – | Not on Planetary Computer; io-lulc used instead for now |
| NISAR | Planned | L/S-band SAR | Bhoonidhi lists NISAR collections | Collections listed in Bhoonidhi spec | Product availability/processing to be studied |
| PlanetScope / SkySat / Maxar | Optional, disabled | 0.3–3 m | Paid | – | Never a core dependency |

## Resolution guidance
- Sentinel-2 10 m: regional land cover, large construction sites, reservoirs, forest loss patches. Not individual
  buildings or narrow roads. A 6-pixel minimum detection = 600 m² at 10 m.
- Landsat 30 m: long baselines (1984+), broad change.
- LISS-IV 5.8 m: finer Indian monitoring once products are verified; still not lane- or small-building level.
- Zooming or resampling never adds detail; the dashboard always shows native resolution and the analysis cell size.

## Attribution strings
- "Contains modified Copernicus Sentinel data [year]"; "Landsat data courtesy of the U.S. Geological Survey";
  "Land cover © Impact Observatory, Microsoft, Esri (CC-BY-4.0)"; "© OpenStreetMap contributors"; "NRSC/ISRO – Bhoonidhi".

## References
- Planetary Computer STAC API: https://planetarycomputer.microsoft.com/api/stac/v1 · docs https://planetarycomputer.microsoft.com/docs/
- Sentinel-2 baseline change (offset): https://nbviewer.org/github/microsoft/PlanetaryComputerExamples/blob/main/datasets/sentinel-2-l2a/baseline-change.ipynb ; ESA: https://forum.step.esa.int/t/info-introduction-of-additional-radiometric-offset-in-pb04-00-products/35431
- Bhoonidhi API: https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/
- CDSE STAC: https://documentation.dataspace.copernicus.eu/APIs/newSTACcatalogue.html · token: https://documentation.dataspace.copernicus.eu/APIs/Token.html · S3: https://documentation.dataspace.copernicus.eu/APIs/S3.html
- ohsome API v2 migration: https://docs.ohsome.org/ohsome-api/v2/migration_guide.html
- USGS Landsat: https://www.usgs.gov/landsat-missions/landsat-data-access
