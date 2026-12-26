# Architecture assessment (start of the expansion, version 1.0.0)

This is the state before the expansion. All times were measured on 24 December 2026 on 4 processor cores without a graphics card. Scripts: `experiments/platform/perf_scale.py`, `experiments/platform/perf_load.py`. Raw files: `experiments/platform/results/perf/`. For the size test, real event records were copied to random positions, so it says something about speed and nothing about real change.

## In short
The analysis core is sound and stays. The product around it is the weak part: the map is not the centre, 28 menu entries stand side by side, and a question cannot start an analysis. The database is fast enough for one server, except for two queries. There is no PostGIS in GeoPulse; it uses SQLite.

## Speed today

| Call | 3,644 events | 50,000 | 200,000 |
|---|---|---|---|
| Events in a city | 49 ms | 54 ms | 60 ms |
| First page of all events | 18 ms | 67 ms | 176 ms |
| **Events of one analysis** | 398 ms | 5.1 s | **20.3 s** |
| One event with its history | 0.7 ms | 0.7 ms | 0.7 ms |
| Save one event | 1.2 ms | 1.2 ms | 1.5 ms |
| Search inside a city | 10 ms | 113 ms | 476 ms |
| **Search in the whole world** | 19 ms | 280 ms | **1.2 s** |
| Memory for search vectors | 11 MB | 154 MB | 614 MB |

| People asking without a pause | Requests per second | Middle answer time | 95 % within | Errors |
|---|---|---|---|---|
| 1 | 163 | 3 ms | 15 ms | 0 |
| 10 | 185 | 51 ms | 89 ms | 0 |
| 50 | 179 | 301 ms | 420 ms | 0 |

All events as one map file: 12.2 MB for 3,644 events. A world map cannot be loaded that way.

## Findings

| # | Area | Finding | Effect on the user | Action |
|---|---|---|---|---|
| 1 | Screens | The home page is text and tables. A map appears only inside single pages. | No overview of where something changed | Map as the central workspace |
| 2 | Screens | 11 menu entries in guided mode, 17 in advanced mode. Asking, the agent, explaining and forecasting are separate pages. | People must know which tool they need | One assistant and one event panel that lead to all tools |
| 3 | Assistant | "Ask" only reads stored records. It cannot start an analysis, a prediction or monitoring, and it forgets the last question. | "Compare them with 2022" is not understood | An assistant that plans and really starts jobs, with memory |
| 4 | Search | The place filter uses boxes, not distance or outlines. "Within 5 km", "the first change", "repeated for years" and "similar to" are left to the language model. | Weak or refused answers | Calculate them in the database, let the model only put them into words |
| 5 | Search | In the first five results it is no better than a plain word search (0.801 against 0.789), and for one exact event it is worse. | Wrong record on top | Test a reranking model, keep it only if it helps |
| 6 | Database | "Events of one analysis" reads the text of every record. | 20 s with many events | Link table between analyses and events |
| 7 | Database | Search reads all allowed records and all vectors into memory. | Slow with many events | Filter first, fetch only the hits, half-size vectors |
| 8 | Map data | Events reach the map as one file with full outlines. | Large areas cannot be shown | Map tiles made by the server, points grouped when zoomed out |
| 9 | Events | No measure of persistence, repetition or importance. "Related" events are found again for every request and not stored. | 3,644 events without an order | Calculated event profile, stored relations, ranking |
| 10 | Events | Only built-up land is predicted for coming years. | No outlook for water or plants | Other land-cover classes, only where they beat "no change" on past years |
| 11 | Reports | There is a report for one analysis, none for an area or an investigation. | Work by hand | Area report from stored data |
| 12 | Monitoring | Alerts say how many events were found, not which one matters or why. | Alerts are ignored | Alert with place, size, reason and rank |
| 13 | Accounts | Every signed-in person sees all records of the server. | Fine for one team, not for several customers | Workspaces, later; stated in the limits |
| 14 | AI speed | One language model on the processor: about 80 s for an answer, 5 minutes for an agent report, one at a time. | Waiting | Answer from the database at once, the model only adds the text; faster with a graphics card |

## Decisions

**Database: SQLite stays for one server, PostGIS when a second server is needed.** With 200,000 events the normal calls take 1 to 176 ms, and saving takes 1.5 ms. The slow calls are slow because of how they ask, and PostGIS would not cure that. A change would touch about 110 database calls in nine files, add a service to run and back up, and bring no gain that a user could notice today. It becomes right when several servers must write at once or several million events are stored. The code for places keeps to one module, so that the step stays possible.

**Knowledge graph: a relation table, no graph database.** The questions are "what is near", "what came before", "what looks alike" and "which report names it". They need one or two steps from one event. A table with two indexes answers them, and the evidence stays in the same transaction.

**Search: one database.** Words, vectors, place and time stay in SQLite. A second search system would have to be kept equal to the first.

**Language model: chooses the tool, never the numbers.** A small model on the processor is good enough to understand a request and to write sentences. Distances, counts, rankings and dates are calculated by code.
