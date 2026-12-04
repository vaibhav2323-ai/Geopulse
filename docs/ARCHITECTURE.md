# TerraMind Architecture (v0.4.0 prototype → target platform)

## 1. Current prototype architecture

```
┌──────────────────────────────── Streamlit UI (app.py) ─────────────────────────────────┐
│ Area & Map │ Satellite Images │ Analysis & Comparison │ Detected Changes │ Context │ …   │
└───────┬───────────────────────────────┬──────────────────────────────┬─────────────────┘
        │                               │                              │
  workflow.py (orchestration: discover → select → load → compare → associate → persist)
        │                               │                              │
┌───────▼─────────┐   ┌─────────────────▼──────────────┐   ┌──────────▼──────────┐
│ Data providers  │   │ Geospatial processing          │   │ Change Event Engine  │
│ stac_service    │   │ raster_analysis (grid, masks,  │   │ event_engine         │
│ copernicus_svc  │   │   indices, COG window reads)   │   │ (associate, lifecycle│
│ place_names     │   │ change_analysis (time series,  │   │  merge/split, review,│
│ landcover_svc   │   │   pairs, detections)           │   │  evidence, history)  │
│ ohsome_service  │   │ comparison (two-date classes,  │   └──────────┬──────────┘
│                 │   │   sectors, change timeline,    │              │
│                 │   │   boundaries, inspection)      │              │
│                 │   │ geo, sensors, visualization    │              │
└───────┬─────────┘   └────────────────────────────────┘              │
        │  Observation (models.py) = provider-independent metadata      │
        ▼                                                              ▼
 External: Planetary Computer STAC + Azure Blob COGs,         event_store (SQLite):
 Copernicus Data Space (STAC, eodata S3, OData),              tm_events, tm_event_history,
 ohsome API v2                                                tm_rois, tm_runs, change_events(v0.2)
```

Presentation: `app.py` (tabs, sidebar, search and run buttons) calls `results_view.render_results(run)` after a run; the
results view only reads the run output (no search or analysis code inside it). `legends.py` builds the legend tables and
tooltips. Tabs and results sections are lazy (`st.tabs(..., on_change="rerun")`): only the open one runs on a rerun.

Design rules applied:
- **Provider isolation** — each provider has its own module; everything downstream consumes `Observation`.
- **Sensor profiles** (`sensors.py`) carry band roles, scaling, masking and supported indices, so no module assumes a
  Sentinel-2 band layout for another sensor.
- **Pure engine, separate store** — `event_engine` works on plain dicts (testable, portable); `event_store` persists them.
- **Explainability** — association decisions, thresholds, grid, provider/collection and software version are stored in
  each event's provenance and history.

## 2. Data flow of one investigation

1. `discover()` → `search_observations()` → STAC search (server-side cloud filter), `item_to_observation()`, coverage,
   `deduplicate_observations()` (identical footprint → keep latest generation; different footprints → same-day mosaic), gaps.
2. `select_observations()` → per-month/quarter/year least-cloudy pick, optional season months, even thinning to `max_count`.
3. `make_grid()` → local UTM grid at the requested cell size (auto-coarsened above `max_grid_dimension`).
4. `load_sequence()` → concurrent `load_observation()` (signed hrefs, WarpedVRT window reads, mask, indices, same-day fill),
   per-observation clear fraction and status log.
5. `analyze_pairs()` → `compare_scenes()` (signed Δ, loss/gain masks) → `extract_detections()` (sieve + polygonise,
   per-polygon statistics, uncertainty flags, evidence score).
6. `process_detections()` → chronological association against non-resolved events of the same ROI / overlapping bbox:
   CREATE or ATTACH (UPDATE), ambiguity + merge candidates, opposite-signal relations.
7. `event_store.upsert_change_event()`, `save_run()`, `mark_roi_checked()`; UI/CLI render report and exports.

## 3. Change Event schema 1.0 (stored as JSON document + indexed columns)

```json
{
  "event_id": "TM-…", "schema_version": "1.0", "roi_id": "ROI-…", "roi_name": "…",
  "geometry": {"type": "Polygon|MultiPolygon"}, "centroid": {"type": "Point"}, "bbox": [w,s,e,n], "affected_area_ha": 0.0,
  "first_observed_at": "YYYY-MM-DD", "last_observed_at": "YYYY-MM-DD",
  "onset_window": {"after": "date of earlier image", "before": "date of later image", "note": "…"},
  "event_type": "candidate_change", "change_category": "vegetation_loss_signal", "index": "ndvi",
  "semantic_states": {"before": null, "after": null, "status": "not_established"},
  "observations": [{"item_id": "…", "date": "…", "collection": "…", "platform": "…", "cloud_cover_pct": 0.0}],
  "detection_records": [{"detection_id": "DET-…", "geometry": {}, "area_ha": 0, "mean_delta": 0, "before": {}, "after": {},
                          "uncertainty_flags": [], "evidence_score": 0.0, "association": {"reason": "…", "ambiguous": false}}],
  "evidence_records": [{"evidence_id": "EVD-…", "kind": "land_cover_composition", "source": "…", "stance": "context"}],
  "hypotheses": [{"hypothesis_id": "HYP-…", "statement": "…", "status": "unknown", "supporting_evidence": [], "contradicting_evidence": []}],
  "related": [{"event_id": "…", "relation": "merged_into|split_from|opposite_signal_overlap"}],
  "confidence": {"evidence_score": 0.0, "method": "heuristic_uncalibrated_v1 …", "supporting_detections": 1},
  "uncertainty": {"flags": [], "notes": [], "association_ambiguity": false},
  "forecast": {"status": "not_available", "reason": "…"},
  "review_status": "pending|confirmed|rejected|needs_more_evidence",
  "lifecycle_state": "candidate|analyzing|verified|monitoring|escalated|resolved",
  "provenance": {"run_id": "…", "provider": "…", "collection": "…", "processing": {}, "association_config": {}, "software_version": "0.3.4"},
  "history": [{"at": "…", "action": "CREATE|UPDATE|TRANSITION|REVIEW|MERGE|SPLIT|RESOLVE|ESCALATE|NOTE|ADD_EVIDENCE|ADD_HYPOTHESIS", "actor": "…", "details": {}}]
}
```

Lifecycle transitions (enforced): candidate→{analyzing, monitoring, resolved}; analyzing→{candidate, verified, monitoring,
resolved}; verified→{monitoring, escalated, resolved}; monitoring→{verified, escalated, resolved}; escalated→{verified,
monitoring, resolved}; resolved→{monitoring} (re-open). Resolved events are excluded from automatic association.

Association criteria (defaults in `AssociationConfig`): same `change_category`; IoU ≥ 0.10 **or** overlap of the smaller
geometry ≥ 0.50 **or** edge distance ≤ 25 m (adjacent expansion); time gap ≤ 400 days. Score = 0.6·spatial + 0.4·temporal;
second-best within 0.10 → `ambiguous` (merge candidate, never auto-merged).

## 4. Migration path (prepared, not implemented)

| Now | Next | Notes |
|---|---|---|
| SQLite `tm_events.doc_json` + bbox columns | PostgreSQL + PostGIS: `geometry(MultiPolygon,4326)` GiST index, `doc JSONB`, `tstzrange` for onset window | `event_store` is the only module touching SQL; keep its function signatures. |
| `tm_event_history` | append-only audit table (+ actor identity from OIDC) | already append-only (INSERT OR IGNORE). |
| `related`, `evidence_records`, `hypotheses` arrays | Neo4j nodes/edges: Region CONTAINS Event, Event OBSERVED_IN Observation, SUPPORTED_BY / CONTRADICTED_BY Evidence | export the arrays as edges; keep IDs stable (`TM-`, `EVD-`, `HYP-`, `DET-`). |
| Evidence records (land cover, OSM) | Permission-filtered spatiotemporal retrieval (Qdrant/hybrid) | evidence records already carry source, licence, stance, caveat. |
| `workflow.run_investigation()` | FastAPI endpoint + background job queue | the function is UI-independent and returns plain data. |
| `check_for_new_observations()` | Scheduled watchlist polling + notifications | records `last_checked_at` / `last_seen_acquisition`. |
| Rule-based `event_engine` | Agent tools (LangGraph or similar) calling the same deterministic functions | agents should call these functions, never write SQL directly. |

## 5. Target platform (long-term, from the handbook)

EO sources → ingestion & quality → screening & detailed vision → Change Event Engine → evidence & reasoning →
prediction & delivery, with PostGIS / Neo4j / Qdrant / object storage and cross-cutting OIDC/RBAC/ABAC, audit, encryption
and MLOps. The prototype implements the first four layers at MVP depth; see `ROADMAP.md`.
