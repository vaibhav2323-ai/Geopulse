"""Command-line end-to-end ROI investigation on REAL imagery (needs internet).

Example (Windows Anaconda Prompt, from the project folder):
    python scripts/run_investigation.py --preset akurdi --start 2022-01-01 --end 2026-11-30 --max-obs 6 --months 11 12 1 2

Writes an HTML report, run JSON and event GeoJSON into outputs/<run_id>/ and stores events in data/events.sqlite.
"""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from terramind import event_store  # noqa: E402
from terramind.config import get_settings  # noqa: E402
from terramind.geo import area_km2, bbox_to_polygon, normalize_geometry  # noqa: E402
from terramind.reporting import build_html_report, run_bundle  # noqa: E402
from terramind.visualization import png_bytes, time_series_png  # noqa: E402
from terramind.workflow import InvestigationParams, discover, run_investigation  # noqa: E402

PRESETS = {
    "akurdi": ("Akurdi / Pimpri", (73.75, 18.63, 73.80, 18.68)),
    "navi-mumbai-airport": ("Navi Mumbai airport area", (73.03, 18.97, 73.10, 19.03)),
    "thane-creek": ("Thane Creek (Mumbai / Thane)", (72.9425, 19.0543, 72.9833, 19.1752)),
    "manhattan": ("Manhattan", (-74.02, 40.70, -73.93, 40.82)),
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--preset", choices=PRESETS, default="akurdi")
    g.add_argument("--bbox", nargs=4, type=float, metavar=("W", "S", "E", "N"))
    g.add_argument("--geojson", type=Path)
    ap.add_argument("--name", default=None)
    ap.add_argument("--start", type=date.fromisoformat, default=date(2022, 1, 1))
    ap.add_argument("--end", type=date.fromisoformat, default=date.today())
    ap.add_argument("--sensor", choices=["sentinel-2-l2a", "landsat-c2-l2", "sentinel-2-l2a-cdse"], default="sentinel-2-l2a",
                    help="sentinel-2-l2a-cdse = Copernicus Data Space (needs CDSE S3 keys in .env)")
    ap.add_argument("--max-cloud", type=float, default=20)
    ap.add_argument("--strategy", choices=["best_per_month", "best_per_quarter", "best_per_year", "all"], default="best_per_year")
    ap.add_argument("--max-obs", type=int, default=6)
    ap.add_argument("--months", type=int, nargs="*", default=[], help="Restrict to these months (same-season comparison)")
    ap.add_argument("--index", default="ndvi")
    ap.add_argument("--threshold", type=float, default=0.2)
    ap.add_argument("--pair-mode", choices=["consecutive", "baseline", "first_last"], default="consecutive")
    ap.add_argument("--no-persist", action="store_true", help="do not save the ROI / Change Events in the local database")
    ap.add_argument("--no-outputs", action="store_true", help="do not write the report folder outputs/<run_id>/")
    args = ap.parse_args()

    settings = get_settings()
    event_store.DB_PATH = settings.db_path
    if args.geojson:
        geometry, name = normalize_geometry(args.geojson.read_text(encoding="utf-8")), args.name or args.geojson.stem
    elif args.bbox:
        geometry, name = bbox_to_polygon(*args.bbox), args.name or "Custom bbox"
    else:
        name, bbox = PRESETS[args.preset]
        geometry, name = bbox_to_polygon(*bbox), args.name or name

    params = InvestigationParams(name, geometry, args.start, args.end, sensor=args.sensor, max_cloud=args.max_cloud,
                                 strategy=args.strategy, max_observations=args.max_obs, season_months=args.months,
                                 index=args.index, extra_indices=["ndwi", "ndbi"], threshold=args.threshold, pair_mode=args.pair_mode)
    t0 = time.time()
    print(f"ROI '{name}' ({area_km2(geometry):.2f} km2), {args.start} .. {args.end}, {args.sensor}, cloud <= {args.max_cloud}%")
    found = discover(params)
    print(f"Catalogue items: {found['catalogue_count']} | unique observations: {len(found['observations'])} | removed/merged: {len(found['removed'])}")
    for o in found["observations"][:5]:
        print(f"  {o.date} {o.platform} cloud={o.cloud_cover_pct}% coverage={o.roi_coverage_pct}% {o.item_id}")
    result = run_investigation(params, discovered=found, persist=not args.no_persist,
                               progress=lambda m, f: print(f"[{f * 100:5.1f}%] {m}"))
    print("\nTime series:")
    for row in result["time_series"]:
        print("  ", row)
    print("\nComparisons:")
    for p in result["pairs"]:
        print(f"  {p['before']['date']} -> {p['after']['date']}: changed {p.get('changed_pct')}% loss {p.get('loss_area_ha')} ha gain {p.get('gain_area_ha')} ha detections {len(p.get('detections', []))} {p.get('error', '')}")
    a = result["association"]
    print(f"\nDetections: {len(result['detections'])} -> events created {len(a['created'])}, updated {len(a['updated'])}")

    if args.no_outputs:
        print(f"\nNo output files written (--no-outputs). Finished in {time.time() - t0:.0f} s")
        return 0
    out = Path(__file__).resolve().parents[1] / "outputs" / result["run_id"]
    out.mkdir(parents=True, exist_ok=True)
    imgs = {"_timeseries": time_series_png(result["time_series"], [k.replace("_median", "") for k in result["time_series"][0] if k.endswith("_median")])}
    for p in result["pairs"][:4]:
        if "arrays" in p:
            imgs[f"Before {p['before']['date']}"] = png_bytes(p["arrays"]["before_rgb"])
            imgs[f"After {p['after']['date']}"] = png_bytes(p["arrays"]["after_rgb"])
            imgs[f"Change {p['before']['date']}->{p['after']['date']}"] = png_bytes(p["arrays"]["diverging"])
    html = build_html_report(roi={"name": name, "area_km2": area_km2(geometry), "start": args.start, "end": args.end},
                             params={k: v for k, v in params.to_dict().items() if k != "geometry"},
                             search_summary={"catalogue_count": found["catalogue_count"], "unique": len(found["observations"]),
                                             "processed": len(result["loaded"]["usable"]), "gaps": found["gaps_quarter"]},
                             observations=[o.summary() for o in result["chosen"]], time_series=result["time_series"],
                             pairs=result["pairs"], events=result["events"], images=imgs, run_id=result["run_id"])
    (out / "report.html").write_text(html, encoding="utf-8")
    (out / "run.json").write_text(run_bundle(run_id=result["run_id"], params=params.to_dict(), observations=[o.summary() for o in result["chosen"]],
                                             time_series=result["time_series"], pairs=result["pairs"], events=result["events"],
                                             processing_log=result["loaded"]["log"]), encoding="utf-8")
    (out / "events.geojson").write_text(json.dumps(event_store.events_to_geojson(result["events"]), default=str), encoding="utf-8")
    print(f"\nOutputs written to {out} in {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
