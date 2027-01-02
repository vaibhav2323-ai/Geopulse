# Report on version 1.9.0

Measured and tested on 2 January 2027 on a computer with 4 processor cores, 16 GB memory and no graphics card, with the real archive of Sentinel-1 and Sentinel-2. Not on the live server. The work of 1.8 (stored image pieces, sharper pictures, five reports, hosted AI as a choice) is described in [its own report](V1_8_REPORT.md).

## What the first audit found

| Place | Cause | Done |
|---|---|---|
| Several requests at once | Reading rows from SQLite and computing took turns badly, so that quick requests waited for slow ones | Shorter turns (`sys.setswitchinterval`) |
| CSV download | Every block of 500 rows sorted all rows again | Sorted once, then read in blocks |
| First look at System health | The whole database file was checked while the page waited | Checked in the background every 30 minutes, shown as "Being checked" until then |
| List of changes | Whole documents were read and decoded for a few fields | Only those fields are read |
| Places on a wide map | Every pair of nearby changes was compared | A search tree picks the candidates, the same rule decides |
| Scan with the profile `low` | Only 3 to 4 readers, although reading is waiting for the network and not work | 8 readers, still one part at a time |
| Search of the assistant | Weak changes stood before well supported ones, and explanations were found by chance | Supported changes first; each explanation knows the questions it answers |

## Server, 51,360 changes

The store is the real scan copied 24 times to other places. It is a load test, not a result. 1.8 and 1.9 on the same data.

| Request | 1.8 | 1.9 |
|---|---|---|
| 99 requests, eight at once, all together | 37.2 s | **7.0 s** |
| of these, 95 % were faster than | 29.8 s | **4.8 s** |
| Download of all changes as a table | 13.3 s | 4.4 s |
| System health, first time | 4.66 s | 0.17 s |
| Insights, first time | 1.78 s | 0.74 s |
| Ten places on a wide map, first / again | 1.40 / 1.32 s | 0.81 / 0.01 s |
| List ordered by size | 0.15 to 0.25 s | 0.04 s |
| Answer about an area | 0.42 s | 0.23 s |
| Map of a wide area, first / again | 0.56 s / not stored | 0.54 / 0.01 s |

Most other requests took less than 0.1 s in both. Seven answers and the downloaded table were compared and were identical when the speed work was done; later the list got the name and a new order. The query plans were read: the indexes are used. No database change was needed.

## Scanning on small computers

154 km² at Hinjawadi in 4 parts, 2022 to 2026, empty store, one measurement each. Processor cores and memory were limited by the operating system. This is **not** the same as a real old laptop, whose cores are slower.

| Limit | Version | Time | Most memory | Downloaded |
|---|---|---|---|---|
| 2 cores, 2.5 GB for GeoPulse (computer with 4 GB) | 1.7 | 166 s | 1,975 MB | 1,563 MB |
| | 1.8 | 159 s | 1,905 MB | 638 MB |
| | 1.9 | **121 s** | 1,881 MB | 638 MB |
| 4 cores, 6 GB (computer with 8 GB) | 1.8 | 101 s | 2,722 MB | 638 MB |
| | 1.9 | **81 s** | 2,620 MB | 638 MB |

All five scans found the same 2,512 detections and 2,140 changes. No part failed. The detection methods and their limits were not touched.

## Pages

With a processor four times slower, 1.6 Mbit/s and 150 ms delay, pages were ready after 1.8 to 2.4 s in 1.8 and 1.8 to 2.1 s in 1.9. That is **no real difference**; pages were already small (158 to 216 KB of program). Long lists come in pages from the server, so nothing was added for them.

What changed for the user:

- The menu has three groups, and "Narrow menu" makes it small. The choice is kept.
- The map opens on the whole scanned area. Before, it opened beside one change, and much of the area was hidden.
- Changes starts with the important ones and shows how strong the evidence is. Names are plain.
- Analyses shows whole scans with their progress above the single parts.
- Forecasts, Reports and Monitoring offer the scanned areas. If there is one, it is already chosen in Forecasts, Reports and Compare. A button that cannot be pressed says why.
- Example questions name a place that was scanned.
- The same report is not made twice at the same time.
- More width on large screens. Looked at with 1366 × 768, 1440 × 900 and 1920 × 1080.

## Pictures

Nothing was changed after 1.8, which shows every pixel of the source. One Sentinel-2 pixel is 10 m wide. Houses and cars cannot be seen in it at any zoom, and no artificial detail is added. In the PDF the pictures are larger now.

## Reports

Two new chapters: **Data quality** (number and dates of images, gaps, cloud, how much was confirmed on several dates) and **Recommendations for further investigation** (which places to check first and why). Chapters follow each other without empty pages: study area 19 pages instead of 22, one change 11 instead of 13. Made in 2 to 9 s. Pages of the study area, change and environment reports were looked at; the other two share their building blocks.

## Assistant

Questions on the real scan, search only, without an AI model:

| | 1.8 | 1.9 |
|---|---|---|
| Changes found that have some or strong evidence | 44.5 % | 90.8 % |
| Changes found that fit the question | 87.5 % | 95 % |
| Right explanation found | 40 % | 100 % |
| Right explanation in first place | 30 % | 90 % |
| Time, middle value | 7.5 ms | 9.3 ms |

The questions were written by the same author as the change, and the set is small. 15 further questions went from 87 % to 100 %. Read these numbers as "better on typical questions", not as a promise. The quality of sentences written by a hosted AI was not measured.

The order of answering is as in 1.8: fixed rules, hosted AI if set up, AI on the server, evidence without text. See [AI_PROVIDERS.md](../setup/AI_PROVIDERS.md).

## Security

- `npm audit`: nothing found. `pip-audit`: one entry, CVE-2026-137940 in Pillow, without a corrected version in that list. It concerns `ImageMath`, which GeoPulse does not use.
- No new address, account right or outside service was added. Keys stay in `.env` on the server.
- No penetration test was made.

## Tests

| | Result |
|---|---|
| Server tests with SQLite | 583 passed, 5 skipped |
| Server tests with PostgreSQL 16 and PostGIS | 589 passed, 11 skipped |
| Copy from SQLite to PostgreSQL | 1 passed |
| Tests in the browser, on the final build | 41 passed |
| Small tests of the pages | 15 passed |
| Type check, code check, build | no errors |

## Partly done

- Speed on PostgreSQL was not measured, only that it works.
- The assistant is better at finding evidence. How well a hosted AI writes with it is open.

## Not tested

- **The hosted AI with a real key.** Limits, errors and the way back are tested with a copy of the service.
- The live server, and many real users at the same time.
- A real small or old laptop.
- Accuracy at Hinjawadi: nobody has checked the places on the ground.

Other limits of the method are in [LIMITATIONS.md](../research/LIMITATIONS.md).

## Going back

The database keeps its version (12). `deploy/update.sh --back --keep-data` brings back 1.8, 1.7 or 1.6 with all data. The branches of those versions are untouched.
