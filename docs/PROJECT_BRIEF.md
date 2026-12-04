# TerraMind Project Brief

> Updated for prototype v0.3.4 (2026-12-04). The project definition is unchanged; for what the prototype actually implements see `IMPLEMENTATION_STATUS.md`.

## Executive definition

TerraMind is a proposed evidence-grounded geospatial intelligence platform that turns repeated Earth Observation into persistent, explainable, and continuously updated records of geographic change. It is designed for users who need more than a one-off difference mask: analysts need to know what changed, where, when it was observed, how it evolved, what other data supports a possible explanation, what remains uncertain, and whether the region should be monitored again.

## Problem

Conventional bitemporal workflows commonly compare two images and output a change mask, class label or caption. Those outputs are useful but do not automatically create a continuous event history or connect later observations to prior detections. Operational interpretation also needs geographical context, source provenance, uncertainty, access control and follow-up workflows. Real-world imagery has clouds, sensor differences, irregular acquisition times, varying resolution and incomplete coverage.

## Proposed system

A user defines an ROI through a place, bounding box, polygon or boundary file and selects a time interval or monitoring objective. TerraMind queries suitable EO catalogs; quality-checks and prepares the data; screens the region; runs appropriate vision models; and creates or updates persistent Change Events. An evidence layer retrieves contextual data by space, time, subject and access policy. Candidate explanations are stored as hypotheses and evaluated against supporting and contradicting evidence. The system reports uncertainty, asks for more evidence or human review when necessary, and eventually uses sufficiently long event histories for forecasting and alerting.

## Core Change Event

A Change Event is a persistent record, not a single model prediction. It may include:

- Event ID, schema version, tenant/org and access classification.
- Geometry, centroid, ROI reference and affected-area estimate.
- First/last observed dates and observation sequence.
- Source item IDs, platform, sensor, collection, acquisition and processing dates.
- Change class and possible before/after land-cover transition.
- Model version, mask/geometry, confidence and quality flags.
- Evidence references, source provenance, support/contradiction relation.
- Candidate hypotheses and confidence/uncertainty fields.
- Forecast horizon, output range, interval and calibration status where available.
- Lifecycle/review state, human decision and audit/provenance record.

Suggested lifecycle: Candidate -> Analyzing -> Verified -> Monitoring -> Escalated -> Resolved. The state machine must be validated for the selected use cases; it is not assumed that every event traverses every state.

## Research direction

The strongest intended direction is the integration of persistent event-centric temporal memory, traceable contextual evidence, explicit uncertainty, active evidence acquisition and closed-loop monitoring. Change-Agent and Change-LISA are anchor works, so TerraMind must not claim that LLM-based interpretation or instruction-conditioned masks are novel. A formal prior-art review is still needed.

## Geographic design

The platform should accept ROI geometries anywhere the selected data provider has coverage and accessible products. It is globally capable by architecture, not a promise of continuous real-time imagery for every location. Use coarse screening and detailed processing only for prioritized candidate areas. Report native resolution, acquisition date, quality, coverage and gaps.

## Intended users

Geospatial analysts, government and urban-planning departments, environmental/forest agencies, disaster-management bodies, water-resource teams, infrastructure and mining operators, researchers and authorized enterprise monitoring teams.

## Expected output for an ROI

1. ROI map, selected boundary and data-coverage summary.
2. Observation timeline with true acquisition dates and source metadata.
3. Before/after imagery and change layers.
4. Event list with locations, dates, classes, affected-area estimates and confidence.
5. Event history with linked observations.
6. Evidence panel listing sources that support or contradict hypotheses.
7. Uncertainty and data-gap notes.
8. Forecast only when supported by adequate historical data and evaluation.
9. Downloadable report, event exports and optional watchlist/alerts.

## Applications

Disaster impact and recovery, forest disturbance and regrowth, urban/infrastructure development, road corridor changes, mining/quarry expansion, reservoir and watershed monitoring, coastal erosion, agricultural land-use transitions, wetland/protected-area monitoring and landslide/terrain-disturbance assessment. These are candidate applications; each requires domain-specific validation and sufficient data.

## Non-goals and cautions

- Do not promise live video or daily clear imagery for any ROI.
- Do not infer construction legality from imagery alone.
- Do not claim exact event onset if observations only bracket the change.
- Do not treat NDVI difference as semantic change or model accuracy.
- Do not treat LLM explanations as verified causes.
- Do not use a 5.8 m or 10 m image as proof of lane-level or small-object detail.
- Do not train forecasts without sufficient temporal observations and labels.
