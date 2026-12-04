"""Real-imagery check of the v0.3.3 comparison features (needs internet; for CDSE also S3 keys in .env).

Runs a small investigation (search + analysis unchanged), then exercises the detailed comparison: moderate class,
change boundaries, click inspection, 5 x 5 regional timeline and the playback GIF, and prints the real numbers.

    python scripts/check_comparison.py                       # Planetary Computer, Akurdi
    python scripts/check_comparison.py --sensor sentinel-2-l2a-cdse
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from terramind.config import load_dotenv  # noqa: E402
from terramind.comparison import animation_gif, change_boundaries, change_timeline, compare_two, inspect_point  # noqa: E402
from terramind.geo import bbox_to_polygon  # noqa: E402
from terramind.workflow import InvestigationParams, run_investigation  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", nargs=4, type=float, default=[73.75, 18.63, 73.80, 18.68], metavar=("W", "S", "E", "N"))
    ap.add_argument("--start", default="2022-01-01")
    ap.add_argument("--end", default="2026-11-30")
    ap.add_argument("--sensor", default="sentinel-2-l2a")
    ap.add_argument("--max-obs", type=int, default=4)
    args = ap.parse_args()
    load_dotenv()  # CDSE S3 keys come from your local .env (values are never printed)
    t0 = time.time()
    p = InvestigationParams("Check", bbox_to_polygon(*args.bbox), date.fromisoformat(args.start), date.fromisoformat(args.end),
                            sensor=args.sensor, max_cloud=20, strategy="best_per_year", max_observations=args.max_obs,
                            season_months=[11, 12, 1, 2], extra_indices=["ndwi", "ndbi"])
    run = run_investigation(p, persist=False)
    u, sc, g = run["loaded"]["usable"], run["loaded"]["scenes"], run["grid"]
    seq = [(o.date, sc[o.item_id]) for o in u]
    print(f"Run: {time.time() - t0:.0f} s; dates {[d for d, _ in seq]}; grid {g.width}x{g.height} {g.crs} {g.resolution_m:.1f} m")
    t1 = time.time()
    cmp = compare_two(seq[0][1], seq[-1][1], g, index="ndvi", threshold=0.2, moderate_threshold=0.1, before_label=seq[0][0],
                      after_label=seq[-1][0], extra_indices=["ndwi", "ndbi"])
    polys = change_boundaries(cmp["masks"], g, signed_delta=cmp["signed_delta"], min_pixels=6, sectors=cmp["sectors"])
    tl = change_timeline(seq, g, threshold=0.2, sector_grid=(5, 5))
    gif = animation_gif([(lbl, s["rgb"]) for lbl, s in seq], inside=seq[0][1]["inside"])
    s = cmp["summary"]
    print(json.dumps({k: s[k] for k in ("before", "after", "comparable_area_ha", "decrease_ha", "increase_ha", "moderate_ha",
                                        "unchanged_ha", "not_comparable_ha", "changed_pct", "median_before", "median_after")}, indent=1))
    print("Findings:", *cmp["findings"], sep="\n - ")
    if polys:
        big = max(polys, key=lambda x: x["area_ha"])
        print(f"Boundaries: {len(polys)} patches; largest {big['id']} {big['class']} {big['area_ha']} ha mean Δ {big.get('mean_delta')} "
              f"at {big['lat']}, {big['lon']} ({big['sector']})")
        info = inspect_point(big["lat"], big["lon"], seq, g, index="ndvi", threshold=0.2, moderate_threshold=0.1, sectors=cmp["sectors"])
        print("Inspect largest patch:", info["classification"],
              [(c["label"], c["before"], c["after"], c["abs_change"], c["pct_change"]) for c in info["changes"]])
    print("Periods:", [(x["from"], x["to"], x.get("decrease_ha"), x.get("increase_ha")) for x in tl["periods"]])
    print(f"5x5 region-period rows: {len(tl['sector_periods'])}; GIF {len(gif) // 1024} KB; post-processing {time.time() - t1:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
