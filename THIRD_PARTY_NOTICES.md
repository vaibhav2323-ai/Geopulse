# Third-party notices

GeoPulse uses the data, models and software below. Each stays under its own terms, whatever licence the project code gets.

## Included in this repository

| Files | Source | Terms |
|---|---|---|
| `terramind/data/places.sqlite` | [GeoNames](https://www.geonames.org/), through the package geonamescache 3.0.2; converted into a search database | CC BY 4.0 |
| `terramind/data/land_50m.geojson` | [Natural Earth](https://www.naturalearthdata.com/), through world-atlas 2.0.2 | public domain |
| `terramind/data/us_nga_egm96_15.tif` | EGM96 geoid of the US National Geospatial-Intelligence Agency, from [PROJ-data](https://github.com/OSGeo/PROJ-data) | public domain |
| `terramind/models_store/*.onnx`, `link_model.json` | Trained by the project on [SpaceNet 7](https://arxiv.org/abs/2102.04420) labels (CC BY-SA 4.0) and Sentinel-2 images | see [LICENSING.md](docs/LICENSING.md) |
| `frontend/public/fonts/instrument-sans.woff2` | [Instrument Sans](https://github.com/Instrument/instrument-sans), Latin characters only | SIL Open Font License 1.1, text beside the file |
| Result files, figures and maps in `experiments/` and `docs/` | Derived from SpaceNet 7 labels, IARPA SMART annotations and Copernicus Sentinel data | sources named here |
| Screenshots | Contain modified Copernicus Sentinel data 2018 to 2026 and Impact Observatory/Esri land cover (CC BY 4.0) | sources named here |

## Data read while the application runs

| Data | Terms and credit |
|---|---|
| Sentinel-1, Sentinel-2 | Free and open under the [Copernicus Sentinel data terms](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice). Credit: "Contains modified Copernicus Sentinel data [year]" |
| Copernicus DEM GLO-30 | Copernicus DEM licence, credit required (© DLR e.V., © Airbus Defence and Space GmbH, provided under COPERNICUS by the European Union and ESA) |
| 10 m Annual Land Cover | Impact Observatory, Microsoft and Esri, CC BY 4.0 |
| OpenStreetMap map and place search | © OpenStreetMap contributors, ODbL. The public servers allow light use only; a busy site needs its own or a paid service |
| ohsome API (optional) | HeiGIT; own key, terms of the service |
| Copernicus Data Space, Planetary Computer (optional) | terms of the providers |

## Used in the research, not redistributed

| Data | Terms |
|---|---|
| SpaceNet 7 labels | CC BY-SA 4.0. Van Etten et al., *The Multi-Temporal Urban Development SpaceNet Dataset*, CVPR 2021 |
| IARPA SMART annotations | Goldberg et al., [doi:10.21227/qd5j-5m17](https://doi.org/10.21227/qd5j-5m17). MIT in the public code repository of the dataset, CC BY 4.0 on IEEE DataPort |

## Models downloaded at the first start

| Model | Terms |
|---|---|
| Qwen3-4B-Instruct-2507, 4-bit | Apache 2.0 |
| EmbeddingGemma 300M, 8-bit | [Gemma terms of use](https://ai.google.dev/gemma/terms) |

## Software

Python packages are listed in `requirements*.txt`, JavaScript packages in `frontend/package-lock.json`. They are installed from their registries and not copied into this repository.

| Group | Licences found |
|---|---|
| Python (server) | MIT, BSD, Apache 2.0, HPND, PSF; MPL 2.0 (certifi); Pyphen under GPL/LGPL/MPL by choice (used by WeasyPrint) |
| Python (research only) | PyTorch: BSD. Its CUDA build installs NVIDIA packages under NVIDIA's own terms |
| JavaScript | MIT, ISC, BSD, Apache 2.0; MPL 2.0; LGPL 3.0 (image library of Next.js, used while building); CC BY 4.0 (browser data table) |
| Containers | Debian, Node.js, Python, llama.cpp (MIT), Caddy (Apache 2.0) |

One package (streamlit-folium, used by the older dashboard only) gives no licence in its metadata; its source repository should be checked before the dashboard is distributed.
