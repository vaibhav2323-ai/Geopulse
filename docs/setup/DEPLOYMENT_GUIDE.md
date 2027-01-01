# Deployment (version 1.2.0)

The containers were tested on a local machine. No public server with a real domain has been set up yet, so treat the public part of this guide as untested.

## 1. One server with Docker (recommended)

**Server:** Linux, x86-64 or ARM64, 4 processor cores, 16 GB memory (8 GB without the AI model), 60 GB disk, Docker with the compose plugin, outgoing internet.

```bash
git clone https://github.com/vaibhav2323-ai/Geopulse.git geopulse && cd geopulse
cp .env.example .env
nano .env        # set GEOPULSE_ADMIN_PASSWORD, GEOPULSE_DOMAIN and GEOPULSE_PUBLIC_URL
docker compose --profile public up -d --build
docker compose ps
```

- The domain must point to the server before the start, and ports 80 and 443 must be open. Caddy then gets the HTTPS certificate by itself.
- The first start downloads the two AI models (about 2.8 GB) and checks them against fixed checksums. Until then the app works, and AI pages say that the model is not ready.
- Without a public address, leave out `--profile public` and open http://localhost:8000 on the server itself.

| Service | Task | Memory |
|---|---|---|
| api | web app and API | 0.3 to 0.6 GB |
| worker | analyses, predictions, monitoring | 0.5 GB when idle, up to 4.3 GB in our tests |
| llm | explanations, answers, agent | about 5 GB |
| embed | search by meaning | about 0.5 GB |
| backup | daily database copy in the data volume, 7 kept | small |
| web | HTTPS | small |

## 2. Without Docker

```bash
python -m venv .venv && . .venv/bin/activate          # Python 3.12 or 3.13 (tested)
pip install -r requirements-core.txt
cd frontend && npm ci && npm run build && cd ..       # Node 20.9 or newer; skip when frontend/out exists
uvicorn terramind_api.main:app --port 8000
```

This starts the API with a worker and the scheduler inside the same process. For a separate worker, set `GEOPULSE_EMBEDDED_WORKER=0` and start `python -m terramind_api.worker` as a second program with the same data folder. AI models: start two llama.cpp servers and set `GEOPULSE_LLM_URL` and `GEOPULSE_EMBED_URL` (see `deploy/llm.sh`).

## 3. Settings

All settings are explained in `.env.example`. The most important ones: `TERRAMIND_JOB_WORKERS` (analyses at the same time), `LLM_THREADS`, `GEOPULSE_SMTP_*` (email alerts), `TERRAMIND_MAX_ROI_KM2` (largest area of one analysis; bigger areas use Large areas).

## 4. Update

```bash
docker compose exec backup python scripts/backup.py     # copy of the database first
git pull && docker compose --profile public up -d --build
```

Database changes run by themselves at the start. Each has a number and runs in one transaction; the version is stored in `tm_meta`. A v0.6.0 database is upgraded in place, after a copy `events.sqlite.before_v3` was written beside it.

## 5. Backup and restore

Backups are in `/data/backups`. Each private project is copied into a folder of its own there. To restore: stop the services, copy the chosen file over `/data/events.sqlite`, delete `events.sqlite-wal` and `events.sqlite-shm`, start again. Copy backups to another machine as well.

## 6. Watching the server

- `GET /api/health` answers when the API is up. `GET /api/health/ready` also tests the database and the storage and is the one for load balancers and container checks. **Administration** lists unexpected errors. The page **System** shows queue, worker, scheduler, disk, AI models and the last errors.
- Logs: `docker compose logs -f api worker`. One JSON line per event.

## 7. Copy to PostgreSQL with PostGIS

```bash
pip install "psycopg[binary]"
export GEOPULSE_POSTGRES_URL=postgresql://user:password@host/dbname      # PostGIS must be installed on that server
python scripts/migrate_to_postgis.py --from data/events.sqlite           # copy and compare every row
python scripts/migrate_to_postgis.py --from data/events.sqlite --check-only
```

The source is only read, also while GeoPulse runs. Every table is compared by number of rows and checksum, and a database that differs is rolled back. Outlines become geometry columns with a spatial index, so QGIS can open them directly. GeoPulse itself still works on SQLite; the copy is for analysis, and the tested data step of a later move.

## 8. Problems

| Sign | Reason and fix |
|---|---|
| Jobs stay "Waiting to start" | The worker is not running: `docker compose up -d worker` |
| "The local AI model is not running" | `docker compose logs llm`; often too little memory. Everything else works without it. |
| "No images" for a place | Clouds, polar night or open ocean. Choose a longer period, a higher cloud limit or radar. |
| Certificate error | The domain does not point to the server yet, or port 80 is closed. |
| Company network with its own certificate | Put the certificate into `deploy/ca/` and build again. |
