"""Does the image search work at random land points of the whole Earth? No analysis, only the catalogue search.
usage: global_availability.py <n> <out.json>   Points are uniform over land area between 60° S and 82° N."""

import json, sys, time
import paths  # noqa: E402,F401
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import numpy as np
from shapely.geometry import Point
from terramind import gazetteer
from terramind.geo import bbox_to_polygon
from terramind.sensors import get_profile
from terramind.stac_service import search_observations
from terramind.tiling import land
from terramind.workflow import open_catalog_for
from shapely.prepared import prep

n, out = int(sys.argv[1]), sys.argv[2]
rng, L, pts = np.random.default_rng(2026), prep(land()), []
while len(pts) < n:
    lon = rng.uniform(-180, 180)
    lat = np.degrees(np.arcsin(rng.uniform(np.sin(np.radians(-60)), np.sin(np.radians(82)))))
    if L.contains(Point(lon, lat)):
        pts.append((round(float(lon), 4), round(float(lat), 4)))
p = get_profile("sentinel-2-l2a-aws")


def one(q):
    lon, lat = q
    dy = 1 / 111.32
    dx = dy / np.cos(np.radians(lat))
    t = time.time()
    try:
        o = search_observations(
            open_catalog_for(p),
            bbox_to_polygon(lon - dx, lat - dy, lon + dx, lat + dy),
            date(2025, 3, 1),
            date(2025, 4, 30),
            profile=p,
            max_cloud=100,
            max_items=200,
        )["observations"]
        return dict(
            lon=lon,
            lat=lat,
            images=len(o),
            full_cover=sum((x.roi_coverage_pct or 0) >= 95 for x in o),
            seconds=round(time.time() - t, 1),
            near=(gazetteer.reverse(lat, lon) or {}).get("label"),
        )
    except Exception as e:
        return dict(lon=lon, lat=lat, images=0, error=repr(e)[:200])


with ThreadPoolExecutor(6) as pool:
    rows = list(pool.map(one, pts))
none = [r for r in rows if r["images"] == 0]
s = dict(
    points=n,
    with_images=n - len(none),
    with_full_cover=sum(r.get("full_cover", 0) > 0 for r in rows),
    median_images=float(np.median([r["images"] for r in rows])),
    window="2025-03-01 to 2025-04-30",
    without=none,
    rows=rows,
)
json.dump(s, open(out, "w"), indent=1, ensure_ascii=False)
print({k: v for k, v in s.items() if k not in ("rows",)})
