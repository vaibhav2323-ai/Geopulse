# Data processing workflow

How satellite images become Change Events. The code is in `terramind/workflow.py` and the modules named below.

```mermaid
flowchart TD
  A["Area and period<br/>place, drawing or GeoJSON"] --> B{"Wider than 14 km?"}
  B -- yes --> T["Split into tiles<br/>tiling.py"] --> C
  B -- no --> C["Search the image catalogues<br/>Sentinel-2, Sentinel-1"]
  C --> D["Choose clear dates<br/>join images of one day"]
  D --> E["Read only the needed window<br/>common grid, cloud mask"]
  E --> F1["Index change<br/>change_analysis.py"]
  E --> F2["New-building network<br/>learned_change.py"]
  C --> S["Sentinel-1 images of one orbit track<br/>sar_service.py"] --> F3["Radar change<br/>sar_analysis.py"]
  F1 --> G["Detections<br/>outline, two dates, strength, area"]
  F2 --> G
  F3 --> G
  G --> H["Change Event engine<br/>event_engine.py"]
  H --> I[("Events, history, relations<br/>SQLite or PostgreSQL")]
  E --> J["Maps, charts, GeoTIFF files<br/>results.py"]
  I --> K["Forecast, search index,<br/>monitoring, reports"]
```

## Steps

1. **Area.** The area is checked for size and shape. One analysis reads at most 1,400 by 1,400 cells. Larger areas are cut into tiles of 14 km; tiles over open sea are left out.
2. **Search.** Sentinel-2 Level-2A images come from the public `sentinel-cogs` archive on AWS. Planetary Computer and the Copernicus Data Space can be chosen instead in the advanced form.
3. **Choice of dates.** Images are chosen by cloud cover and spread over the period. Images of the same day are joined.
4. **Reading.** Only the window of the area is read. All dates are put on one grid in the local UTM zone. Clouds, shadows and missing data are masked with the scene classification.
5. **Detection.** Up to three detectors compare each pair of consecutive dates:

   | Detector | Input | Signal |
   |---|---|---|
   | `index-threshold-v1` | NDVI, NDBI, NDWI or MNDWI | change above a threshold (0.20 unless set otherwise) |
   | `cnn-v1` | five Sentinel-2 bands on two dates | score for new buildings; needs cells of 15 m or finer |
   | `sar-logratio-v1` | Sentinel-1 composites of one orbit track | log-ratio in decibel |

   A detector that cannot run reports the reason. It is never counted as "nothing found".
6. **Detections.** Changed pixels are grouped into patches. Of each image pair and signal, the largest become detections: at least 40 (`GEOPULSE_MAX_PATCHES`), or one per km² (`GEOPULSE_PATCHES_PER_KM2`), for building marks eight per km² (`GEOPULSE_BUILDINGS_PER_KM2`). Marks in a river bed get the flag `river_bed`, which makes their evidence weak (`riverbed.py`). The change maps and area sums still contain every pixel.
7. **Events.** Each detection is attached to an existing event or starts a new one. See [CHANGE_EVENT.md](CHANGE_EVENT.md).
8. **Does it stay?** A change between two dates can be the season. If at least about one and a half years of images exist before the change, `persistence.py` compares each later image with the same time of earlier years and says *yearly cycle*, *lasted*, *went back* or *unclear*. New analyses are often too short for this, so the page of a change offers to read five years of images. How well this works: [results](../../experiments/detection_1_3/RESULTS.md).
9. **Afterwards.** Events are indexed for the map and search, a forecast is calculated where the history is long enough, and suggestions are renewed.
