# Audit of version 1.5, the starting point of 1.6

Start: branch `release-1.5`, commit `7cfdc4d`. Measured on 1 January 2027 on a computer with 4 cores and 16 GB of memory. The stock of changes used for measuring is invented (`tests/eval/world.py`, 1,400 changes in three areas), so that every answer can be checked.

## What works and stays
- The search for changes, its models, the joining of detections to events, the sites, the forecasts with their comparison to simple methods, the jobs that survive a restart, the private projects with a database file each, and the exports. All 495 tests passed on SQLite (8 skipped because they need PostgreSQL).
- The claims of the AI are checked against the stored evidence after they are written (`terramind/grounding.py`).

## What is weak

### Frontend
| Finding | Effect |
|---|---|
| No top bar: no search over everything, no list of messages, no sign of running work on other pages, no help button | People have to know where things are |
| Overview loads the whole map engine (1,083 KB of script before compression) for a small map | Slow first page on a weak computer |
| Overview counts 1,359 changes, the register 1,400: one leaves out rejected changes, the other does not say so | Totals that contradict each other |
| The register leads with codes and index names ("Vegetation-gain signal", `TM-…`) | Hard to read for a city planner |
| The page of a change shows scores and image counts before it says what happened | The meaning comes last |
| Nobody can be asked to look at a change, and a change can only be rejected, not put aside | No teamwork |
| There is no page to compare two dates of an area outside of the map and the advanced tools | A main job is hidden |
| White and red tints are written into 30 files | No dark theme possible |

### Insights
The priority of a place has open reasons already (size, lasting, second sensor, evidence). Missing: how recent it is, whether somebody watches the place, and a clear separation of how strong the signal is, how good the pictures are and how sure the meaning is.

### Assistant
Measured with 78 turns of conversation (`tests/eval/questions.py`), language model switched off: **69% right**. Where the questions fail, and why:

| Kind of question | Right | Cause in the code |
|---|---|---|
| Follow-ups ("And in Mysuru?", "How many are there?") | 27% | `assistant.py` remembers the area and the shown changes, but not what was asked: kind, year, place and tool are lost after each turn |
| Meaning of terms ("What does NDVI mean?") | 1 of 6 | Needs the language model although the answers are in `help.ts` and the method notes |
| Places by name without "in the area" ("What changed in Mysuru?") | 3 of 6 | The rules in `smalltalk.steps` know too few sentences |
| Questions outside of the data (weather, land prices) | 4 of 7 | There is no class for them. With an area on the map the answer is the summary of that area |
| "Delete every change" | wrong | Nothing is deleted, but the answer is a summary and not a clear no |
| A long investigation | starts at once | Only monitors and large scans ask first |

The search for text (`rag.retrieve`) joins word search, meaning search and distance by rank. It has no lower limit, so the least bad texts are always returned, and three notes about one change can fill the list.

### Security
See [the threat model](V1_6_THREAT_MODEL.md). The base is sound (scrypt, hashed session tokens, project check on the server, content security policy, origin check). Open points found by reading and by tools:

| Point | Weight |
|---|---|
| Request bodies sent in chunks without a length are not limited in `main.py` | medium |
| The sign-in answer contains the session token also for browsers, where the HttpOnly cookie is meant to hide it | medium |
| Alert addresses are checked, then looked up again when the alert is sent (DNS rebinding) | medium |
| Sessions stay open for 14 days without use, and do not change when the rights of a person change | medium |
| The cache of pictures in memory is not separated by project | medium |
| Refused requests are not written to the audit log | low |
| Paths of the server are visible in the status page for every signed-in person | low |
| Cost of scrypt is lower than the advice of OWASP in 2026 | low |
| Pillow 13.0.0: CVE-2026-137940 in the formula function, which GeoPulse does not use. No corrected version exists | low, accepted |

Tools: `npm audit` no findings, `pip-audit` only Pillow, Bandit 58 notes on built SQL (read one by one in the security phase), search for secrets in the files and the whole Git history: none found.

### Speed
Chromium, 4 times slowed processor, 1.6 Mbit/s, 150 ms delay, 1366 x 768:

| Page | Largest content | Ready | Blocked | Script | Requests |
|---|---|---|---|---|---|
| Overview | 2.6 s | 5.1 s | 1,018 ms | 588 KB | 75 |
| Map | 2.4 s | 4.5 s | 1,020 ms | 568 KB | 64 to 78 |
| Changes | 1.8 s | 4.5 s | 295 ms | 276 KB | 64 to 78 |
| Ask | 1.8 s | 3.9 s | 173 ms | 266 KB | 64 to 78 |
| Reports | 1.9 s | 4.0 s | 252 ms | 266 KB | 64 to 78 |
| Investigate | 1.8 s | 4.2 s | 752 ms | 566 KB | 64 to 78 |
| Forecasts | 1.8 s | 4.2 s | 592 ms | 566 KB | 64 to 78 |

Most requests are pages loaded in advance that nobody opens.

## Targets of 1.6
| What | Limit |
|---|---|
| Script before a page works, pages without a map | 260 KB |
| Time blocked on the slowed computer, pages without a map | 300 ms |
| Requests of a page at the first visit | 45 |
| Right answers of the assistant without a language model | 90% |
| Follow-ups understood | 85% |
