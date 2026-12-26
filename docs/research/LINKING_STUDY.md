# Linking study

**Question.** Two change patches come from different dates. Do they belong to the same place? The study compares a learned link probability with a distance rule that was tuned with the same care.

The code is in [`experiments/linking_study/`](../../experiments/linking_study/), the saved results in its folder `results/`, and the rules set beforehand in [PROTOCOL.md](../../experiments/linking_study/PROTOCOL.md). None of the link models of this study is used in the application.

![Steps of the method](figures/linking/flow.png)

## Data

| | SpaceNet 7 | SMART, 25 regions | SMART, final test |
|---|---|---|---|
| Meaning of a place | building | construction site | construction site |
| Areas (with links to test) | 60 (44) | 25 (25) | 20 (20) |
| Independent groups | 33 | 15 | 20 |
| Change patches | 9,972 | 36,686 | 19,888 |
| Scored pairs up to 250 m | 23,159 | 44,739 | 23,656 |
| of these in the same place | 3.6 % | 77.5 % | 50.6 % |

The detector, the link model and all settings used for an area were fitted on other areas. The 20 windows of the final test were not downloaded or looked at before the method was fixed.

## Detection of new buildings, 60 areas

| Method | Pixel F1 (95 % interval) | Precision | Recall |
|---|---|---|---|
| Index NDBI | 0.041 (0.029–0.058) | 0.022 | 0.286 |
| Boosted trees on single pixels | 0.266 (0.192–0.338) | 0.248 | 0.287 |
| Network, one image pair | 0.368 (0.300–0.415) | 0.354 | 0.384 |
| Network, averaged over four pairs | 0.382 (0.319–0.428) | 0.356 | 0.411 |

Size decides what is found: 2 % of the buildings below 50 m² and 73 % of those above 1,000 m².

![Share of new buildings found, by size](figures/linking/sizes.png)

## Linking

![Association accuracy of all methods with 95 % intervals](figures/linking/forest.png)

AssA is the association accuracy. The difference is measured against the tuned outline distance.

| Method | Buildings | Difference | Sites, 25 regions | Sites, final test | Difference |
|---|---|---|---|---|---|
| Never link | 0.854 | −0.089 to −0.051 | 0.471 | 0.454 | −0.355 to −0.255 |
| Overlap with last outline | 0.901 | −0.038 to −0.006 | 0.508 | 0.489 | −0.318 to −0.220 |
| GeoPulse 0.6, fixed rules | 0.772 | −0.186 to −0.116 | 0.642 | 0.603 | −0.206 to −0.107 |
| GeoPulse 1.0 and 1.1, link score (**the application**) | 0.910 | −0.025 to −0.002 | 0.551 | 0.529 | −0.279 to −0.182 |
| Centre distance, tuned | 0.905 | −0.031 to −0.005 | 0.786 | 0.735 | −0.046 to −0.003 |
| **Outline distance, tuned** | 0.923 | reference | 0.795 | 0.760 | reference |
| **Learned link, first version** | 0.935 | 0.002 to 0.022 | 0.772 | 0.728 | −0.057 to −0.006 |
| **Learned link, second version** | 0.938 | 0.004 to 0.026 | 0.787 | 0.740 | −0.041 to 0.001 |

- **Buildings.** The learned link is better by 0.012. It gains by leaving single patches alone, not by finding more true links. The confirmatory value is the first version, because the second was chosen with these areas in view.
- **Construction sites.** The learned link has no advantage. The tuned rule joins everything within 80 m.
- **The application.** Its link score is below the tuned distance in all three datasets.

## Is the probability right?

![Stated probability against observed share](figures/linking/calibration.png)

For buildings the calibration error is 0.002. That limit is easy to pass, because only 3.6 % of the pairs are true; for pairs with a stated probability of at least 0.1 the error is 0.039. For construction sites in new places it is 0.153, and the probabilities are too high.

## Why the rules disagree

![Share of pairs in one place by distance, and accuracy for each limit](figures/linking/definition.png)

Two patches 20 to 40 m apart belong to the same building in 3 % of the cases and to the same construction site in more than 80 %. The most likely reason is the definition of a place: both answers are right for their own dataset. The datasets also differ in other ways, so this is an interpretation and not a proof. A limit taken from one dataset fails for the other. A few labelled regions are enough to set it: four groups of regions gave 0.753 and fifteen gave 0.760.

## Hypotheses

| | Buildings | Construction sites |
|---|---|---|
| **H1** learned link better than the tuned distance | holds, small gain | fails |
| **H2** calibration error at most 0.05 | holds, but the limit was easy | fails |
| **H3** checking uncertain links first helps more than random checks | holds | in part |
| **H4** network better than single pixels, 60 areas | holds | not tested |

The protocol first named the transfer from buildings to construction sites as the confirmatory test. The learned link lost that test (0.555 against 0.587). The final test replaced it and answers an easier question.

## Limits

- The histories are short, 4 to 10 dates for each area.
- Only patches that were detected can be linked.
- Each network was trained once per fold, so the variation between training runs is unknown.
- With 15 to 33 independent groups the intervals tend to be too narrow.
- Linking was not tested for deforestation, mining, floods or other changes.
