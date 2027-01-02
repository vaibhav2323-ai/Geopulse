# Deployment (version 1.8.0)

Version 1.2 runs on a public server with the steps of section 1. Versions 1.3 and 1.4 were installed, updated and taken back with these scripts on a test machine. They are not yet on the public server. How to try a version on a second server first, and with real people: [STAGING_AND_USER_TEST.md](STAGING_AND_USER_TEST.md).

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
| worker | analyses, predictions, monitoring | 0.7 GB when idle; 1.8 GB with two analyses at once. Very large areas need more (4.3 GB in a test of an earlier version) |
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

## 4. Update and go back

**Try the new version on a staging server first**: the same steps on a second machine, or on your own computer with `GEOPULSE_DOMAIN=localhost`, with a copy of the database. Then on the real server:

```bash
git clone https://github.com/vaibhav2323-ai/Geopulse.git /opt/geopulse-new
sudo bash /opt/geopulse-new/deploy/update.sh /opt/geopulse
```

The script builds the new version while the old one goes on working, makes a checked backup, switches, and runs `scripts/smoke_test.py`. If the new version does not answer or a test fails, the old version and the old database come back by themselves. In our drills the site was away for 7 to 10 seconds, and for 35 seconds when a test failed and the old version came back. With a large database, the backup and its return take longer.

To go back later:

```bash
sudo bash /opt/geopulse/deploy/update.sh --back                 # version and database as before the update
sudo bash /opt/geopulse/deploy/update.sh --back --keep-data     # the old version with everything stored since
```

Version 1.2 can open a database of version 1.3, because 1.3 only adds tables and columns. This was tested. It shows archived projects as 1.2 did and ignores the new information.

Database changes run by themselves at the start. Each has a number and runs in one transaction; the version is stored in `tm_meta`.

**Smoke test by hand.** It reads only, so it is safe on the real server. `--write` also creates and removes a project and runs a job; use that on staging.

```bash
python scripts/smoke_test.py https://your.domain --user admin
```

## 5. Backup and restore

- SQLite: daily copies in `/data/backups`, seven kept, each tested after writing. Private projects have a folder of their own there. To restore: stop `api`, `worker` and `backup`, copy the chosen file over `/data/events.sqlite`, delete `events.sqlite-wal` and `events.sqlite-shm`, start again. The same for `/data/projects/<project>/events.sqlite`.
- PostgreSQL: `/data/backups/geopulse_*.dump` holds all projects. Restore it into an empty database: `pg_restore --no-owner -d geopulse FILE`.
- Pictures, maps and reports are files in `/data/runs` and `/data/projects`. They are **not** in these copies. Copy the whole data volume to another machine from time to time.
- A deleted project stays in the trash for 30 days (`GEOPULSE_TRASH_DAYS`).

## 6. Watching the server

**More > System health** shows administrators what needs attention as sentences, every server and worker with processor, memory and storage, the number, failures and times of requests, image reading and AI answers, and failed work sorted by where the fault lies: GeoPulse itself, an outside service, the AI models, the satellite images, an analysis, or the settings. The numbers are kept for 30 days and survive a restart.

| For | Address |
|---|---|
| Is the process alive | `GET /api/health` |
| Can it work (database and storage) | `GET /api/health/ready`, for load balancers and an outside watcher |
| Everything above as data | `GET /api/admin/health`, administrators only |

GeoPulse cannot tell you that the whole machine is off. Let a free outside service ask `/api/health/ready` every few minutes. Logs: `docker compose logs -f api worker`, one JSON line per request. A person who sees an error gets a reference number; the same number is in **Administration > Errors** and in the log.

## 7. PostgreSQL with PostGIS, several servers

**When it is worth it.** One server with SQLite is as fast or faster ([measurements](../research/RELEASE_1_3_RESULTS.md)). Choose PostgreSQL when one machine is not enough, or when the site must stay up while one server restarts.

Start with an empty database: set `POSTGRES_PASSWORD` in `.env`, then

```bash
export COMPOSE_FILE=docker-compose.yml:docker-compose.postgres.yml
docker compose --profile public up -d --build --scale api=2 --scale worker=2
```

Move an existing installation:

```bash
docker compose stop api worker backup                      # nobody writes during the move
docker compose up -d --wait db                             # with COMPOSE_FILE as above
docker compose run --rm --no-deps worker python scripts/migrate_to_postgis.py --from /data/events.sqlite
docker compose --profile public up -d --scale api=2 --scale worker=2
```

Every table is compared by number of rows and checksum, and a move that differs is taken back. The SQLite file is only read. To return to SQLite, use `--back /data/sqlite/events.sqlite` with the same script; it compares in the same way.

Servers on several machines need the same database address and the same `/data` folder, for example over NFS. We tested this with simulated machines: containers with networks of their own on one computer, whose cables were cut and which were killed while people worked ([results](../research/RELEASE_1_4_RESULTS.md)). Several real machines, and a folder shared over NFS, have **not** been tested.

A job whose worker is lost goes to another worker after three minutes without a sign of life (`GEOPULSE_STALE_SECONDS`, 180).

## 8. Problems

| Sign | Reason and fix |
|---|---|
| Jobs stay "Waiting to start" | The worker is not running: `docker compose up -d worker` |
| "The local AI model is not running" | `docker compose logs llm`; often too little memory. Everything else works without it. |
| "No images" for a place | Clouds, polar night or open ocean. Choose a longer period, a higher cloud limit or radar. |
| Certificate error | The domain does not point to the server yet, or port 80 is closed. |
| Company network with its own certificate | Put the certificate into `deploy/ca/` and build again. |
