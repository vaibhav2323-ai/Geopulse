"""Choose the final test windows from the second part of the SMART dataset. usage: pick_windows.py ANNOTATIONS_ROOT OUT_DIR"""

import sys, json, glob, os
import numpy as np
from shapely.geometry import shape, box, mapping
from areas import distance_km

ROOT, OUT = sys.argv[1:3]
N, SIDE_KM = 20, 10.0
load = lambda f: json.load(open(f))["features"]
used = [
    shape(p["geometry"]).centroid.coords[0]
    for f in glob.glob(f"{ROOT}/primary_dataset/region_models/*.geojson")
    for p in load(f)
    if p["properties"]["type"] == "region"
]
R = []
for f in glob.glob(f"{ROOT}/secondary_dataset/region_models/*.geojson"):
    F = load(f)
    s = [p for p in F if p["properties"]["type"] != "region" and p["properties"]["status"].startswith("positive")]
    R.append((len(s), os.path.basename(f)[:-8], F, s))
os.makedirs(f"{OUT}/region_models", exist_ok=True)
taken = []
for n, name, F, s in sorted(R, key=lambda r: (-r[0], r[1])):
    if len(taken) == N:
        break
    c = np.array([shape(p["geometry"]).centroid.coords[0] for p in s])
    best = (0, None)
    for x, y in c:  # windows centred on a site
        dy = SIDE_KM / 2 / 110.57
        dx = SIDE_KM / 2 / (111.32 * np.cos(np.radians(y)))
        k = int(((abs(c[:, 0] - x) < dx) & (abs(c[:, 1] - y) < dy)).sum())
        if k > best[0]:
            best = (k, (x, y, dx, dy))
    k, (x, y, dx, dy) = best
    if min(distance_km((x, y), u) for u in used + [t[1] for t in taken]) < 250:
        continue
    w = box(x - dx, y - dy, x + dx, y + dy)
    reg = next(p for p in F if p["properties"]["type"] == "region")
    reg = {**reg, "geometry": mapping(w)}
    json.dump(
        {
            "type": "FeatureCollection",
            "features": [reg]
            + [p for p in F if p["properties"]["type"] != "region" and shape(p["geometry"]).intersects(w)],
        },
        open(f"{OUT}/region_models/{name}.geojson", "w"),
    )
    taken.append((name, (x, y)))
    print(name, k, "sites", round(x, 2), round(y, 2))
