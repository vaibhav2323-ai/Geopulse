# Results: detection in version 1.3

Protocol: [PROTOCOL.md](PROTOCOL.md), written first. Raw numbers: the JSON files in this folder. Programs: `buildings.py`, `reliability.py`, `collect_series.py`, `seasons.py`, `radar.py`.

## Buildings: the network stays as it is

Truth: outlines of new buildings drawn by people (SpaceNet 7). 15 test places. They had been used once before, for version 1.1, so this is not a fresh test.

| Method | F1 on 10 places for the choice | F1 on 15 test places |
|---|---|---|
| **network, first against last image (used)** | 0.347 | **0.305** |
| network, mean of mirror images and of two dates (best on the 10) | 0.361 | 0.302 (difference −0.012 to 0.013) |
| network, change must be seen on the last two images | 0.341 | 0.285 |
| trees on all months, no network | 0.271 | 0.170 |
| trees on the pixels of two dates, no network | 0.235 | 0.223 |
| fall of NDVI or rise of NDBI | 0.072 | 0.031 |

The best candidate of the 10 places was not better on the 15, so nothing was replaced. Networks trained on more places reached 0.27 to 0.28, also not better.

What the network finds on the test places:

| Size of the new building | Found |
|---|---|
| under 150 m² (less than 2 cells) | 13 % |
| 150 to 400 m² | 32 % |
| over 400 m² | 51 % |

The score is informative. The app now shows this table beside a building score:

| Score of a patch | Patches that touch a new building, 15 test places | 10 other places |
|---|---|---|
| under 0.45 | 18 % | 25 % |
| 0.45 to 0.60 | 35 % | 47 % |
| 0.60 and more | 64 % | 69 % |

Small buildings stay the main weakness. At 10 m per pixel, a house of 100 m² is one mixed pixel. Free images with finer pixels do not exist for the whole world.

## Plants and water: lasting or seasonal

Places: 36 windows of 3 km, 18 to choose the rule and 18 for the test, which was opened once. Reference: maps of other groups (Hansen forest loss, ESA WorldCover, JRC surface water). These maps have errors of their own and are not labels for these events.

| On the 18 test places | Before | New rule |
|---|---|---|
| Real forest loss wrongly called a season (132 detections, 4 places) | 52 % | **0.8 %** |
| Cropland cycle recognised as a season (826 detections, 6 places) | 85 % | **96 %** |
| Seasonal water recognised as a season (184 detections, **2 places**) | 85 % | 64 % |

For plants the rule is clearly better. For water it names the season less often, on two places only. Of the 184 seasonal water detections, 117 were called yearly, 31 "went back", 16 unclear (the old hint is used there) and 20 (11 %) were wrongly called lasting. So "it lasted" on water needs a look at the pictures.

The rule needs about one and a half years of images before the change. Without them the app says "not checked" and keeps the old, weaker hint about the time of year.

## Radar

**On ground that did not change.** Share marked by the comparison at 3 dB, as the app does it. Windows of 3 km; fields, built-up land and forest from ESA WorldCover and Hansen. Two of the 14 windows had no radar image for one date and were left out.

| Ground | Same season, one year apart | Opposite season | Opposite season with the new check |
|---|---|---|---|
| Fields, 3 places for the choice | 0.9 % | 17.5 % | 0.8 % |
| Fields, 3 test places | **28.1 %** | 27.2 % | 14.4 % |
| Built-up land, 4 and 2 places | 1.9 %, 1.6 % | 2.4 %, 0.8 % | 1.8 %, 0.8 % |

On farmland a radar signal alone therefore says little. Another crop than last year is enough for it.

**Real changes.** Radar finds almost no forest loss (0.5 % and 1.3 % of the cells). At places with new buildings (SpaceNet 7, January 2018 to July 2019):

| | 10 places: new building cells marked | other ground marked | 15 places: new building cells marked | other ground marked |
|---|---|---|---|---|
| before | 28.9 % | 7.1 % | 10.7 % | 8.6 % |
| wider smoothing | 26.9 % | 6.2 % | 10.1 % | 8.0 % |
| new check, whole patches | 24.6 % | 4.7 % | 8.9 % | **3.3 %** |

The new check compares the newer image also with the same month of a year before the change. It removes 62 % of the wrong marks on the 15 places, but also 17 % of the right ones. Our condition was that at least 90 % of the right ones stay, so the app does **not** delete these patches. It marks them as "probably the season", ranks them lower and says why. Wider smoothing met the condition, but the relation of right to wrong marks did not get better on the 15 places (1.25 before and after), so it was not adopted.

The check reads one more set of radar images when the two dates are of different seasons. This costs about as much time as one more date in the analysis.
