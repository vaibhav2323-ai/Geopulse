# Verification report

Date: 26 December 2026. It covers the revised repository, on Linux with x86-64, Python 3.13, Node.js and Chrome. Unless noted, the checks ran on a **fresh copy** made with `git clone`, so that no file outside the repository could help.

This report is about whether things **run**. How exact the results are is described in the [research overview](../research/README.md). Earlier tests of version 1.1.0 are in [TEST_REPORT.md](TEST_REPORT.md).

## Overview

| State | Parts |
|---|---|
| Implemented and tested on a fresh copy | Python pipeline and API, database, sign-in and roles, web app |
| Implemented and run on real data | Search and analysis with index, network and radar detector; the six Docker services on one local machine; the six functions with AI models, once each |
| Partly tested | Monitoring (single scheduled checks), email alerts (local test server only), HTTPS (local certificate only) |
| Not tested | Public server, real domain and certificate, real mail and webhook receivers, use by real users over a longer time, Windows, macOS, ARM64 |
| Experimental | Written answers, explanations, assistant and agent; the learned link model of the linking study is not used by the application |

"Tested" and "run" mean that a function finished and its output was plausible. They do not mean that every result is correct.

## Passed

| Check | Result |
|---|---|
| Python tests, `python -m pytest` | 210 passed, 6 skipped |
| Web app: type check, lint, unit tests, production build | no errors, 10 unit tests passed |
| Browser tests with synthetic images, `npm run test:e2e` | 28 passed, after the corrections below |
| Server without Docker: start, health, sign-in, web app | works |
| Database: new file, migrations to schema 6, tables filled by an analysis | works |
| API: protected route without session | refused with 401 |
| Real analysis, small area at Akurdi, 2021 to 2024, three detectors | finished in 82 seconds: 4 images, 167 detections, 145 events |
| Real analysis, Navi Mumbai airport area, 2019 to 2026, three detectors | finished: 8 images, 676 events; used for the screenshots |
| All six Docker Compose services, with the public profile, on one local machine | built from the source; all started, the three services with a health check (app, language model, search model) are healthy; HTTPS answers with a local test certificate; HTTP is redirected; a database copy was written |
| Real analysis in the containers, 4.2 km² at Hinjawadi, 2021 to 2025, three detectors | finished in 162 seconds, 357 events |
| Functions with AI models in the containers, one try each | written explanation 90 seconds, answer to a question, search by meaning, assistant 15 seconds, agent report 277 seconds: all finished |
| Area report from this analysis | made in 12 seconds |
| Docker image of the application: build and start | healthy; web app answers; not running as root |
| Platform results and all their tables made again from the saved result files | identical |
| API reference and glossary made again from the code | identical |
| Research scripts after moving and formatting | compared with the originals: only imports, paths and layout differ |
| Links inside the documentation, seven diagrams | all links lead to a file; all diagrams are drawn |

The analyses at Akurdi and Navi Mumbai ran on the code before it was moved into the new folder structure. The application code was changed afterwards only by removing unused imports and correcting comments, names and texts. The container test used Pillow 12.3; the tests on the fresh copy and a new build of the application image used Pillow 13.

The first analysis in the containers failed, because the test machine sends its traffic through a proxy with its own certificate that the image library did not know. After this certificate was made known in the test settings, it worked. A server without such a proxy does not need this.

The six skipped tests need online services with keys (Planetary Computer, Copernicus, ohsome) or the prepared SpaceNet 7 data.

## Defects found and corrected

| Defect | Correction |
|---|---|
| The browser tests could not run any more: their test server did not know the sign-in and used the file names of an older image archive | Test server and synthetic images updated |
| Two browser tests expected pages of an older version | Rewritten for the present start page and tools |
| Old start page `Home.tsx`, no longer used by any route | Removed |
| `.env.example` gave a wrong default for cross-origin access and lacked twelve settings | Corrected and completed |
| Research scripts contained fixed folders of one computer | Replaced by settings |
| Installation guides for cloud servers expected a package file | Changed to `git clone` |
| Unused imports in several modules | Removed |
| Pillow 12.3 has published security problems | Pillow 13 required |

No method, threshold, model or result was changed.

## Not tested in this round

- The **quality** of the AI texts. The new try only shows that the functions run. Measured error rates are in [PLATFORM_RESULTS.md](../research/PLATFORM_RESULTS.md); texts can be wrong or incomplete.
- A public server with a real domain and certificate.
- Training of the networks and a full repetition of the experiments.
- Email and webhook alerts with real receivers.
- Windows, macOS, ARM64, and browsers other than Chrome.
- The map background and online place search, because the OpenStreetMap servers could not be reached from the test machine.
