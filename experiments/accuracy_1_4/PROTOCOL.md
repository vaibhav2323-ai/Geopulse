# Protocol for the accuracy studies of version 1.4

Written on 1 January 2027, before any result of version 1.4 was computed. Everything that version 1.3 or earlier used for a final test counts as **seen** here and may only be used for development or for a comparison with 1.3.

## 1. Linking of building-site events

| Set | Use | Seen |
|---|---|---|
| SMART, 25 regions + 20 windows of the study + 20 windows of 1.3 (65 areas) | development, in five folds of whole places | yes |
| SpaceNet 7, 60 areas | check that single buildings do not get worse | yes |
| SMART, 19 new windows of 10 by 10 km (`pick_fresh.py`, `APART=100`) | the test that decides, run once | **no** |

Honest limit of the new windows: only 6 places are left that lie 250 km from every earlier one, so the distance was lowered to 100 km. Images, network (`fold2.pt`) and labels are made exactly as in 1.3.

Measures: accuracy (association accuracy, mean over areas), **fragmented**, **mixed**, continuity, purity, as in `event_engine/PROTOCOL_1_3.md`.

A rule is a candidate when, on the development areas, fragmentation falls and neither mixing nor accuracy gets worse than 1.3. Among candidates the lowest sum of fragmented and mixed wins; within 0.005 the simpler rule.
**Decision:** it replaces 1.3 only if on the 19 new windows fragmentation and mixing are both not worse (point values) and the 95 % interval (2,000 paired draws of areas) of at least one excludes zero. Otherwise 1.3 stays.

## 2. New buildings

One new idea is tried, because 1.3 already compared nine ways to use the present network: **several images per side**. The same network reads up to three images before and three after, and the mean of their features is compared. Trained on the 35 training places only, with one to three images per side, so that it also works with two images.
Choice of step and threshold on the 10 places. The 15 test places have been opened twice before; they are the only independent ones left, so the result is called a *repeated* test. It replaces the present network only if the 95 % interval of the F1 difference (10,000 draws of places) lies above zero. By size of building as before.

## 3. Lasting or seasonal: water and plants

New windows of 3 km, listed in `places.py` before any image was read, chosen from general knowledge.
- Water: 12 places to choose, 20 to test. Development may also use the 12 water places of 1.3.
- Plants: 20 places, test only. The plant rule is not changed unless the water work changes a shared part.

| Group | Reference | Right answer |
|---|---|---|
| seasonal water | JRC Global Surface Water 1984-2021 | yearly |
| permanent water | JRC and the yearly Impact Observatory land cover agree in all years | not "lasting" |
| land turned to water, or back, between 2018 and 2023 | Impact Observatory: the class is stable for two years or more on both sides | lasting |
| forest loss | Hansen 2020-2022 | lasting |
| cropland | ESA WorldCover | yearly |
| dry grassland without other change | ESA WorldCover | not "lasting" |

These references are maps made by other groups, **not labels by people**, and the land-cover maps come from the same satellite as ours. They can show that a rule is better than another, not how often it is right in general.
**Decision:** a new water rule is used if on the 20 test places the mean of the three water rates is higher than with the rule of 1.3 and none of the three falls by more than 5 points.

## 4. Radar on ground that did not change

Idea: a place where the same month already differs between earlier years needs a larger difference to count. Measured with one or two earlier years of the same month, and with the land-cover class.
Places: the 14 windows and 25 SpaceNet 7 places of 1.3 for the choice, 12 new windows (8 of them fields) for the test.
Kept: share of new-building cells that stay unmarked as doubtful (25 SpaceNet 7 places). Wanted: fewer stable cells left without a doubt mark. Patches are only ranked and explained, never deleted.

**Frozen after the development places, before the new windows were opened:** two earlier years of the same month, a patch is marked when at least half of its cells stay within 1.5 dB of
one of them (`years 2, margin 1.5`). Of the rules tried it leaves the least unchanged farmland unmarked among those that lose at most a tenth of the new-building cells that 1.3 left unmarked.
The app takes the earlier years from the images that an analysis reads anyway.

## Decisions made later are listed at the end of RESULTS.md, with the reason.
