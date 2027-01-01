"""Background jobs.

Every job is a row in `tm_jobs`. Worker threads claim rows with one atomic UPDATE, so the same queue serves threads inside the API process
(default) and separate worker processes (`python -m terramind_api.worker`), on one machine or, with PostgreSQL, on several.

What happens when something goes wrong:
- A worker dies: its heartbeats stop and the job returns to the queue, three tries at most.
- A worker is told to stop: its jobs return to the queue at their next step, and this does not count as a try.
- The satellite archive or the AI model does not answer: the job waits 1, then 5 minutes and is tried again.
- A worker was away for long and its job went to another one: `event_store.JobLost` ends the old one before it stores anything."""
from __future__ import annotations

from datetime import date, datetime, timezone
import ctypes
import gc
import logging
import os
import socket
import threading
import time
import traceback
import uuid

from terramind import event_store, projects
from terramind.event_engine import AssociationConfig
from terramind.workflow import InvestigationParams, SourceMismatchError, clearest_season, run_investigation, run_radar_investigation, validate

from . import storage
from .errors import FRIENDLY, classify_exception
from .results import build_outputs

log = logging.getLogger("terramind.jobs")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_investigation_id() -> str:
    return "INV-" + uuid.uuid4().hex[:10].upper()


class JobCancelled(RuntimeError):
    pass


class Stopping(RuntimeError):
    """This worker shuts down; the job goes back to the queue."""


PASSING = {"provider_unreachable", "ai_offline", "database_away"}        # faults that usually go away by themselves


AI_KINDS = ["agent", "explain"]   # minutes of waiting for the language model; they have one slot of their own
ASK_KINDS = ["ask"]               # somebody sits in front of the screen: a question never waits behind an investigation. The model server has two slots


class JobRunner:
    def __init__(self, workers: int | None = None):
        self.workers = workers or int(os.environ.get("TERRAMIND_JOB_WORKERS", "1"))
        self.name = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:4]}"
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.active: dict[str, str | None] = {}        # job -> project
        self.embedded = os.environ.get("GEOPULSE_EMBEDDED_WORKER", "1") != "0"
        # Test hooks (synthetic offline loaders); None in production.
        self.item_loader = None
        self.same_day_loader = None
        self.landcover_catalog = None
        self.landcover_reader = None
        self.sar_catalog = None

    # ---------------------------------------------------------------- queue
    def start(self) -> None:
        with self._lock:
            self._threads = [t for t in self._threads if t.is_alive()]
            if self._threads and not self._stop.is_set():
                return
            few_heaps()
            self._stop = threading.Event()      # threads of an earlier start that are still ending keep their own signal, and nobody mistakes them for working ones
            self._threads = [threading.Thread(target=self._loop, args=(i,), name=f"geopulse-worker-{i}", daemon=True) for i in range(self.workers)]
            self._threads.append(threading.Thread(target=self._loop, args=(self.workers, AI_KINDS), name="geopulse-worker-ai", daemon=True))
            self._threads.append(threading.Thread(target=self._loop, args=(self.workers + 1, ASK_KINDS), name="geopulse-worker-ask", daemon=True))
            self._threads.append(threading.Thread(target=self._heartbeats, name="geopulse-heartbeat", daemon=True))
        for t in self._threads:
            t.start()

    def stop(self, wait: float = 0) -> None:
        """Takes no new jobs. Running ones get `wait` seconds to reach their next step, where they return to the queue; what is left then is returned here."""
        self._stop.set()
        self._wake.set()
        end = time.time() + wait
        while self.active and time.time() < end:
            time.sleep(0.2)
        for job_id, pid in list(self.active.items()):
            with projects.use(pid):
                if event_store.give_back(job_id, self.name, "The server was restarted; the job was queued again"):
                    log.warning("Job %s was returned to the queue", job_id)

    def submit(self, job_id: str, request: dict, *, sync: bool = False) -> None:
        if sync:
            event_store.update_job(job_id, status="running", worker=self.name)
            self._execute(event_store.get_job(job_id) | {"project_id": event_store.PROJECT.get()})
        elif self.embedded:
            self.start()
            self._wake.set()

    def _loop(self, i: int, kinds: list[str] | None = None) -> None:
        kinds = kinds or [k for k in HANDLERS if k not in AI_KINDS + ASK_KINDS]
        stop = self._stop
        while not stop.is_set():
            try:
                job = projects.claim_job(self.name, kinds)
            except Exception:  # e.g. the database is briefly locked: keep the worker alive
                log.exception("Could not read the job queue")
                job = None
            if job is None:
                self._wake.wait(2.0)
                self._wake.clear()
                continue
            self._execute(job)

    def _heartbeats(self) -> None:
        stop = self._stop
        while not stop.wait(min(20, event_store.STALE_SECONDS / 4)):
            try:
                projects.for_busy(lambda: (event_store.heartbeat(self.name), event_store.recover_stale_jobs()))
            except Exception:
                log.exception("Heartbeat failed")

    def progress(self, job_id: str, scale: float = 0.9, parent: str | None = None):
        last, stop = {"t": 0.0, "told": 0.0}, self._stop

        def cb(message: str, fraction: float) -> None:
            frac = max(last["t"], round(min(max(fraction, 0.0), 1.0) * scale, 3))
            last["t"] = frac
            if (event_store.get_job(job_id) or {}).get("status") == "cancelled":
                raise JobCancelled(job_id)
            if stop.is_set():
                raise Stopping(job_id)
            event_store.update_job(job_id, progress=frac, message=message)
            if parent and time.time() - last["told"] > 3:       # the bar of the whole scan moves while a part is at work
                last["told"] = time.time()
                handlers.large_area_progress(parent)
        return cb

    def _execute(self, job: dict) -> None:
        with projects.use(job["project_id"]), event_store.owning(job):
            self._run(job)

    def _run(self, job: dict) -> None:
        job_id, t0 = job["job_id"], time.time()
        with self._lock:
            self.active[job_id] = job.get("project_id")
        try:
            handler = HANDLERS[job["kind"]]
            fields = handler(self, job_id, job["params"], self.progress(job_id, 0.9 if job["kind"] == "investigation" else 1.0, job.get("parent_id")))
            if (event_store.get_job(job_id) or {}).get("status") == "cancelled":
                raise JobCancelled(job_id)
            if fields is not WAITING:
                event_store.update_job(job_id, **({"status": "succeeded", "progress": 1.0, "message": "Finished", "finished_at": _now()} | (fields or {})))
        except (JobCancelled, event_store.JobLost):
            log.info("Job %s was cancelled or belongs to another worker now", job_id)
        except Stopping:
            event_store.give_back(job_id, job["worker"], "The server was restarted; the job was queued again")
            log.info("Job %s returned to the queue, because this worker stops", job_id)
        except Exception as exc:  # every failure is recorded on the job, never lost
            code = classify_exception(exc)
            msg, hint = FRIENDLY.get(code, FRIENDLY["processing_failed"])
            log.exception("%s job %s failed", job["kind"], job_id)
            tries = job.get("attempts") or 0        # 0: started directly, without the queue
            if code in PASSING and 0 < tries < event_store.MAX_ATTEMPTS:
                wait = event_store.RETRY_AFTER[min(tries, len(event_store.RETRY_AFTER)) - 1]
                event_store.give_back(job_id, job["worker"], f"{msg} Next try in {max(1, wait // 60)} min ({tries} of {event_store.MAX_ATTEMPTS} done).", seconds=wait, used=True)
                return
            try:
                event_store.update_job(job_id, status="failed", message=msg, finished_at=_now(), error={
                    "code": code, "message": msg, "hint": hint, "detail": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc(limit=8)})
            except event_store.JobLost:
                return
            if job["params"].get("report_id"):
                handlers.save_report(job["params"]["report_id"], status="failed", doc={"error": msg})
        finally:
            with self._lock:
                self.active.pop(job_id, None)
            release_memory()
            log.info("Job %s (%s) ended after %.1f s", job_id, job["kind"], time.time() - t0)
            if job.get("parent_id"):
                handlers.large_area_progress(job["parent_id"])


def few_heaps() -> None:
    """Without Docker nobody sets MALLOC_ARENA_MAX. Then the C library keeps up to eight heaps per processor core, and each holds on to memory of finished image work."""
    if "MALLOC_ARENA_MAX" not in os.environ:
        try:
            ctypes.CDLL("libc.so.6").mallopt(-8, 2)     # -8 is M_ARENA_MAX
        except (OSError, AttributeError):   # not a glibc system
            pass


def release_memory() -> None:
    """Gives the memory of finished image work back to the system. Without this the C library keeps several GB for later use."""
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):   # not a glibc system
        pass


WAITING = object()   # a handler returns this when child jobs will finish the job later


def params_from_request(req: dict) -> InvestigationParams:
    return InvestigationParams(
        roi_name=req["roi_name"], geometry=req["geometry"], start=date.fromisoformat(req["start"]), end=date.fromisoformat(req["end"]),
        sensor=req["sensor"], max_cloud=req["max_cloud"], strategy=req["strategy"], max_observations=req["max_observations"],
        season_months=req.get("season_months") or [], index=req["index"], extra_indices=req.get("extra_indices") or [],
        threshold=req["threshold"], resolution_m=req.get("resolution_m"), pair_mode=req["pair_mode"],
        min_pixels=req["min_pixels"], min_clear_fraction=req["min_clear_fraction"],
        max_grid_dimension=req["max_grid_dimension"], max_roi_km2=req.get("max_roi_km2", 2500.0), detectors=req.get("detectors") or ["index"])


def run_investigation_job(runner: "JobRunner", job_id: str, req: dict, progress) -> dict:
    if req.get("analysis_type") == "landcover":
        from .landcover_job import run_landcover
        out = run_landcover(job_id, req, progress=progress, catalog=runner.landcover_catalog, reader=runner.landcover_reader)
        return {"roi_id": out["roi_id"], "message": "Land-cover comparison complete"}
    small = req.get("keep") == "changes"        # a part of a town scan
    handlers.enough_disk()
    params = params_from_request(req)
    if req.get("auto_season") and not params.season_months and not req.get("search_id") and params.detectors != ["sar"]:
        progress("Finding the clearest months of the year here", 0.02)
        params.season_months = clearest_season(params.geometry, params.end, sensor=params.sensor)
    assoc = AssociationConfig(**req["association"]) if req.get("association") else None
    if params.detectors == ["sar"]:
        errors = validate(params)
        if errors:
            raise ValueError(" ".join(errors))
        run = run_radar_investigation(params, assoc_cfg=assoc, progress=progress, sar_catalog=runner.sar_catalog)
        if small:
            handlers.keep_changes(job_id, run)
            return {"run_id": run["run_id"], "roi_id": run["roi_id"], "message": "Radar analysis complete"}
        return handlers.finish_radar(job_id, run)
    discovered = None
    if req.get("search_id"):
        discovered = storage.load_search(req["search_id"])
        if discovered is None:
            raise ValueError("The catalogue search referenced by this investigation has expired. Search again.")
        if discovered.get("sensor") and discovered["sensor"] != params.sensor:
            raise SourceMismatchError("The catalogue search used a different data source.")
    try:
        run = run_investigation(params, discovered=discovered, selected_ids=req.get("selected_ids") or None, persist=True, assoc_cfg=assoc,
                                progress=progress, item_loader=runner.item_loader, same_day_loader=runner.same_day_loader, sar_catalog=runner.sar_catalog, light=small)
    except RuntimeError as exc:
        # Too cloudy for optical images: radar still answers when it was requested, and the result says so.
        if "sar" not in params.detectors or classify_exception(exc) not in ("insufficient_observations", "insufficient_clear_imagery"):
            raise
        run = run_radar_investigation(params, assoc_cfg=assoc, progress=progress, sar_catalog=runner.sar_catalog)
        if small:
            handlers.keep_changes(job_id, run, note=f"No usable optical images: {exc}")
            return {"run_id": run["run_id"], "roi_id": run["roi_id"], "message": "Radar analysis complete"}
        return handlers.finish_radar(job_id, run, note=f"No usable optical images: {exc}")
    event_store.update_job(job_id, run_id=run["run_id"], roi_id=run["roi_id"], progress=0.92, message="Preparing results")
    origin = "test" if (runner.item_loader or runner.same_day_loader) else "live"
    if small:
        handlers.keep_changes(job_id, run)
    else:
        build_outputs(job_id, run, moderate_threshold=req.get("moderate_threshold"), palette=req.get("palette") or "", data_origin=origin,
                      progress=lambda m, f: event_store.update_job(job_id, message=m, progress=f))
        handlers.after_events(run["run_id"], run["events"])
    if origin == "live":
        handlers.follow_with_area_check(run, (event_store.get_job(job_id) or {}).get("created_by"))
    return {"message": "Analysis complete"}


from . import handlers  # noqa: E402  (handlers uses the names above)

HANDLERS = {"investigation": run_investigation_job, "large_area": handlers.large_area, "prediction": handlers.prediction, "monitor": handlers.monitor,
            "explain": handlers.explain, "event_forecast": handlers.event_forecast, "area_check": handlers.area_check, "agent": handlers.agent, "ask": handlers.ask, "area_report": handlers.area_report, "index": handlers.index}
RUNNER = JobRunner()
