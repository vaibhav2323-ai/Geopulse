# Was version 1.2.0 as good as its report said?

Checked in January 2027 on commit `eaba959`, on a test machine with 4 processor cores and 15 GB memory. The check was made by the same AI developer that wrote version 1.3, so it is a second look and not an audit by an outside person.

**Short answer:** the tests and the build are real and repeat. The tests were weaker than the number 300 suggests: they missed 5 of 14 faults that we planted.

## 1. Reproduced

| Claim | What we got |
|---|---|
| 300 Python tests pass, 6 skipped | 300 passed, 6 skipped, with a real PostgreSQL |
| 33 browser tests pass | 33 of 33 |
| 12 frontend checks, types, lint, build | all pass |
| GitHub checks pass | success for Python, web and Docker on this commit. The commit `8d8c34d` before it had failed and was repaired |
| Docker starts, HTTPS, sign-in, job, backup, restart | all work, and the data is there after a restart |
| Linking accuracy on the study areas | the same numbers |
| Pages load 604 to 639 KB | 604 to 634 KB |

## 2. Partly reproduced

| Claim | What we got |
|---|---|
| Copy to PostGIS is complete | True for the copy. The application itself could not run on it; 1.2 said so |
| Analyses take 65 to 75 s, peak memory 2,825 MB | Two smaller areas at the same time: 65 s and 1,053 MB. The large case was not repeated |
| Pages are not faster | True on a fast line. On a slow line the map needed 4.1 s, which 1.2 had not measured |

## 3. Not reproduced

| Claim | What we got |
|---|---|
| The tests protect the main behaviour | 9 of 14 planted faults were noticed, 5 were not (below) |
| Unexpected errors can be seen by the administrator | Crashes were not counted as server errors |
| Every backup is tested after writing | True, but a backup that failed the test stayed in the folder under a good name |

## 4. Could not be tested here

- The public website, a public address with a real certificate, and real visitors.
- The Copernicus service with an account, and sending real email.
- The speed table of the server against version 1.1, and the restart of an AI investigation after a hard stop. They were not repeated.

## How good are the tests?

**Planted faults.** We changed one line at a time in a copy of 1.2.0 and ran its whole test suite. A copy without a fault passed.

| Noticed | Not noticed |
|---|---|
| index with the wrong sign | sign-ins never end |
| clouds not masked | a split is missing in the history of an event |
| no time limit when linking | the radar noise filter does nothing |
| a viewer may write | the forecast range is far too narrow |
| a merge loses detections | a damaged backup is kept |
| areas 10 % too large | |
| a broken job is tried for ever | |
| wrong numbers in AI texts pass | |
| every password is accepted | |

Version 1.3 has a test for each of the five. Each new test fails when its fault is planted again.

**What the tests check.** Only 2 of about 240 test functions check nothing more than "the page answers". Most compare values, and database contents are read back.

**What they replace.** About 34 tests use a stand-in for an outside service. The language model and the satellite archives are always replaced, and the live tests are skipped unless they are switched on. So passing tests say nothing about the quality of AI answers or of detections. The browser tests run without sign-in on artificial images. Communication between the Docker services was not in any test; 1.3 has `scripts/smoke_test.py` for it.
