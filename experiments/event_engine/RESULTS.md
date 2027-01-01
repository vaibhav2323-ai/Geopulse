# Linking detections into Change Events: four methods compared

What was measured: `terramind.event_engine.process_detections`, the code the app runs, on detections with known identity. Run it again with
`compare.py` (this folder). The labels and detections are those of the linking study in `experiments/linking_study`.

| Method | What it does |
| --- | --- |
| rules | fixed overlap rules of version 0.6 |
| confidence | learned link model, the default until now ("existing") |
| distance | nearest known outline within a limit per change category, ties decided by shared part and size (new default) |
| geometry | weighted agreement of overlap, shape, area and distance, lowest score 0.3 |

## Development areas (used to choose settings)

60 areas with labelled **buildings**, 9,972 detections:

| Method | Accuracy | Fragmented | Events that mix places | Precision | Recall | ms per detection |
| --- | --- | --- | --- | --- | --- | --- |
| rules | 0.812 | 27.6% | 19.9% | 0.143 | 0.729 | 1.38 |
| confidence (existing) | 0.925 | 23.1% | 8.5% | 0.545 | 0.753 | 0.95 |
| **distance, building, 5 m** | 0.931 | 21.4% | 7.4% | 0.546 | 0.773 | 0.72 |
| distance, site, 80 m | 0.679 | 6.4% | 42.1% | 0.091 | 0.938 | 1.94 |
| geometry, 5 m | 0.935 | 32.6% | 5.0% | 0.685 | 0.645 | 0.74 |

25 areas with labelled **construction sites**, 36,686 detections:

| Method | Accuracy | Fragmented | Events that mix places | Precision | Recall | ms per detection |
| --- | --- | --- | --- | --- | --- | --- |
| confidence (existing) | 0.551 | 80.3% | 0.4% | 0.984 | 0.007 | 1.05 |
| distance, building, 5 m | 0.553 | 80.6% | 0.3% | 0.984 | 0.007 | 0.89 |
| **distance, site, 80 m** | 0.697 | 46.5% | 11.2% | 0.882 | 0.046 | 1.96 |
| geometry, 5 m | 0.529 | 87.0% | 0.2% | 0.984 | 0.004 | 0.83 |

Limits of 0, 5, 10 and 20 m were tried on buildings and 40, 80 and 120 m on sites; 80 and 120 m are level on sites (0.726 and 0.724 on the
24 smaller areas), and 80 m mixes half as many events.

## One frozen run on construction-site areas kept for testing

20 areas, 19,888 detections, settings fixed before the run. These areas were already used once by the linking study, so this confirms that
the app behaves as intended. It is not a new independent test.

| Method | Accuracy | Fragmented | Events that mix places | Precision | Recall |
| --- | --- | --- | --- | --- | --- |
| confidence (existing) | 0.529 | 89.0% | 0.1% | 0.994 | 0.057 |
| distance, building | 0.524 | 90.0% | 0.1% | 0.991 | 0.054 |
| **distance, site** | 0.670 | 58.6% | 11.3% | 0.739 | 0.296 |

## What was decided

* The meaning of "one event" matters more than the method. The setting is called `place`, and the analyst chooses a building or a construction site.
* `building` is the default because choosing wrongly costs less: 0.15 on sites, against 0.25 for using the site limit on buildings.
* The learned model is kept as an option. It is not better than a distance limit on either kind of place.
* The geometry method mixes fewest places but fragments more, so it is an option for analysts who mainly want to avoid false links.
* Vegetation, water and radar have no labelled histories. Their limits are one or two pixels, and they are not validated.

Accuracy is the mean per area of association accuracy (shared links divided by all true and claimed links of a detection, averaged over detections).
"Fragmented" is the share of places seen on two or more dates that end up in more than one event.
