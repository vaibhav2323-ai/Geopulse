# TerraMind Roadmap (updated for v0.3.3)

Principle: build one tested vertical slice at a time; never ship a layer whose underlying services are unverified.

| Phase | Goal | Status after v0.3 | Next concrete steps | Exit criteria |
|---|---|---|---|---|
| 0 Repository & API verification | Audit, tests, live checks | **Done** (except Bhoonidhi live login/download and full local E2E) | Team runs `check_stac.py`, `run_investigation.py`, `check_bhoonidhi.py`; logs results | Live E2E report for 2 ROIs; one LISS-IV product inspected |
| 1 Data acquisition & preprocessing | Multi-observation, multi-provider metadata, quality | **Largely done** (S2, Landsat, dedup, mosaics, gaps) | Sentinel-1 backscatter analysis for cloudy periods (Copernicus GRD search exists; PC RTC is an alternative); co-registration check (phase correlation) between dates. Copernicus Data Space added as second provider in v0.3.1 | Monsoon-period ROI has radar observations; sub-pixel shift reported per pair |
| 2 Vision analysis | Baselines → learned models | Spectral baselines done | Benchmark FC-Siamese / U-Net / SegFormer change models on LEVIR-CD / OSCD (proper splits) with TorchGeo; plug best model in as a `detector` alongside index thresholds | Precision/recall/F1/IoU on public test sets; per-region error analysis |
| 3 Change Event Engine | Versioned, persistent, explainable events | **MVP done** (schema 1.0, association, lifecycle, merge/split, history) | Build a small labelled event set for Pune/Mumbai; tune association thresholds; add automatic merge suggestions UI; semantic states from land cover | Event-level P/R, duplicate rate, wrong merges/splits measured |
| 4 Evidence & memory | PostGIS, graph, RAG, hypotheses | Evidence/hypothesis records only | Migrate `event_store` to PostGIS (keep API); export graph to Neo4j; first permission-filtered retrieval over a curated document set (planning notices, reports) with citations | Retrieval relevance and citation correctness on a test set |
| 5 Active investigation & agents | Controlled tool use | Not started | Wrap deterministic functions (search, analyse, attach evidence) as tools; rule-based "need more evidence → search radar" loop before any LLM agent | Auditable loop that reduces uncertainty flags on test events |
| 6 Forecasting & monitoring | Watchlists, scheduled jobs, alerts | Manual watchlist poll | Scheduler (cron/APScheduler) for watchlist polling; notifications; statistical baseline forecasts only when ≥N observations per event | Alert latency measured; forecast MAE/coverage on held-out periods |
| 7 Platform hardening | Security, API, deployment | Not started | FastAPI around `workflow`; OIDC; RBAC; Docker; CI (GitHub Actions running `pytest`) | Threat model + passing CI + authz tests |

## Immediate next 5 tasks (highest value per effort)
1. ~~Run the live end-to-end demo on the team's laptop~~ (done for Akurdi, 4 Dec 2026). Next: tune detection fragmentation
   (`min_pixels`, threshold, 40-per-pair cap, adjacency) and repeat for Navi Mumbai airport.
2. Verify Copernicus S3 pixel reads with the team's own keys (`scripts/check_copernicus.py`) and run one Akurdi analysis on
   the Copernicus source; compare NDVI medians with the Planetary Computer run for the same dates (same ESA products, so they should agree).
   LISS-IV (Bhoonidhi) stays optional until an approved account is available.
3. Add Sentinel-1 VV/VH log-ratio change as a second detector for cloudy periods (GRD scenes already listed by the Copernicus tab).
4. Add co-registration QA (phase correlation between consecutive NIR bands; flag pairs > 0.5 px shift).
5. Create a 30–50 event labelled validation set and compute event-level precision/recall (see `EVALUATION_PLAN.md`).
