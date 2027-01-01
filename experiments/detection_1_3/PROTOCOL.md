# Protocol: detection in version 1.3

Written before any result of this study was computed.

## Buildings

Truth: SpaceNet 7 building footprints, drawn and followed by people, on Sentinel-2 images of 60 places. The places are split by distance as in version 1.1: 35 to train, 10 to choose, 15 to test. The network in the application was trained on the 35 places.

**Honest limit:** the 15 test places were used once in version 1.1 to report the network. They are used once more here. This study therefore fixes its one candidate on the 10 places before it opens the 15.

Candidates, all with the installed network unless named otherwise:

| Name | What it does |
| --- | --- |
| now | first image against last image, as the application does today |
| flips | mean over the picture and its three mirror images |
| dates | mean over the two earliest against the two latest images |
| flips and dates | both |
| shift | mean over the older image moved by 0 and by 1 pixel in four directions (registration error) |
| lasting | lower of the scores against the last and the second-last image (a change must stay) |
| pixel trees | gradient-boosted trees on the 5 bands of both dates and three indices, no network |
| pixel trees, months | the same trees on the medians of three early and three late images |
| index | fall of NDVI or rise of NDBI |

Choice: the candidate with the highest pixel F1 on the 10 places, at its best threshold there. It replaces the present method only if, on the 15 test places, the 95 % interval of the F1 difference (10,000 resamples of places) is above zero.

Also reported, never used for the choice: buildings found by size (under 150, 150 to 400, over 400 m²), share of detected patches that touch a new building, F1 by difference in season, time and memory.

## Vegetation

Question: does a loss signal stay, come back, or belong to a yearly cycle? The application gets a class computed from the whole image series. Checked against Hansen Global Forest Change (loss year, made by another group from Landsat) and against ESA WorldCover cropland. These are maps with errors of their own, not human labels for these events. Classes are worded as "derived from the images".

## Water

Same idea, checked against the JRC Global Surface Water seasonality and transition layers.

## Radar

No truth exists. Measured: share of area marked between two periods in which independent data shows no change, and the effect of the speckle steps on it.
