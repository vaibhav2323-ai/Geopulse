"""Background worker: runs queued jobs and starts due monitoring checks.

    python -m terramind_api.worker            one process, TERRAMIND_JOB_WORKERS threads, plus the monitoring scheduler

Several workers may run beside each other on the same data folder; database claims keep every job and check unique."""
from __future__ import annotations

import logging
import os
import signal
import threading
import time

from terramind import automation, event_store, lifecycle, llm, monitoring, projects, rag, sites, vitals

log = logging.getLogger("terramind.worker")
logging.getLogger("fontTools").setLevel(logging.WARNING)
WATCH_SECONDS = 120          # two checks in a row see a problem before somebody is told
STATE: dict = {"last_tick": None, "started_checks": 0}


def scheduler_loop(stop: threading.Event, wake=None, every_s: float | None = None) -> None:
    every_s = every_s or float(os.environ.get("GEOPULSE_SCHEDULER_SECONDS", "30"))
    watched = time.time()
    tidied = time.time()        # not in the first hour: a server that starts with a wrong clock or the wrong folder should not begin by removing things
    while not stop.is_set():
        try:
            ids = []
            for pid in projects.scopes():
                try:
                    with projects.use(pid):
                        ids += _check()
                except Exception:       # one damaged project must not stop the checks of the others
                    log.exception("Scheduled checks of project %s failed", pid or "shared")
            now = monitoring._now()
            STATE.update(last_tick=now, started_checks=STATE["started_checks"] + len(ids))
            with event_store._connect_main() as c:
                c.execute("INSERT INTO tm_meta(key, value) VALUES ('scheduler_heartbeat', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (now,))
            if time.time() - watched > WATCH_SECONDS:
                watched = time.time()
                from .platform import watch

                for text in watch():
                    log.warning("Told the administrators: %s", text)
            if time.time() - tidied > 3600:
                tidied = time.time()
                lifecycle.tidy()
            if ids:
                log.info("Started %s monitoring check(s): %s", len(ids), ", ".join(ids))
                if wake:
                    wake.set()
        except Exception:
            log.exception("The monitoring scheduler failed once and goes on")
        stop.wait(every_s)


def _check() -> list[str]:
    ids = monitoring.tick()
    if automation.due():
        for s in automation.refresh()["new_unusual"]:
            monitoring.notify({"monitor_id": None, "created_by": None}, "unusual", s["title"], s["why"], "/monitoring/?tab=suggestions")
    return ids


def index_loop(stop: threading.Event, every_s: float = 10) -> None:
    """Gives new records their meaning vector in the background, so that no analysis waits for the search index. One process at a time."""
    me = f"{os.getpid()}-{threading.get_ident()}"
    noted: set = set()
    while not stop.is_set():
        n, mine = 0, 0
        try:
            now = time.time()
            with event_store._connect_main() as c:
                mine = c.execute("INSERT INTO tm_meta(key, value) VALUES ('index_lease', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value "
                                 "WHERE CAST(substr(tm_meta.value, 1, 10) AS REAL) < ? OR tm_meta.value LIKE ?", (f"{now + 120:.0f} {me}", now, f"% {me}")).rowcount
            for pid in projects.scopes() if mine else ():
                with projects.use(pid):
                    if pid not in noted:
                        noted.add(pid)
                        rag.index_knowledge()   # method notes are searchable from the first question on
                    sites.settle()          # after an update of GeoPulse, and for changes by other ways than an analysis
                    n += rag.embed_missing(limit=16) if not llm.writing() else 0
        except Exception:
            log.exception("The search index update failed once and goes on")
        stop.wait(0.2 if n else 30 if rag.offline else 3 if mine else every_s)


def main() -> None:
    from .main import _configure_db
    from . import storage
    from .jobs import RUNNER

    _configure_db()
    storage.SCENES.max_runs = 0   # only the web process shows images again, so the worker does not keep them in memory
    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: stop.set())
    RUNNER.start()
    threading.Thread(target=index_loop, args=(stop,), daemon=True).start()
    told = threading.Thread(target=vitals.loop, args=(stop, RUNNER.name, "worker", lambda: len(RUNNER.active)), daemon=True)
    told.start()
    log.info("Worker %s started with %s thread(s)", RUNNER.name, RUNNER.workers)
    scheduler_loop(stop, RUNNER._wake)
    RUNNER.stop(wait=float(os.environ.get("GEOPULSE_STOP_SECONDS", "45")))
    told.join(3)


if __name__ == "__main__":
    main()
