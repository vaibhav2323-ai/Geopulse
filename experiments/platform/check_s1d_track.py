"""Check the S1D orbit offset: at one place, passes of the same track repeat at the same time of day, whichever satellite flies."""

import paths  # noqa: E402,F401
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from terramind.geo import bbox_to_polygon
from terramind.sar_service import SarCatalog

C = SarCatalog()
for name, box in {
    "Berlin": (13.38, 52.5, 13.42, 52.53),
    "Manhattan": (-74.0, 40.72, -73.97, 40.75),
    "Akurdi": (73.75, 18.63, 73.80, 18.68),
}.items():
    g = bbox_to_polygon(*box)
    seen = defaultdict(lambda: defaultdict(set))
    with ThreadPoolExecutor(3) as pool:
        for r in pool.map(lambda i: C.scenes_on(date(2026, 11, 1) + timedelta(days=i), g), range(12)):
            for s in r:
                seen[s.track][s.platform].add(f"{s.date} {s.start_time}")
    for t, p in sorted(seen.items()):
        print(name, t, {k: sorted(v) for k, v in p.items()}, flush=True)
