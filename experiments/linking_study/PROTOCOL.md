# Experiment protocol, written before any result of this study was computed
Date: 2026-12-25.

## Question
Can change detections from many satellite dates be linked into persistent construction sites better than with a tuned distance rule,
and can each link carry a probability that is right?

## Hypotheses
- H1 A learned link probability with global grouping has higher association accuracy (AssA) than the best distance rule tuned on the same data.
- H2 The learned probability is calibrated on places it was not trained on (expected calibration error at most 0.05).
- H3 Link uncertainty finds wrong links: checking the most uncertain links first corrects more errors than checking links at random.
- H4 The network detects new buildings better than a per-pixel model across all SpaceNet 7 areas, not only the earlier 15 test areas.
If H1 fails, the paper reports that simple distance is enough.

## Data
- D1 SpaceNet 7: building identities tracked by people. Five geographic folds; areas closer than 250 km stay together.
- D2 IARPA SMART: construction-site polygons drawn by people. Independent of D1. Distance is not used in the truth.
- Sentinel-2 L2A at 10 m for both.

## Truth
- D1 two detections are the same when they touch a common new building, otherwise different. No pair is dropped. Results also by distance class.
- D2 two detections are the same when they touch the same positive site polygon.
- Only pairs from different date intervals count. Detections that touch no labelled object take part in linking but are not scored; their share is reported.

## Methods
Never link; overlap with last outline; nearest centroid (tuned); outline distance with connected components (tuned); version 0.6 rules;
version 1.0 engine as shipped; logistic model refitted; boosted trees with geometry, spectral and context features.
Grouping: greedy in time order, connected components, average linkage. All settings are chosen on training folds only.

## Measures
Primary: AssA (association part of HOTA), averaged over areas with at least one linkable pair, and pooled. Secondary: pair precision, recall, F1,
split sites, mixed events. Calibration: Brier score, expected calibration error, reliability curve.
Intervals: 2,000 bootstrap draws of independent geographic groups, paired between methods. D2 is the confirmatory test; it is run with settings fixed on D1.

## Not possible here
No graphics card, no independent human judges. No language-model score is used as evidence in this study.

## Details fixed before results
- Detections: network only, at least 4 pixels, consecutive scenes at least 4 months apart, threshold from held-back training groups.
- D1 is scored fold by fold: detector, link model and all settings come from the other folds.
- D2 test one ("transfer"): everything fitted on D1. D2 test two ("local"): link model and settings fitted on the other SMART region groups.
- Every distance rule gets the same grouping methods and the same tuning as the learned models.
- AssA counts, for each labelled detection, itself plus the cross-date detections correctly joined, divided by the union of joined and true partners.

## Radar experiment (exploratory, added before any result)
Sentinel-1 VV composites (up to 4 passes of one track within 30 days of each Sentinel-2 date) on the SMART regions. Radar patches: VV increase of at least 3 dB,
at least 6 pixels. Questions: how many labelled sites are found by radar only, optical only and both; and is cross-sensor linking better
with the learned model than with a tuned distance, fitted on the other region groups.

## Detection experiment, details fixed before results
All 60 SpaceNet 7 areas, first against last scene, each area scored by a network that did not see its fold. Methods: NDBI index; boosted trees on single pixels;
network on one image pair; network averaged over four pairs (two earliest and two latest dates) and over flips. Thresholds come from the other folds.
Measures: pixel F1 (pooled and mean of areas), F1 with a one-pixel tolerance, share of new buildings touched by building size, and F1 under other label rules
(any coverage, 10, 25 and 50 percent).

## Change 1, made after a trial run on 14 areas with unfinished networks and before any full result
The trial showed that the best distance on SMART lay at the edge of the search range. Cause: joining a site with an unrelated patch cost nothing, because only
labelled patches were scored. The labels cover each area completely, so a patch that touches no labelled object is known not to belong to one.
New rule: such a pair counts as different. Patches within 20 m of an object without touching it, and patches on "ignore" sites, are left out as unclear.
Pairs of two unlabelled patches stay unscored. The first rule is still reported as a sensitivity check.
SMART regions are fitted in five blocks of whole region groups instead of one block per group, to limit computing time.

## Change 2, before any full result
Running all five networks on the SMART regions would take hours without a graphics card. One network is used there: fold 2, because it was trained on the most areas.

## Round 1 results (fixed as they are, reported in the paper)
SpaceNet 7: H1 and H2 hold. SMART: H1 fails (0.772 against 0.795 for the tuned distance, interval includes zero) and H2 fails (ECE 0.079, transfer 0.73).
Likely cause on SMART: two regions in the Emirates hold 86 percent of the training pairs, so the model learned mostly from them.

## Round 2, written before it was run
Changes allowed to the learned method, chosen only on SpaceNet 7 and the 25 SMART regions above: (a) weights that stop large areas from dominating the fit,
(b) constraints that a larger distance can never raise the probability and a larger overlap can never lower it. One recipe is then frozen.
Final test: 20 windows of 10 by 10 km from the second part of the SMART dataset, which had not been downloaded or looked at before. Rule for choosing them:
regions in order of the number of labelled sites; at least 250 km from every region used so far and from each other; in each, the window with the most sites.
Both Indian regions are kept if they qualify. Network, link model, distance limit and grouping come from the first 25 regions without any change.
The comparison with the tuned outline distance on this set is the confirmatory test of H1 and H2 for construction sites.

## Recipe frozen before the final test
Boosted trees, all evidence, balanced weights, distance and overlap constraints. Reason: best AssA on SpaceNet 7 (0.938) and within 0.001 of the best learned
version on the 25 SMART regions (0.787 against 0.788). The tuned distance is still ahead there (0.795), so a win on the final test is not expected.
Final settings are chosen on all 25 regions with the same nested procedure, then applied once to the 20 new windows.

## Final results
Final test, 20 windows: tuned outline distance 0.760, frozen recipe 0.740, difference -0.041 to 0.001; ECE 0.153. H1 and H2 fail for construction sites.
This final test replaced the transfer from D1 to D2 as confirmatory test. The transfer test was lost by the learned link (0.555 against 0.587).
Checks made after the final test, all exploratory: number of regions needed for the distance limit, correction for the share of true pairs, upper bound with
perfect answers, comparison of grouping methods, chance level of radar patches. The two GeoPulse engines were left out of the radar linking because of their run time.
