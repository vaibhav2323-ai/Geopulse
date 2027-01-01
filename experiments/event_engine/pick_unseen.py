"""New test windows that no earlier study used (see PROTOCOL_1_3.md).   usage: pick_unseen.py SMART_ANNOTATIONS USED_WINDOWS OUT"""
import glob, json, os, sys
from pathlib import Path

import numpy as np
from shapely.geometry import box, mapping, shape

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linking_study"))
from areas import distance_km  # noqa: E402

ROOT, USED, OUT = sys.argv[1:4]
N, SIDE_KM, APART_KM = 26, 10.0, 250      # a few spare ones, because some windows have too few clear scenes


def load(f):
    return json.load(open(f))["features"]


used = [shape(p["geometry"]).centroid.coords[0] for f in glob.glob(f"{ROOT}/primary_dataset/region_models/*.geojson") + glob.glob(f"{USED}/*.geojson")
        for p in load(f) if p["properties"]["type"] == "region"]
old = {os.path.basename(f) for f in glob.glob(f"{USED}/*.geojson")}
regions = []
for f in glob.glob(f"{ROOT}/secondary_dataset/region_models/*.geojson"):
    F = load(f)
    s = [p for p in F if p["properties"]["type"] != "region" and p["properties"]["status"].startswith("positive")]
    if s and os.path.basename(f) not in old:
        regions.append((len(s), os.path.basename(f)[:-8], F, s))
os.makedirs(f"{OUT}/region_models", exist_ok=True)
taken = []
for _, name, F, s in sorted(regions, key=lambda r: (-r[0], r[1])):
    if len(taken) == N:
        break
    c = np.array([shape(p["geometry"]).centroid.coords[0] for p in s])
    best = (0, None)
    for x, y in c:
        dy, dx = SIDE_KM / 2 / 110.57, SIDE_KM / 2 / (111.32 * np.cos(np.radians(y)))
        k = int(((abs(c[:, 0] - x) < dx) & (abs(c[:, 1] - y) < dy)).sum())
        if k > best[0]:
            best = (k, (x, y, dx, dy))
    k, (x, y, dx, dy) = best
    if min(distance_km((x, y), u) for u in used + taken) < APART_KM:
        continue
    w = box(x - dx, y - dy, x + dx, y + dy)
    reg = {**next(p for p in F if p["properties"]["type"] == "region"), "geometry": mapping(w)}
    feats = [reg] + [p for p in F if p["properties"]["type"] != "region" and shape(p["geometry"]).intersects(w)]
    json.dump({"type": "FeatureCollection", "features": feats}, open(f"{OUT}/region_models/{name}.geojson", "w"))
    taken.append((x, y))
    print(name, k, "sites", round(x, 2), round(y, 2))
