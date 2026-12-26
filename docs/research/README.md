# Research overview

This page describes what was asked, how it was tested and what came out. It separates four things that are easy to mix up:

| Kind | Where | In the application? |
|---|---|---|
| Functions of the application | `terramind/`, `terramind_api/`, `frontend/` | yes |
| Tests of these functions | `experiments/platform/`, [PLATFORM_RESULTS.md](PLATFORM_RESULTS.md) | – |
| Linking study with its own networks and link models | `experiments/linking_study/`, [LINKING_STUDY.md](LINKING_STUDY.md) | **no**, research only |
| Future work | end of this page | no |

## Objectives

1. Detect change of vegetation, water, buildings and surface roughness from free satellite data.
2. Link detections of many dates into events with a history that can be checked.
3. Use these events for forecasting, monitoring, search and explanation in one application.
4. Measure each part on real data and report where it fails.

## Research questions and answers

| Question | Short answer |
|---|---|
| **RQ1** Does a compact network find new buildings in 10 m images better than index thresholds and a single-pixel model? | Yes. F1 0.368 against 0.266 and 0.041 over 60 areas. Most small buildings stay invisible. |
| **RQ2** Does a learned link probability group detections better than the best tuned distance rule? | For buildings slightly, for construction sites not. |
| **RQ3** Is this probability right in unseen places, and does it show which links to check first? | On average for buildings; too high for construction sites in new places. Checking borderline links helps, but a distance rule can order them as well. |
| **RQ4** Does linking carry over between definitions of a place? | No. The best limit is 0 to 5 m for buildings and 80 m for construction sites. |
| **RQ5** Do forecasts beat simple guesses on past dates? | For events clearly up to six months ahead, barely at one year. For built-up land it depends on the region. |
| **RQ6** Can stored records be searched and explained on an ordinary computer? | Search works on constructed questions. The correctness of the written texts was not judged independently. |

## Method

```mermaid
flowchart LR
  subgraph D["Data"]
    SN["SpaceNet 7<br/>60 areas, tracked buildings"]
    SM["IARPA SMART<br/>25 regions + 20 new windows"]
    S2["Sentinel-2 and Sentinel-1"]
  end
  D --> SP["Geographic split<br/>areas within 250 km stay together"]
  SP --> TR["Train detector and<br/>link model, tune settings"]
  TR --> TE["Test on places<br/>not used for fitting"]
  BL["Baselines tuned<br/>with the same care"] --> TE
  TE --> CI["95 % intervals<br/>from whole groups of areas"]
  CI --> RES["Results, also the<br/>negative ones"]
```

- **Split.** Areas closer than 250 km are always in the same part, because neighbouring areas look alike.
- **Protocol.** Hypotheses, methods and measures of the linking study were written down before its full experiments. All later changes are listed in the [protocol](../../experiments/linking_study/PROTOCOL.md). It was not registered with an outside service, so its date cannot be checked independently.
- **Baselines.** Index thresholds and gradient boosting on single pixels for detection; never linking, overlap, tuned distances and both GeoPulse engines for linking; "no change" and "same season of last year" for event forecasts; "no change" and a neighbour rule for growth; plain word search for retrieval.
- **Measures.** Pixel F1, precision, recall and IoU; association accuracy (AssA, from the HOTA tracking measure), pair F1, split and mixed places; Brier score and expected calibration error; mean absolute error and coverage of the 80 % range; figure of merit for the places of growth; precision and recall of the first results for search.
- **Intervals.** 95 % intervals come from drawing whole groups of areas with replacement 2,000 times. They are not corrected for the number of comparisons.

## Data

| Data | Used for | Truth |
|---|---|---|
| SpaceNet 7, 60 areas, 2017 to 2020 | detection, linking of buildings | building outlines and identities drawn by people |
| IARPA SMART, 25 regions and 20 further windows | linking of construction sites | site outlines drawn by people |
| Sentinel-2 L2A, Sentinel-1 GRD | input of all methods | – |
| Yearly land cover, 2017 to 2025 | growth and land-cover outlook | the maps themselves, made by a model |
| Four study regions: Akurdi/Pimpri, Navi Mumbai, Thane Creek, Manhattan | event forecasts, whole system | later images; no labels made by people |

Sources and licences are in [DATA_SOURCES.md](DATA_SOURCES.md). Datasets are not part of the repository.

## Main results

The numbers, tables and figures are in [LINKING_STUDY.md](LINKING_STUDY.md) and [PLATFORM_RESULTS.md](PLATFORM_RESULTS.md). Three notes on reading them:

- The network of the application (F1 0.297 on 15 areas) and the networks of the study (0.368 on 60 areas) were tested on different areas. On the same 15 areas the averaged study network reaches 0.279. There is no improvement from one to the other.
- "It works in 19 of 20 places" means that the analysis finished there. It says nothing about accuracy.
- Texts written by the language model were judged by the AI coding assistant used in the development. That is not an independent review, and these counts are not used as evidence for correctness.

## Reproducing the results

[experiments/README.md](../../experiments/README.md) lists every script, its input and its order. The saved result files are in the repository, so tables and figures of the platform tests can be made again without downloading data. Repeating the experiments needs the public datasets and about a day of computing per part on four processor cores.

## Future work

1. Replace the link score of the application with a tuned distance or the learned link, and show the definition of a place as a setting.
2. Give a link model the definition of a place as an input.
3. Label a few hundred events of other kinds in the study regions, to measure vegetation, water and radar events for the first time.
4. A stronger building detector and seasonal baselines for vegetation.
5. A study with real users.
