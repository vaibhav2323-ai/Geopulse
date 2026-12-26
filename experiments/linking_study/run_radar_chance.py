"""How many labelled sites would the patches of each sensor touch by chance? The patches of a region are moved as a whole and counted again.
usage: run_radar_chance.py COMBINED.pkl ANN OUT.json"""

import sys, json, pickle
import numpy as np, rasterio.warp as rw
from shapely.geometry import shape
from shapely.affinity import translate
from shapely.strtree import STRtree


def hits(T, g, site):
    """Sites that share at least one pixel (100 square metres) with one patch."""
    return sum(any(g[i].intersection(s).area >= 100 for i in T.query(s, predicate="intersects")) for s in site)


S = pickle.load(open(sys.argv[1], "rb"))
out = {}
SHIFT = [(dx, dy) for dx in (-2000, -1000, 0, 1000, 2000) for dy in (-2000, -1000, 0, 1000, 2000)]
for a, r in S.items():
    x, y = shape(r["dets"][0]["geometry"]).centroid.coords[0]
    epsg = (32600 if y > 0 else 32700) + int((x + 180) // 6) + 1
    site = [
        shape(rw.transform_geom("EPSG:4326", f"EPSG:{epsg}", p["geometry"])).buffer(0)
        for p in json.load(open(f"{sys.argv[2]}/region_models/{a}.geojson"))["features"]
        if p["properties"]["type"] != "region" and p["properties"]["status"].startswith("positive")
    ]
    out[a] = {}
    for k, n in ((0, "optical"), (1, "radar")):
        g = [
            shape(rw.transform_geom("EPSG:4326", f"EPSG:{epsg}", d["geometry"])).buffer(0)
            for d in r["dets"]
            if d["sensor"] == k
        ]
        if not g:
            out[a][n] = [0] * len(SHIFT)
            continue
        T = STRtree(g)
        out[a][n] = [hits(T, g, [translate(s, -dx, -dy) for s in site]) for dx, dy in SHIFT]
    out[a]["sites"] = len(site)
z = SHIFT.index((0, 0))
R = {
    n: dict(
        real=sum(o[n][z] for o in out.values()),
        moved=float(np.mean([sum(o[n][i] for o in out.values()) for i in range(len(SHIFT)) if i != z])),
    )
    for n in ("optical", "radar")
}
R["sites"] = sum(o["sites"] for o in out.values())
print(R)
json.dump(dict(total=R, regions=out, shifts=SHIFT), open(sys.argv[3], "w"))
