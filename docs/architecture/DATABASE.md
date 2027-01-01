# Database

GeoPulse runs on SQLite or on PostgreSQL with PostGIS. Without a setting it uses one SQLite file (`TERRAMIND_DB_PATH`, default `data/events.sqlite`) in WAL mode and one more file per private project. With `GEOPULSE_DATABASE_URL` it uses PostgreSQL: the schema `geopulse` for the shared workspace and one schema per private project. Both pass the same tests. Rasters and exports are files in `data/runs/`; the database holds only their descriptions. The schema has version 12. Numbered migrations in `terramind/migrations.py` upgrade older files at the start, each in one transaction.

```mermaid
erDiagram
  tm_rois ||--o{ tm_runs : "analysed in"
  tm_rois ||--o{ tm_events : contains
  tm_runs ||--o{ gp_run_events : touched
  tm_events ||--o{ gp_run_events : "touched by"
  tm_events ||--o{ gp_detections : "supported by"
  tm_events ||--o{ tm_event_history : records
  tm_events ||--|| gp_event_index : "short row"
  tm_events ||--o{ gp_relations : "related to"
  gp_users ||--o{ gp_sessions : "signed in"
  gp_monitors ||--o{ gp_monitor_runs : "checked in"
  gp_threads ||--o{ gp_messages : holds
```

Links between users and sessions, monitors and their runs, and conversations and messages are enforced as foreign keys. The other links are kept by the application, which writes an event and its derived rows in one transaction.

| Table | Content |
|---|---|
| `tm_rois` | Saved areas |
| `tm_runs` | Finished analyses: settings, images, summary |
| `tm_events` | Change Events: common fields as columns, the full event as a JSON document |
| `tm_events_rtree` | Spatial index of the event boxes. In PostgreSQL a geometry column with a GiST index |
| `tm_event_history` | One row per change of an event |
| `tm_jobs` | Job queue: state, progress, worker, attempts, error, urgency, earliest start, and a key that stops the same request from being queued twice |
| `tm_meta` | Schema version and internal counters |
| `gp_event_index` | One short row per event for the map, ranking and exact questions. `stays` says whether the change lasted, came back or belongs to the year. `level` holds how strong the evidence is |
| `gp_event_flags` | Who put a change aside and who should look at it |
| `gp_detections` | One row per detection, for yearly numbers |
| `gp_relations` | Relations between events: near, followed by, same place, reversed |
| `gp_run_events` | Which analysis touched which event |
| `gp_documents`, `gp_documents_fts` | Search records with text, place, dates and embedding; full-text index |
| `gp_reports` | Area reports and agent reports |
| `gp_monitors`, `gp_monitor_runs`, `gp_notifications` | Monitoring plans, their runs, alerts |
| `gp_suggestions` | Suggestions with their numbers |
| `gp_threads`, `gp_messages` | Assistant conversations of each user |
| `gp_users`, `gp_sessions`, `gp_audit` | Accounts, hashed session tokens, audit log |
| `gp_projects`, `gp_project_members`, `gp_busy_projects` | Private projects, who may open them, and which have waiting work. Only in the main file |
| `gp_transfers` | Which area was copied or moved to or from another project, when and by whom |
| `gp_limits`, `gp_workers`, `gp_load` | Request limits, running processes, load per minute. In SQLite a file of their own (`live.sqlite`), because they change all the time and can be lost without harm |
| `gp_invites`, `gp_errors` | Hashed invitation codes, unexpected errors |
| `change_events` | Table of the first prototype, kept so that old files can be opened |

## Which database

| | SQLite | PostgreSQL with PostGIS |
|---|---|---|
| Servers | one machine | several web servers and workers |
| Speed on one machine | faster for most pages ([measurements](../research/RELEASE_1_3_RESULTS.md)) | slower for single calls, because every query crosses a network connection |
| Writing at the same time | one writer per project at a time | many |
| Extra work | none | one more service, about 0.5 GB of memory |
| Maps in QGIS | after an export | directly, all outlines are geometry columns |

SQLite stays the default because most installations have one server. `scripts/migrate_to_postgis.py` moves the data in both directions and compares every row ([how to](../setup/DEPLOYMENT_GUIDE.md)).

The application writes one dialect of SQL. `terramind/db.py` translates the few places where the two differ (search index, place search, JSON lists, time differences, upserts) and keeps one connection pool. Locks that concern more than one server, such as linking the changes of one project, are advisory locks in PostgreSQL and file locks in SQLite.
