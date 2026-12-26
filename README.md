# GeoPulse

GeoPulse is a web platform that finds changes on the ground in free satellite images and keeps track of them over time. It was developed as a final-year engineering project in Artificial Intelligence and Data Science in Pune, India.

Most change-detection tools compare two images and return a map of changed pixels. That map has no memory. If a quarry grows in 2021, rests in 2022 and grows again in 2024, three maps show three unrelated patches, and somebody has to notice that they are the same place. GeoPulse stores the place itself. Detections from many dates are linked into a *Change Event*, which keeps its outline, the period in which the change began, the images behind it and its history.

This makes one step decisive: is a new detection part of a known place, or a new one? The research part of the project tests that step against data labelled by people.

![Navi Mumbai airport area in March 2019 and January 2026](docs/screenshots/compare_dates.jpg)
*Two Sentinel-2 images of the Navi Mumbai airport area in GeoPulse, March 2019 and January 2026. Contains modified Copernicus Sentinel data.*

GeoPulse is a research prototype. It is not ready for production use, and its results have been checked against reference data only for some kinds of change and some places.

## What it can do

A user picks an area and a period. GeoPulse looks up Sentinel-2 and Sentinel-1 images in public archives, reads only the part it needs and compares the dates with up to three detectors: vegetation, water and built-up indices, a small neural network for new buildings, and radar change. The results appear on a map as events that can be opened, compared, reviewed, merged or split.

![A new-construction event on the map](docs/screenshots/event_on_map.jpg)
*One event with its images from before and after. The street map in the background is missing because the test computer could not reach the OpenStreetMap server.*

On top of the events there are forecasts, scheduled monitoring with alerts, reports, and a search with written answers. The written parts use a small language model that runs on the same computer.

The table shows how far each part has been tested. "Measured" means compared with reference data; "runs" means that it was used on real data without measuring how correct it is.

| Part | State | Evidence |
|---|---|---|
| New buildings (neural network) | measured | 15 areas with labels made by people; finds about 3 of 10 labelled pixels |
| Vegetation, water and radar change | runs | accuracy unknown for vegetation and water; radar did not help to find buildings |
| Linking detections into events | measured | weaker than a tuned distance rule, see below |
| Event forecast | measured | past dates in four regions |
| Growth of built-up land | measured | past years; good in some regions, worse than "no change" in one of four |
| Search | measured | 91 constructed questions |
| Written answers, explanations, agent, assistant | experimental | small samples, not judged by independent people |
| Monitoring and alerts | partly tested | single scheduled checks; no long run, no real mail server |
| Use on a public server, use by real users | not tested | |

## How it is built

```mermaid
flowchart LR
  UI["Web app<br/>Next.js, MapLibre"] --> API["API<br/>FastAPI"]
  API --> DB[("SQLite and files<br/>events, jobs, rasters")]
  DB <--> W["Worker<br/>jobs and scheduler"]
  W --> SRC["Open data on AWS<br/>Sentinel-2, Sentinel-1, land cover"]
  API --> AI["Language models<br/>llama.cpp, optional"]
  W --> AI
```

The server is written in Python with FastAPI, Rasterio, NumPy, scikit-learn and ONNX Runtime; PyTorch is used only for training. The web app uses Next.js, React, TypeScript and MapLibre. Data is kept in one SQLite database.

More detail: [architecture](docs/architecture/ARCHITECTURE.md), [from image to event](docs/architecture/DATA_WORKFLOW.md), [the Change Event](docs/architecture/CHANGE_EVENT.md), [database](docs/architecture/DATABASE.md), [modules](docs/architecture/MODULES.md), [API](docs/api/API_REFERENCE.md).

## Try it

With Docker (16 GB of memory and about 60 GB of disk for everything; 8 GB of memory without the language models):

```bash
git clone https://github.com/vaibhav2323-ai/Geopulse.git geopulse
cd geopulse
cp .env.example .env                       # set GEOPULSE_ADMIN_PASSWORD in this file
docker compose up -d --build api worker    # leave out "api worker" to start the language models too
```

Without Docker, with Python 3.12 or 3.13 and Node.js 20.9 or newer:

```bash
python -m venv .venv
source .venv/bin/activate                  # Windows: .venv\Scripts\activate
pip install -r requirements-core.txt
cd frontend && npm ci && npm run build && cd ..
uvicorn terramind_api.main:app --port 8000
```

Then open http://localhost:8000. Sign in with the account from `.env`; without one, the server log shows a setup code for the first account. Search for a town or draw a rectangle and press **Find changes**. A small area takes a minute or more, because the images are read from the public archives. No account is needed for the satellite data.

Settings are listed in [CONFIGURATION.md](docs/setup/CONFIGURATION.md). The [deployment guide](docs/setup/DEPLOYMENT_GUIDE.md) covers backup, updates and common problems, and the [user guide](docs/guide/USER_GUIDE.md) explains the screens.

To run the tests:

```bash
pip install -r requirements.txt
python -m pytest
cd frontend && npm run typecheck && npm run lint && npm test
```

The [verification report](docs/reports/VERIFICATION_REPORT.md) says what was run on this version, what was only partly tested and what was not.

## Research results

The linking study compares a learned link probability with a simple rule, "join everything closer than *x* metres", whose limit was tuned with the same care. The truth comes from people: building identities in SpaceNet 7 and outlines of construction sites in IARPA SMART. AssA is the association accuracy; 1 is perfect.

| Method | Buildings, 44 areas | Construction sites, 20 areas |
|---|---|---|
| Tuned distance | 0.923 | **0.760** |
| Learned link | **0.935** | 0.740 |
| Difference, 95 % interval | 0.002 to 0.022 | −0.041 to 0.001 |
| Link score used in the application | 0.910 | 0.529 |

For buildings the learned link is slightly better. For construction sites it has no advantage, and its probabilities are too high. The best limit was 0 to 5 m for buildings but 80 m for construction sites. The most likely reason is that the two datasets mean different things by "one place".

The study came after the application was finished. Neither the learned link nor the tuned rule is in GeoPulse yet, and the score it uses now is weaker than both. Replacing it is the first point of future work.

Other measurements:

- **New buildings.** Pixel F1 of 0.297 for the network in the application on 15 areas, against 0.033 for index rules. The networks of the study reached 0.368 on 60 areas. These are different tests and not an improvement from one to the other.
- **Event forecasts.** Mean error of 0.072 over 10,398 past forecasts, against 0.082 for repeating last year's season. One year ahead the gain is small.
- **Search.** 92 % of the relevant records were among the first ten.

The [research overview](docs/research/README.md) explains questions, data, method and all results, including the negative ones. Code and result files are in [experiments/](experiments/README.md).

## Limitations

One pixel is 10 m wide, so small houses and narrow roads are mostly missed. Clouds, harvest and floods can look like change, and the start of a change is known only as a range between two images. GeoPulse can analyse almost any place on land, but that does not mean its results were checked there. The evidence score of an event is a rule of thumb and not a probability. Generated texts can be wrong even after the built-in check.

A detection is a reason to look closer, not proof, and should not be the basis for a decision about a person or a property. All limits are listed in [LIMITATIONS.md](docs/research/LIMITATIONS.md).

## Finding your way around

```
terramind/        analysis: image access, detectors, event engine, forecasts, search
terramind_api/    web API, job queue, worker, assistant
frontend/         web application
experiments/      research code and saved results
tests/            automatic tests, with synthetic images
scripts/, deploy/ command line tools, server set-up
docs/             documentation, see docs/README.md
app.py            older Streamlit dashboard, kept for reference
```

The packages are called `terramind` because that was the first name of the project. They were not renamed, so that older databases and scripts keep working.

## Maintainer and credits

This repository is owned and maintained by Vaibhav Langoo ([vaibhav2323-ai](https://github.com/vaibhav2323-ai)).

The project is described in the thesis *GeoPulse: An Agentic Platform for Continuous Multi-Temporal Geospatial Change Intelligence* by Vaibhav Langoo, Manas Pardeshi, Aditya Gabale and Atharva Tudamwar, supervised by Sunayana Sutar, Assistant Professor, at the Department of Artificial Intelligence and Data Science, Dr. D. Y. Patil Institute of Engineering, Management & Research, Akurdi, Pune. The thesis itself is not part of this repository.

An AI coding assistant was used for coding, testing, running experiments and documentation. [AI_USE.md](docs/AI_USE.md) describes what the project records show, and which AI models are part of GeoPulse itself.

GeoPulse builds on open data from the Copernicus programme, the SpaceNet partners, IARPA SMART, Impact Observatory and Esri, GeoNames, Natural Earth and OpenStreetMap contributors. Terms and credits are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Citation and licence

To cite GeoPulse, use [CITATION.cff](CITATION.cff). No licence has been granted yet, so the code may be read but not reused without permission; see [LICENSING.md](docs/LICENSING.md).
