# Changelog

## 1.9.0

Not released. Same design, database version (12) and detection methods as 1.8. Measurements and open points: [report](docs/reports/V1_9_REPORT.md).

### Added
- Reports: chapters on data quality and on what to check next.
- Changes: order by importance and a column for the evidence. Analyses: whole scans with their progress.
- Menu in groups that can be made narrow.

### Changed
- Many requests at the same time, downloads, System health and places on a wide map are faster.
- The profiles `low` and `balanced` read more pieces at the same time and are faster, with the same results.
- The assistant puts well supported changes first and finds the right explanation more often.
- The map opens on the whole scanned area. Forms offer the scanned areas.

### Fixed
- The same report could be made twice at the same time.
- Empty pages in the PDF reports.


## 1.8.0

Not released. The pages are those of 1.5, improved in place. The database version (12), the addresses and the detection methods stay as they are. Measurements and open points: [report](docs/reports/V1_8_REPORT.md).

### Added
- **Five research reports** as a web page, PDF and data file: study area, one change, changes over time, environment, urban development. Made on the map, on the Reports page or by asking the assistant. The short report of before is still there.
- **Free AI service** as a choice of the operator: Groq, Gemini, OpenRouter or another one with the same protocol. The AI on the server takes over when the service cannot answer. Nothing changes without a key. [Setup](docs/setup/AI_PROVIDERS.md).
- **Scan progress** per part: waiting, running, finished and failed parts, stage, last sign of life and time left from measured speed. Failed parts can be tried again, and a stopped scan goes on where it was.
- **Profiles** `low`, `balanced` and `fast` for small and large computers.
- The assistant knows the chosen place, the open change and the years of the timeline, and answers the common questions of a study without the AI model.

### Changed
- Scans read each piece of a satellite image once and keep it, so parts of a scan and later scans do not download it again.
- Before and after pictures are read at the full detail of the source and are not compressed twice. The comparison has zoom, full window, dates and source.
- Map with satellite background, one row of tools, a year bar with the kinds of change, and a change panel with pictures, evidence, history and meaning.
- Lists of important changes start with those that have strong or some evidence.

### Fixed
- Two analyses at the same time could write the same temporary file and fail.


## 1.7.0

Not released. Only the web pages changed. The server, its data, the database version (12), the addresses and all results are those of 1.6.0.

### Added
- **Overview as a workspace**: numbers in groups, map and review table side by side, sorting, filters for kind and year, the chosen change with pictures, measures and meaning below, research insights.
- **Map as a workspace**: layers with counts at the left, tools for measuring, timeline with the years, status bar with position and scale, weak evidence dashed.
- Before and after pictures in high resolution (Esri Wayback) in every change, with date and source where Esri gives them.

### Changed
- Larger text and more space on every page, a wider menu with groups and icons, one palette in which each kind of change has a colour and a shape.
- The page of a change has three columns: pictures, measures, meaning.
- One part of a large scan explains that it has no maps of its own instead of showing an error.


## 1.6.0

Not released. Details, measurements and open points: [engineering report](docs/reports/V1_6_REPORT.md).

### Added
- **New look** on every page, light and dark, for desktop, tablet and phone. A top bar with search over everything (Ctrl K), running work, messages and help.
- **Look here first**: the overview says for each important place what happened, why it matters, how reliable it is and what to do next. A change can be marked as real, not real or not sure, put aside, or given to somebody.
- **Compare** shows two dates of any place next to each other, without an analysis.
- **Analyses** lists single analyses and large scans together, with the changes that each of them found.
- **Ask** is one conversation that understands follow-ups ("and water?", "what about Jammu", "the second one"), names its sources and says at once what it cannot know.
- **Investigate** keeps measured facts, readings of the AI, possible explanations and open guesses apart, and works without the AI model.
- **Lightweight mode** for weak computers and slow lines. It is chosen automatically and changes no result.
- Own sign-ins are listed and can be ended. Administrators can withdraw invitations, sign people out and filter the security log.

### Changed
- Pages without a movable map no longer load the map engine: a third of the requests and about a third less to two thirds less script.
- A sign-in ends after 72 hours without use (`GEOPULSE_IDLE_HOURS`).
- An AI address outside of the own network is refused unless `GEOPULSE_AI_ALLOW_REMOTE=1`.
- Passwords are stored with a stronger setting. Old ones are renewed at the next sign-in.
- The Docker image installs exact package versions with checksums, and its processes have no special rights.
- The database goes to version 12 at the first start. Version 1.5 can still open it.

### Fixed
- A change that a new analysis saw again was missing from the list of that analysis.
- Requests without a length were not limited, alert addresses could be redirected while sending, and the picture cache was not separated by project.

## 1.5.0

### Added
- **Scan a whole city.** Search a place and scan all of it. The work runs part by part, the centre first. The map shows what is done and what nobody has looked at, **Scan the rest** reads only the missing parts, and a scan goes on after a restart.
- **The short answer** of an area or a change: what changed, why it matters, how sure it is, and what to do next. It is counted from stored changes, so it is there in about a second and works without the AI model. Places have names instead of positions and codes.
- **See it sharp** shows high-resolution photographs of the same spot from before and after, from Esri, after a click.
- Marks in river beds and on shores are recognised with yearly land-cover maps. Moving sand looked like new buildings before.
- **Assistant**: small talk and clear orders are answered at once, without the AI model. A question without a place means the place on the map. Technical records stay closed until you open them.

### Changed
- The map shows every change of the chosen area. Weak ones are rings called possible, and one click hides them.
- Larger areas keep more changes than the 40 largest of each comparison.
- Answers and investigations start with the short answer at once. The AI adds its explanation later. Reports begin with the places to look at, and codes and positions stand at the end.
- A scan keeps changes, not pictures, and holds one part of 7 km in memory at a time. It stops in time when the disk is nearly full.
- "Confirmed by the evidence" is gone. Evidence is strong, some, or weak with the advice to check the picture. New building work counts as strong only when the building detector gave it a good score.
- Pins on the map no longer hide behind the filters or the year bar.

## 1.4.0

### Added
- **Does it last?** After an analysis, one month-by-month check of five years tells for all plant, soil and water changes of the area at once whether they lasted, follow the yearly cycle or went back. Before, this needed a click for each change.
- **Questions**: rankings by confidence, lasting or seasonal changes, positions and distances, the selected region, and comparisons of two places are counted in the database and answered in under a second.
- Every question has its own address, runs in the background, can be cancelled and stays in a private history.
- Neighbouring building events that may be one site are offered for joining, with the share that belonged together in checked cases.
- Administrators see database connections and whether the satellite archives answer, and are told under the bell when a problem starts and when it is over (`GEOPULSE_ALERT_EMAIL`, `GEOPULSE_ALERT_WEBHOOK`).

### Changed
- **Radar** compares a change with up to two earlier years, also when both images are of the same season. On seven farming regions that were not used before, unchanged fields without a mark fell from 12.8 to 1.9 % ([results](experiments/accuracy_1_4/RESULTS.md)).
- **Investigations**: fixed checks choose the steps instead of the language model, counted facts appear at once, and the model writes only what connects and explains them ([results](experiments/ai_1_4/RESULTS.md)).
- A question about a place gives the model counted facts about that place instead of single records with matching words.
- Water: lasting or yearly is judged by how often a place is under water.
- The word search on PostgreSQL leaves very frequent words out while a rarer one is found: 2 to 6 times faster, same first results.
- The page of a change asks for its parts at the same time and loads the pictures before the map library: the largest part is visible after 2.6 instead of 3.0 seconds on a slow connection.
- **Memory**: two analyses at once need at most 1.8 GB instead of 3.8 GB, and 0.65 GB instead of 2.9 GB stay in use afterwards. They take about 6 % longer.
- The language model uses all processor cores unless `LLM_THREADS` says otherwise.

### Fixed
- An uploaded picture with a false size in its header could fill the memory. Very large requests were read completely before they were refused.
- On a computer without sign-in, a foreign web page could start work in GeoPulse.
- Names of worker machines were visible to every account.
- A short outage of the database was shown as a failed analysis or as a problem of the satellite service. It has its own message now, the browser reads once more, and jobs try again.
- Workers that were stopped and started again in the same program at once took no more work.
- A machine that had been restarted stayed on the list of silent machines.

## 1.3.0

### Added
- **PostgreSQL with PostGIS** can run the whole application, with several web servers and workers (`docker-compose.postgres.yml`). SQLite stays the default. The move works in both directions and compares every row.
- **Projects**: archive, trash with restore for 30 days, final removal by typing the name, copy or move of an area with its whole history, export as one ZIP file, storage by kind and person.
- **Does a change stay?** With enough images, a change is named as yearly cycle, lasting or gone back. The page of a change can read five years of images for it.
- **System health** for administrators: what needs attention, every server and worker, load and failures of the last day, failures sorted by cause, and a check for files that belong to nothing.
- Investigations and answers show their statements while the model is still writing.
- `deploy/update.sh` updates a server, tests it and goes back by itself when a test fails. `scripts/smoke_test.py` tests a running server from outside.

### Changed
- **Change Event engine**: building sites keep one event through long pauses. On 20 areas that were not used before, the share of correct links rose from 0.70 to 0.78 ([results](experiments/event_engine/RESULTS_1_3.md)).
- The job queue survives crashes and restarts, tries again when a service does not answer, and does not run the same request twice.
- A job can be cancelled while the language model is writing.
- Radar changes that look the same in the same month of an earlier year carry a mark, are called the yearly cycle and are ranked lower.
- The website loads the map library only where a map is shown, and goes straight to the place on the first visit.
- The strength of a building signal comes with its measured hit rate.

### Fixed
- Several web servers each counted sign-in attempts and request limits for themselves.
- Crashes were not counted as server errors on the health page.
- Error messages showed internal paths and table names to everybody. Too long names gave a server error, and guessable passwords were accepted.
- A backup that failed its check stayed in the folder under the name of a good one.
- In a short window the narrow menu showed a scrollbar and cut off its words.

## 1.2.0

### Added
- **Overview**: totals, kinds, years, areas, important and newest changes, checks, analyses, forecasts and reports of the open project, with filters for area, kind and year. Every number is counted from the stored data.
- **Changes**: the register can be searched, filtered by area, kind, review, dates and size, and sorted. The choice stands in the address. The list as shown can be downloaded as CSV, GeoJSON or JSON.
- **Private projects** with owners, editors and viewers. Each has its own database and result folder, so another project cannot appear in a list, a map tile, a search or an answer.
- Registration with a one-time invitation link, or open registration if the server allows it. Administration page for people, invitations, projects, the security log and unexpected errors.
- Number questions (how many, how much, which area, per year, compare) are counted by the database and answered in milliseconds without the language model.
- The page of a change shows its pictures, why each detection belongs to it, connected and similar changes, and its investigations.
- `/api/v1` addresses, `/api/health/ready`, request limits, compressed answers, `scripts/migrate_to_postgis.py`, automatic checks for GitHub.

### Changed
- AI investigations and explanations have a job slot of their own and no longer hold up analyses, forecasts and monitoring.
- A forecast uses half the processor cores. Before, it could stall for minutes while the language model was working. The result is the same.
- Detections are linked by a distance limit per kind of change. On the development areas this is a little more accurate and faster than before; for building sites, choose "a whole building site" ([results](experiments/event_engine/RESULTS.md)).
- Names in the history of a change come from the account and can no longer be typed in.
- On the map, a group of changes is coloured after a kind only if that kind is more than 60 % of it. Before, the single most important change gave the whole group its colour and name.
- Questions in words read fewer notes and are answered faster. The same question is answered from memory until the data changes.

### Fixed
- Map tiles, pictures and lists were marked as publicly cacheable. They are now private.
- An unknown API address answered with a web page, and a wrong method with a misleading error.
- Ranking settings accepted an empty body and reset the weights.
- Steps of a new analysis that could not be opened yet looked clickable, tables overflowed on small screens, and the road history button worked without the key it needs.

## Unreleased

### Added
- **Fewer dots.** The map starts with the ten most important places. Nearby changes are grouped, and every change is one click away (`POST /api/events/sites`, `terramind/sites.py`).
- Each place has a plain headline, position, size, start, strength of evidence with its reasons, before and after pictures, and a hint what to do next. The same card opens for every single change.
- The edge of a change is drawn on its pictures. The year bar shows the kinds of change.
- Images from different times of the year are named as a reason for doubt, and such changes are ranked lower.

### Changed
- Your decision about a change stands directly under its pictures. After going back, the map returns to where it was.
- Error messages on the map have a solid background.
- **Find changes** is about three times faster with the same results: 49 instead of 162 seconds for a 6 x 6 km area at Pune, 2021 to 2026, on 4 cores. Radar images are read while the optical ones load, no band is read twice, and storing changes and pictures takes less work.

## Repository preparation (no change of functions)

The results of version 1.1.0 are unchanged.

### Added
- The linking study: code, protocol and saved results in `experiments/linking_study/`.
- Pages on the data workflow, Change Event, database, modules, configuration, research and linking study; AI models, citation file, third-party notices, state of the licence, contribution guide, audit and verification reports.

### Changed
- `research/` and its raw results moved to `experiments/platform/`; fixed paths in the scripts were replaced by settings. Documents are sorted into folders below `docs/`.
- `.env.example` lists every setting. Its comment on cross-origin access was wrong: the default is none, not all.
- Pillow 13 is now required, because earlier versions have published security problems.
- Messages, reports and file names of the application now say GeoPulse where the old working name TerraMind was left. The Python packages keep their old name.

### Removed
- Working notes, progress lists and documents of version 0.6.0. 
- `scripts/capture_screenshots.py`, which did not work any more since the sign-in was added.


## 1.1.0 — 2026-12-24

The map becomes the start page, and an assistant runs the tools from plain sentences.

### Added
- Map workspace: all changes of the world on one map, filters, year bar, drawing, comparison of any two dates with real satellite pictures, event panel, predictions as a layer. Works on phones.
- Assistant with twelve real tools, live state of every step, follow-up questions, and a question back before regular or long work.
- Priority for every event, history of a place, relations, similar events, exact questions by distance, year, size and order.
- One-step analysis: images, season, detectors and tiles are chosen automatically.
- Area reports as web page, PDF and data file.
- Agent: collects what the question needs first, compares optical with radar results, looks for similar events, uses stored predictions, and stops with a clear message when the evidence is not enough.
- Suggestions with their numbers, alerts that say what, where and why, rules for automatic investigations and reports.
- A saved copy of the app for looking around without a server (`frontend/demo`).
- Outlook for crops, bare ground, trees, water and grass, and a table of what became what.

### Fixed
- **Areas wider than 15 km were analysed with 20 m cells, which switched the building detector off, and the result looked like "no building change".** Such areas are now split into tiles with full 10 m detail, and a method that could not run is never counted as "nothing found". The same fix applies to large areas and to regular checks.
- Loading the events of one analysis took 20 seconds with 200,000 events. It takes 3 milliseconds now.
- Wide tables made some pages wider than a phone screen. They scroll inside their card now.
- The agent retold counted numbers and sometimes mixed them up. Numbers that a question asks for are now quoted from the stored count, and sentences that tell years backwards are removed.
- Search looked through all records in memory. It now filters by place first.

### Changed
- One person can have three open assistant requests at a time, so the language model stays free for others.
- Seven menu entries instead of 28. All earlier pages are still there under More.
- Database schema 6. Older databases are copied and upgraded by themselves.

## 1.0.0 — 2026-12-24

First complete version, under the name GeoPulse. All functions of 0.6.0 are kept.

### Added
- Search and analysis anywhere in the world: 235,000 places offline, custom areas, large regions in tiles.
- Sentinel-2 and yearly land cover from open data on AWS, without an account. Land cover now reaches 2025.
- Neural network for new buildings (three runs, ONNX), and radar change detection with Sentinel-1.
- Event linking with a measured confidence, automatic split, possible merges for a person to decide, full history.
- Search and answers with evidence, explanations, and an investigation agent, all with a language model on the own server.
- Forecast for each event and prediction of built-up land for the coming years, both with 80 % ranges.
- Scheduled monitoring in a background worker, with alerts in the app, by email or webhook.
- Accounts with three roles, audit log, system page, daily backup, Docker files, numbered database changes.

### Fixed
- Long periods lost their older images: only the newest 500 images were looked at before the season was chosen.
- Scenes whose brightness offset flag is wrong in the archive are now recognised from their pixels.
- Scenes at the edge of a map tile band were not found in some places.
- A few scenes of 2022 that exist only as JPEG 2000 files are skipped instead of failing.
- Asking about an event by its number did not find it.
- Changes of NDVI on open water were reported as loss or gain of vegetation. A change now counts only where plants were present on one of the two dates.
- The language model server kept up to 8 GB of old prompts in memory, and the worker kept several GB after an analysis. Both are given back now.
- ONNX Runtime no longer sends usage reports to its maker.
- The search index pauses while the language model answers, because both use the same processor cores.

### Changed
- The rules that linked changes to events were replaced, because they chained many separate sites together. The old rules can still be chosen.
- The documents of 0.6.0 are in `docs/history/`.

## 0.6.0 — 2026-12-06

Real-data validation for four regions, land-cover transition analysis, a redesigned report, a region dashboard and a full
technical explanation. Prototype scope only: no RAG, LLM, agent, radar-analysis or forecasting features were added.

### Added
- **Land-cover transition analysis** (`terramind/landcover_transition.py`, `terramind_api/landcover_job.py`): two annual
  Impact Observatory / Esri 10 m maps compared class by class over the area (all intersecting tiles mosaicked). Output:
  transition matrix, transition groups, class area per year, deterministic findings, three GeoTIFFs, CSV and an HTML report.
  It is run as `analysis_type: "landcover"` through the normal investigation job, and does not create Change Events.
- **Six analysis options** with data source, bands, outputs and limitations for each. The OpenStreetMap context option is
  shown as not configured when no ohsome key is set.
- **Report v2** (`terramind_api/report_v2.py`): sections A–K plus collapsible Detailed data, real before/after images,
  change map over the later image, SVG charts (one scale each), a statistics table with unit, denominator, interpretation
  and limitation, sector grid, events, data quality, and method/provenance (states that no CNN is used). It is rendered from
  the manifest on request, so older runs get it too. The previous layout is kept as `report_pairs.html`.
- **Region dashboard** (`/regions`, `GET /api/regions/summary`): the latest result per analysis and source for each area;
  side-by-side only for the same analysis and source; listed alphabetically, never ranked.
- **Provenance label** `data_origin` (`live` / `test`) in manifests, results header, report banner and dashboard.
- **Thane Creek preset** (bbox of the OSM Thane Creek Flamingo Sanctuary relation 15073373, from Nominatim).
- `scripts/four_roi_validation.py`: real catalogue searches and analyses through the API, writing JSON and Markdown.
- Docs: `TERRAMIND_PROTOTYPE_THEORY_AND_WORKFLOW.md`, `FOUR_ROI_VALIDATION.md`, `REPORT_METHODOLOGY.md`; provider
  audit in `DATA_SOURCES.md`; new glossary terms.
- Tests: 7 land-cover tests, 2 API tests (report sections, region summary), 1 selection regression test, 3 e2e tests.

### Fixed
- **Scene selection picked slivers.** Automatic selection ranked by scene cloud cover before area coverage, so a
  cloud-free scene on a neighbouring tile covering 0.18 % of Navi Mumbai beat full-coverage scenes. This was found by the
  four-region validation. Scenes covering less than 80 % of the area are now skipped, and ≥ 95 % coverage is preferred.
- A wording bug in the findings ("stayed from 0.778 to 0.778").
- The catalogue search limit can now be raised to 1000 items (the Navi Mumbai Copernicus search reached 500).

## 0.5.0 — 2026-12-06

Web interface, web API and deployment path. The analysis pipeline is unchanged apart from one bug fix; the Streamlit
dashboard is kept as a fallback.

### Added
- **FastAPI backend** `terramind_api/`: geometry validation, ROIs, catalogue search (cached as `search_id`), investigations
  as background jobs with progress and explained failures, results manifest, PNG map layers, file exports, any-two-date
  comparison, per-pixel change history, pixel inspection, Change Event register (filters, pagination), review / lifecycle /
  merge / split / land-cover evidence, context (land cover, OSM), Copernicus status and Sentinel-1 search, image-pair tool,
  health and provider diagnostics. One error shape `{error: {code, message, hint, detail}}`, JSON request logs, CORS and
  Private Network Access headers, OpenAPI docs at `/api/docs`. Serves the built frontend at `/`.
- **Next.js 16 web interface** `frontend/` (React 19, TypeScript, Tailwind 4, MapLibre GL 6), static export:
  Prototype Mode (five-step wizard, results with overview / map / before-after / timeline / events / report) and Advanced
  Workspace (15 pages). Mode switch keeps data. Tooltips, "What does this mean?" panels, Help page and glossary. Colour-blind
  safe and high-contrast palettes; every chart has a table view.
- `event_store`: `tm_jobs` table and job functions; event counting and offset/category/review/run filters (additive).
- Tests: 17 API tests; 10 frontend unit tests; 25 Playwright end-to-end tests against a synthetic-data server.
- Deployment: `requirements-api.txt`, `Dockerfile`, `.dockerignore`, `frontend/vercel.json`, new `.env.example` entries.
- Docs: UI_GUIDE, FEATURE_DICTIONARY, INPUT_OUTPUT_REFERENCE, GLOSSARY and API_REFERENCE (generated from code),
  DEPLOYMENT_GUIDE, MIGRATION_LOG, TEST_REPORT, four architecture diagrams; ARCHITECTURE and IMPLEMENTATION_STATUS updated.

### Fixed
- **Repeated runs double-counted detections.** Re-running an analysis over the same images attached the same patches to
  the existing Change Events again (detection IDs are random per run), inflating supporting detections and evidence
  scores. `event_engine.find_duplicate` now skips a detection from the same image pair, index and direction with IoU ≥ 0.9
  and records a `DUPLICATE` association decision. Applies to Streamlit too. Existing events are not rewritten.

### Unchanged
- `app.py` and all other analysis modules; the same settings give the same numbers.

## 0.4.1 — 2026-12-04

Fixes from the v0.4.0 laptop check (results unchanged: Akurdi PC and CDSE numbers matched v0.3.4 exactly).
- **"Read failed" on every image when the analysis ran more than ~1 hour after the search.** Search results store asset
  links already signed by Planetary Computer; `planetary_computer.sign()` skips links that carry a token, so expired
  tokens were never renewed. Stored links are now stripped of the old token before signing
  (`stac_service._strip_sas`); regression tests in `tests/test_resign_expired_links.py`.
- Compare Dates side-by-side maps re-fit to the area once their final size is known (they opened at zoom 11).
- Statistics table shows "–" instead of "None"; legend tables drop empty or repeated Period / Unit columns.
- Parts of the Copernicus, Settings & Status and Data Sources & Methods tabs ran while closed; they are now lazy too.
- `.streamlit/config.toml` silences the harmless widget-state duplication log warning.
- Known, not changed: a repeat run on the same area spends longer associating with the events stored by earlier runs.

## 0.4.0 — 2026-12-04

Interface refinement, removal of the ISRO Bhoonidhi connector, and faster reruns. Search, analysis, masking, indices,
comparison and change algorithms, statistics, Change Events, reports and storage are unchanged: the same run gives the
same numbers.

### Removed
- The Bhoonidhi / LISS-IV connector, completely: `terramind/bhoonidhi_service.py`, `terramind/liss4_product.py`,
  `scripts/check_bhoonidhi.py`, their tests and fixture, the LISS-IV sensor profile, the dashboard tab and status row,
  the `BHOONIDHI_*` settings in `config.py` and `.env.example`, and the live test. The app makes no Bhoonidhi requests.
  A test (`test_removed_provider_has_no_traces_in_code`) fails if any code reference comes back. Nothing replaces it;
  Planetary Computer and Copernicus Data Space are untouched.

### Changed (interface only)
- Compact dark theme: smaller headings, metric cards, tabs and padding.
- Plain labels, with the scientific terms kept and explained in tooltips (NDVI, NDWI, MNDWI, NDBI, cloud coverage,
  resolution): ROI → Selected area, Observations → Satellite images, Change events → Detected changes, Temporal
  comparison → Compare dates, Regional analysis → Area-wise insights, Data & methodology → Data sources & methods,
  thresholds → Significant / Moderate change level.
- Header cards: Total area, Observation period, Satellite images available, Changes detected, Changes to review.
- Main tabs: Area & Map, Satellite Images, Analysis & Comparison, Detected Changes, Context, Copernicus, Reports,
  Settings & Status.
- Results view: seven sections (Overview, Map, Compare Dates, Statistics, Area-wise Insights, Data Sources & Methods,
  Image Pairs). Earlier date (A) and later date (B) are labelled on the maps (EARLIER / LATER, SHOWING · date).
- **Key findings**: short statements built only from computed results (`comparison.key_insights`).
- **Legend tables** on every map and chart (`terramind/legends.py`): colour, meaning, explanation and area; they follow
  the selected index, dates, change levels and colour scheme. Chart colours are set explicitly so the legend matches.
- Satellite images timeline: selected images are large orange diamonds, others small blue circles. The images table
  has friendly column names, 25 rows per page, and all original columns in an *Advanced image details* expander.
- Detected changes table: friendly columns and a score bar; the timeline chart is capped at 60 rows with a legend.

### Performance
- Lazy tabs (Streamlit `st.tabs(..., on_change="rerun")`): only the open main tab and the open results section run.
  Widget values in closed tabs are kept.
- Map overlays are cached by image content, so switching sections, dates or views does not re-warp the same layer.
- The area map draws only Change Events that overlap the selected area.
- Measured with Streamlit AppTest on the synthetic 5-image test run (same machine): rerun with results open
  ~720–870 ms in v0.3.4 → ~130–220 ms in v0.4.0; first load ~3.3 s → ~1.0 s. Real Sentinel-2 grids are larger, so the
  absolute times on the laptop differ.

## 0.3.4 — 2026-12-04

Fixes from the v0.3.3 live test on the team's laptop (all seven dashboard checks had passed):
- Prev / Next in the Interactive map jumped back to the Overview section: the open section is now kept across reruns.
- Regional analysis: the per-period chart for the selected region was drawn without bars; it is now a stacked bar chart
  with a table of the same numbers underneath.
- ROI area: the Overview card now shows the analysis-grid area used by every statistic, with the polygon area beside it.
- Change boundaries are drawn as outlines only and are off by default, so they no longer hide the imagery or heatmaps.
- 5 × 5 regions have readable names, e.g. "R1C1 (north, west)".
- `scripts/check_comparison.py` loads `.env`, so the Copernicus check works without extra steps.

## 0.3.3 — 2026-12-04

Search and analysis (catalogue search, loading, masking, indices, pairwise change, detections, Change Events) are
unchanged; everything below reads the output of a completed run.

### Added
- **Detailed results view in six sections** (`terramind/results_view.py`), with shared comparison settings (period A,
  period B, index, strong and moderate thresholds, colour scheme, 3 × 3 / 5 × 5 regions, minimum boundary size):
  1. **Overview**: ROI area, dates processed vs catalogued, comparable area, affected area, decrease / increase / moderate /
     unchanged / unavailable hectares, key findings from computed numbers (largest period, repeated change, largest patch),
     before / after / change thumbnails, index time series.
  2. **Interactive map**: date slider with Prev / Next, true colour / false colour / index / basemap only, change since the
     previous date or since period A, change boundaries with tooltips, OSM or Esri basemap, **click-to-inspect** panel
     (place name, coordinates, grid cell and CRS, region, values of every index before / after, absolute and % change,
     class, unavailable reason, the pixel's index history), coordinate entry, **playback** (animated GIF of the real
     frames with optional change overlay, downloadable).
  3. **Temporal comparison**: side-by-side synced maps, **swipe slider**, **difference map** (signed Δ), **change-intensity
     heatmap** (|Δ|), classified change with boundaries; **timeline of all catalogue dates** (processed, excluded with
     reason, not selected, quarters with no observation); several periods at once; "when did each place change?".
  4. **Change statistics**: area table (% of ROI and of comparable area), donut, Δ histogram coloured by class, period-wise
     chart and table, region-wise % change chart, highest and most stable regions, all-index table, changed patches;
     downloads: JSON, class GeoTIFF (with moderate = 4), boundaries GeoJSON, regions CSV.
  5. **Regional analysis**: clickable region map (3 × 3 or 5 × 5), region detail (bounds, areas, medians, rank,
     per-period chart, patches), all-regions table.
  6. **Data & methodology**: sources, observations, parameters, grid / CRS, method steps, class and percentage
     definitions, limitations and uncertainty, missing periods, processing log.
- **Moderate change class** (yellow, `moderate_threshold ≤ |Δ| < threshold`, either direction) — strong decrease / increase
  are unaffected; **colour schemes** (standard red / green / yellow / grey, colour-blind safe, high contrast). Unavailable
  pixels are always darker than unchanged.
- `comparison.py`: `change_boundaries`, `inspect_point`, `pixel_at`, `classify_delta`, `intensity_rgba`, `difference_rgba`,
  `animation_gif`, `observation_timeline`, per-region per-period table in `change_timeline(sector_grid=…)`.
- `place_names.py`: OSM Nominatim reverse geocoding on click (cached, ≤1 request/s, can be switched off).
- `scripts/check_comparison.py`: real-imagery check of the new features. CLI `--no-outputs` (skip the report folder).
- API docs: evaluation of Sentinel Hub, Google Earth Engine and NASA Earthdata (HLS) against the current providers.

### Fixed (from the v0.3.2 laptop test)
- Maps in a hidden tab opened zoomed out to the whole world: maps now start at a zoom computed from the ROI and re-fit
  when their tab becomes visible.
- Metric cards had faint text in the dark theme: card style now uses translucent colours that work in both themes.
- Progress text stayed on "Searching the satellite catalogue" when the search had already been done: it now says it is
  using the search results, then shows the loading step.

## 0.3.2 — 2026-12-04

### Fixed (root causes)
- **"The selected satellite item has no 'B02_10m' asset"** (dashboard, Copernicus selected): the observations came from an
  earlier Planetary Computer search; after switching the sidebar source, Planetary Computer items were analysed with the
  Copernicus asset names. `discover()` now records the sensor; `run_investigation()` refuses observations from another
  source (`SourceMismatchError`), and the dashboard disables *Run* until the catalogue is searched again for the current
  ROI/dates/source/cloud limit.
- **"TopologyException: found non-noded intersection"** during event association (live dashboard run, Akurdi 2022–2026):
  polygons vectorised from 8-connected rasters touch themselves at vertices and reprojection WGS84↔UTM made them invalid.
  `geo.make_valid_geom` repairs geometries before every union/intersection/distance, operations retry on a snapped
  precision grid, and detections are validated when created. Regression tests added.
- **Dashboard stuck at "Associating detections with Change Events"** (8 observations, live run): every candidate test built
  new pyproj Transformers and ran full geometry tests against every stored event. Transformers are now cached per UTM
  zone and candidates are pre-filtered by bounding box (plus the adjacency margin). Benchmark in the build container:
  280 detections × 128 events took >120 s before (stopped) and 2.5 s after.
- ohsome notes corrected: v1 is shut down (verified unreachable); the v2 client was re-checked against the live v2 OpenAPI
  spec (endpoint, GeoJSON `aoi`, columnar result) — it needs a free key from account.heigit.org.

### Added
- **Map timeline** (Change analysis → 🗺️): date slider over the processed observations; true colour, false colour or a fixed-scale
  index map; optional overlay of change since the previous date (red decrease, green increase, grey not comparable).
- **"When did each place change?"** map: per-pixel most recent / first change period or number of periods with change, legend,
  area summary (changed once / repeatedly / never / never comparable) and a per-period decrease/increase bar chart.
- **Compare two dates** (Change analysis → 🔍): any two processed dates, any index and threshold; synchronised side-by-side maps
  (folium DualMap) with change overlay; decrease / increase / unchanged / not-comparable areas and percentages; median and
  % change of the median; Δ histogram; donut chart; region-wise 3 × 3 compass-sector table and choropleth; all-index table;
  plain-language findings generated only from the computed numbers; JSON and class-GeoTIFF downloads.
- `terramind/comparison.py` (`compare_two`, `change_timeline`, sector helpers, colour ramps); `visualization.index_rgba`.
- Tests: 5 comparison/timeline/source-guard tests, 2 geometry-robustness tests and an app render test with a completed run (87 offline tests).

## 0.3.1 — 2026-12-04

### Added
- **Copernicus Data Space Ecosystem as the second provider** (`terramind/copernicus_service.py`), chosen because Bhoonidhi
  registration needs an organisation email:
  - public STAC search; sensor profile `sentinel-2-l2a-cdse` runs through the unchanged workflow, dedup and Change Event Engine;
  - Sentinel-2 L2A pixel reads from the `eodata` S3 store via GDAL `/vsis3/` with the user's free S3 keys from `.env`;
  - OIDC login (`cdse-public`, optional 2FA code) and refresh; streamed full-product download with a redirect host
    allow-list, 2 GB guard, length and MD5 checks;
  - Sentinel-1 GRD catalogue search (SAR analysis pending).
- Dashboard: 🇪🇺 Copernicus tab (key status, setup steps, Sentinel-1 scenes, product download), Copernicus option in the sensor
  list with a missing-keys warning, provider-aware captions, status rows.
- `scripts/check_copernicus.py` (staged live check), CLI `--sensor sentinel-2-l2a-cdse`, three opt-in live tests.
- 23 offline Copernicus tests: real CDSE STAC/OData/401 fixtures, mocked login/download, and a local fake-S3 server
  test of the real GDAL read path (checks SigV4 signing and path-style addressing).
- `.env.example`: `CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY`, `CDSE_USERNAME`, `CDSE_PASSWORD` placeholders.
- Docs: live laptop run (Akurdi) and the Windows Smart App Control / PyPI-wheel fix recorded; README troubleshooting.

### Changed
- `item_to_observation` reads the tile from `grid:code` and the baseline from `processing:version` when the
  Planetary Computer fields are absent; the −1000 DN offset check applies to every `sentinel-2-l2a*` profile.
- `workflow.open_catalog_for(profile)` picks the catalogue by provider; saved ROIs store the sensor key (identical to the
  collection id for existing Planetary Computer profiles, so older databases keep working).
- Bhoonidhi is labelled an optional connector.

### Fixed (found in the first live Copernicus run on the team's laptop, 4 Dec 2026)
- Copernicus STAC rejected the 250-item page size (`LimitValidationError: Limit of 250 exceeds maximum of 200 for
  sentinel-2-l2a ...`); `search_items` now takes `page_limit` and Copernicus searches use 100 per page (pagination still
  fetches up to `max_items`). Regression test added.
- Copernicus pixel reads failed when scenes loaded in parallel: GDAL config options set from a worker thread are
  thread-local, so the first read came back empty (0 % clear) and later reads reported missing AWS credentials.
  `copernicus_service.configure_gdal()` now places the S3 settings in the process environment (memory only), and
  `run_investigation` calls it before the parallel load. Regression test reads from a thread pool against a local fake S3.

## 0.3.0 — 2026-12-04

### Fixed (found in the v0.2 audit)
- **Sentinel-2 reflectance offset.** v0.2 divided DNs by 10 000 without removing the `BOA_ADD_OFFSET` (−1000 DN) that ESA
  introduced with processing baseline 04.00 (Jan 2022). Every live item checked for the Akurdi ROI uses baselines 05.11–05.13, so
  v0.2 reflectances were biased by +0.1 and NDVI was compressed (e.g. true 0.78 reported as 0.54). Now corrected per item
  from `s2:processing_baseline` (`terramind/sensors.py`).
- CartoDB basemap now requires an API key in folium 1.0 → replaced by OpenStreetMap + Esri World Imagery reference layers.
- Map overlays were not used in v0.2; v0.3 overlays are reprojected to Web Mercator so they align with basemaps.
- `use_container_width` deprecations handled with a compatibility helper.

### Added
- Provider-independent `Observation` model and sensor profiles (Sentinel-2 L2A, Landsat C2 L2, LISS-IV MX70).
- Multi-observation discovery (pagination up to 500 items), ROI coverage, duplicate/reprocessed item removal (validated on
  real duplicate items), same-day granule mosaicking, temporal sampling (month/quarter/year, same-season months), gap report.
- Landsat Collection 2 Level-2 support with QA_PIXEL masking; Landsat-7 SLC-off flag.
- NDWI, MNDWI, NDBI (where bands exist); ROI polygon masks for non-rectangular ROIs; COG window reads via WarpedVRT.
- Multi-temporal change workflow: index time series, consecutive/baseline/first-last comparisons, signed loss/gain, season-gap
  flags, polygonised detections with uncalibrated evidence scores.
- **Change Event Engine**: schema 1.0, explicit association (category + IoU/overlap/adjacency + time gap), ambiguity flags,
  opposite-signal notes, lifecycle state machine, review, merge, split, hypotheses, evidence records, audit history.
- SQLite tables `tm_events`, `tm_event_history`, `tm_rois` (watchlist), `tm_runs`; v0.2 `change_events` kept.
- Land-cover context (io-lulc annual v02), OSM road-length context (ohsome API v2, key required), watchlist catalogue check.
- Bhoonidhi: RS-2 + RS-2A LISS-IV collections, pagination, logout, documented error bodies, Observation mapping; LISS-IV
  product inspector with zip-slip-safe extraction and user-confirmed band mapping for false colour.
- Redesigned 8-tab Streamlit dashboard, map drawing, GeoJSON upload, HTML report, JSON/GeoJSON/GeoTIFF exports.
- CLI `scripts/run_investigation.py`; `.env.example`; `environment.yml`; 55 offline tests + opt-in live tests.

### Not changed
- Upload image-pair fallback (moved to *Status & tools*), v0.2 public functions (`choose_observation_pair`, `load_scene`,
  `compare_scenes`, `save_event`, `list_events`) remain available.

## 0.2.0 — 2026-12-04 (baseline received)
- Sentinel-2 two-date NDVI comparison, SQLite event register, Bhoonidhi LISS-IV auth/search/download, 5 unit tests.
