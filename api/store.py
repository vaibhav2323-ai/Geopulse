"""In-memory stores for catalogue searches and analysis runs (background jobs).

* Searches and completed runs live in memory, as they do in the original Streamlit session.
  An API restart loses them; events, ROIs and run summaries are persisted by the existing event_store.
* Completed runs are kept in an LRU cache (TERRAMIND_RUN_CACHE_SIZE, default 4). An evicted run
  answers with status "evicted" and must be re-run; it is never silently recomputed.
* Repeating the same run request while an identical job is queued or running returns the existing job
  (no duplicate execution, no duplicate event writes). A completed identical run is returned too unless
  the request sets `force`.
* Progress comes only from the progress callback of `workflow.run_investigation()`; nothing is estimated.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import traceback
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable


def fingerprint(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:20]


class LRU:
    def __init__(self, size: int):
        self.size = size
        self._d: OrderedDict[str, Any] = OrderedDict()
        self._lock = threading.Lock()
        self.evicted: list[str] = []

    def put(self, key: str, value: Any) -> list[str]:
        with self._lock:
            self._d[key] = value
            self._d.move_to_end(key)
            gone = []
            while len(self._d) > self.size:
                k, _ = self._d.popitem(last=False)
                gone.append(k)
            self.evicted.extend(gone)
            return gone

    def get(self, key: str) -> Any | None:
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                return self._d[key]
            return None

    def keys(self) -> list[str]:
        with self._lock:
            return list(self._d)


@dataclass
class Job:
    job_id: str
    kind: str
    key: str
    status: str = "queued"          # queued | running | completed | failed | evicted
    message: str = "Waiting to start"
    progress: float | None = None   # only values reported by the workflow; None until the first report
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    error: str | None = None
    summary: dict | None = None
    meta: dict = field(default_factory=dict)

    def public(self) -> dict:
        return {"job_id": self.job_id, "kind": self.kind, "status": self.status, "message": self.message,
                "progress": self.progress, "created_at": self.created_at, "started_at": self.started_at,
                "finished_at": self.finished_at, "error": self.error, "summary": self.summary, **self.meta}


class JobManager:
    def __init__(self, workers: int = 2, cache_size: int = 4):
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="tm-job")
        self.jobs: dict[str, Job] = {}
        self.results = LRU(cache_size)
        self._lock = threading.Lock()

    def submit(self, kind: str, key: str, fn: Callable[[Callable[[str, float], None]], Any], *, force: bool = False,
               summarize: Callable[[Any], dict] | None = None, meta: dict | None = None) -> tuple[Job, bool]:
        """Start `fn(progress)` in the background. Returns (job, created). Identical active jobs are reused."""
        with self._lock:
            for job in self.jobs.values():
                if job.kind == kind and job.key == key:
                    if job.status in ("queued", "running"):
                        return job, False
                    if job.status == "completed" and not force and self.results.get(job.job_id) is not None:
                        return job, False
            job = Job(job_id=f"{kind[:3].upper()}-{uuid.uuid4().hex[:10].upper()}", kind=kind, key=key, meta=meta or {})
            self.jobs[job.job_id] = job

        def progress(msg: str, frac: float) -> None:
            job.message = msg
            try:
                job.progress = max(0.0, min(1.0, float(frac)))
            except (TypeError, ValueError):
                pass

        def run() -> None:
            job.status, job.started_at, job.message = "running", time.time(), "Started"
            try:
                result = fn(progress)
                job.summary = summarize(result) if summarize else None
                for gone in self.results.put(job.job_id, result):
                    if gone in self.jobs:
                        self.jobs[gone].status = "evicted"
                        self.jobs[gone].message = ("Removed from memory to make room for newer runs. "
                                                   "Results are not kept after eviction; run the analysis again.")
                job.status, job.message = "completed", job.message or "Done"
            except Exception as exc:  # reported to the client, never swallowed
                job.status, job.error = "failed", f"{type(exc).__name__}: {exc}"
                job.message = "Failed"
                job.meta["traceback_tail"] = traceback.format_exc(limit=3)[-1500:]
            finally:
                job.finished_at = time.time()

        self.pool.submit(run)
        return job, True

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def result(self, job_id: str) -> Any | None:
        return self.results.get(job_id)
