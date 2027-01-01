# Version 1.4.0: what changed and what was measured

Test machine: 4 processor cores, 15 GB memory, no graphics card. Version 1.3.0 (`6d3c888`) ran on the same machine with the same data and took turns with 1.4.0. Real data: five areas near Pune and Mumbai with 2,706 changes.

## At a glance

| | 1.3.0 | 1.4.0 |
|---|---|---|
| Unchanged fields that radar shows without a warning, 7 new regions, images a year apart | 12.8 % | **1.9 %** |
| The same, images of different seasons | 4.6 % | **0.7 %** |
| The six example questions of the owner | 1 right | **6 right** |
| 20 held-back questions about numbers | 6 right | **19 right**, under one second |
| Three AI investigations together | 572 s | **351 s** |
| First facts of these investigations | after 0.4 to 135 s | **after 0.4 s or less** |
| Four questions in words | 269 s, 2 right | **172 s, 4 right** |
| Memory, peak of two analyses at once | 3,780 MB | **1,830 MB** |
| Memory afterwards | 2,900 MB | **650 MB** |
| Word search on PostgreSQL, 35,000 changes, five frequent words | 148 to 307 ms | **28 to 135 ms** |
| Page of one change, main part visible on a slow connection | 2.96 s | **2.56 s** |
| Linking of building sites | 77.7 % | unchanged |
| New buildings, F1 | 0.305 | unchanged |
| Python tests, on SQLite and on PostgreSQL | 390 | 417 |
| Browser tests | 37 | 38 |

**What got worse or did not get better**
- Two analyses at once take 56 s instead of 53 s. That is the price of the smaller memory.
- About 1 of 14 new-building cells that radar showed without a mark now carries one.
- A search on PostgreSQL for a rare word takes 3 ms instead of 0.4 ms.
- After an analysis of an area up to 200 km², a check of five years runs behind all other work. It took 66 s and 457 MB for Hinjawadi. It can be switched off (`GEOPULSE_AREA_CHECK=0`).
- Small houses, split building sites and lost forest are as weak as before.

## Accuracy

Everything with its protocol, which was written first: [experiments/accuracy_1_4](../../experiments/accuracy_1_4/RESULTS.md).

| Kind | Measured against | Places | Result | Labels by people? |
|---|---|---|---|---|
| New buildings | outlines drawn by people (SpaceNet 7) | 15, used before | precision 0.28, recall 0.33, F1 0.305, IoU 0.18. Found: 13 % under 150 m², 51 % over 400 m² | yes |
| Radar, unchanged fields | land-cover map | 7 new | wrong marks without a warning: 1.9 and 0.7 % | no |
| Cropland called yearly | land-cover map | 6 new | 92.6 % of 720 | no |
| Dry grassland not called lasting | land-cover map | 6 new | 99.2 % of 720 | no |
| Forest loss called lasting | Hansen forest map | 5 new | 41 % mean of places, 70 % of 300 detections | no |
| Water, three groups | JRC water map | 11 new with detections | mean 74.9 to 83.4 %, **rests on few places**; water that comes and goes 128 of 255 before and after | no |
| Linking of building sites | outlines drawn by people | 20 in 1.3 | 77.7 % right, 40 % of sites split | yes |

For plants, water and radar there are no labels by people. Precision, recall and IoU of these kinds are therefore **not known**.

## AI answers

[Details](../../experiments/ai_1_4/RESULTS.md). Fixed checks choose the steps instead of the language model, which now writes once instead of up to three times and reads less. The app counts first and shows the facts at once. An investigation still takes one and a half to two and a half minutes until the explanation is complete. 1.4.0 uses all cores for the model; the comparison gave both versions the same four.

## Speed and memory

| Three rounds, taking turns | 1.3.0 | 1.4.0 before the memory work |
|---|---|---|
| Hinjawadi and Ulwe at the same time | 54.5, 50.1, 53.0 s | 54.5, 50.9, 50.8 s |
| Report, first time and repeated | 8.8, 1.3, 1.5 s | 8.8, 1.2, 1.3 s |
| Forecast with five years of images | 60.5, 69.0, 25.5 s | 58.3, 68.5, 25.3 s |

| Two rounds | 1.3.0 | network without its own memory pool | and two memory pools (Docker) |
|---|---|---|---|
| Two analyses at once | 52.7, 52.9 s | 53.0, 51.6 s | 56.9, 55.1 s |
| Peak memory | 3,456, 3,778 MB | 2,321, 2,743 MB | **1,537, 1,828 MB** |

- **Cause:** the library that runs the building network kept 860 MB from the first image pair until the program ended. Results are identical without that pool.
- The time of an analysis that got 9 % longer in 1.3 did not come back. Images read over the network are the largest part, and it differs from run to run by about as much.

| Main part visible: empty browser, 1.6 Mbit/s, processor slowed four times, median of 5 | 1.3.0 | 1.4.0 |
|---|---|---|
| Map | 2.19 s | 2.20 s |
| Overview | 2.18 s | 2.18 s |
| Changes | 1.78 s | 1.80 s |
| One change | 2.96 s | **2.56 s** |
| Analyses | 1.70 s | 1.70 s |
| Projects | 1.73 s | 1.73 s |

On one machine SQLite stays the default. PostgreSQL is for several servers.

## Several machines: simulated

Each "machine" was a container with a network of its own on **one** real computer (`experiments/platform/several_machines.py`): two web servers, two workers, PostgreSQL, a proxy, and 16 people who click all the time.

| Event | Result |
|---|---|
| cable between one web server and the database cut, and put back | no failed request |
| a web server killed, and started again | one answer broken off in the whole run |
| a worker cut off, another killed, 40 jobs each time | all 80 finished. One job each time moved to the other worker, after 180 s of silence |
| database restarted | no failed request in this run; one in the run before, which led to the correction below |
| together | 28,308 requests, 92 jobs, nothing lost, nothing twice |

An outage of the database was shown as "the analysis stopped" or as a problem of the satellite service. Now it has its own message, the browser reads once more, and jobs try again.
**Not shown by this:** real network delays, a real shared disk (NFS), clocks that differ, two real machines.

## Update and way back

With containers, real data and somebody asking every half second: 1.3.0 to 1.4.0 and back again, 2,708 changes, 5 areas and the account complete each time. The site was away for about 8 s each way. 1.4.0 does not change the structure of the database, so 1.3.0 can open it. The drill ran on SQLite; the PostgreSQL way was last tested for 1.3.

## Security

Checked with pip-audit, npm audit, bandit and semgrep, and by hand against the list in [SECURITY.md](../reports/SECURITY.md). Found and closed:

- A small uploaded picture with a false size in its header could fill the memory. Cut-off pictures were accepted after a PDF report had been made.
- Very large requests were read completely before they were refused.
- On a computer without sign-in, a foreign web page could start work.
- Names of worker machines were visible to every account, and failed sign-ins gave different answers.

Open: **CVE-2026-137940** in Pillow 13.0.0. The fault is in ImageMath; GeoPulse and its libraries do not use that part, and a test watches this. The corrected version 13.1.0 was not on PyPI when this was written.
**These tests were written by the developer. Nobody independent has audited GeoPulse.**

## State of each part

| | |
|---|---|
| **Verified improvements** | radar on farmland, questions about numbers, AI investigations and questions in words, memory, page of one change, word search on PostgreSQL, upload and request limits, messages for administrators |
| **Partly done** | water (few places), lost forest, splitting of building sites (only an offer to join by hand), AI explanations (shorter wait, sometimes clumsy) |
| **Worse** | see above |
| **Not tested** | several real machines, NFS, very large areas and their memory, update with a large database, update on PostgreSQL for 1.4, usefulness of AI texts for people |
| **Needs somebody from outside** | public staging server and real users ([guide](../setup/STAGING_AND_USER_TEST.md)), an independent security audit, labels for plants, water and radar |

## Tests of the final state

| | |
|---|---|
| Python on SQLite | 417 passed, 7 skipped |
| Python on PostgreSQL 16 with PostGIS 3.4 | 417 passed, 7 skipped |
| Browser | 38 of 38 |
| Frontend: types, lint, unit tests, build | pass, 12 of 12 |
| Docker: build, start, smoke test through the update | pass |

Skipped tests need real outside services, the other database, or the study data. Passing tests do not prove that an application is ready for public use.
