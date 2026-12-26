# Results (version 1.1.0)
All experiments ran on 24 December 2026 on a machine with 4 processor cores, 15 GB memory and no graphics card. Raw result files are in `experiments/platform/results/`. Weak results are listed as openly as good ones.

## Experiment A: does the neural network find new buildings better than the existing method?
**Data.** SpaceNet 7: building outlines drawn and tracked by people, 60 areas on six continents, 2017 to 2020. Input images are Sentinel-2 L2A from AWS sentinel-cogs. 35 areas for training, 10 for choosing settings, 15 for this test. Areas closer than 250 km are always in the same part. The test has 2,790,828 pixels of 10 m, of which 28,272 are new buildings.
**Method.** Every method sees the same pairs of images and the same pixels. A pixel is a new building when new outlines cover at least 25 % of it. Thresholds marked "tuned" were chosen on the 10 validation areas. The 95 % intervals come from drawing whole areas again 2,000 times.

| Method | Precision | Recall | F1 | F1 low | F1 high | IoU | False positive rate | F1 with 1 pixel tolerance | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Existing: NDVI loss, T=0.20 | 0.016 | 0.271 | 0.031 | 0.022 | 0.045 | 0.016 | 0.168 | 0.081 | 7,672 | 462,770 | 20,600 | 2,299,786 |
| Existing: NDBI gain, T=0.20 | 0.013 | 0.132 | 0.024 | 0.013 | 0.046 | 0.012 | 0.102 | 0.064 | 3,745 | 281,224 | 24,527 | 2,481,332 |
| Existing: either signal, T=0.20 | 0.018 | 0.312 | 0.033 | 0.022 | 0.052 | 0.017 | 0.179 | 0.085 | 8,828 | 495,120 | 19,444 | 2,267,436 |
| NDVI loss, tuned threshold | 0.017 | 0.163 | 0.031 | 0.021 | 0.044 | 0.015 | 0.097 | 0.074 | 4,609 | 269,287 | 23,663 | 2,493,269 |
| NDBI gain, tuned threshold | 0.014 | 0.204 | 0.026 | 0.016 | 0.048 | 0.013 | 0.148 | 0.071 | 5,755 | 408,457 | 22,517 | 2,354,099 |
| Pixel-wise gradient boosting | 0.235 | 0.253 | 0.243 | 0.151 | 0.323 | 0.139 | 0.008 | 0.397 | 7,150 | 23,340 | 21,122 | 2,739,216 |
| Neural network (ensemble) | 0.282 | 0.312 | 0.297 | 0.221 | 0.375 | 0.174 | 0.008 | 0.458 | 8,833 | 22,475 | 19,439 | 2,740,081 |
| Neural network, run 0 | 0.267 | 0.336 | 0.297 | 0.224 | 0.375 | 0.175 | 0.009 | 0.469 | 9,493 | 26,102 | 18,779 | 2,736,454 |
| Neural network, run 1 | 0.258 | 0.315 | 0.283 | 0.207 | 0.357 | 0.165 | 0.009 | 0.450 | 8,900 | 25,620 | 19,372 | 2,736,936 |
| Neural network, run 2 | 0.236 | 0.307 | 0.267 | 0.200 | 0.333 | 0.154 | 0.010 | 0.423 | 8,675 | 28,149 | 19,597 | 2,734,407 |
<sub>Table file: `tables/A1_detection.csv`</sub>

![F1 of all methods](figures/fig_detection_f1.png)
![Confusion matrices](figures/fig_detection_confusion.png)
![F1 per test area](figures/fig_detection_per_area.png)
![Three test areas](figures/fig_detection_maps.png)

**Radar.** The same test on the 12 test areas that have matching Sentinel-1 images:

| Method | Precision | Recall | F1 | F1 low | F1 high | IoU |
|---|---|---|---|---|---|---|
| Radar change, 3 dB | 0.028 | 0.358 | 0.052 | 0.029 | 0.077 | 0.027 |
| Radar gain, tuned threshold | 0.126 | 0.104 | 0.114 | 0.075 | 0.154 | 0.060 |
| Neural network (ensemble) | 0.295 | 0.288 | 0.291 | 0.195 | 0.394 | 0.171 |
| Neural network + radar | 0.294 | 0.289 | 0.291 | 0.196 | 0.394 | 0.170 |
| Existing: NDBI gain, T=0.20 | 0.013 | 0.149 | 0.024 | 0.011 | 0.050 | 0.012 |
<sub>Table file: `tables/A2_radar.csv`</sub>

![Radar](figures/fig_detection_radar.png)

**Result.** The network finds as many building pixels as the existing index method, with 22 times fewer false alarms. Its F1 is higher by 0.263 (95 % interval 0.187 to 0.346), and higher than a simple learned model on single pixels by 0.053 (0.035 to 0.086).
**What is not good.** The network is still far from complete: about 7 of 10 labelled pixels are missed, and about 7 of 10 flagged pixels are not labelled. In one test area it is worse than the index method, and in four it finds very little. Radar added nothing to the network for buildings. The index method was never meant to find buildings only, so many of its "false alarms" are real changes of plants or soil. The labels cannot say how many.
<sub>Files: `experiments/platform/results/expA/`. Script: `experiments/platform/exp_a_detection.py`. Run 2026-12-24T08:56:28+00:00, 4 CPU cores, no GPU, code 102fa1b.</sub>

## Experiment B: are changes linked to the right event?
**Data.** Changes found by the network in the time series of the 15 test areas (13,309 patches). The human outlines have an identity over time, so two patches that touch the same buildings belong together, and patches on different buildings do not. 898 pairs belong together and 160,379 do not. Patches that touch no labelled building cannot be judged.
**Method.** The model was fitted on 5,185 pairs of the 10 validation areas, and its settings were chosen there. The test areas were used once.
*Wrong links* are pairs in one event that do not belong together. *Missed links* are pairs that belong together but are in two events. *Mixed events* contain more than one building group. *Split buildings* are spread over several events.

| Method | Precision | Recall | F1 | F1 low | F1 high | Wrong links | Missed links | Mixed events | Split buildings |
|---|---|---|---|---|---|---|---|---|---|
| Never link | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0 | 898 | 0.125 | 1.000 |
| Overlap with the last outline | 0.994 | 0.188 | 0.316 | 0.272 | 0.402 | 1 | 729 | 0.129 | 0.757 |
| Nearest event within 100 m | 0.673 | 0.403 | 0.504 | 0.413 | 0.641 | 176 | 536 | 0.292 | 0.737 |
| Rules of v0.6.0 | 0.053 | 0.726 | 0.099 | 0.047 | 0.287 | 11,624 | 246 | 0.243 | 0.419 |
| Link confidence (GeoPulse 1.0) | 0.394 | 0.599 | 0.475 | 0.384 | 0.634 | 828 | 360 | 0.179 | 0.481 |
| Link confidence with automatic merging | 0.356 | 0.630 | 0.455 | 0.371 | 0.664 | 1,026 | 332 | 0.179 | 0.476 |
<sub>Table file: `tables/B1_linking.csv`</sub>

![Event linking](figures/fig_linking.png)

**Result.** Wrong links fell from 11,624 to 828 and F1 rose from 0.099 to 0.475 (difference 0.376, 95 % interval 0.246 to 0.523).
**What is not good.** Missed links rose from 246 to 360. The very simple rule "nearest event within 100 m" reaches a slightly higher F1 (0.504); the intervals overlap, so the test cannot say which is better. GeoPulse keeps its own method because fewer events mix different sites (18 % against 29 %) and fewer buildings are split (48 % against 74 %). Automatic merging made F1 lower, so it is switched off and possible merges are shown to the user. The labels are buildings; links between other changes are not measured.

Representative pairs from the smaller test areas:

| Area | Truth | Outcome | First patch | Second patch | Distance, m |
|---|---|---|---|---|---|
| L15-1172E-1306N | different building sites | fixed by the new method | 2018-08-14 to 2018-12-27, 0.2091 ha | 2018-08-14 to 2018-12-27, 0.0697 ha | 865.9 |
| L15-1672E-1207N | different building sites | fixed by the new method | 2019-04-18 to 2019-08-16, 0.1995 ha | 2019-04-18 to 2019-08-16, 0.0898 ha | 79.9 |
| L15-1172E-1306N | same building site | fixed by the new method | 2018-04-26 to 2018-08-14, 0.0797 ha | 2018-08-14 to 2018-12-27, 0.1792 ha | 0.0 |
| L15-1672E-1207N | same building site | fixed by the new method | 2018-10-05 to 2019-04-18, 0.3091 ha | 2019-04-18 to 2019-08-16, 2.0444 ha | 0.0 |
| L15-1172E-1306N | same building site | broken by the new method | 2018-08-14 to 2018-12-27, 0.2091 ha | 2018-08-14 to 2018-12-27, 732.4931 ha | 0.0 |
| L15-1672E-1207N | same building site | broken by the new method | 2018-10-05 to 2019-04-18, 0.3091 ha | 2018-10-05 to 2019-04-18, 0.1795 ha | 10.0 |
| L15-1172E-1306N | different building sites | both wrong | 2018-12-27 to 2019-04-01, 0.1195 ha | 2019-08-14 to 2019-12-17, 0.1294 ha | 1360.3 |
| L15-1672E-1207N | different building sites | both wrong | 2018-10-05 to 2019-04-18, 0.1296 ha | 2019-04-18 to 2019-08-16, 0.369 ha | 119.8 |
| L15-1172E-1306N | same building site | both wrong | 2018-04-26 to 2018-08-14, 0.9757 ha | 2018-08-14 to 2018-12-27, 732.4931 ha | 0.0 |
| L15-1672E-1207N | same building site | both wrong | 2018-10-05 to 2019-04-18, 0.3091 ha | 2018-10-05 to 2019-04-18, 0.2393 ha | 63.2 |
<sub>Table file: `tables/B2_cases.csv`</sub>

<sub>Files: `experiments/platform/results/link_val.json`, `link_test.json`, `link_test_cases.json`. Script: `experiments/platform/event_linking.py`.</sub>

## Experiment C: do the forecasts hold on past dates?
In both parts the forecast is made as if today were a past date. No image or map after that date is used as input. The result is then compared with what really happened.
### C1. Forecast of one event
600 places of change in the four study regions, 10,398 forecasts of greenness (NDVI) from 8 past dates between 2022-07-01 and 2025-12-15.

| Part | Forecasts | GeoPulse, mean error | GeoPulse, RMSE | Nothing changes, mean error | Same season last year, mean error | Error lower than "nothing changes", % | Values inside the 80 % range, % |
|---|---|---|---|---|---|---|---|
| All | 10,398 | 0.072 | 0.108 | 0.107 | 0.082 | 33.010 | 83.006 |
| 91 days ahead | 2,842 | 0.076 | 0.130 | 0.106 | 0.084 | 28.291 | 83.075 |
| 182 days ahead | 3,356 | 0.075 | 0.104 | 0.155 | 0.096 | 51.328 | 81.377 |
| 365 days ahead | 4,200 | 0.066 | 0.095 | 0.070 | 0.070 | 5.533 | 84.262 |
| Akurdi / Pimpri | 2,695 | 0.057 | 0.078 | 0.078 | 0.062 | 26.679 | 78.664 |
| Navi Mumbai | 2,100 | 0.064 | 0.091 | 0.090 | 0.073 | 28.523 | 84.381 |
| Thane Creek | 2,461 | 0.091 | 0.122 | 0.120 | 0.116 | 24.517 | 82.690 |
| Manhattan | 3,142 | 0.075 | 0.128 | 0.134 | 0.080 | 44.128 | 86.060 |
<sub>Table file: `tables/C1_event_forecast.csv`</sub>

![Event forecast](figures/fig_event_forecast_error.png)
**Result.** Clearly better than both simple guesses for three and six months ahead. One year ahead the gain is small, because the same season of the year already gives a good guess. The 80 % ranges contain slightly more than 80 % of the values.
### C2. Built-up land in the coming years
Yearly 10 m land-cover maps of 2017 to 2025. For each region 12 tests: cut-off years 2020 to 2024, one, two and three years ahead. *Figure of merit* says how well the predicted places match the real ones (1 is perfect). The simple neighbour rule adds growth next to land that is already built up. With the true amount given, only the choice of places is tested.

| Region | Ahead | Tests | GeoPulse, area error, ha | No change, area error, ha | Inside the 80 % range | Figure of merit | Neighbour rule | Figure of merit, true amount | Neighbour rule, true amount |
|---|---|---|---|---|---|---|---|---|---|
| Akurdi / Pimpri | 1 y | 5 | 5.8 | 13.0 | 5 of 5 | 0.219 | 0.204 | 0.260 | 0.236 |
| Akurdi / Pimpri | 2 y | 4 | 7.3 | 27.1 | 4 of 4 | 0.270 | 0.246 | 0.289 | 0.263 |
| Akurdi / Pimpri | 3 y | 3 | 8.0 | 40.8 | 3 of 3 | 0.301 | 0.299 | 0.302 | 0.308 |
| Akurdi / Pimpri | all | 12 | 6.8 | 24.7 | 12 of 12 | 0.257 | 0.242 | 0.280 | 0.263 |
| Navi Mumbai | 1 y | 5 | 71.2 | 105.7 | 3 of 5 | 0.135 | 0.100 | 0.215 | 0.155 |
| Navi Mumbai | 2 y | 4 | 133.2 | 202.8 | 2 of 4 | 0.170 | 0.126 | 0.235 | 0.174 |
| Navi Mumbai | 3 y | 3 | 178.1 | 303.0 | 2 of 3 | 0.175 | 0.136 | 0.235 | 0.190 |
| Navi Mumbai | all | 12 | 118.6 | 187.4 | 7 of 12 | 0.157 | 0.117 | 0.227 | 0.170 |
| Thane Creek | 1 y | 5 | 39.2 | 28.8 | 3 of 5 | 0.109 | 0.096 | 0.135 | 0.119 |
| Thane Creek | 2 y | 4 | 63.3 | 38.4 | 3 of 4 | 0.103 | 0.114 | 0.119 | 0.120 |
| Thane Creek | 3 y | 3 | 71.3 | 24.4 | 2 of 3 | 0.119 | 0.126 | 0.108 | 0.127 |
| Thane Creek | all | 12 | 55.2 | 30.9 | 8 of 12 | 0.110 | 0.110 | 0.123 | 0.121 |
| Manhattan | 1 y | 5 | 8.2 | 7.4 | 5 of 5 | 0.034 | 0.035 | 0.194 | 0.144 |
| Manhattan | 2 y | 4 | 8.4 | 11.9 | 4 of 4 | 0.058 | 0.036 | 0.206 | 0.148 |
| Manhattan | 3 y | 3 | 12.0 | 14.6 | 3 of 3 | 0.068 | 0.042 | 0.211 | 0.159 |
| Manhattan | all | 12 | 9.2 | 10.7 | 12 of 12 | 0.050 | 0.037 | 0.202 | 0.149 |
<sub>Table file: `tables/C2_growth.csv`</sub>

![Growth tests](figures/fig_growth_backtest.png)
![Growth error](figures/fig_growth_error.png)
**Result.** The predicted area is better than "no change" in Akurdi and Navi Mumbai and about equal in Manhattan. **It is worse in Thane Creek**, where the map shows built-up land going up and down. In Navi Mumbai the 80 % range held in only 7 of 12 tests, so growth there was faster than expected. The predicted places are only a little better than the neighbour rule.
The land-cover maps are themselves made by a model. The test therefore shows how well GeoPulse predicts the next maps, not a survey on the ground.
<sub>Files: `experiments/platform/results/expC/`, `growth.json`. Scripts: `experiments/platform/exp_c_build.py`, `exp_c_event_forecast.py`, `growth_backtest.py`.</sub>

## Experiment D: the whole system on the four study regions
Every region went through the same steps in the running app: optical images of one season per year from 2018 to 2026, index change, neural network, radar, event linking, event forecast, growth prediction, scheduled monitoring, search, explanation and agent. **There are no human labels in these regions, so the counts say what the system found, not how much of it is right.** Of each image pair only the 40 largest patches per signal are kept.

|  | Akurdi / Pimpri | Navi Mumbai | Thane Creek | Manhattan |
|---|---|---|---|---|
| Images used | 9 | 9 | 9 | 9 |
| First and last image | 2018-03-06 to 2026-01-08 | 2018-01-03 to 2026-01-11 | 2018-03-04 to 2026-01-11 | 2018-07-07 to 2026-08-12 |
| Area analysed, ha | 2,929 | 4,910 | 5,770 | 10,149 |
| Radar track | descending-136 | descending-34 | descending-34 | ascending-33 |
| Patches: index | 347 | 360 | 400 | 417 |
| Patches: neural network | 109 | 53 | 13 | 261 |
| Patches: radar | 640 | 640 | 595 | 640 |
| Events | 873 | 817 | 844 | 1,110 |
| Events seen on several dates | 106 | 124 | 89 | 117 |
| Events seen by several detectors | 44 | 19 | 4 | 60 |
| Possible merges shown to the user | 19 | 32 | 17 | 23 |
| Events with a forecast | 851 | 782 | 780 | 1,029 |
| Built-up land in 2025, ha | 2,429 | 1,654 | 657 | 7,692 |
| Predicted for 2026, ha (80 % range) | 2,445 (2,432 to 2,459) | 1,741 (1,668 to 1,813) | 663 (613 to 713) | 7,696 (7,672 to 7,719) |
| Predicted for 2028, ha (80 % range) | 2,472 (2,446 to 2,498) | 1,888 (1,750 to 2,026) | 674 (578 to 769) | 7,701 (7,656 to 7,746) |
| Predicted for 2030, ha (80 % range) | 2,494 (2,457 to 2,531) | 2,008 (1,814 to 2,202) | 682 (549 to 816) | 7,706 (7,642 to 7,769) |
| Scheduled check: new images | 17 | 27 | 20 | 46 |
| Scheduled check: new and updated events | 22 and 9 | 35 and 2 | 64 and 17 | 77 and 14 |
<sub>Table file: `tables/D1_regions.csv`</sub>

![Regions](figures/fig_regions.png)
The monitoring checks were started by the scheduler, not by hand. The prediction for 2030 is outside the tested time span.

| Region | Images | Analysis with all three detectors, s | Highest memory of the worker, GB |
|---|---|---|---|
| Akurdi / Pimpri | 9 | 162 | 2.1 |
| Navi Mumbai | 9 | 278 | 3.3 |
| Thane Creek | 9 | 211 | 3.3 |
| Manhattan | 9 | 229 | 4.3 |
<sub>Table file: `tables/D2_time.csv`</sub>

**Correction during the test.** While reading the AI texts of a first run, we saw that the app reported a loss of vegetation on the open water of the Hudson. NDVI changes from day to day on water. Since then an NDVI change counts only where there were plants (NDVI of at least 0.2) on one of the two dates, and this experiment and the event forecasts were run again. The new-building and event-linking tests do not use this rule. Radar has the same weakness on water, because wind and ships change the echo, and it is not corrected.

### Search
Questions about place, year and signal, about single events, and about the method. Relevant records follow from the database (place, dates and signal of each event), so nobody had to judge them. Precision and recall are divided by what can be reached when fewer than 5 or 10 records are relevant.

| Search method: question type | Questions | Precision at 5 | Recall at 10 | First hit (reciprocal rank) |
|---|---|---|---|---|
| keyword only: all | 91 | 0.789 | 0.799 | 0.784 |
| vectors only: all | 91 | 0.520 | 0.523 | 0.523 |
| both, no place and date filter: all | 91 | 0.744 | 0.844 | 0.708 |
| GeoPulse 1.0 (both, with place and date filter): all | 91 | 0.801 | 0.900 | 0.726 |
| GeoPulse 1.0 (both, with place and date filter): place, period and signal | 40 | 0.921 | 0.921 | 0.946 |
| GeoPulse 1.0 (both, with place and date filter): one event | 40 | 0.625 | 0.850 | 0.472 |
| GeoPulse 1.0 (both, with place and date filter): method | 11 | 1.000 | 1.000 | 0.848 |
<sub>Table file: `tables/D3_search.csv`</sub>

![Search](figures/fig_search.png)
**Result.** Words and meaning together, with the place and dates taken from the question, find the most relevant records in the first ten. The gain comes from questions about a place, a year and a signal. In the first five results a plain word search is about as good, and for a question about one exact event it is better.

### AI texts
The real local models wrote all texts: Qwen3-4B-Instruct-2507 (4-bit) and EmbeddingGemma 300M, on the 4 processor cores of the test machine. Test events and questions were drawn at random or by a fixed rule, and events that had been read while the text rules were written were left out.
**Who judged.** The AI coding assistant that was used to build this system read every sentence against its evidence. That is not an independent review, and nobody else has checked it. *Partly wrong* means that a number, date or place is right but the sentence says more than the evidence, for example "steady decline" when the value recovered. Possible reasons are marked as not confirmed in the app; *poor* reasons contradict the evidence or exclude something without support.

| Text | Texts | Factual statements | Right | Partly wrong | Possible reasons | Acceptable | Poor | Removed by the rule check |
|---|---|---|---|---|---|---|---|---|
| Explanation of one event | 11 | 57 | 49 | 8 | 25 | 21 | 4 | 0 |
| Answer to a question | 17 | 43 | 41 | 2 | 6 | 6 | 0 | 2 |
| Report of the agent | 4 | 14 | 13 | 1 | 8 | 6 | 2 | 5 |
<sub>Table file: `tables/D4_ai_texts.csv`</sub>

**Questions.** 32 questions: 22 that the records can answer and 10 that they cannot, such as who owns the land. GeoPulse answered 17 of the 22. In 4 of the other 5 the search had found right records, but the model said that it had no answer. In the last one the search did not bring up the right record. It refused all 10 questions that cannot be answered. An answer took 88 seconds in the middle case.
**Same model without evidence.** Asked the same questions without the search, it named none of the places in the 16 questions about places and events. It invented a land owner, placed Manhattan at the Great Lakes and called 2025 the future. For 10 of the 11 events it named a likely cause, such as population growth or a building permit, that nothing in the data supports.
**What is not good.** About one in seven factual sentences of the explanations says a little too much. The rule check finds wrong numbers, dates, directions and sources, but not such wording. The agent once called a place open land before, although the land-cover map already showed buildings.
**What changed during the test.** Reading the texts led to two new checks: a sentence may not name a source that its evidence does not come from, and a sentence about one event may not use numbers of another. The table shows the same texts after these checks. They removed 4 statements, all wrong. The first agent run looked at the largest events instead of those the question was about, and the first answers were refused or removed although they were right. The events for the question are now chosen by rule, the model writes its statements before it decides whether it can answer, and long lists of places keep their sources. The answers were then tested again with newly drawn questions. The agent questions are the same as before, because there is one for each region, so the agent result is probably a little too good. A report took between 4.5 and 7 minutes.
<sub>Files: `experiments/platform/results/rag/` (all texts with evidence; earlier runs in `development_round/`). Script: `experiments/platform/exp_d_rag.py`.</sub>

## Experiment E: what version 1.1 added

### Speed with many events
Made-up events, spread like the real ones. Milliseconds in the middle case, one processor.

| With 200,000 events | Version 1.0 | Version 1.1 |
|---|---|---|
| events in a city | 59.9 | 50.6 |
| first page of all events | 175.9 | 11.1 |
| count of all events | 4.5 | 3.7 |
| events of one analysis | 20,334.8 | 3.3 |
| one event with history | 0.7 | 0.8 |
| save one event | 1.5 | 5.6 |
| search in a city | 475.8 | 20.6 |
| search in the whole world | 1,213.4 | 23.9 |
| first search after a start (s) | 1.77 | 1.64 |
| vector memory_mb | 614 | 205 |
| map tile, whole world | not possible | 138.1 |
| map tile, city with outlines | not possible | 298.5 |
| best events within 5 km | not possible | 99.0 |
| best events of the world | not possible | 118.4 |
| similar events | not possible | 55.6 |
| events per year, whole world | not possible | 411.2 |
<sub>Table file: `tables/E2_speed.csv`</sub>

| People at the same time | Requests per second, 1.0 | Requests per second, 1.1 | Slowest 5 % take at least, ms, 1.0 | Slowest 5 % take at least, ms, 1.1 | Errors |
|---|---|---|---|---|---|
| 1 | 163 | 219 | 15 | 7 | 0 |
| 10 | 185 | 175 | 89 | 90 | 0 |
| 50 | 179 | 175 | 420 | 509 | 0 |
<sub>Table file: `tables/E3_load.csv`</sub>

**Result.** Single large queries became much faster. The number of requests per second for the usual pages stayed about the same.

### Search
The same 91 kinds of questions as in experiment D, drawn again. Version 1.1 reads positions and dates in the question and keeps 256 numbers per record instead of 768, which needs a third of the memory. The written answers in experiment D were made with version 1.0 and were not repeated.

| Search method: question type | Questions | Precision at 5 | Recall at 10 | First hit (reciprocal rank) |
|---|---|---|---|---|
| 1.0 way, 768 numbers: all | 91 | 0.813 | 0.882 | 0.732 |
| 1.0 way, 768 numbers: place, period and signal | 40 | 0.850 | 0.832 | 0.881 |
| 1.0 way, 768 numbers: one event | 40 | 0.725 | 0.900 | 0.550 |
| 1.0 way, 768 numbers: method | 11 | 1.000 | 1.000 | 0.848 |
| 1.1 with positions, 256 numbers: all | 91 | 0.932 | 0.924 | 0.938 |
| 1.1 with positions, 256 numbers: place, period and signal | 40 | 0.845 | 0.827 | 0.892 |
| 1.1 with positions, 256 numbers: one event | 40 | 1.000 | 1.000 | 1.000 |
| 1.1 with positions, 256 numbers: method | 11 | 1.000 | 1.000 | 0.882 |
| words only: all | 91 | 0.775 | 0.768 | 0.779 |
| words only: place, period and signal | 40 | 0.514 | 0.472 | 0.565 |
| words only: one event | 40 | 1.000 | 1.000 | 1.000 |
| words only: method | 11 | 0.909 | 1.000 | 0.755 |
<sub>Table file: `tables/E4_search.csv`</sub>

### Does the assistant understand a request?
Written sentences with the right tools, place, years, kinds and interval. Each set was written before its test and run once. The mistakes of each set were corrected afterwards, so later runs of the same sentences say nothing about new ones.

| Set | Sentences | Right tools | Right place, years and kinds | Everything right | Seconds, middle case |
|---|---|---|---|---|---|
| first | 40 | 90 % | 96 % | 85 % | 4.4 |
| second | 30 | 83 % | 100 % | 83 % | 4.8 |
<sub>Table file: `tables/E5_assistant.csv`</sub>

**Result.** About five of six new sentences are understood completely. The typical mistake is an extra step or a wrong tool, not a wrong place or year. The app shows which tool ran, for which place and years. The sentences were written by the AI coding assistant used in the development, not by real users.

### Land cover in the coming years
Yearly maps of 48 places on six continents, 2017 to 2025, one to three years ahead from every year since 2020. Five simple methods were compared on 24 places. The best one for each class was then tested once on the other 24. The error is given in percent of the land of a place.

| Class | Method | Places | Error | Error of "nothing changes" | Closer in | Inside the 80 % range |
|---|---|---|---|---|---|---|
| trees | no change | 18 | 1.98 | 1.98 |  | 77 % |
| crops | half trend | 19 | 2.14 | 2.40 | 11 of 19 | 68 % |
| water | smooth trend | 16 | 0.47 | 0.28 | 5 of 16 | 82 % |
| wetland | no change | 5 | 0.64 | 0.64 |  | 81 % |
| grass and shrub | no change | 23 | 2.21 | 2.21 |  | 85 % |
| bare ground | half trend | 10 | 0.78 | 0.99 | 4 of 10 | 80 % |
| built-up | half trend | 19 | 1.66 | 2.52 | 14 of 19 | 72 % |
<sub>Table file: `tables/E6_land_cover.csv`</sub>

**Built-up land with the method of the product.** It was made on the four study regions, so all 40 places with buildings are new to it. Error 1.39 against 2.31 for "nothing changes", closer in 30 of 40 places, 77 % of the values inside the 80 % range.
**Result.** Crops, bare ground and built-up land can be predicted better than "nothing changes". The trend for water won on the first places and lost on the others, so the product does not use it. Trees, wetland and grass jump between the yearly maps, and no trend helped. The product shows no trend for these classes. For crops it was closer in 11 of 19 places and for bare ground only in 4 of 10: there, a few places with large steady change make the difference.

**Where will trees disappear?** A learned map marked 23 % of the right cells, the rule "at the edge of the forest" 24 %, and chance 9 %. The learned map is not better than the rule, so GeoPulse has no such map.

### Investigation agent, old and new
Seven questions about stored areas. The right answers were computed from the database, and the AI coding assistant used in the development read every report.

| Question | Old agent answers it | Version 1.1 answers it | Seconds, old | Seconds, 1.1 |
|---|---|---|---|---|
| In which year was the most vegetation lost here? | no: said 2022, the count says 2025 | yes | 495 | 256 |
| How did construction develop over the years here? | no: described two single events | yes | 420 | 261 |
| Do the radar images confirm what the optical images show in this area? | no: no count | yes | 344 | 374 |
| What is the largest building change here and when did it happen? | yes | yes | 714 | 310 |
| Has something similar happened somewhere else? | no: named places, but events of other sizes and no event numbers | yes | 406 | 144 |
| How much built-up land will there be here in 2029? | no: listed old events | yes | 644 | 156 |
| Did a flood cover this area? (never analysed for water) | partly: said that no flood is indicated, not that water was never analysed | yes: stops and says what is missing | 719 | 0 |
<sub>Table file: `tables/E7_agent.csv`</sub>

**Result.** The old agent answered one of seven, version 1.1 all seven. This is not a test on new questions: the first run of the new agent had five right, and one wrong number that the automatic check did not catch (52 % of the radar changes instead of 52 % of the optical changes). The counted numbers are quoted directly since then, and the affected questions were asked again. The expected answer for "similar" was also corrected, because it listed events of the same area. So the table shows what the agent can do, not how often it is right on questions that nobody tried.
The times are not a fair comparison. The old agent shared the processor with other work, version 1.1 mostly did not.

**An error that the live test found.** Asked for building changes in Jammu since 2020, the system first said that there were none. The area was 20 km wide, was read with 20 m cells, and the building detector does not work on those and had been skipped. After the correction (tiles with 10 m detail) it found 747 changes. Areas wider than 15 km that were analysed with version 1.0 have to be analysed again for buildings.
<sub>Files: `experiments/platform/results/perf/`, `copilot/`, `landcover/`, `agent/`. Scripts: `experiments/platform/perf_scale.py`, `perf_load.py`, `exp_search.py`, `exp_copilot.py`, `landcover_backtest.py`, `exp_agent.py`.</sub>

## Does it work everywhere?
These are tests of **function**, not of accuracy. At 120 random points on land, 120 had Sentinel-2 images for 2025-03-01 to 2025-04-30, 120 with full cover, and 16 images in the middle case.
20 places were searched by name and analysed through the app. 19 analyses finished. The place in the open Pacific has no images, and the app said so. In Libya the first try found no images because of an error at the edge of a map tile; it was corrected and the test was run again.

| Place | Land | Found as | Detectors | Outcome |
|---|---|---|---|---|
| Nairobi | city | Nairobi, Kenya | index, cnn, sar | analysis finished |
| São Paulo | city | São Paulo, Brazil | index, cnn | analysis finished |
| 東京 | city | Tokyo, Japan | index, cnn | analysis finished |
| Dubai | coastal city | Dubai, United Arab Emirates | index, cnn | analysis finished |
| Lagos | coastal city | Lagos, Nigeria | index, sar | analysis finished |
| Berlin | city | Berlin, Germany | index, cnn, sar | analysis finished |
| Sydney | coastal city | Sydney, Australia | index | analysis finished |
| -9.95, -63.05 | tropical forest edge, Rondônia, Brazil | -9.95000, -63.05000 (near Ariquemes, Brazil) | index | analysis finished |
| 42.03, -93.62 | farmland, Iowa, USA | 42.03000, -93.62000 (near Ames, Iowa, United States) | index | analysis finished |
| 30.90, 75.85 | farmland, Punjab, India | 30.90000, 75.85000 (near Ludhiana, India) | index | analysis finished |
| 48.30, 8.15 | forest, Black Forest, Germany | 48.30000, 8.15000 (near Hausach, Germany) | index | analysis finished |
| 36.15, -114.40 | lake, Lake Mead, USA | 36.15000, -114.40000 (near Meadview, Arizona, United States) | index | analysis finished |
| 24.20, 23.30 | desert and oasis, Kufra, Libya | 24.20000, 23.30000 (near Al Jawf, Libya) | index | analysis finished |
| 27.99, 86.92 | high mountains, Everest | 27.99000, 86.92000 (near Lobuche, Nepal) | index | analysis finished |
| Reykjavík | city at 64° N | Reykjavík, Iceland | index, cnn | analysis finished |
| Longyearbyen | Arctic town at 78° N | Longyearbyen, Svalbard and Jan Mayen | index | analysis finished |
| Suva | island town near the date line | Suva, Fiji | index | analysis finished |
| Ushuaia | town at 55° S | Ushuaia, Argentina | index | analysis finished |
| -77.85, 166.70 | Antarctica, McMurdo | -77.85000, 166.70000 | index | analysis finished |
| 0.0, -140.0 | open Pacific Ocean | 0.00000, -140.00000 | index | no images, clear message |
<sub>Table file: `tables/E1_world.csv`</sub>

**Large area.** One job covered 3,750 km² in Luxembourg, Belgium and Germany. It was split into 16 tiles. 14 were analysed and 2 had no image that was clear enough in the chosen months. The server was stopped in the middle, and the job went on with the open tiles after the restart.

<sub>Files: `experiments/platform/results/global_availability.json`, `global_tests.json`. Scripts: `experiments/platform/global_availability.py`, `global_tests.py`.</sub>
