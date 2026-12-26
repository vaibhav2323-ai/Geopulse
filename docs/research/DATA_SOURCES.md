# Data sources (version 1.1.0)

| Data | Used for | Where it is read | Licence |
|---|---|---|---|
| Sentinel-2 L2A, 10 to 20 m, since 2017 (complete for most of the world since 2018) | index change, neural network, event forecast | AWS open data `sentinel-cogs` | Copernicus, free with source named |
| Sentinel-1 GRD, 10 m | radar change | AWS open data `sentinel-s1-l1c` | Copernicus, free with source named |
| Copernicus DEM 30 m | placing radar pixels on the ground | AWS open data | Copernicus, free with source named |
| Yearly land cover 10 m, 2017 to 2025 (Impact Observatory, Esri) | land-cover change, growth prediction | AWS open data `io-10m-annual-lulc` | CC BY 4.0 |
| SpaceNet 7 building footprints | training and test of the neural networks and of event linking | AWS open data `spacenet-dataset` | CC BY-SA 4.0, as stated in the [dataset paper](https://arxiv.org/abs/2102.04420) |
| IARPA SMART construction-site annotations | linking study only | [IEEE DataPort](https://doi.org/10.21227/qd5j-5m17), free account | MIT in the public code repository of the dataset, CC BY 4.0 on IEEE DataPort; not redistributed here |
| Natural Earth land outline | skipping open sea | in the app | public domain |
| EGM96 geoid grid (US NGA, from PROJ-data) | heights for radar geocoding | in the app | public domain |
| GeoNames places | place search | in the app | CC BY 4.0 |
| OpenStreetMap | background map, optional online place search | OSM servers, from the browser | ODbL |
| Planetary Computer, Copernicus Data Space | other sources for Sentinel-2 and Landsat, as in v0.6.0 | chosen in the form | see provider |

All image sources need no account. Only the part of an image inside the chosen area is read.

## What to keep in mind
- Sentinel-2 passes every 2 to 5 days, but clouds can hide a place for months. The app then says which dates are missing. Radar works through clouds.
- There is no Sentinel-2 image over open ocean, and in winter none near the poles.
- Sentinel-1 had fewer satellites from December 2021 to 2025, so many places have an image only every 12 days, and some places from one direction only.
- The yearly land-cover maps are made by a computer model. They are not surveyed on the ground. Their accuracy differs by class and place, and a wrong class in one year looks like a change.
- The scene flag for the Sentinel-2 brightness offset is wrong for part of the AWS archive. GeoPulse checks the pixels of every scene instead (`aws_service.probe_offset_applied`).
