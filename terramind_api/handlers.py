"""What each background job kind does (the queue itself is in jobs.py)."""
from __future__ import annotations

from datetime import date, datetime, timezone
import json
import logging
import os
import shutil
import uuid

import numpy as np

from terramind import __version__, event_store, monitoring, rag, scan
from terramind.geo import area_km2, roi_bounds
from terramind.visualization import geotiff_bytes

from . import storage
from .errors import DiskFull

log = logging.getLogger("terramind.handlers")
MIN_FREE_GB = float(os.environ.get("GEOPULSE_MIN_FREE_GB", "2"))
GROUP = {"spatial": "large area"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- shared

def ramp(values: np.ndarray, valid: np.ndarray, stops: list[tuple[float, tuple[int, int, int, int]]]) -> np.ndarray:
    """Colour an array by linear interpolation between (value, RGBA) stops."""
    x = np.nan_to_num(values.astype(np.float32))
    xs = [s[0] for s in stops]
    out = np.stack([np.interp(x, xs, [s[1][c] for s in stops]) for c in range(4)], -1).astype(np.uint8)
    out[~(valid & np.isfinite(values))] = 0
    return out


CNN_RAMP = [(0.0, (255, 247, 188, 0)), (0.05, (254, 217, 118, 60)), (0.3, (253, 141, 60, 190)), (0.6, (227, 26, 28, 225)), (1.0, (128, 0, 38, 240))]
SAR_RAMP = [(-8.0, (5, 48, 97, 235)), (-3.0, (67, 147, 195, 200)), (-1.5, (209, 229, 240, 40)), (0.0, (247, 247, 247, 0)), (1.5, (253, 219, 199, 40)), (3.0, (214, 96, 77, 200)), (8.0, (103, 0, 31, 235))]


def detector_layers(rd, run: dict) -> dict:
    """Map layers, GeoTIFFs and a plain summary of the neural-network and radar results of one run."""
    from .results import _write_layer

    out = {}
    for key, colours, name in (("learned", CNN_RAMP, "cnn"), ("radar", SAR_RAMP, "sar")):
        r = run.get(key)
        if not r:
            continue
        rows = []
        for i, p in enumerate(r["pairs"]):
            lay = _write_layer(rd, f"{name}_{i:02d}", ramp(p["values"], p["valid"], colours), run["grid"])
            tif = f"{name}_{p['before']}_{p['after']}.tif"
            (rd / "exports" / tif).write_bytes(geotiff_bytes(np.where(p["valid"], p["values"], np.nan).astype(np.float32), run["grid"], nodata=float("nan")))
            ha = run["grid"].pixel_area_m2 / 1e4
            hit = p["valid"] & (np.abs(np.nan_to_num(p["values"])) >= p["threshold"])
            rows.append({"before": p["before"], "after": p["after"], "layer": lay, "file": tif, "threshold": p["threshold"], "detections": len(p["detections"]),
                         "flagged_ha": round(float(hit.sum() * ha), 3), "season_check": p.get("season_check"), "compared_ha": round(float(p["valid"].sum() * ha), 2)})
        out[name] = {"status": r["status"], "reason": r.get("reason"), "detector": r.get("detector"), "errors": r.get("errors", []), "track": r.get("track"),
                     "scenes": r.get("scenes"), "missing_dates": r.get("missing", []), "pairs": rows,
                     "scale": [{"value": v, "rgba": list(c)} for v, c in colours], "unit": "score 0 to 1" if name == "cnn" else "dB"}
    return out


def finish_radar(job_id: str, run: dict, note: str | None = None) -> dict:
    """Store a radar-only result (no optical image was usable or wanted)."""
    from .results import event_summary

    event_store.update_job(job_id, run_id=run["run_id"], roi_id=run["roi_id"], progress=0.93, message="Preparing results")
    rd = storage.run_dir(job_id, create=True)
    storage.write_json(rd / "grid.json", storage.grid_to_dict(run["grid"]))
    p, g = run["params"], run["params"]["geometry"]
    det = detector_layers(rd, run)
    events = [event_store.get_change_event(e["event_id"]) or e for e in run["events"]]
    (rd / "exports" / "events.geojson").write_text(json.dumps(event_store.events_to_geojson(events), default=str), encoding="utf-8")
    storage.write_json(rd / "manifest.json", {
        "kind": "radar", "investigation_id": job_id, "run_id": run["run_id"], "roi_id": run["roi_id"], "software": f"GeoPulse {__version__}", "data_origin": "live", "params": p, "note": note,
        "roi": {"name": p["roi_name"], "geometry": g, "area_km2": round(area_km2(g), 4), "bbox": list(roi_bounds(g))}, "detectors": det,
        "events": [event_summary(e) for e in events], "exports": [{"key": f.name, "file": f.name, "bytes": f.stat().st_size} for f in sorted((rd / "exports").iterdir())],
        "limits": ["Radar shows that the surface became rougher, smoother, wetter or drier. It does not show what was built or removed.", "The detection threshold is fixed at 3 dB; field edges, ships and wet soil can also reach it."]})
    after_events(run["run_id"], run["events"])
    return {"message": "Radar analysis complete"}


def after_events(run_id: str, events: list[dict]) -> None:
    """Make new facts searchable. A failure here must not fail the analysis; the nightly index job repairs it."""
    try:
        ids = [e["event_id"] for e in events]
        for i in range(0, len(ids), 500):
            past = event_store._histories(ids[i:i + 500])
            rag.index_events([ev | {"history": past.get(k, [])} for k, ev in event_store.get_change_events(ids[i:i + 500]).items()])
        run = event_store.get_run(run_id)
        if run:
            rag.index_run(run)
    except Exception:
        log.exception("Search index update failed for run %s", run_id)


# ---------------------------------------------------------------- large areas

def enough_disk() -> None:
    """Stops a scan before it fills the disk, which would also stop the database."""
    free = shutil.disk_usage(storage.base_dir()).free / 1e9
    if free < MIN_FREE_GB:
        raise DiskFull(f"Only {free:.1f} GB of disk space is free.")


def keep_changes(job_id: str, run: dict, note: str | None = None) -> None:
    """A part of a town scan keeps its changes, which are in the database, and a short record. Its maps and pictures would take hundreds of MB."""
    p = run["params"]
    storage.write_json(storage.run_dir(job_id) / "manifest.json", {"kind": "scan_part", "investigation_id": job_id, "run_id": run["run_id"], "roi_id": run["roi_id"], "software": f"GeoPulse {__version__}", "params": p, "note": note,
                       "dates": [o.date for o in run.get("chosen") or []], "detections": len(run["detections"]), "events": [e["event_id"] for e in run["events"]]})
    after_events(run["run_id"], run["events"])


def large_area(runner, job_id: str, req: dict, progress):
    """Split the area into tiles and queue one normal investigation per tile; any worker can take a tile."""
    from .jobs import WAITING, new_investigation_id

    base = req["analysis"] | ({"keep": req["keep"]} if req.get("keep") else {})
    plan = scan.plan(req["geometry"], date.fromisoformat(base["start"][:10]), date.fromisoformat(base["end"][:10]), base.get("detectors") or ["index"], req["tile_km"])
    if not plan["tiles"]:
        raise ValueError("This area has no land inside it.")
    enough_disk()
    missing, whole = plan.pop("missing"), len(plan["tiles"])
    plan.pop("missing_geometry")
    if req.get("only_missing"):
        if not missing:
            return {"message": "Every part of this area was scanned before"}
        plan["tiles"] = missing
        plan |= {"skipped": whole - len(missing), "area_km2": round(sum(t["area_km2"] for t in missing), 1)}
    rd = storage.run_dir(job_id, create=True)
    kids = []
    for i, t in enumerate(plan["tiles"], 1):
        cid = new_investigation_id()
        kids.append({"investigation_id": cid, "row": t["row"], "col": t["col"], "area_km2": t["area_km2"], "geometry": t["geometry"]})
        event_store.create_job(cid, "investigation", base | {"geometry": t["geometry"], "roi_name": f"{req['roi_name']} · tile {i}/{len(plan['tiles'])}"[:120]}, parent_id=job_id)
    storage.write_json(rd / "large_area.json", {k: v for k, v in plan.items() if k != "tiles"} | {"children": kids, "request": {k: v for k, v in req.items() if k != "analysis"}, "analysis": base})
    event_store.update_job(job_id, worker="children", progress=0.01, message=f"0 of {len(kids)} parts done")
    runner._wake.set()
    return WAITING


def large_area_progress(parent_id: str) -> None:
    kids = event_store.child_jobs(parent_id)
    parent = event_store.get_job(parent_id)
    if not kids or not parent or parent["status"] != "running":
        return
    ended = [k for k in kids if k["status"] not in ("queued", "running")]
    ok = [k for k in ended if k["status"] == "succeeded"]
    bad = len(ended) - len(ok)
    msg = f"{len(ended)} of {len(kids)} parts done" + (f", {bad} without a result" if bad else "")
    if len(ended) < len(kids):
        event_store.update_job(parent_id, progress=round(min(0.99, (len(ended) + sum(k["progress"] or 0 for k in kids if k["status"] == "running")) / len(kids)), 3), message=msg)
        return
    # A tile without a clear image is normal in a large area: the summary names every such tile and its reason.
    event_store.update_job(parent_id, status="succeeded" if ok else "failed", progress=1.0, message=msg, finished_at=_now(),
                           error=None if ok else {"code": "processing_failed", "message": "No part of the area could be scanned.", "hint": "Open the parts to see the reason for each.", "detail": msg})


def scan_progress(job: dict) -> dict | None:
    """Where a scan stands, counted from the stored parts, so it is the same after a restart. The time left comes from measured parts only."""
    from datetime import datetime

    kids = event_store.child_jobs(job["job_id"])
    if not kids:
        return None
    n = {s: sum(k["status"] == s for k in kids) for s in ("succeeded", "running", "queued", "failed", "interrupted", "cancelled")}
    km2 = {k["job_id"]: area_km2(k["params"]["geometry"]) if k["params"].get("geometry") else 0.0 for k in kids}
    at = lambda s: datetime.fromisoformat(s)
    done = sorted((k for k in kids if k["status"] == "succeeded" and k["started_at"] and k["finished_at"]), key=lambda k: k["finished_at"])
    took = [(at(k["finished_at"]) - at(k["started_at"])).total_seconds() for k in done]
    running = [k for k in kids if k["status"] == "running"]
    rate, source = None, None
    if done and (ground := sum(km2[k["job_id"]] for k in done[-8:])) > 0:
        rate, source = sum(took[-8:]) / ground, "this scan"
    else:
        rate = scan.seconds_per_km2(job["params"].get("analysis", {}).get("detectors") or ["index"], default=None)
        source = "earlier scans" if rate else None
    left = None
    if rate and job["status"] in ("queued", "running"):
        open_km2 = sum(km2[k["job_id"]] * (1 - (k["progress"] or 0) if k["status"] == "running" else 1) for k in kids if k["status"] in ("queued", "running"))
        side = max(1, len(running))      # parts that really are at work now, not the number that was configured
        left = round(open_km2 * rate / side)
    share = sum(km2[k["job_id"]] * (1 if k["status"] not in ("queued", "running") else (k["progress"] or 0) if k["status"] == "running" else 0) for k in kids) / max(sum(km2.values()), 1e-9)
    ends = [k["finished_at"] for k in kids if k["finished_at"]]
    begins = [k["started_at"] for k in kids if k["started_at"]]
    until = job["finished_at"] or _now()
    return {"total": len(kids), "completed": n["succeeded"], "running": n["running"], "waiting": n["queued"], "failed": n["failed"] + n["interrupted"], "cancelled": n["cancelled"],
            "retrying": sum(k["status"] == "queued" and (k["attempts"] or 0) > 0 for k in kids), "percent": round(100 * min(1.0, share), 1),
            "stages": [{"part": kids.index(k) + 1, "stage": k["message"], "percent": round(100 * (k["progress"] or 0)), "started_at": k["started_at"]} for k in running],
            "updated_at": max([job["updated_at"], *(k["updated_at"] for k in kids if k["updated_at"]), *ends]), "elapsed_s": round(max(0.0, (at(until) - at(min(begins))).total_seconds())) if begins else 0,
            "seconds_left": left, "estimate_from": source, "seconds_per_part": round(sum(took) / len(took), 1) if took else None}


def large_area_summary(job_id: str) -> dict:
    d = storage.read_json(storage.run_dir(job_id) / "large_area.json")
    jobs = {k["job_id"]: k for k in event_store.child_jobs(job_id)}
    tot = {"events_created": 0, "events_updated": 0, "detections": 0}
    analysed = 0.0
    for t in d["children"]:
        j = jobs.get(t["investigation_id"])
        t |= {"status": j["status"] if j else "missing", "message": j["message"] if j else None, "reason": (j["error"] or {}).get("detail") if j and j["error"] else None}
        run = event_store.get_run(j["run_id"]) if j and j["run_id"] else None
        if run and t["status"] == "succeeded":
            analysed += t["area_km2"]
            t["summary"] = {k: run["summary"].get(k, 0) for k in tot}
            for k in tot:
                tot[k] += run["summary"].get(k) or 0
    return d | {"totals": tot, "analysed_km2": round(analysed, 1), "coverage_pct": round(100 * analysed / max(d["area_km2"], 1e-9), 1)}


# ---------------------------------------------------------------- prediction for upcoming years

LIKE_RAMP = lambda hi: [(0.0, (255, 255, 204, 0)), (0.15 * hi, (255, 237, 160, 70)), (0.5 * hi, (253, 141, 60, 170)), (hi, (177, 0, 38, 230))]  # noqa: E731


def prediction(runner, job_id: str, req: dict, progress) -> dict:
    from terramind.growth_job import predict

    from .results import _write_layer

    out = predict(req["geometry"], tuple(req["horizons"]), say=progress)
    rd = storage.run_dir(job_id, create=True)
    L, grid, res = out["layers"], out["grid"], out["result"]
    progress("Drawing the maps", 0.92)

    def flat(mask, rgba):
        a = np.zeros((*mask.shape, 4), np.uint8)
        a[mask] = rgba
        return a
    layers = {"built_now": _write_layer(rd, "built_now", flat(L["built_now"], (70, 70, 80, 200)), grid)}
    for h in res["horizons"]:
        k = h["years_ahead"]
        like = L[f"likelihood_{k}"]
        hi = float(np.nanpercentile(like[np.isfinite(like)], 99)) if np.isfinite(like).any() else 1.0
        h["layers"] = {"likelihood": _write_layer(rd, f"likelihood_{k}", ramp(like, L["roi"] & ~L["built_now"] & ~L["water"], LIKE_RAMP(max(hi, 1e-3))), grid),
                       "new_built": _write_layer(rd, f"new_built_{k}", flat(L[f"new_{k}"], (200, 0, 60, 235)), grid), "likelihood_top": round(hi, 4)}
        (rd / "exports" / f"likelihood_{h['year']}.tif").write_bytes(geotiff_bytes(like, grid, nodata=float("nan")))
        (rd / "exports" / f"predicted_new_built_{h['year']}.tif").write_bytes(geotiff_bytes(L[f"new_{k}"].astype(np.uint8), grid, nodata=255))
    g = req["geometry"]
    m = {"kind": "prediction", "prediction_id": job_id, "software": f"GeoPulse {__version__}", "created_at": _now(), "roi": {"name": req["roi_name"], "geometry": g, "area_km2": round(area_km2(g), 3), "bbox": list(roi_bounds(g))},
         "layers": layers, **res}
    (rd / "exports" / "prediction.json").write_text(json.dumps(m, default=str, indent=1), encoding="utf-8")
    m["exports"] = [{"key": f.name, "file": f.name, "bytes": f.stat().st_size} for f in sorted((rd / "exports").iterdir())]
    storage.write_json(rd / "manifest.json", m)
    if res["status"] == "ok":
        text = (f"Built-up land in '{req['roi_name']}' was {res['history'][0]['built_ha']} ha in {res['history'][0]['year']} and {res['history'][-1]['built_ha']} ha in {res['history'][-1]['year']} on the yearly land-cover maps. "
                + " ".join(f"Prediction for {h['year']}: {h['built_ha']} ha, 80 % range {h['low_ha']} to {h['high_ha']} ha; most of the predicted growth is in the sector {h['sectors'][0]['sector']}." for h in res["horizons"]))
        rag.put("prediction", job_id, f"Prediction of built-up land for {req['roi_name']}", text, f"GeoPulse prediction {job_id}", bbox=roi_bounds(g), start=f"{res['history'][0]['year']}-01-01", end=f"{res['horizons'][-1]['year']}-12-31")
    return {"message": "Prediction complete" if res["status"] == "ok" else f"No prediction: {res['reason']}"}


# ---------------------------------------------------------------- monitoring

def monitor(runner, job_id: str, req: dict, progress) -> dict:
    from terramind.workflow import InvestigationParams

    from .jobs import new_investigation_id
    from .results import build_outputs

    def analyse(m: dict, chosen: list) -> dict:
        from datetime import date

        from terramind.workflow import run_investigation

        p = m["params"]
        inv = new_investigation_id()
        areq = {"roi_name": m["name"], "geometry": m["geometry"], "start": chosen[0].date, "end": max(chosen[-1].date, chosen[0].date), "sensor": p["sensor"], "max_cloud": p["max_cloud"], "strategy": "all",
                "max_observations": len(chosen), "season_months": [], "index": p["index"], "extra_indices": [i for i in ("ndbi", "mndwi") if i != p["index"]], "threshold": p["threshold"], "resolution_m": p.get("resolution_m"),
                "pair_mode": "consecutive", "min_pixels": p["min_pixels"], "min_clear_fraction": p["min_clear_fraction"], "max_grid_dimension": p["max_grid_dimension"], "detectors": p["detectors"], "monitor_id": m["monitor_id"]}
        params = InvestigationParams(**{k: v for k, v in areq.items() if k not in ("start", "end", "monitor_id")}, start=date.fromisoformat(areq["start"]), end=date.fromisoformat(areq["end"]))
        found = {"observations": chosen, "catalogue_count": len(chosen), "sensor": p["sensor"], "removed": [], "truncated": False, "gaps_quarter": []}
        run = run_investigation(params, discovered=found, selected_ids=[o.item_id for o in chosen], progress=progress, item_loader=runner.item_loader, same_day_loader=runner.same_day_loader, sar_catalog=runner.sar_catalog)
        event_store.create_job(inv, "investigation", areq, created_by="monitoring", status="running")
        event_store.update_job(inv, run_id=run["run_id"], roi_id=run["roi_id"], message="Started by monitoring")
        build_outputs(inv, run, data_origin="test" if runner.item_loader else "live")
        event_store.update_job(inv, status="succeeded", progress=1.0, message="Analysis complete (started by monitoring)", finished_at=_now())
        after_events(run["run_id"], run["events"])
        a = run["association"]
        return {"detections": len(run["detections"]), "events_created": len(a["created"]), "events_updated": len(a["updated"]), "created_ids": a["created"], "updated_ids": a["updated"], "investigation_id": inv}

    def follow_up(m: dict, alert: dict, rules: dict) -> list[str]:
        from datetime import date

        from terramind import intelligence, llm

        said, owner = [], m.get("created_by")
        best = intelligence.describe(alert["events"][0]) or {}
        if rules.get("investigate_from") is not None and best.get("priority", 0) >= rules["investigate_from"]:
            if llm.status()["language"]["ready"]:
                jid, q = "AGNT-" + uuid.uuid4().hex[:10].upper(), "What happened here, how did it develop, and how sure is it?"
                rid = new_report("agent", f"{m['name']}: {best['name']}", q, jid, owner, best["event_id"])
                event_store.create_job(jid, "agent", {"question": q, "geometry": None, "event_id": best["event_id"], "max_steps": 8, "report_id": rid}, created_by=owner)
                said.append(f"Started an investigation of {best['event_id']}, because its priority of {best['priority']:.0f} reaches your limit of {rules['investigate_from']:.0f}.")
            else:
                said.append("The automatic investigation was not started, because the AI model is not running.")
        if rules.get("report"):
            jid = "ARPT-" + uuid.uuid4().hex[:10].upper()
            rid = new_report("area", f"{m['name']}: area report", f"Report on {m['name']} after a check with changes", jid, owner)
            event_store.create_job(jid, "area_report", {"roi_name": m["name"], "geometry": m["geometry"], "start": f"{date.today().year - 1}-01-01", "end": None, "families": None, "report_id": rid}, created_by=owner)
            said.append("Started an area report. It appears under Reports.")
        runner._wake.set()
        return said

    monitoring.run_check(req["monitor_id"], req["monitor_run_id"], analyse, catalog=getattr(runner, "optical_catalog", None), follow_up=follow_up)
    return {"message": "Monitoring check complete"}


# ---------------------------------------------------------------- AI jobs

def explain(runner, job_id: str, req: dict, progress) -> dict:
    from terramind.explain import explain_event

    progress("Collecting evidence and writing the explanation", 0.2)
    explain_event(req["event_id"])
    return {"message": "Explanation ready"}


def event_forecast(runner, job_id: str, req: dict, progress) -> dict:
    from terramind.event_history import extend_history

    f = extend_history(req["event_id"], say=progress)
    ev = event_store.get_change_event(req["event_id"])
    if ev:
        rag.index_event(ev)
    return {"message": "Forecast ready" if f["status"] == "ok" else f"No forecast: {f['reason']}"}


def area_check(runner, job_id: str, req: dict, progress) -> dict:
    """Whether the changes of an area lasted, from five years of monthly images."""
    from terramind import area_history

    got = area_history.check_area(req["roi_id"], catalog=getattr(runner, "optical_catalog", None), item_loader=runner.item_loader, same_day_loader=runner.same_day_loader, say=progress)
    return {"message": area_history.summary(got), "roi_id": req["roi_id"]}


def follow_with_area_check(run: dict, user: str | None) -> None:
    """Queues the five-year check behind all other work. Switched off with GEOPULSE_AREA_CHECK=0."""
    from terramind import area_history

    if os.environ.get("GEOPULSE_AREA_CHECK", "1") == "0" or not run.get("roi_id") or not area_history.due(run["params"], run["events"]):
        return
    event_store.create_job("AREA-" + uuid.uuid4().hex[:10].upper(), "area_check", {"roi_id": run["roi_id"], "roi_name": run["params"]["roi_name"]}, created_by=user)


def save_report(report_id: str, **f) -> None:
    f = {("doc_json" if k == "doc" else k): (json.dumps(v, default=str) if k == "doc" else v) for k, v in f.items()} | {"updated_at": _now()}
    with event_store._connect() as c:
        c.execute(f"UPDATE gp_reports SET {', '.join(k + '=?' for k in f)} WHERE report_id=?", (*f.values(), report_id))


def new_report(kind: str, title: str, question: str, job_id: str, user: str | None, ref_id: str | None = None) -> str:
    rid = "REP-" + uuid.uuid4().hex[:10].upper()
    with event_store._connect() as c:
        c.execute("INSERT INTO gp_reports(report_id, kind, ref_id, title, status, question, job_id, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (rid, kind, ref_id, title, "running", question, job_id, user, _now(), _now()))
    return rid


def stored_prediction(geometry: dict) -> dict | None:
    """The newest finished prediction that covers an area."""
    from terramind.area_report import predictions_for

    for j in predictions_for(geometry):
        p = storage.run_dir(j["job_id"]) / "manifest.json"
        r = storage.read_json(p) if p.exists() else None
        if r and r.get("status") == "ok" and r.get("horizons"):
            return r
    return None


def agent(runner, job_id: str, req: dict, progress) -> dict:
    from terramind.investigator import Investigation

    doc = Investigation(req["question"], req.get("geometry"), req.get("event_id"), name=req.get("name"), prediction=stored_prediction, say=progress,
                        partial=lambda d: save_report(req["report_id"], doc=d)).run(req.get("max_steps", 8))
    save_report(req["report_id"], status="succeeded", doc=doc)
    return {"message": "Investigation report ready"}


def ask(runner, job_id: str, req: dict, progress) -> dict:
    """A question to the evidence search. What is finished can be read at once, and the answer stays when the person leaves the page."""
    rid = req["report_id"]
    progress("Searching the stored records", 0.05)

    def part(got: dict) -> None:
        n = sum(len(got.get(k) or []) for k in ("observations", "predictions", "interpretations"))
        progress(f"Writing: {n} checked statement{'' if n == 1 else 's'} so far" if n else f"Reading {len(got['evidence'])} records that fit", min(0.3 + 0.15 * n, 0.95))     # raises when it was cancelled
        save_report(rid, doc=got | {"partial": True})
    doc = rag.ask(req["question"], bbox=req.get("bbox"), start=req.get("start"), end=req.get("end"), partial=part)
    save_report(rid, status="succeeded", doc=doc)
    return {"message": "Answer ready"}


def area_report(runner, job_id: str, req: dict, progress) -> dict:
    from terramind import area_report as R

    def prediction_result(pid: str) -> dict | None:
        p = storage.run_dir(pid) / "manifest.json"
        return storage.read_json(p) if p.exists() else None
    progress("Collecting the stored results", 0.05)
    kind = req.get("type") or "short"
    if kind == "short":
        d = R.collect(req["roi_name"], req["geometry"], req.get("start"), req.get("end"), req.get("families"), prediction=prediction_result)
        page, data = R.render(d, say=progress), R.to_json(d)
        summary = {"summary": d["summary"], "total": d["total"], "area_ha": d["area_ha"], "events": [e["event_id"] for e in d["events"]]}
    else:
        from terramind import research_report as Q

        d = Q.collect(kind, req["roi_name"], req["geometry"], req.get("start"), req.get("end"), req.get("families"), event_id=req.get("event_id"), prediction=prediction_result)
        if req.get("ai"):
            progress("The AI model writes the discussion", 0.1)
            d["ai"] = Q.discuss(d)
        page, data = Q.render(d, say=progress, discussion=d.get("ai")), Q.to_json(d)
        summary = {"summary": d["facts"], "total": d.get("events_found", 1), "area_ha": d["ground_ha"]["supported"] if d.get("places") else d.get("measured_ha"), "type": kind, "events": [req["event_id"]] if kind == "event" else [x["event_id"] for x in d.get("important", [])]}
    progress("Making the PDF", 0.92)
    out = storage.run_dir(job_id, create=True) / "exports"
    out.mkdir(exist_ok=True)
    (out / "report.html").write_text(page, encoding="utf-8")
    (out / "report.json").write_text(data, encoding="utf-8")
    pdf = R.pdf(page)
    if pdf:
        (out / "report.pdf").write_bytes(pdf)
    save_report(req["report_id"], status="succeeded", doc=summary | {"files": sorted(f.name for f in out.iterdir())})
    return {"message": "Report ready"}


def index(runner, job_id: str, req: dict, progress) -> dict:
    n = rag.index_all()
    return {"message": "Search index: " + ", ".join(f"{v} {k}" for k, v in n.items())}
