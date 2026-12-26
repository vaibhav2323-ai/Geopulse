"""Four-region live validation (v0.6.0): real catalogue searches and real analyses through the running GeoPulse API.

Needs internet and a running backend (uvicorn terramind_api.main:app). Nothing here is simulated: every number in the
output comes from a live catalogue response or from a finished investigation's stored manifest. A step that fails is
recorded as failed with its error message; it is never filled in.

Example (Anaconda Prompt, project folder, backend already running on port 8000):
    python scripts/four_roi_validation.py --out validation
    python scripts/four_roi_validation.py --regions akurdi manhattan --analyses vegetation landcover

The script was written for version 0.6.0 and does not sign in. Run it only against a local server that was started with
GEOPULSE_AUTH=off.

Outputs: <out>/validation.json (everything) and <out>/validation.md (feasibility and results tables).
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sys
import time

import requests

REGIONS = {
    "akurdi": {"name": "Akurdi / Pimpri (Pune, India)", "bbox": (73.75, 18.63, 73.80, 18.68),
               "boundary": "GeoPulse preset (rectangle around Akurdi and Pimpri, Pimpri-Chinchwad)"},
    "navi-mumbai": {"name": "Navi Mumbai airport area (India)", "bbox": (73.03, 18.97, 73.10, 19.03),
                    "boundary": "GeoPulse preset; contains the Nominatim airport polygon (way 455547086) and eastern Ulwe"},
    "thane-creek": {"name": "Thane Creek (Mumbai / Thane, India)", "bbox": (72.9425, 19.0543, 72.9833, 19.1752),
                    "boundary": "Nominatim bounding box of Thane Creek Flamingo Sanctuary (OSM relation 15073373)"},
    "manhattan": {"name": "Manhattan (New York, USA)", "bbox": (-74.02, 40.70, -73.93, 40.82),
                  "boundary": "GeoPulse preset (rectangle over Manhattan; Nominatim relation 8398124 is larger)"},
    "rondonia": {"name": "Rondônia forest frontier (Brazil)", "bbox": (-63.10, -9.80, -63.00, -9.70),
                 "boundary": "GeoPulse preset (optional fifth region)"},
}
SENSORS = ["sentinel-2-l2a", "landsat-c2-l2", "sentinel-2-l2a-cdse"]
ANALYSES = ["vegetation", "water", "builtup", "landcover"]
INDEX_OF = {"vegetation": ("ndvi", ["ndbi", "mndwi", "ndwi"]), "water": ("mndwi", ["ndwi", "ndvi"]),
            "builtup": ("ndbi", ["ndvi", "mndwi"]), "general": ("ndvi", ["ndwi", "mndwi", "ndbi"])}


def poly(b):
    w, s, e, n = b
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Api:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.s = requests.Session()

    def get(self, path, retries: int = 20, **kw):
        # Polling must survive dropped connections (seen on Windows: WinError 10054 / RemoteDisconnected while the
        # backend was busy). A failed poll is retried; it never abandons the investigation.
        for i in range(retries):
            try:
                return self.s.get(self.base + path, timeout=120, **kw)
            except requests.RequestException:
                if i == retries - 1:
                    raise
                time.sleep(5)
                self.s = requests.Session()

    def post(self, path, body, timeout=300):
        return self.s.post(self.base + path, json=body, timeout=timeout)


def err_text(r):
    try:
        e = r.json().get("error", {})
        return f"HTTP {r.status_code}: {e.get('message')} ({e.get('detail')})"
    except Exception:
        return f"HTTP {r.status_code}: {r.text[:300]}"


def search(api, reg, sensor, start, end, args):
    body = {"geometry": poly(reg["bbox"]), "start": start, "end": end, "sensor": sensor, "max_cloud": args.max_cloud,
            "strategy": args.strategy, "max_observations": args.max_obs, "max_items": args.max_items}
    t0 = time.time()
    r = api.post("/api/observations/search", body)
    out = {"sensor": sensor, "http": r.status_code, "seconds": round(time.time() - t0, 1)}
    if r.status_code != 200:
        return out | {"status": "failed", "error": err_text(r)}
    d = r.json()
    obs = d["observations"]
    sel = [o for o in obs if o["item_id"] in set(d["auto_selected"])]
    covs = [o.get("roi_coverage_pct") for o in sel if o.get("roi_coverage_pct") is not None]
    clouds = [o.get("cloud_cover_pct") for o in sel if o.get("cloud_cover_pct") is not None]
    return out | {
        "status": "ok", "search_id": d["search_id"], "provider": d["provider"], "catalogue_count": d["catalogue_count"],
        "unique_count": d["unique_count"], "removed": len(d["removed"]), "truncated": d["truncated"],
        "first_date": obs[0]["date"] if obs else None, "latest_date": obs[-1]["date"] if obs else None,
        "gaps_quarter": d["gaps_quarter"], "selected": [{k: o.get(k) for k in ("item_id", "date", "platform", "cloud_cover_pct",
                                                                                   "roi_coverage_pct", "tile_id")} for o in sel],
        "selected_count": len(sel), "selected_cloud_range": [min(clouds), max(clouds)] if clouds else None,
        "selected_coverage_min": min(covs) if covs else None,
    }


def run_job(api, reg, analysis, start, end, srch, args):
    body = {"roi_name": reg["name"], "geometry": poly(reg["bbox"]), "start": start, "end": end, "analysis_type": analysis,
            "palette": "Colour-blind safe (orange / blue / yellow / grey)" if args.cb_palette else None}
    if analysis != "landcover":
        idx, extra = INDEX_OF[analysis]
        body |= {"sensor": srch["sensor"], "max_cloud": args.max_cloud, "strategy": args.strategy,
                 "max_observations": args.max_obs, "index": idx, "extra_indices": extra, "threshold": args.threshold,
                 "moderate_threshold": args.threshold / 2, "search_id": srch["search_id"],
                 "selected_ids": [o["item_id"] for o in srch["selected"]]}
    body = {k: v for k, v in body.items() if v is not None}
    t0 = time.time()
    r = api.post("/api/investigations", body)
    if r.status_code != 202:
        return {"analysis": analysis, "status": "failed_to_start", "error": err_text(r)}
    inv = r.json()["investigation_id"]
    print(f"    started {inv}", flush=True)
    last = ""
    while True:
        time.sleep(5)
        j = api.get(f"/api/investigations/{inv}").json()
        if j["message"] != last:
            last = j["message"]
            print(f"      {round(100 * j['progress']):3d}% {last}", flush=True)
        if j["status"] not in ("queued", "running"):
            break
        if time.time() - t0 > args.timeout:
            return {"analysis": analysis, "investigation_id": inv, "status": "timeout", "seconds": round(time.time() - t0)}
    return summarize(api, j, analysis, round(time.time() - t0))


def _job_seconds(j):
    try:
        a = datetime.fromisoformat(j["created_at"])
        b = datetime.fromisoformat(j["finished_at"])
        return round((b - a).total_seconds())
    except Exception:
        return None


def summarize(api, j, analysis, seconds=None):
    inv = j["investigation_id"]
    out = {"analysis": analysis, "investigation_id": inv, "status": j["status"],
           "seconds": seconds if seconds is not None else _job_seconds(j)}
    if j["status"] != "succeeded":
        return out | {"error": j.get("error")}
    m = api.get(f"/api/investigations/{inv}/results").json()
    if m.get("kind") == "landcover":
        res = m["result"]
        return out | {"kind": "landcover", "data_origin": m.get("data_origin"), "years": [m["year_before"], m["year_after"]],
                      "items": m["items_before"] + m["items_after"], "grid": m["grid"],
                      "roi_area_ha": res["roi_area_ha"], "comparable_pct_of_roi": res["comparable_pct_of_roi"],
                      "changed_area_ha": res["changed_area_ha"], "changed_pct_of_comparable": res["changed_pct_of_comparable"],
                      "groups": {g["key"]: g["area_ha"] for g in res["groups"]},
                      "top_transitions": [{k: t[k] for k in ("from", "to", "area_ha")} for t in res["transitions"] if t["changed"]][:5],
                      "class_area_before_ha": res["class_area_before_ha"], "class_area_after_ha": res["class_area_after_ha"],
                      "findings": m["findings"], "exports": [e["file"] for e in m["exports"]]}
    o, s = m["overview"], m["overall"]["summary"]
    log = m["processing_log"]
    return out | {
        "kind": "spectral", "data_origin": m.get("data_origin"), "run_id": m["run_id"], "sensor": m["sensor"]["key"],
        "index": m["index"], "grid": m["grid"], "catalogue_items": o["catalogue_items"], "unique": o["unique_observations"],
        "selected": o["selected_observations"], "processed": o["processed_observations"], "excluded": o["excluded_observations"],
        "processing_log": [{k: x.get(k) for k in ("item_id", "date", "status", "clear_fraction", "reason") if k in x} for x in log],
        "processed_dates": [sc["date"] for sc in m["scenes"]],
        "processed_items": [sc["item_id"] for sc in m["scenes"]],
        "roi_clear_pct": [sc["roi_clear_pct"] for sc in m["scenes"]],
        "first_date": o["first_date"], "last_date": o["last_date"], "data_quality": o["data_quality"],
        "comparable_pct_of_roi": o["comparable_pct_of_roi"], "analysed_area_ha": o["analysed_area_ha"],
        "summary": {k: s.get(k) for k in ("median_before", "median_after", "median_change", "changed_pct", "decrease_ha",
                                          "increase_ha", "net_change_ha", "comparable_area_ha", "not_comparable_ha", "not_comparable_pct_of_roi", "pct_change_of_median")},
        "pairs": o["pairs"], "detections": o["detections"], "events_created": o["events_created"],
        "events_updated": o["events_updated"], "insights": m["insights"], "exports": [e["file"] for e in m["exports"]],
    }


def find_existing(api, reg_name, analysis):
    """Latest succeeded investigation for this area and analysis already on the backend (for --collect)."""
    page = 1
    while True:
        d = api.get(f"/api/investigations?page={page}&page_size=100").json()
        for j in d["items"]:
            p = j.get("params") or {}
            if j["roi_name"] == reg_name and p.get("analysis_type") == analysis and j["status"] == "succeeded":
                return j
        if page * 100 >= d["total"]:
            return None
        page += 1


def md_table(rows, cols):
    head = "| " + " | ".join(c for c, _ in cols) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "".join("| " + " | ".join(str(f(r)) for _, f in cols) + " |\n" for r in rows)


def write_md(out_dir, data):
    lines = [f"# GeoPulse v0.6.0 four-region validation\n\nMode: {data.get('mode')}. Generated {data['finished_at']} from {data['api']} "
             f"(software {data['software']}). Period {data['start']} to {data['end']}, cloud ≤ {data['max_cloud']} %, "
             f"strategy {data['strategy']}, up to {data['max_obs']} observations.\n"]
    feas = []
    for key, reg in data["regions"].items():
        for s in reg["searches"]:
            feas.append({"region": reg["name"], **s})
    lines.append("## Catalogue feasibility\n")
    lines.append(md_table(feas, [
        ("Region", lambda r: r["region"]), ("Source", lambda r: r["sensor"]), ("Search", lambda r: r["status"]),
        ("Items", lambda r: r.get("catalogue_count", "—")), ("Unique", lambda r: r.get("unique_count", "—")),
        ("Truncated", lambda r: "yes" if r.get("truncated") else "no"),
        ("Dates", lambda r: f"{r.get('first_date')} – {r.get('latest_date')}" if r.get("first_date") else "—"),
        ("Quarters without a scene", lambda r: ", ".join(r.get("gaps_quarter") or []) or "none"),
        ("Auto-selected", lambda r: r.get("selected_count", "—")),
        ("Selected cloud %", lambda r: "–".join(f"{x:.1f}" for x in r["selected_cloud_range"]) if r.get("selected_cloud_range") else "—"),
        ("Min ROI coverage %", lambda r: r.get("selected_coverage_min", "—")),
    ]))
    runs = []
    for key, reg in data["regions"].items():
        for j in reg["runs"]:
            runs.append({"region": reg["name"], **j})
    lines.append("\n## Analyses\n")
    sp = [r for r in runs if r.get("kind") == "spectral" or (r.get("analysis") != "landcover" and r.get("status") != "succeeded")]
    lines.append(md_table(sp, [
        ("Region", lambda r: r["region"]), ("Analysis", lambda r: r["analysis"]), ("Investigation", lambda r: r.get("investigation_id", "—")),
        ("Status", lambda r: r["status"]), ("Processed / selected", lambda r: f"{r.get('processed', '—')} / {r.get('selected', '—')}"),
        ("First – last", lambda r: f"{r.get('first_date')} – {r.get('last_date')}" if r.get("first_date") else "—"),
        ("Comparable %", lambda r: r.get("comparable_pct_of_roi", "—")),
        ("Median first → last", lambda r: f"{r['summary']['median_before']:.3f} → {r['summary']['median_after']:.3f}" if r.get("summary") and r["summary"]["median_before"] is not None else "—"),
        ("Decrease / increase ha", lambda r: f"{r['summary']['decrease_ha']:.1f} / {r['summary']['increase_ha']:.1f}" if r.get("summary") else "—"),
        ("Detections", lambda r: r.get("detections", "—")), ("Events new", lambda r: r.get("events_created", "—")),
        ("Minutes", lambda r: round(r.get("seconds", 0) / 60, 1)),
    ]))
    lc = [r for r in runs if r.get("kind") == "landcover" or (r.get("analysis") == "landcover" and r.get("status") != "succeeded")]
    lines.append("\n## Land-cover transition (Impact Observatory / Esri annual 10 m maps)\n")
    lines.append(md_table(lc, [
        ("Region", lambda r: r["region"]), ("Investigation", lambda r: r.get("investigation_id", "—")), ("Status", lambda r: r["status"]),
        ("Years", lambda r: "→".join(map(str, r["years"])) if r.get("years") else "—"),
        ("Comparable %", lambda r: r.get("comparable_pct_of_roi", "—")),
        ("Changed ha (% of comparable)", lambda r: f"{r['changed_area_ha']:.1f} ({r['changed_pct_of_comparable']:.1f} %)" if r.get("changed_area_ha") is not None else "—"),
        ("To built ha", lambda r: r.get("groups", {}).get("to_built", "—")),
        ("Largest transition", lambda r: (lambda t: f"{t['from']} → {t['to']} {t['area_ha']:.1f} ha")(r["top_transitions"][0]) if r.get("top_transitions") else "—"),
    ]))
    errs = [r for r in runs if r.get("status") != "succeeded"]
    if errs:
        lines.append("\n## Failures (recorded as they happened)\n")
        for r in errs:
            lines.append(f"- {r['region']} · {r['analysis']}: {r['status']} — {r.get('error')}\n")
    (out_dir / "validation.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--out", type=Path, default=Path("validation"))
    ap.add_argument("--regions", nargs="*", default=["akurdi", "navi-mumbai", "thane-creek", "manhattan"], choices=list(REGIONS))
    ap.add_argument("--analyses", nargs="*", default=ANALYSES, choices=ANALYSES + ["general"])
    ap.add_argument("--analysis-sensor", default="sentinel-2-l2a", choices=SENSORS)
    ap.add_argument("--search-sensors", nargs="*", default=SENSORS, choices=SENSORS)
    ap.add_argument("--start", default="2022-01-01")
    ap.add_argument("--end", default=(date.today()).isoformat())
    ap.add_argument("--max-cloud", type=float, default=30.0)
    ap.add_argument("--strategy", default="best_per_quarter")
    ap.add_argument("--max-obs", type=int, default=8)
    ap.add_argument("--max-items", type=int, default=1000)
    ap.add_argument("--threshold", type=float, default=0.2)
    ap.add_argument("--timeout", type=int, default=1800, help="seconds per analysis")
    ap.add_argument("--cb-palette", action="store_true")
    ap.add_argument("--collect", action="store_true",
                    help="do not start analyses: collect the latest finished investigation per region and analysis from the backend")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    api = Api(args.api)
    h = api.get("/api/health").json()
    data = {"started_at": now(), "mode": "collect" if args.collect else "run", "api": args.api, "software": h.get("version"), "start": args.start, "end": args.end,
            "max_cloud": args.max_cloud, "strategy": args.strategy, "max_obs": args.max_obs, "regions": {}}
    path = args.out / "validation.json"
    for key in args.regions:
        reg = REGIONS[key]
        entry = {"name": reg["name"], "bbox": reg["bbox"], "boundary": reg["boundary"], "searches": [], "runs": []}
        data["regions"][key] = entry
        print(f"== {reg['name']}", flush=True)
        for sensor in dict.fromkeys([args.analysis_sensor, *args.search_sensors]):
            s = search(api, reg, sensor, args.start, args.end, args)
            print(f"  search {sensor}: {s['status']} {s.get('catalogue_count')}/{s.get('unique_count')} selected {s.get('selected_count')}", flush=True)
            entry["searches"].append(s)
            path.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
        main_search = next((s for s in entry["searches"] if s["sensor"] == args.analysis_sensor), None)
        for analysis in args.analyses:
            if analysis != "landcover" and (not main_search or main_search["status"] != "ok" or main_search["selected_count"] < 2):
                entry["runs"].append({"analysis": analysis, "status": "skipped", "error": "fewer than two usable observations in the search"})
                continue
            print(f"  analysis {analysis}", flush=True)
            try:
                if args.collect:
                    found = find_existing(api, reg["name"], analysis)
                    j = summarize(api, found, analysis) if found else {"analysis": analysis, "status": "not_found",
                                                                         "error": "no finished investigation on the backend"}
                else:
                    j = run_job(api, reg, analysis, args.start, args.end, main_search, args)
            except Exception as exc:  # recorded, never filled in
                j = {"analysis": analysis, "status": "error", "error": f"{type(exc).__name__}: {exc}"}
            print(f"    → {j['status']} ({j.get('seconds', 0)} s)", flush=True)
            entry["runs"].append(j)
            path.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    data["finished_at"] = now()
    path.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    write_md(args.out, data)
    print(f"Wrote {path} and {args.out / 'validation.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
