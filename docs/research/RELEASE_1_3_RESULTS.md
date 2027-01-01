# Version 1.3.0: what changed and what was measured

Test machine: 4 processor cores, 15 GB memory, no graphics card. Everything was compared with version 1.2.0 (`eaba959`) on the same machine. The check of 1.2.0 itself is in [VERIFICATION_1_2.md](../reports/VERIFICATION_1_2.md).

## At a glance

| | 1.2.0 | 1.3.0 |
|---|---|---|
| Correct links of building-site events, 20 new areas | 70.3 % | **77.7 %** |
| Forest loss wrongly called a season | 52 % | **0.8 %** |
| AI investigation, mean of two | 293 s | **195 s** |
| First statement of an AI answer | at the end | after 14 to 51 s |
| "Which events show new buildings near ..." | 4 listed, by the AI model | all 115 counted, in 19 ms |
| Map on a slow connection | 4.1 s | **2.2 s** |
| Linking with a large database, per analysis | 290 ms | **90 ms** |
| Web servers at the same time | 1 | several, with PostgreSQL |
| Python tests | 300 | 390 on SQLite and 390 on PostgreSQL |
| Browser tests | 33 | 37 |

**What got worse:** a real analysis takes about 9 % longer and 70 MB more memory (extra seasonal radar images). Linking a patch takes 1.9 ms instead of 1.4 ms. The page of one change shows its largest part after 2.5 s instead of 2.3 s, because it holds more.

## Phase by phase

### 2. Change Event Engine
- **Wrong:** a building site that rested for more than 400 days became a second event, and events that grew together were never joined.
- **Changed:** 1,200 days and 45 m for building sites, joining of events, a growth record, limits named in the explanation. Files: `event_engine.py`.
- **Measured:** the share of split places fell from 50.7 to 40.0 %, mixed events from 10.7 to 7.9 %. Better in 17 of 20 areas, worse in 3. [Details](../../experiments/event_engine/RESULTS_1_3.md).
- **Limits:** it applies when "a whole building site" is chosen. Plants, water and radar have no labels, so their rules did not change.

### 3. Detection
- **Buildings:** other ways to use the network, newly trained networks and methods without a network were compared. None was better on the test places, so the network stays (F1 0.305). The app now shows how often a score was right. 13 % of new houses under 150 m² are found, and 51 % of buildings over 400 m².
- **Plants and water:** a change is now named as yearly cycle, lasting or gone back (`persistence.py`). Much better for forest and fields, weaker for water (2 places only).
- **Radar:** the same month of an earlier year is compared as well. Patches that looked the same then are marked and ranked lower. On fields radar still marks up to 28 % of unchanged ground.
- [Details, with what did not work](../../experiments/detection_1_3/RESULTS.md). No labels were invented. The reference maps of other groups have errors of their own.

### 4. PostgreSQL with PostGIS
- **Wrong:** 1.2 could only copy its data there. About 30 places in the code worked with SQLite only.
- **Changed:** one access layer for both databases (`db.py`), a schema for each project, a move in both directions. New dependencies: `psycopg`, `psycopg-pool`.
- **Measured:** 34,000 events move in 21 s and every table is identical. 26 pages and lists gave the same answers; only the order of some word searches differs.

| One machine, 34,000 events | SQLite | PostgreSQL |
|---|---|---|
| Overview | 211 ms | 249 ms |
| First page of changes | 11 ms | 19 ms |
| Map tile | 35 ms | 60 ms |
| Word search | 53 ms | 245 ms |
| Reads per second | 521 | 407 |

- **Decision:** PostgreSQL passes all tests, but on one machine it is slower. SQLite stays the default. PostgreSQL is for several servers.

### 5. Several servers
- **Wrong:** sign-in limits, request limits and caches counted for each process alone.
- **Changed:** they are kept in the shared database. Files are shared through one folder.
- **Measured:** two web servers and two workers answered 3,886 requests, 631 more were refused by the limit on purpose, and none failed when one server was stopped.
- **Redis was not added.** It would be faster (0.16 against 1.01 ms for one limit check), but PostgreSQL does 828 checks a second, more than the server can answer anyway.
- **Not tested:** servers on different machines.

### 6. Background jobs
Order by urgency and age, repeat after passing faults, a lease for each worker, cancelling during AI writing, no double jobs. 30 jobs with workers killed in between were each finished exactly once, on both databases.

### 7. AI answers
- **Cause of the waiting:** the model read long prompts again and wrote facts that the database already knew.
- **Changed:** shared beginnings of prompts, statements shown while the model writes, counts and lists from the database.
- **Measured, one run each:** investigations 318 and 268 s before, 203 and 188 s now. Four questions in words: 250 s before and 253 s now in total, so **no gain there**, but the first statement comes after 14 to 51 s.
- Every statement is still checked against the evidence; 0 to 1 were refused, as before.
- Writing ahead with word patterns was tried and was slower, so it was not used.

### 8. Projects and storage
Archive, trash for 30 days, restore, final removal by typing the name, copy and move of an area with its history, ZIP export, storage by kind, a check for files that belong to nothing. Files: `lifecycle.py`, `Projects.tsx`.

### 9. Security
Tests for access between projects, roles, sessions, foreign requests, limits, file paths, uploads, error texts and passwords. They found and closed: internal paths in error texts, a server error from very long names, and guessable passwords. Scans: no finding in `npm audit`, one in `pip-audit` (Pillow, CVE-2026-137940, no corrected version yet). **These tests were written by the developer. Nobody independent has audited GeoPulse.**

### 10. Website
Empty browser, 1.6 Mbit/s, 150 ms delay, processor slowed four times, median of 3 (`experiments/platform/page_load.cjs`). The background map was blocked for both.

| Page | Largest part visible, 1.2 | 1.3 | Loaded, 1.2 | 1.3 |
|---|---|---|---|---|
| Map | 4.06 s | **2.15 s** | 604 KB | 621 KB |
| Overview | 2.19 s | 2.08 s | 634 KB | 647 KB |
| Changes | 1.84 s | 1.71 s | 626 KB | **346 KB** |
| One change | 2.30 s | 2.49 s | 625 KB | 638 KB |
| Analyses | 1.78 s | 1.64 s | 624 KB | **341 KB** |
| Projects | 1.76 s | 1.66 s | 606 KB | **324 KB** |

- **Causes:** every page loaded the map library along with its link to the map, and the first visit flew across the world and loaded every level on the way.
- New pages for projects and system health, a fuller page of a change, and a repaired menu in short windows. The look was kept.

### 11. Deployment
The staging drills used real analyses, on both databases.

| Drill | Result |
|---|---|
| Update 1.2.0 to 1.3.0 | data complete, site away for 7 s |
| Back to 1.2.0 with the old data | works, away for 10 s |
| Back to 1.2.0 with the new data | 1.2.0 opens the newer database |
| A test fails after the update | the old version and data return by themselves, away for 35 s |
| The new version cannot start | the same, 12 s |
| The backup fails | nothing is changed |

The drills found faults that no test had shown, all corrected: the proxy kept the settings of the old version; the PostgreSQL backup failed at random, and the update then went on with an older one; two servers starting together on an empty database crashed in 3 of 5 tries (now 0 of 6); one command in the guide came too early.

### 12. Monitoring
**More > System health** lists what needs attention, every server and worker, load, and failures sorted by cause. Crashes now count as server errors.

## State of each part

| | |
|---|---|
| **A. Checked independently of its author's numbers** | The claims of 1.2.0, as listed in the verification report |
| **B. Improved and measured** | Event engine for building sites, season or lasting for plants, PostgreSQL, several servers on one machine, jobs, AI investigations, loading of the map and lists, update and way back |
| **C. Partly done** | Water (2 test places), radar on farmland, small houses, word questions to the AI model, splitting of building sites (4 of 10) |
| **D. Not tested** | Servers on several machines, a large database on the update drill, the large memory case of 1.2 (2,825 MB), the report and forecast times that 1.2 had made slower, AI answers read by an independent person |
| **E. Needs somebody from outside** | Public server, real visitors, an independent security audit, labels for plants, water and radar |

Passing tests do not prove that an application is ready for public use. A trial on the real server comes next.

## Tests of the final state

| | |
|---|---|
| Python on SQLite | 390 passed, 8 skipped |
| Python on PostgreSQL 16 with PostGIS 3.4 | 390 passed, 8 skipped |
| Browser | 37 of 37 |
| Frontend: types, lint, unit tests, build | pass, 12 of 12 |
| Docker: build, start, smoke test through HTTPS with writing | pass |

Skipped: five tests that need real outside services, two that belong to the other database or to a separate setting, and one that needs the study data. The regression run also found a fault of this version: the map assistant answered "no changes are stored" for an area nobody had analysed, instead of starting an analysis. It was corrected before this table.

GitHub ran the same checks on the branch `release-1.3` (commit `c761322`): Python with PostgreSQL, web with browser tests, and Docker all passed.
