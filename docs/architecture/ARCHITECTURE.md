# Architecture (version 1.6.0)

GeoPulse finds change on the ground in satellite images anywhere in the world, keeps each change as an event with its evidence, and explains, forecasts and watches it. One database, one job queue and one web app serve all functions.

Related pages: [data workflow](DATA_WORKFLOW.md), [Change Event](CHANGE_EVENT.md), [database](DATABASE.md), [modules](MODULES.md). The same diagram as a picture: [architecture.png](architecture.png).

```mermaid
flowchart LR
  UI["Web app in the browser<br/>React, MapLibre"] --> WEB["web: Caddy<br/>HTTPS"] --> API["api: FastAPI<br/>sign-in, roles, checks"]
  API --> STORE
  subgraph STORE["Storage"]
    direction TB
    DB[("SQLite or PostgreSQL<br/>events, history, jobs,<br/>monitors, documents")]
    FS[("Run folders<br/>images, exports")]
  end
  subgraph AI["AI models on the server (llama.cpp)"]
    direction TB
    LLM["llm: Qwen3-4B"]
    EMB["embed: EmbeddingGemma"]
  end
  subgraph SRC["Open data on AWS, read in small windows"]
    direction TB
    S2["Sentinel-2 images"]
    S1["Sentinel-1 radar"]
    LC["Yearly land cover 2017 to 2025"]
  end
  STORE <--> WRK["worker: jobs,<br/>scheduler, search index"]
  BAK["backup: daily copy"] --> STORE
  API --> AI
  WRK --> AI
  WRK --> SRC
```

## Parts and code

| Part | Code | What it does |
|---|---|---|
| Place search | `terramind/gazetteer.py` | 235,000 places offline, coordinates, optional online search |
| Optical images | `aws_service.py`, `stac_service.py`, `raster_analysis.py` | finds images for any area, joins tiles, masks clouds, reads only the needed window |
| Index change | `change_analysis.py` | NDVI, NDBI, NDWI, MNDWI change. As in v0.6.0, except that an NDVI change now needs plants (NDVI of at least 0.2) on one of the two dates |
| Neural network | `learned_change.py`, `models_store/` | new buildings, three Siamese U-Nets through ONNX Runtime |
| Radar | `sar_service.py`, `sar_analysis.py` | log ratio of Sentinel-1 images of the same orbit track; works through clouds |
| Event linking | `event_engine.py`, `event_store.py` | create, update, merge, split off, close; every step is written to the event history |
| Land cover | `landcover_service.py`, `landcover_transition.py` | which class turned into which |
| Event forecast | `forecasting.py`, `event_history.py` | next year of one event with an 80 % range |
| Growth prediction | `growth_prediction.py`, `growth_job.py` | built-up land in the next years: how much and where |
| Search and answers | `rag.py`, `grounding.py`, `llm.py` | keyword + vector search with place and date filter, cited answers, rule check |
| Explanations | `explain.py`, `evidence.py` | plain text for one event from numbered evidence |
| Event intelligence | `intelligence.py` | search index of all events, priority, history of a place, relations, similar events, exact questions, coverage |
| Map tiles | `maptiles.py`, `terramind_api/explore.py` | grouped points and outlines as vector tiles |
| Pictures | `imagery.py` | real optical and radar pictures of an event, a view or two dates |
| Insights | `insights.py` | what, where, why, how reliable and what next for each place, by rules on stored numbers |
| Conversation rules | `dialog.py`, `replies.py` | understand counts, lists, follow-ups, terms and refusals without the language model |
| Assistant | `planner.py`, `terramind_api/assistant.py` | sentence to steps, steps to real tools, conversations per user |
| Investigation agent | `investigator.py` | collects what the question needs, lets the language model pick more checks from a fixed list, stops when the evidence is not enough, writes a report |
| Area reports | `area_report.py` | web page, PDF and data file from stored records |
| Land-cover outlook | `landcover_forecast.py` | crops, bare ground, trees, water and grass in the coming years |
| Automation | `automation.py` | suggestions and the text of alerts |
| Monitoring | `monitoring.py`, `terramind_api/worker.py` | scheduled checks, alert rules, automatic investigation and report, alerts in the app, by email or webhook |
| Private projects | `projects.py`, `terramind_api/projects_api.py` | members and roles; one database and result folder per project |
| Counted answers | `questions.py`, `analytics.py` | numbers, sums and rankings straight from the database |
| Large areas | `tiling.py` | splits up to several countries into tiles, one job per tile |
| Lasting or not | `persistence.py` | tells a yearly cycle from a lasting change, with up to five years of images |
| Life of a project | `lifecycle.py` | trash, restore, removal, copy or move of an area with its history, export, storage use |
| Two databases | `db.py` | SQLite and PostgreSQL behind one interface |
| Health | `vitals.py` | every process reports itself and its work; failures sorted by cause |
| Accounts | `accounts.py`, `terramind_api/auth.py` | scrypt passwords, sessions, roles, login limits, audit log |
| Schema changes | `migrations.py` | numbered, one transaction each, backup before the first |

## Jobs

Every long task is a row in `tm_jobs`. AI investigations and explanations have a slot of their own, so they do not hold up analyses. A worker claims a row with one database update, so two workers can never run the same job. A running job renews its claim; if a worker dies, the claim runs out and the job is tried again, three times at most. A worker that is told to stop gives its jobs back. If the satellite archive does not answer, the job waits and is tried again. Two equal requests give one job. Jobs can be cancelled, also while the language model is writing, show progress, and keep their error text. More workers can be started on the same data folder. The scheduler is part of the worker and starts monitoring checks that are due; a check that was missed while the server was off runs once after the restart.

## How a change becomes an event

1. Each detector returns patches: outline, two dates, signal, strength, area, the two source images.
2. For each patch the engine looks up nearby events through the R-tree. The distance limit depends on the kind of change and on the choice of one building (5 m) or a whole building site (45 m).
3. The nearest event within the limits for distance and time gets the patch; ties are decided by the shared part and the size. Without one, a new event is created. The reason is stored in words. Other methods, also the score of version 1.1, can be chosen. A second event that also fits is kept as a possible merge and shown to the user, who decides.
4. An event whose patches have moved apart can be split. Merging and splitting keep all evidence and are written to the history. A wrong merge is corrected with a split, a wrong split with a merge.

## Event intelligence

Table `gp_event_index` has one short row per event and is written in the same transaction as the event, so both always agree. It holds the position, kind, size, dates, number of methods, number of episodes and the priority. `gp_detections` holds one row per patch and gives the yearly numbers. `gp_relations` holds four kinds of relation between events: near, followed by, same place, reversed. They are positions in space and time, not causes. A graph database was considered. One table answers all questions of the product, so it was not added.

`coverage` tells which part of an area was analysed, on images of which years and **with which methods that really ran**. Without it, "nothing found" and "never looked" would be the same answer.

## The assistant

First the rules of `dialog.py` read the sentence together with what was asked before. If every word is explained, the database answers and the model is not asked. Only other sentences go on:

1. The local model fills a fixed form: up to three steps with tool, place, kinds, years and interval. It cannot write anything else.
2. `planner.check` corrects the form with what stands in the sentence. Places, years and kinds that are not in the sentence are removed. Reports, new analyses and regular checks are only accepted when the words ask for them.
3. Each step runs a normal GeoPulse function with the rights of the user. The reply is built by code from what the function returned. The model does not write it. The exception is a question about stored evidence, which goes through the checked answers below.
4. A step is `done` only after its function returned. Background work is `running` until its job ends, and takes over the result or the error of the job.
5. Regular checks and analyses above 400 km² wait for a yes. A yes can be given once.

## Areas of any size

One analysis reads up to 1,400 by 1,400 cells. Up to 14 km width this is the full 10 m detail. Wider areas are split into tiles of 14 km. A scan from the map uses parts of 7 km, reads the centre first, leaves out parts that were scanned before, and keeps only the changes. One part is in memory at a time, so memory does not grow with the city. The tiles of one area count as one place in rankings, suggestions and names.

## What happens without a person

The scheduler starts due checks. After a check with changes, the rules of the area decide about the alert, an investigation and a report. After each analysis, and at least every six hours, the suggestions are calculated again from stored numbers. "Unusual year" compares only images about one year apart, because a year that was looked at more often would otherwise seem to have more change. Suggestions never start work.

## How AI text is kept honest

The language model gets numbered evidence and must return claims with the numbers of that evidence. `grounding.py` then checks every claim by rule, without a model: the cited items must exist, every number and date must be in them, causes are moved to "possible explanations", and predictions are kept apart. Claims that fail are removed and listed with the reason. The level of uncertainty is calculated from countable facts such as the number of dates and detectors, not from the model's own opinion. If the model is offline, the app says so and shows only the evidence.

The check compares numbers, dates and sources. It cannot find every wrong sentence, for example a wrong direction in words.

## Limits of the design

- SQLite serves one machine. For several, use PostgreSQL ([guide](../setup/DEPLOYMENT_GUIDE.md)). Result files need a folder that all machines share.
- One job uses one worker thread. A large area is faster with more workers, not with a larger grid.
- The language model runs on the processor. An answer takes from half a minute to a few minutes, depending on the server.
