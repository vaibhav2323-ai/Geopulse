# Evaluation Plan

No accuracy has been measured yet. Synthetic test rasters validate software logic only.

## 1. Spectral change baseline (current detector)
- Data: public bi-temporal change datasets with Sentinel-2 (e.g. OSCD) plus a team-labelled set for Pune/Mumbai ROIs.
- Metrics: pixel precision, recall, F1, IoU per change class; also per index (NDVI/NDBI/MNDWI) and per threshold (PR curve).
- Controls: same-season vs cross-season pairs (quantify phenology false positives), cloud fraction strata.

## 2. Learned change models (Phase 2)
- FC-Siamese, U-Net, SegFormer / transformer CD; LEVIR-CD (0.5 m, buildings) and OSCD (Sentinel-2) with official splits.
- Report P/R/F1/IoU, per-class, and transfer to Indian ROIs (domain shift). Never report training-set metrics as results.

## 3. Change Event Engine
| Metric | Definition |
|---|---|
| Event precision / recall | Matched events vs labelled real-world events (IoU ≥ 0.3 and temporal overlap) |
| Duplicate-event rate | Labelled events represented by >1 open TerraMind event |
| Wrong-merge / wrong-split rate | From analyst review of association decisions |
| Temporal onset error | Days between true onset and `onset_window` (and whether the window contains it) |
| Association consistency | Same inputs → same events (determinism), robustness to observation subsampling |

Procedure: run `workflow.run_investigation` over 2018–2026 with yearly dry-season sampling; analysts label each event
(`review_status`), then compute metrics from `tm_events` + `tm_event_history`.

## 4. Evidence (Phase 4)
Retrieval relevance (nDCG@k), citation correctness, supporting/contradicting accuracy, unsupported-claim rate, abstention quality.

## 5. Forecasting (Phase 6)
MAE, RMSE, prediction-interval coverage, calibration; only for events with sufficient history; compare against naive persistence.

## 6. System
Search latency, per-observation load time, end-to-end run time per km², API failure rate, memory, alert delay.
v0.3 logs per-observation status and errors in `tm_runs.summary_json.log` to support this.

## 7. Calibration of the evidence score
The current `heuristic_uncalibrated_v1` score combines magnitude, size, clear fraction and persistence. After labelling,
fit a calibration (isotonic/logistic) and report reliability diagrams before calling it a confidence.
