# Change Event

A Change Event is the record of one place that changed. Detections are its input; the event is what users see, review, search and forecast. The code is `terramind/event_engine.py`, stored through `terramind/event_store.py`.

## What an event holds

| Part | Fields |
|---|---|
| Identity | `event_id`, `schema_version`, `roi_id`, `roi_name` |
| Place | `geometry` (outline of all its detections), `centroid`, `bbox`, `affected_area_ha` |
| Time | `first_observed_at`, `last_observed_at`, `onset_window` (the two images between which the change began) |
| Signal | `change_category`, `index` |
| Evidence | `detection_records` with outline, images, detector and link decision; `observations`; `evidence_records` |
| Judgement | `confidence.evidence_score` (a heuristic, **not** a probability), `uncertainty` with flags and notes |
| People | `review_status`, `hypotheses`, notes |
| Forecast | `forecast` with model, points, 80 % range and its error on past dates |
| History | `history`: every create, update, merge, split, transition and review with time and actor; `provenance` |

## From detection to event

```mermaid
flowchart TD
  D["New detection"] --> DUP{"Same image pair, signal<br/>and outline as before?"}
  DUP -- yes --> X["Not counted again"]
  DUP -- no --> C["Look for events nearby<br/>within the distance limit for this<br/>kind of change, matching signal,<br/>gap of at most 400 days<br/>(1,200 for building sites)"]
  C --> P{"Any event within<br/>the limits?"}
  P -- no --> N["CREATE a new event"]
  P -- yes --> U["UPDATE the best event"]
  U --> M{"Another event fits<br/>almost as well?"}
  M -- yes --> W["Note a possible merge<br/>for a person to decide"]
  M -- no --> E["Outline, dates and<br/>evidence score renewed"]
  W --> E
  E --> Z{"Parts more than 60 m apart?"}
  Z -- yes --> S["SPLIT into separate events"]
  Z -- no --> H["History entry"]
  S --> H
  N --> H
```

**Linking.** The default takes the nearest event within a distance limit: 5 m for a building, 45 m when "a whole building site" is chosen, one or two pixels for vegetation, water and radar. The comparison of all methods is in [RESULTS.md](../../experiments/event_engine/RESULTS.md), the change of version 1.3 in [RESULTS_1_3.md](../../experiments/event_engine/RESULTS_1_3.md).

**Link confidence (`link-logit-v1`),** the default until version 1.1 and now an option. A logistic model with six inputs: overlap (IoU), share of the smaller outline that is covered, distance, time gap, size ratio, and whether the signal is the same. It was fitted on 5,185 pairs from ten SpaceNet 7 areas; the values are in `terramind/models_store/link_model.json`. A link that is not an overlap may not make an event wider than 1,500 m.

**Merging.** Two events of a building site are joined when a later patch lies within the limit of both, because sites grow from several ends. This lowered split and mixed events together on areas that were not used before. Nothing is joined when a person judged one of the events, when the kinds differ, or when the result would be wider than the largest event size. The event that was stored first keeps its number. For all other kinds merging is not automatic: the user interface shows possible merges and a person decides.

**Growth.** Each event holds `growth`: the total ground after every date, the part that was new on that date, and a pattern (`single_date`, `growing` or `same_ground`). Splitting of parts that lie apart is automatic, except for events that an analyst has confirmed or rejected.

**Known weakness.** In the [linking study](../research/LINKING_STUDY.md) a tuned distance rule linked better than this score, for buildings and above all for construction sites. The older rules of version 0.6 can still be chosen with `method="rules"`.

## Lifecycle

New events start as *candidate*. The state is changed by a person, never by a detector. The arrows are the allowed changes in `ALLOWED_TRANSITIONS`.

```mermaid
stateDiagram-v2
  [*] --> candidate: created from a detection
  candidate --> analyzing
  candidate --> monitoring
  candidate --> resolved
  analyzing --> candidate
  analyzing --> verified
  analyzing --> monitoring
  analyzing --> resolved
  verified --> monitoring
  verified --> escalated
  verified --> resolved
  monitoring --> verified
  monitoring --> escalated
  monitoring --> resolved
  escalated --> verified
  escalated --> monitoring
  escalated --> resolved
  resolved --> monitoring: re-opened
```

A resolved event receives no new detections. When two events are merged, the second becomes *resolved* and points to the first, so nothing is lost.

The **review status** is separate from the state: *pending*, *confirmed*, *rejected* or *needs more evidence*.

## What the engine does not claim

- An event says that a signal changed. It does not say who did something or why.
- `onset_window` is a range between two images, not a date.
- Relations between events (near, followed by, same place, reversed) are positions in space and time, not causes.
