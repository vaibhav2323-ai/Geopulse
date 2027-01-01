# Platform report, version 1.2.0

What was wrong in version 1.1.0, what was changed, what was run, and what was not. Every figure here was measured on one 4-core cloud machine without a graphics card. Something that was not run is listed under [Not tested](#not-tested).

## 1. Issues found and fixed

Found by using every page (33 addresses, 241 controls clicked) and calling 100 API operations with wrong and right input. Number 1 is improved and the others are fixed on the branch `professional-platform`.

| # | Issue | Severity | Location | Cause | Fix |
|---|---|---|---|---|---|
| 1 | One construction site became many events: 89 % of sites were split | High | `terramind/event_engine.py` | One combined score was used to link, and growth over years lowered it | Distance limit per kind of change, reason stored in words, and a choice for whole building sites. Improved, not solved: see section 3 |
| 2 | Number questions were not answered (0 of 5) | High | `terramind/rag.py` | The language model saw a few text passages, not the table | Counts, sums and rankings are computed by the database |
| 3 | Every user saw all data | High | `terramind_api/auth.py`, storage | There was one common data store | Private projects, each with its own database file, checked on the server |
| 4 | The name in the review history could be forged | High | `terramind_api/actions.py` | The name was taken from the request | The signed-in account is used |
| 5 | No limit on requests, and wrong sign-ins were only limited per account | Medium | `terramind_api/main.py` | Only an account lock existed | Limits per address as well, answer 429 |
| 6 | Map layers of private data could be kept by shared caches | Medium | `terramind_api/explore.py` | Public cache header | Private cache header |
| 7 | An unknown API address returned a web page, a wrong method a misleading text | Medium | `terramind_api/main.py` | The web page fallback caught everything | JSON errors with the right code |
| 8 | Priority weights accepted an empty body | Medium | `terramind_api/schemas.py` | No validation | Validated |
| 9 | Large answers, exports built in memory, slow summary and status | Medium | `platform.py`, `storage.py` | No compression, hundreds of queries per page | Compression, smaller lists, one query, results kept until the data changes |
| 10 | The change list had no search, area, size, order or table download | Medium | `views/Events.tsx` | Missing | New register, same filters for list and downloads |
| 11 | One failing project could stop scheduled work, and errors were not recorded | Medium | `jobs.py`, `errors.py` | Shared loop, no store | Each project handled alone, errors kept for administrators |
| 12 | Groups on the map were named after the wrong kind of change | Medium | `terramind/maptiles.py` | Named after the most important event, not the majority | Named after a kind only above 60 %, otherwise "mixed" |
| 13 | No dashboard and no page for several projects | Medium | frontend | Missing | Overview, Projects and Administration pages |
| 14 | No automatic checks, no readiness check | Medium | repository | Missing | `.github/workflows/checks.yml`, `/api/health/ready` |
| 15 | A forecast did not finish within 8 minutes while the AI model was working | High | `terramind/growth_prediction.py` | Both used every processor core and the forecast's threads waited for each other | The forecast uses half the cores, same result |
| 16 | AI investigations held up analyses, forecasts and monitoring for minutes | High | `terramind_api/jobs.py` | They used the same job slots | AI jobs have a slot of their own |
| 17 | Pages wider than the screen, cut tables | Low | advanced pages, Regions, Reports | Fixed widths | Tables scroll inside their frame |
| 18 | Empty add-user form did nothing, step tabs looked clickable, history update gave no feedback | Low | `views/More.tsx`, `AdvancedAnalysis.tsx` | Missing states | Messages and disabled states |
| 19 | The OpenStreetMap history button failed without a key | Low | `views/AdvancedTools.tsx` | The key was not checked first | Disabled, with the reason |

## 2. Work per phase

| Phase | Result | Main files |
|---|---|---|
| 1 Website test | Table above, second click-through after the changes | `frontend/tests/e2e/ui.spec.ts` |
| 2 API | `/api/v1` alias, validation, limits, error format, compression | `terramind_api/web.py`, `errors.py`, `register.py` |
| 3 Performance | Section 4 | `terramind/memo.py`, `analytics.py`, `tiling.py` |
| 4 Change events | Section 3 | `terramind/event_engine.py`, `experiments/event_engine/` |
| 5 AI answers | Counted answers, shorter prompts, finished answers kept | `terramind/questions.py`, `rag.py` |
| 6 Interface | Labelled navigation, overview, register, event page, projects, administration, phone layout | `frontend/src/views/`, `components/Shell.tsx` |
| 7 Database | Migration to schema 7 keeps existing data. Copy to PostGIS with proof | `migrations.py`, `scripts/migrate_to_postgis.py` |
| 8 Scaling | API and worker run as separate containers | `docker-compose.yml` |
| 9 Several users | Owner, editor and viewer per project, invitations, sign-in throttling | `projects.py`, `accounts.py`, `projects_api.py` |
| 10 Deployment | Docker with HTTPS, backup, health and readiness | `Dockerfile`, `docs/setup/DEPLOYMENT_GUIDE.md` |
| 11 Extras | Table and map downloads, evidence and "why linked" per event | `register.py`, `views/EventDetail.tsx` |

**New dependency:** only `psycopg`, free and optional, for the PostGIS copy. No paid service was added.

## 3. Linking detections to events

Accuracy is the association accuracy used in tracking research, averaged over the areas; 1 is perfect. "Split" means one real object became several events, "mixed" means one event holds several objects.

| Data | Method | Accuracy | Split | Mixed |
|---|---|---|---|---|
| Buildings, 60 development areas | rules | 0.812 | 27.6 % | 19.9 % |
| | link score of version 1.1 | 0.925 | 23.1 % | 8.5 % |
| | **distance 5 m, new default** | 0.931 | 21.4 % | 7.4 % |
| | outline comparison | 0.935 | 32.6 % | 5.0 % |
| Sites, 25 development areas | link score of version 1.1 | 0.551 | 80.3 % | 0.4 % |
| | **"a whole building site" chosen** | 0.697 | 46.5 % | 11.2 % |
| Sites, 20 held-out areas, run once after the settings were fixed | link score of version 1.1 | 0.529 | 89.0 % | 0.1 % |
| | **"a whole building site" chosen** | 0.670 | 58.6 % | 11.3 % |

For sites the better method has to be chosen when an analysis starts ("a whole building site"). The default treats each building as its own object. The gain on sites has a price: about one event in nine now joins more than one site. The held-out areas had been used in an earlier study, so they are not completely unseen. Details: [RESULTS.md](../../experiments/event_engine/RESULTS.md).

## 4. Before and after

### Server, median time and size of the answer

| Request | Before | After |
|---|---|---|
| Event list | 8.7 ms, 22.6 KB | 7.6 ms, 1.9 KB |
| Event detail | 5.1 ms, 8.9 KB | 6.0 ms, 2.5 KB |
| Event profile, 20 users at once | 1,859 ms | 74 ms |
| Region summary, 20 users at once | 999 ms | 51 ms |
| System status | 36.0 ms | 7.3 ms |
| Analysis results | 563 ms, 1,711 KB | 255 ms, 241 KB |
| Export as JSON | 1,165 ms, 19,863 KB | 482 ms, 1,696 KB |
| Overview numbers | did not exist | 4.1 ms |
| Linking 3,015 detections | 6.11 s | 2.08 s, same events |
| Planning map tiles | 0.64 s | 0.09 s |

### Pages, empty browser cache, same machine, median of 3

| Page | Before | After |
|---|---|---|
| Map with the ranked list | 2,203 ms, 2,091 KB | 2,250 ms, 721 KB |
| Change list | 260 ms, 2,070 KB | 302 ms, 632 KB |
| Change opened on the map | 1,435 ms, 2,055 KB | 1,567 ms, 657 KB |
| Full record of a change | 269 ms, 2,040 KB | 284 ms, 666 KB |
| Analysis result | 1,392 ms, 3,720 KB | 893 ms, 887 KB |
| Overview | did not exist | 228 ms, 639 KB |

On the same machine most pages are **not** faster, and four are 2 to 16 % slower. They load 65 to 76 % less data, which should help on a real connection, but that was not measured.

### Analyses, AI and memory

| | Before | After |
|---|---|---|
| Hinjawadi, satellite images to events (one run) | 78.0 s | 65.7 s |
| Ulwe (one run) | 86.9 s | 75.2 s |
| Events found in both | 1,225 | 1,173 |
| Report | 8.5 s | 10.2 s |
| Forecast, learning step, AI model busy | not finished after 8 minutes | 17.4 s |
| Forecast, learning step, AI model idle | 12.0 s | 19.4 s |
| Number question | not answered | 9 to 14 ms |
| Word question | 81.7 s | 31.0 s, the same again in 0.01 s |
| Memory, start | 136 MB | 135 MB |
| Memory, peak during two analyses | 2,409 MB | 2,825 MB |

Analyses depend on the network and ran once each. Word questions depend on the processor, and other work ran beside the first measurement. The report and the peak memory got worse.

## 5. Tests that were run

| Test | Result |
|---|---|
| Python tests | 300 pass and 6 are skipped, in the final run on GitHub. The skipped ones need the old Streamlit page or keys for outside services. Two tests were corrected on the way. One test copies data to a real PostgreSQL with PostGIS |
| Browser tests on artificial data | 33 of 33 pass |
| Frontend unit tests, types, lint, build | 12 of 12 pass, no errors |
| Use on real data: search, filters, download, notes, questions, invitation, roles, archive | all steps pass |
| 36 pages at 1440, 820 and 390 pixels | no page errors, no unlabelled controls. Four pages were too wide, fixed and checked again |
| GitHub checks on the uploaded branch: Python with PostGIS, web with browser tests, Docker | all three pass |
| Docker: build, start, HTTPS with a local certificate, sign-in, job, restart, backup | passes |
| AI investigation, forecast and monitoring check started together, server stopped hard in between | all finish after the restart, the investigation after about 3.5 minutes of work. An investigation that is interrupted twice is marked as interrupted |
| PostGIS copy: 27 tables in 2.6 s | all counts and checksums equal, a planted change is detected |

## Not tested

- The public website. It was not reachable from the test machine and nothing was installed there.
- A public address with a real certificate, and the image with the language model.
- Background map pictures, which were blocked on the test machine. The pages say so when this happens.
- Distance limits for vegetation, water and radar. There is no reference data for them.

## 6. Remaining limitations

- The application still runs on SQLite. About 30 places with queries would have to be ported before it could run on PostGIS. The copy is ready for other tools.
- Request limits are counted per process, not across several servers.
- Analyses cannot be moved between projects, and files of archived projects stay on the disk.
- This work is not proof of readiness for public production use. That needs a trial on the real server and an independent security test.

## 7. Checklist

- [x] Test the whole site and list the issues
- [x] Fix critical issues first
- [x] API, performance, linking, AI answers, interface
- [x] Private projects and roles
- [x] PostGIS evaluation and proven copy
- [x] Docker with HTTPS and backup, run locally
- [ ] Merge into `main` (needs the owner's decision)
- [ ] Update the public site and test it there (needs the owner's decision)
- [ ] Port the application to PostGIS, if many users write at the same time
