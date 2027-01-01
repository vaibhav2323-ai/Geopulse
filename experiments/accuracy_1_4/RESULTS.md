# Results of the accuracy studies of version 1.4

The rules were fixed before the results: [PROTOCOL.md](PROTOCOL.md).

## Lasting or yearly: water

Share of detections named rightly, mean over places. Opened once with the settings of commit e8086a9 (`lasting.py ... test`).

| 20 test places, never used before | detections | places | 1.3 | 1.4 |
|---|---|---|---|---|
| water that comes and goes: called yearly | 255 | 6 | 0.627 | **0.800** |
| water that is always there: not called lasting | 776 | 9 | 0.991 | 0.997 |
| land turned to water or back: called lasting | 143 | 4 | 0.628 | **0.704** |
| mean | | | 0.749 | **0.834** |

The condition of the protocol is met: the mean rises and none of the three falls. The new rule is used. How far this carries:

- The first row rests on few places. The jump comes mainly from one place with a single detection (Shasta). Over the four places with five detections or more the rate is 0.69 before and 0.70 now, and over all detections it is 128 of 255 with both rules. **This row does not show an improvement for water that comes and goes.**
- The third row improves mainly at one place (Volta, 53 to 82 % of 17 detections). Sudd stays at 0 of 5.
- False "lasting" on permanent water falls from 10 to 3 of 776.
- At Baihetan only 23 % are called yearly. The dam was filled in 2021, and the reference map ends in 2021, so "lasting" is probably right there and the reference out of date. The number was not corrected for this.
- Of 20 places, 11 had detections that fit a group. The reference is a map made from satellites, not observations by people.

## Lasting or yearly: plants (rule unchanged from 1.3, first test on 20 new places)

| | detections | places | right |
|---|---|---|---|
| cropland: called yearly | 720 | 6 | 0.926 |
| dry grassland: not called lasting | 720 | 6 | 0.992 |
| forest loss: called lasting | 300 | 5 | 0.407 (mean of places), 0.697 (all detections) |

The season is recognised well on new continents. Lost forest is not: 53 of 300 are called "returned", because grass and shrubs turn a clearing green within a year or two, and 27 "yearly". Two places had only 2 detections each, both wrong. The app now says at such a place that green again does not mean that the same plants are back.
