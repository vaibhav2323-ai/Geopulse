"""Measures one area scan from an empty data folder, the same way for any version of GeoPulse.

    python experiments/performance_1_8/bench.py --repo /path/to/checkout --box 73.66 18.55 73.79 18.67 --out result.json

It queues the same job as the button "Scan the whole area", runs the real worker and real satellite archive, and writes:
total and per-tile time, time in every stage (summed over threads, and by wall clock), processor time, peak memory, bytes downloaded,
repeated reads of the same piece of an image, failed tiles, and every stored change in a form that two runs can be compared by."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import functools
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

STAGES = {      # stage -> (module, function) of the code that does it. A name that one version does not have is left out.
    "catalogue: season": ("terramind_api.jobs", "clearest_season"), "catalogue: search": ("terramind.workflow", "discover"),
    "read: optical band": ("terramind.raster_analysis", "read_band"), "read: radar scene": ("terramind.sar_service", "read_sigma0"), "optical: load scene": ("terramind.raster_analysis", "load_scene"),
    "radar: find scenes": ("terramind.sar_analysis", "series"), "detect: index": ("terramind.workflow", "analyze_pairs"), "detect: network": ("terramind.workflow", "run_cnn"),
    "detect: radar": ("terramind.sar_analysis", "detect"), "classify: river bed": ("terramind.riverbed", "mark"), "events: link": ("terramind.workflow", "process_detections"),
    "events: series": ("terramind.workflow", "update_series"), "events: forecast": ("terramind.workflow", "forecast_event"), "database: save event": ("terramind.event_store", "upsert_change_event"),
    "database: load events": ("terramind.event_store", "load_events_for_association"), "database: settle sites": ("terramind.sites", "settle"), "after: search index": ("terramind_api.handlers", "after_events"),
}


def union_s(spans: list[tuple[float, float]]) -> float:
    total, end = 0.0, 0.0
    for a, b in sorted(spans):
        total += max(0.0, b - max(a, end))
        end = max(end, b)
    return total


def net_bytes() -> int:
    return sum(int(x.split(":", 1)[1].split()[0]) for x in Path("/proc/net/dev").read_text().splitlines()[2:] if not x.strip().startswith("lo:"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--box", nargs=4, type=float, required=True, metavar=("W", "S", "E", "N"))
    ap.add_argument("--start", default="2022-01-01")
    ap.add_argument("--end", default="2026-12-31")
    ap.add_argument("--kinds", default="building,vegetation,radar")
    ap.add_argument("--workers", default="1")
    ap.add_argument("--data", help="data folder to use (default: a new empty one)")
    ap.add_argument("--stop-after", type=int, help="end the program hard when this many tiles are done, to test going on")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    a.out = os.path.abspath(a.out)
    data = Path(a.data or tempfile.mkdtemp(prefix="gpbench-")).resolve()
    data.mkdir(parents=True, exist_ok=True)
    os.environ.update(TERRAMIND_DATA_DIR=str(data), TERRAMIND_DB_PATH=str(data / "events.sqlite"), GEOPULSE_AUTH="off", TERRAMIND_JOB_WORKERS=a.workers, GEOPULSE_LLM_URL="http://127.0.0.1:9",
                      GEOPULSE_EMBED_URL="http://127.0.0.1:9", GEOPULSE_ONLINE_GEOCODER="0", GEOPULSE_AREA_CHECK="0", MALLOC_ARENA_MAX="2")
    os.environ.setdefault("GEOPULSE_STALE_SECONDS", "15")
    sys.path.insert(0, a.repo)
    os.chdir(a.repo)
    import importlib

    import psutil

    from terramind import event_store, geo, tiling
    from terramind_api import actions, handlers, jobs
    from terramind_api.main import _configure_db
    _configure_db()

    spans, reads, lock, t0 = defaultdict(list), Counter(), threading.Lock(), time.time()

    def watch(stage, f):
        @functools.wraps(f)
        def g(*args, **kw):
            t = time.time()
            try:
                return f(*args, **kw)
            finally:
                with lock:
                    spans[stage].append((t - t0, time.time() - t0))
        return g
    for stage, (mod, name) in STAGES.items():
        m = importlib.import_module(mod)
        old = getattr(m, name, None)
        if old is None:
            continue
        new = watch(stage, old)
        for other in list(sys.modules.values()):        # names that were imported from there too
            if getattr(other, "__name__", "").startswith("terramind") and getattr(other, name, None) is old:
                setattr(other, name, new)

    w, s, e, n = a.box
    g = geo.bbox_to_polygon(w, s, e, n)
    kinds = a.kinds.split(",")
    settings = actions.analysis_settings(kinds, 5) | {"start": a.start, "end": a.end, "association": {"place": "building"}}
    from terramind_api.platform import LargeArea
    from terramind_api.schemas import InvestigationCreate
    base = InvestigationCreate(roi_name="bench", geometry=g, **settings).model_dump(mode="json")
    LargeArea(name="bench", geometry=g, tile_km=tiling.SCAN_TILE_KM, keep="changes", analysis=settings)
    known = [j for j in event_store.list_jobs("large_area", limit=5)]
    parent = known[0]["job_id"] if known else "AREA-BENCH"
    if not known:
        event_store.create_job(parent, "large_area", {"roi_name": "bench", "geometry": g, "tile_km": tiling.SCAN_TILE_KM, "analysis": base, "keep": "changes", "only_missing": True})
    proc, peak, cpu0, net0, stop = psutil.Process(), [0], psutil.Process().cpu_times(), net_bytes(), threading.Event()

    memory: list[tuple[float, int]] = []

    def sample():
        while not stop.wait(0.2):
            rss = proc.memory_info().rss
            peak[0] = max(peak[0], rss)
            memory.append((time.time() - t0, rss))
    threading.Thread(target=sample, daemon=True).start()
    first_change, jobs.RUNNER.embedded = None, True
    jobs.RUNNER.start()
    while True:
        time.sleep(0.5)
        j = event_store.get_job(parent)
        kids = event_store.child_jobs(parent)
        if first_change is None and event_store.count_change_events():
            first_change = round(time.time() - t0, 1)
        if a.stop_after and sum(k["status"] == "succeeded" for k in kids) >= a.stop_after:
            print("stopped hard after", round(time.time() - t0, 1), "s")
            os._exit(9)
        if j["status"] not in ("queued", "running"):
            break
    total = time.time() - t0
    stop.set()
    c1 = proc.cpu_times()
    from datetime import datetime
    secs = lambda k: (datetime.fromisoformat(k["finished_at"]) - datetime.fromisoformat(k["started_at"])).total_seconds() if k["finished_at"] and k["started_at"] else None
    events = event_store.list_change_events(limit=100000)
    dets = sorted([d["change_category"], d["before"]["date"], d["after"]["date"], d["n_pixels"], round(d["mean_delta"], 3), [round(v, 5) for v in geo.roi_bounds(d["geometry"])]] for ev in events for d in ev["detection_records"])
    out = {"total_s": round(total, 1), "first_change_s": first_change, "status": j["status"], "message": j["message"], "tiles": [{"s": secs(k), "status": k["status"], "km2": round(geo.area_km2(k["params"]["geometry"]), 1)} for k in kids],
           "cpu_s": round(c1.user + c1.system - cpu0.user - cpu0.system, 1), "peak_rss_mb": round(peak[0] / 2**20), "downloaded_mb": round((net_bytes() - net0) / 1e6, 1),
           "stages": {k: {"calls": len(v), "sum_s": round(sum(y - x for x, y in v), 1), "wall_s": round(union_s(v), 1)} for k, v in spans.items()},
           "events": len(events), "categories": dict(Counter(ev["change_category"] for ev in events)), "detections": dets, "data_mb": round(sum(f.stat().st_size for f in data.rglob("*") if f.is_file()) / 1e6, 1)}
    # highest memory while each stage was running. Stages overlap, so a high value does not prove that the stage itself needs it.
    out["peak_rss_mb_during"] = {k: round(max((m for t, m in memory if any(x <= t <= y for x, y in v)), default=0) / 2**20) for k, v in spans.items()}
    out["memory_mb_every_2s"] = [round(m / 2**20) for _, m in memory[::10]]
    out["cpu_pct_of_machine"] = round(100 * out["cpu_s"] / total / os.cpu_count(), 1)
    try:
        from terramind import blockstore
        out["blockstore"] = blockstore.stats()
    except ImportError:
        pass
    Path(a.out).write_text(json.dumps(out))
    print(json.dumps({k: v for k, v in out.items() if k != "detections"}, indent=1))
    os._exit(0)


if __name__ == "__main__":
    main()
