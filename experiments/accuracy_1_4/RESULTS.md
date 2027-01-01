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

## 1. Linking of building-site events: the rule of 1.3 stays

**No rule passed the first step of the protocol, so the 19 new windows were not opened.** They stay free for a later version.

On the 65 areas seen before, 36 % of the 1,921 sites with work on several dates are split over two or more events. To see whether that can be repaired, every pair of building
events within 160 m was labelled by the outlines that people drew (5,505 pairs; for 20,366 more the labels say nothing).

| Distance between two events | Pairs | Really one site | 95 % interval (areas drawn again) |
|---|---|---|---|
| up to 60 m | 994 | 56 % | 50 to 63 % |
| 60 to 80 m | 966 | 42 % | 34 to 50 % |
| 80 to 110 m | 1,359 | 33 % | 26 to 39 % |
| 110 to 160 m | 2,186 | 24 % | 18 to 30 % |

Joining at 60 m would be wrong nearly as often as right. What was tried to tell the cases apart (areas in five folds, never the same area for learning and checking):

| Sign | How well it sorts pairs (0.5 = guessing, 1 = perfect) |
|---|---|
| Distance alone | 0.64 |
| Distance, size, shape, dates, pauses, neighbours and the colours of both places together | 0.62 |
| Weaker change that the network sees on the ground between the two (17 areas) | 0.57, and with distance 0.665 against 0.662 for distance alone |

Two events that were seen on the same dates are not more often one site than two that were not. So a rule that lowers splitting here pays for it with wrong joins.
**What 1.4 does instead:** the page of a building event lists neighbours up to 110 m away with the share above, and a person can join them with two clicks.

## 2. New buildings: no improvement, the network stays

The idea: compare the mean of up to three images before with the mean of up to three after, so that one hazy or wet image matters less. Truth are the outlines of new buildings that people drew (SpaceNet 7).

**Training did not help.** Starting from the present network, the best F1 on the 10 choice places was 0.351 before the first step and between 0.337 and 0.345 in 1,000 steps (learning rate 1.5e-4, `buildings_training_log.json`). A higher rate had made it worse (0.275), and a lower one gave 0.343 after 200 steps and was stopped. So the choice was the idea with the three present networks as they are (0.351 against 0.347, threshold 0.12).

**Counted once on the 15 test places** (used twice before, in 1.1 and 1.3):

| | Precision | Recall | F1 | IoU | under 150 m² | 150 to 400 m² | over 400 m² |
|---|---|---|---|---|---|---|---|
| **network, first against last image (stays)** | 0.284 | 0.329 | **0.305** | 0.180 | 13 % | 32 % | 51 % |
| up to three images per side | 0.277 | 0.301 | 0.289 | 0.169 | 12 % | 27 % | 45 % |

The 95 % interval of the difference in F1 is −0.033 to 0.013, so by the protocol nothing changes. Together with the nine ways that 1.3 tried, this is the tenth that did not help. What is missing is probably finer images or many more labelled places, not another way to use these.
A house under 150 m² covers less than two pixels of 10 m. GeoPulse does not claim to find such houses reliably.

## 4. Radar: farmland that did not change

1.3 compared a change with one earlier year, and only when the two images were of different seasons. 1.4 compares it with up to two earlier years in every case. A patch gets the mark
"already looked like this in an earlier year" when at least half of its cells stay within 1.5 dB of one of them. Marked patches are kept, rank lower and are explained.

Choice on 14 windows and 17 SpaceNet 7 places seen before (`radar_dev.json`; 8 of the 25 places have no radar image of July 2016):

| Unmarked share of | none | 1.3 | **1.4** | stricter: 3 dB |
|---|---|---|---|---|
| unchanged fields, images a year apart | 14.7 % | 14.7 % | **2.8 %** | 1.6 % |
| unchanged fields, different seasons | 21.5 % | 6.7 % | **5.7 %** | 0.2 % |
| cells of really new buildings (labels by people) | 15.6 % | 14.0 % | **13.0 %** | 10.9 % |
| other ground around them | 5.8 % | 4.7 % | **3.9 %** | 2.7 % |

The strict rule was not taken because it hides a quarter of the new buildings that 1.3 showed without a mark.

**Test on new windows, opened once after the rule was frozen** (`radar_test.json`). Seven windows have unchanged fields, six unchanged built-up ground. Saskatchewan has no radar image for two of the dates and is missing.

| Unmarked share of | 1.3 | **1.4** |
|---|---|---|
| unchanged fields, a year apart | 12.8 % | **1.9 %** |
| unchanged fields, different seasons | 4.6 % | **0.7 %** |
| unchanged built-up ground, a year apart | 0.73 % | 0.41 % |
| unchanged built-up ground, different seasons | 1.25 % | 0.83 % |

- It is better or equal in all seven field windows. Much of the gain comes from two (Kherson 42 to 0.2 %, Beauce 33 to 7 %).
- "Unchanged" means cropland in a land-cover map, not a check by people. Kherson was a war zone in 2022, so a part of its change may be real.
- The price: about 1 of 14 new-building cells that radar showed without a mark now carries one. Radar alone still finds only 15.6 % of these cells.
- Both earlier years were present here. An analysis whose first image is from its first year has one of them, read as one extra image.
