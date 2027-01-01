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

