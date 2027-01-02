# Configuration

GeoPulse reads environment variables and a file `.env` in the project folder. Copy `.env.example` to `.env` and fill in what you need. `.env` is ignored by git and must never be committed.

Nothing is required for a first test on your own computer. For a server, set at least the first four.

| Variable | Default | Meaning |
|---|---|---|
| `GEOPULSE_ADMIN_USER`, `GEOPULSE_ADMIN_PASSWORD` | `admin`, empty | First account. With an empty password the server log shows a one-time setup code. |
| `GEOPULSE_DOMAIN`, `GEOPULSE_PUBLIC_URL` | `localhost`, `http://localhost:8000` | Domain for the certificate, address used in alerts |
| `TERRAMIND_JOB_WORKERS` | 1 | Analyses at the same time. AI investigations and explanations have one more slot of their own, so they never hold up an analysis |
| `GEOPULSE_PROFILE` | auto | `low`, `balanced` or `fast`: how much runs at the same time. It never changes what is found |
| `GEOPULSE_RADAR_READERS`, `GEOPULSE_IMAGE_READERS`, `GEOPULSE_CNN_THREADS` | from the profile | Set one value of the profile by hand |
| `GEOPULSE_CACHE_GB`, `GEOPULSE_CACHE_DIR` | 4, `archive` in the data folder | Store for pieces of satellite images, so that nothing is downloaded twice. 0 switches it off |
| `GEOPULSE_AI_PROVIDER`, `GEOPULSE_AI_KEY` or `GEOPULSE_AI_KEY_FILE` | empty | Free AI service: `groq`, `gemini`, `openrouter` or `custom`. See [AI_PROVIDERS.md](AI_PROVIDERS.md) |
| `GEOPULSE_AI_MODEL`, `GEOPULSE_AI_URL`, `GEOPULSE_AI_RPM`, `GEOPULSE_AI_RPD`, `GEOPULSE_AI_TPM`, `GEOPULSE_AI_TIMEOUT`, `GEOPULSE_AI_CACHE_DAYS`, `GEOPULSE_AI_PRIVATE_PROJECTS` | from the provider; 45; 7; `local` when the service may learn from data | Models, address (https only), limits, seconds to wait, days an answer is kept, and whether private projects may use the service |
| `GEOPULSE_SCHEDULER_SECONDS` | 30 | How often due monitoring checks are looked for |
| `GEOPULSE_MAX_PATCHES` | 40 | Smallest number of detections kept per image pair and signal |
| `GEOPULSE_PATCHES_PER_KM2`, `GEOPULSE_BUILDINGS_PER_KM2` | 1, 8 | More detections are kept in larger areas. The second number is for marks of the building network |
| `GEOPULSE_SCAN_TILE_KM` | 7 | Width of one part of a scan. A smaller part needs less memory |
| `GEOPULSE_MAX_SCAN_KM2` | 3000 | Largest area of one scan |
| `GEOPULSE_MIN_FREE_GB` | 2 | A scan stops before the disk has less free space than this, and can go on later |
| `GEOPULSE_SHARP_PICTURES` | on | `off` hides the button for sharp pictures. They come from Esri, straight to the browser, and only after a click |
| `GEOPULSE_MAX_QUEUE` | 500 | Largest number of waiting jobs |
| `GEOPULSE_ONLINE_GEOCODER` | on | `off` uses only the built-in place list |
| `GEOPULSE_SMTP_*` | empty | Mail server for alerts |
| `GEOPULSE_ALERT_EMAIL`, `GEOPULSE_ALERT_WEBHOOK` | empty | Also sends a problem of the server here. Administrators always see it under the bell |
| `GEOPULSE_AREA_CHECK` | 1 | `0` switches off the five-year check that follows an analysis |
| `GEOPULSE_EMBEDDED_WORKER` | 1 | 0 when the worker runs as its own process |
| `GEOPULSE_LLM_URL`, `GEOPULSE_EMBED_URL`, `GEOPULSE_LLM_KEY` | ports 8081 and 8082 on the same computer, empty | llama.cpp servers |
| `GEOPULSE_LLM_SLOTS`, `GEOPULSE_LLM_QUEUE`, `GEOPULSE_LLM_QUEUE_SECONDS` | 1, 4, 180 | Answers of the AI model at the same time, questions that may wait behind them, and how long they wait. Everybody else is told that the AI is busy |
| `GEOPULSE_AI_ALLOW_REMOTE` | empty | `1` allows an AI address outside of this computer and its network. Questions and evidence of private projects are then sent there. Without it, such an address is refused |
| `GEOPULSE_IDLE_HOURS` | 72 | A sign-in that nobody used for this long ends. Every sign-in ends after 14 days |
| `GEOPULSE_CSP_HOSTS` | empty | More `https://` addresses that the pages may load map pictures from, separated by spaces |
| `GEOPULSE_REGISTRATION` | invite | `invite`: a new account needs a link from an administrator. `open`: anybody may register and gets a private project, without the shared data |
| `GEOPULSE_RATE_LIMIT` | 1 | Scales all request limits. 2 allows twice as many, 0 switches them off |
| `GEOPULSE_JOBS_PER_USER` | 4, analysts 20 | Unfinished jobs of one person. Administrators have no limit |
| `GEOPULSE_TRUST_PROXY` | 0 | 1 when a reverse proxy stands in front, so that limits count the real address. Docker Compose sets it |
| `GEOPULSE_AUTH` | on | `off` removes the sign-in. Only for tests on your own computer |
| `GEOPULSE_CNN_THREADS` | 0 | Processor threads of the building network, 0 = automatic |
| `GEOPULSE_DATABASE_URL` | empty | `postgresql://user:password@host/name` uses PostgreSQL with PostGIS instead of SQLite |
| `GEOPULSE_TRASH_DAYS` | 30 | How long a deleted project can be restored |
| `GEOPULSE_STOP_SECONDS` | worker 45, server 8 | How long a stopping process waits for its jobs to reach their next step |
| `TERRAMIND_DATA_DIR`, `TERRAMIND_DB_PATH` | `data`, `data/events.sqlite` | Storage |
| `TERRAMIND_CORS_ORIGINS` | empty | Other web origins that may call the API |
| `TERRAMIND_SERVE_FRONTEND`, `TERRAMIND_FRONTEND_DIR` | 1, `frontend/out` | Serve the built web app |
| `TERRAMIND_MAX_ROI_KM2`, `TERRAMIND_MAX_GRID_DIMENSION`, `TERRAMIND_MAX_SEARCH_ITEMS` | 2500, 1400, 500 | Limits of one analysis |
| `GDAL_CACHEMAX`, `MALLOC_ARENA_MAX` | 128, 2 in Docker | Memory kept by the image library and the C library. Lower peak memory for about 5 % more time. The server sets the second one itself on Linux |
| `OHSOME_API_KEY` | empty | Optional OpenStreetMap history statistics (free key from HeiGIT) |
| `CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY`, `CDSE_USERNAME`, `CDSE_PASSWORD` | empty | Optional access to the Copernicus Data Space |

The web app reads `NEXT_PUBLIC_TERRAMIND_API_URL` when it is built, and only needs it when it is hosted on another address than the API (`frontend/.env.example`).

The research scripts use `GEOPULSE_RESEARCH_DATA` and `GEOPULSE_RESEARCH_RUNS`; see [experiments](../../experiments/README.md).

## Services that need an account

None for normal use. Sentinel-1, Sentinel-2, elevation and land-cover data are read from public AWS buckets without an account. The optional ohsome and Copernicus Data Space functions need your own free keys.
