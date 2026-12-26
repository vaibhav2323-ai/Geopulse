# Database

GeoPulse uses one SQLite file (`TERRAMIND_DB_PATH`, default `data/events.sqlite`) in WAL mode. Rasters and exports are files in `data/runs/`; the database holds only their descriptions. The schema has version 6. Numbered migrations in `terramind/migrations.py` upgrade older files at the start, each in one transaction.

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
| `tm_events_rtree` | Spatial index of the event boxes |
| `tm_event_history` | One row per change of an event |
| `tm_jobs` | Job queue: state, progress, worker, attempts, error |
| `tm_meta` | Schema version and internal counters |
| `gp_event_index` | One short row per event for the map, ranking and exact questions |
| `gp_detections` | One row per detection, for yearly numbers |
| `gp_relations` | Relations between events: near, followed by, same place, reversed |
| `gp_run_events` | Which analysis touched which event |
| `gp_documents`, `gp_documents_fts` | Search records with text, place, dates and embedding; full-text index |
| `gp_reports` | Area reports and agent reports |
| `gp_monitors`, `gp_monitor_runs`, `gp_notifications` | Monitoring plans, their runs, alerts |
| `gp_suggestions` | Suggestions with their numbers |
| `gp_threads`, `gp_messages` | Assistant conversations of each user |
| `gp_users`, `gp_sessions`, `gp_audit` | Accounts, hashed session tokens, audit log |
| `change_events` | Table of the first prototype, kept so that old files can be opened |

## Limits

SQLite serves one server with many readers and one writer at a time. In a load test with 200,000 events, normal calls took milliseconds ([design assessment](DESIGN_ASSESSMENT.md)). For several servers the tables would have to move to a database such as PostgreSQL with PostGIS.
