"""Data for the event-forecast test: monthly Sentinel-2 index maps of one study region, and the events that the app finds
using only the images up to the first cutoff. usage: exp_c_build.py <region> <out folder>"""

import pickle, sys, time
import paths  # noqa: E402,F401
from datetime import date
import numpy as np
from terramind.change_analysis import analyze_pairs, load_sequence
from terramind.event_engine import AssociationConfig, process_detections
from terramind.geo import bbox_to_polygon
from terramind.raster_analysis import make_grid
from terramind.sensors import get_profile
from terramind.stac_service import search_observations, select_observations
from terramind.workflow import open_catalog_for

BOX = {
    "akurdi": (73.75, 18.63, 73.80, 18.68),
    "navi_mumbai": (73.03, 18.97, 73.10, 19.03),
    "thane_creek": (72.9425, 19.0543, 72.9833, 19.1752),
    "manhattan": (-74.02, 40.70, -73.93, 40.82),
}
FIRST_CUTOFF = "2022-07-01"
name, out = sys.argv[1], sys.argv[2]
t = time.time()
g = bbox_to_polygon(*BOX[name])
p = get_profile("sentinel-2-l2a-aws")
found = search_observations(
    open_catalog_for(p), g, date(2018, 1, 1), date(2026, 12, 20), profile=p, max_cloud=40, max_items=3000
)["observations"]
obs = select_observations(found, "best_per_month", 0)
grid = make_grid(g, 20.0, 1000)
seq = load_sequence(obs, grid, p, ("ndvi", "ndbi", "mndwi"), g, min_clear_fraction=0.5, max_workers=8)
use = seq["usable"]
past = [o for o in use if o.date < FIRST_CUTOFF]
events = {}
for index in ("ndvi", "ndbi"):
    # One clear image per quarter, as in the app's default setting.
    sel = select_observations(past, "best_per_quarter", 0)
    det = [
        d
        for r in analyze_pairs(list(zip(sel, sel[1:])), seq["scenes"], grid, index=index, threshold=0.2, min_pixels=6)
        for d in r.get("detections", [])
    ]
    events |= process_detections(det, [], roi_id=name, roi_name=name, provenance={}, cfg=AssociationConfig())["events"]
pickle.dump(
    dict(
        region=name,
        grid=grid,
        dates=[o.date for o in use],
        items=[o.item_id for o in use],
        stack={
            k: np.stack([seq["scenes"][o.item_id]["indices"][k] for o in use]).astype("f2") for k in ("ndvi", "ndbi")
        },
        valid=np.stack([seq["scenes"][o.item_id]["valid"] for o in use]),
        events=list(events.values()),
        first_cutoff=FIRST_CUTOFF,
        failed=[r for r in seq["log"] if r["status"] == "failed"],
    ),
    open(f"{out}/{name}.pkl", "wb"),
)
print(
    name,
    "catalogue",
    len(found),
    "monthly",
    len(obs),
    "usable",
    len(use),
    "events",
    len(events),
    "failed",
    sum(r["status"] == "failed" for r in seq["log"]),
    round(time.time() - t),
    "s",
)
