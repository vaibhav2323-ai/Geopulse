"""What the administrator's health page shows: every server and worker reports itself, and what it did, once a minute.

Each process counts in memory (`note`, `timed`) and writes one row per minute and kind of work into `gp_load`, and its own state
(processor, memory, disk, running jobs) into `gp_workers`. So the page also sees the processes of other machines, and still knows
yesterday after a restart. Nothing leaves the server."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import shutil
import socket
import threading
import time
from typing import Any, Callable

from . import event_store

log = logging.getLogger("terramind.vitals")
EVERY_S = 30            # a process reports this often; after three missing reports it counts as gone
KEEP_DAYS = 30
KINDS = {"request": "Requests", "image search": "Image search", "image read": "Image reading", "radar read": "Radar reading", "language": "Language model", "hosted language": "Hosted language model", "embedding": "Search model"}
STARTED = datetime.now(timezone.utc).isoformat(timespec="seconds")

_lock = threading.Lock()
_now: dict[tuple[str, str], list] = {}      # (minute, kind) -> [errors, times]


def _iso(d: datetime) -> str:
    return d.isoformat(timespec="seconds")


def note(kind: str, ms: float, ok: bool = True) -> None:
    minute = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    with _lock:
        x = _now.setdefault((minute, kind), [0, []])
        x[0] += not ok
        x[1].append(ms)


@contextmanager
def timed(kind: str, expected: tuple = (), only: tuple = (Exception,)):
    """Times one piece of work. An exception counts as an error when it is one of `only` and not one of `expected`."""
    t, ok = time.perf_counter(), False
    try:
        yield
        ok = True
    except Exception as exc:
        ok = isinstance(exc, expected) or not isinstance(exc, only)
        raise
    finally:
        note(kind, 1000 * (time.perf_counter() - t), ok)


# ---------------------------------------------------------------- the machine

def _read(path: str) -> str:
    try:
        return Path(path).read_text()
    except OSError:
        return ""


class _Cpu:
    """Share of the processors in use since the last look: the whole machine, and this process."""

    def __init__(self):
        self.last = self._look()

    @staticmethod
    def _look() -> tuple[float, float, float, float]:
        v = [float(x) for x in _read("/proc/stat").split("\n", 1)[0].split()[1:9]] or [0.0] * 8
        return sum(v), v[3] + v[4], time.process_time(), time.time()

    def __call__(self) -> tuple[float | None, float]:
        total0, idle0, own0, at0 = self.last
        total, idle, own, at = self.last = self._look()
        return (round(100 * (1 - (idle - idle0) / (total - total0)), 1) if total > total0 else None), round(100 * (own - own0) / max(at - at0, 1e-3) / (os.cpu_count() or 1), 1)


def memory() -> dict[str, float | None]:
    """MB. Inside a container with a limit, the limit counts."""
    info = {k: int(v.split()[0]) / 1024 for k, v in (x.split(":", 1) for x in _read("/proc/meminfo").splitlines() if x)}
    total, free = info.get("MemTotal"), info.get("MemAvailable")
    limit, used = _read("/sys/fs/cgroup/memory.max").strip(), _read("/sys/fs/cgroup/memory.current").strip()
    if limit.isdigit() and used.isdigit() and total and int(limit) / 2**20 < total:
        cache = next((int(x.split()[1]) for x in _read("/sys/fs/cgroup/memory.stat").splitlines() if x.startswith("inactive_file ")), 0)
        total = int(limit) / 2**20
        free = total - (int(used) - cache) / 2**20
    rss = next((int(x.split()[1]) / 1024 for x in _read("/proc/self/status").splitlines() if x.startswith("VmRSS")), None)
    return {"total_mb": total and round(total), "free_mb": free and round(free), "own_mb": rss and round(rss)}


# ---------------------------------------------------------------- reporting

def report(name: str, role: str, cpu: _Cpu, active: Callable[[], int] | None = None, *, everything: bool = False) -> None:
    """Writes this process and the finished minutes of its counters."""
    from . import __version__

    now = datetime.now(timezone.utc)
    this = now.strftime("%Y-%m-%dT%H:%M")
    with _lock:
        done = {k: _now.pop(k) for k in list(_now) if everything or k[0] != this}
    machine, own = cpu()
    d = shutil.disk_usage(event_store.DB_PATH.parent)
    doc = {"host": socket.gethostname(), "version": __version__, "cores": os.cpu_count(), "cpu_pct": machine, "own_cpu_pct": own, **memory(),
           "disk_free_gb": round(d.free / 1e9, 1), "disk_used_pct": round(100 * d.used / d.total, 1), "running": active() if active else 0}
    with event_store._connect_side() as c:
        c.execute("INSERT INTO gp_workers(name, role, started_at, heartbeat_at, doc_json) VALUES (?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET heartbeat_at=excluded.heartbeat_at, doc_json=excluded.doc_json",
                  (name, role, STARTED, _iso(now), json.dumps(doc)))
        for (minute, kind), (errors, ms) in done.items():
            ms.sort()
            c.execute("INSERT INTO gp_load(minute, server, kind, n, errors, ms_sum, ms_p95) VALUES (?,?,?,?,?,?,?) ON CONFLICT(minute, server, kind) DO UPDATE SET "
                      "n=gp_load.n+excluded.n, errors=gp_load.errors+excluded.errors, ms_sum=gp_load.ms_sum+excluded.ms_sum, ms_p95=excluded.ms_p95",
                      (minute, name, kind, len(ms), errors, round(sum(ms), 1), round(ms[int(len(ms) * 0.95)], 1)))
        if now.minute == 0:
            c.execute("DELETE FROM gp_load WHERE minute < ?", ((now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H:%M"),))
            c.execute("DELETE FROM gp_workers WHERE heartbeat_at < ?", (_iso(now - timedelta(days=1)),))


def loop(stop: threading.Event, name: str, role: str, active: Callable[[], int] | None = None) -> None:
    cpu = _Cpu()
    while True:
        last = stop.wait(EVERY_S if cpu.__dict__.get("told") else 1)
        cpu.told = True
        try:
            report(name, role, cpu, active, everything=last)
            if last:            # a process that was stopped on purpose is not a missing one
                with event_store._connect_side() as c:
                    c.execute("DELETE FROM gp_workers WHERE name=?", (name,))
        except Exception:
            log.exception("The health report failed once and goes on")
        if last:
            return


# ---------------------------------------------------------------- reading

def machines() -> list[dict[str, Any]]:
    with event_store._connect_side() as c:
        rows = c.execute("SELECT * FROM gp_workers ORDER BY role, started_at").fetchall()
    now = datetime.now(timezone.utc)
    return [{"name": r["name"], "role": r["role"], "started_at": r["started_at"], "heartbeat_at": r["heartbeat_at"],
             "alive": (now - datetime.fromisoformat(r["heartbeat_at"])).total_seconds() < 3 * EVERY_S + 5} | json.loads(r["doc_json"]) for r in rows]


def load(hours: int = 24) -> dict[str, list[dict[str, Any]]]:
    """Per kind of work and hour: how many, how many failed, the mean time, and the slowest minute's 95 % value."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")
    with event_store._connect_side() as c:
        rows = c.execute("SELECT kind, substr(minute, 1, 13) h, SUM(n) n, SUM(errors) errors, SUM(ms_sum) ms, MAX(ms_p95) worst FROM gp_load WHERE minute >= ? GROUP BY kind, substr(minute, 1, 13) ORDER BY h", (since,)).fetchall()
    out: dict[str, list] = {}
    for r in rows:
        out.setdefault(r["kind"], []).append({"hour": r["h"] + ":00:00+00:00", "n": r["n"], "errors": r["errors"], "mean_ms": round(r["ms"] / r["n"], 1), "worst_p95_ms": r["worst"]})
    return out


# Where a failure comes from decides who can do something about it.
SOURCES = {
    "application": ("GeoPulse itself", "An error in the program. Send the reference number and the time to the developer."),
    "service": ("An outside service", "The satellite archive or another service on the internet did not answer. GeoPulse tries again by itself."),
    "ai": ("The AI models", "Analyses work without them. Check that the two model containers are running."),
    "data": ("The satellite images", "No usable images for the area or period, mostly because of clouds. Another period or radar can help."),
    "processing": ("An analysis", "A calculation stopped. Run it again; if it stops again, look at its log."),
    "input": ("The settings", "The request asked for something that is not possible. Nothing is broken."),
}
_CODE = {"disk_full": "processing", "provider_unreachable": "service", "authentication": "service", "ai_offline": "ai", "insufficient_observations": "data", "insufficient_clear_imagery": "data", "no_observations": "data",
         "landcover_unavailable": "data", "source_mismatch": "data", "invalid_input": "input", "busy": "input", "unsupported_provider": "input", "not_found": "input"}


def source_of(code: str | None) -> str:
    return _CODE.get(code or "", "processing")


def failures(days: int = 7) -> dict[str, Any]:
    """Failed jobs of all projects and unexpected errors of the program, by where they come from. Contents of private projects are not shown, only kind, time and reason."""
    from . import projects

    since = _iso(datetime.now(timezone.utc) - timedelta(days=days))
    rows = []
    for pid in projects.scopes():
        with projects.use(pid), event_store._connect() as c:
            for r in c.execute("SELECT job_id, kind, finished_at, error_json FROM tm_jobs WHERE status='failed' AND finished_at > ? ORDER BY finished_at DESC LIMIT 200", (since,)):
                e = json.loads(r["error_json"] or "{}")
                rows.append({"at": r["finished_at"], "source": source_of(e.get("code")), "what": r["kind"], "reference": r["job_id"], "message": e.get("message") or "", "private": pid is not None})
    with event_store._connect_main() as c:
        for r in c.execute("SELECT at, request_id, method, path, kind, detail FROM gp_errors WHERE at > ? ORDER BY id DESC LIMIT 200", (since,)):
            rows.append({"at": r["at"], "source": "application", "what": f"{r['method']} {r['path']}", "reference": r["request_id"], "message": f"{r['kind']}: {r['detail']}", "private": False})
    rows.sort(key=lambda r: r["at"] or "", reverse=True)
    counts = {k: sum(r["source"] == k for r in rows) for k in SOURCES}
    return {"days": days, "sources": [{"key": k, "label": a, "advice": b, "count": counts[k]} for k, (a, b) in SOURCES.items()], "latest": rows[:50]}


# One small request to each outside service tells whether it can be reached from this server. No key is needed or sent.
SERVICES = {
    "Sentinel-2 search (Planetary Computer)": "https://planetarycomputer.microsoft.com/api/stac/v1",
    "Sentinel-2 images (AWS)": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/?list-type=2&max-keys=1",
    "Sentinel-1 radar images (AWS)": "https://sentinel-s1-l1c.s3.amazonaws.com/?list-type=2&max-keys=1",
    "Copernicus Data Space search": "https://stac.dataspace.copernicus.eu/v1",
}


def services() -> list[dict[str, Any]]:
    from concurrent.futures import ThreadPoolExecutor

    import requests

    def ask(x):
        t = time.perf_counter()
        try:
            r = requests.get(x[1], timeout=8)
            said = None if r.ok else f"answered with HTTP {r.status_code}"
        except requests.RequestException as e:
            said = "no answer within 8 seconds" if isinstance(e, requests.Timeout) else "not reachable from this server"
        return {"name": x[0], "ok": said is None, "ms": round(1000 * (time.perf_counter() - t)), "text": said}
    with ThreadPoolExecutor(len(SERVICES)) as pool:
        return list(pool.map(ask, SERVICES.items()))


def alerts(found: list[dict[str, str]], keep: dict[str, Any]) -> tuple[list[dict[str, str]], list[str], dict[str, Any]]:
    """Which problems to tell the administrators now, which are over, and what to remember. A problem is told once, and only when two checks in a row saw it, so a restart raises no alarm.
    Numbers in a sentence change all the time, so they don't make a new problem."""
    import re

    key = lambda p: re.sub(r"\d+(\.\d+)?", "#", p["text"])
    now = {key(p): p for p in found}
    told, seen = dict(keep.get("told", {})), set(keep.get("seen", []))
    new = [p for k, p in now.items() if k not in told and k in seen]
    over = [told.pop(k) for k in list(told) if k not in now and k not in seen]
    told |= {key(p): p["text"] for p in new}
    return new, over, {"told": told, "seen": sorted(now)}


def problems(ms: list[dict], work: dict[str, list[dict]], waiting: dict[str, Any], ai: dict, scheduler_alive: bool, database_ok: bool, database: dict | None = None) -> list[dict[str, str]]:
    """What needs attention now, worst first, as sentences."""
    out = []

    def add(level: str, source: str, text: str) -> None:
        out.append({"level": level, "source": source, "text": text})

    alive = [m for m in ms if m["alive"]]
    if database_ok is False:        # None: the first check has not finished yet
        add("bad", "application", "The check of the database found damage. Stop the server and restore the last backup.")
    if database and (database["waiting"] or database["open"] > 0.85 * database["most"]):
        add("warn", "application", f"PostgreSQL has {database['open']} of {database['most']} connections open, and {database['waiting']} request(s) of this server wait for one. Lower GEOPULSE_DATABASE_POOL or raise max_connections.")
    if not scheduler_alive:
        add("bad", "application", "The scheduler has not reported for three minutes, so monitoring checks do not start. Restart the worker.")
    if not any(m["role"] in ("worker", "both") for m in alive):
        add("bad", "processing", "No worker is running. New analyses wait until one starts.")
    back = {(m["host"], m["role"]) for m in alive}        # the same machine has started again
    for m in ms:
        if not m["alive"] and (m["host"], m["role"]) not in back:
            add("warn", "application", f"The {'worker' if m['role'] == 'worker' else 'server'} on {m['host']} stopped reporting. Its jobs go to another worker by themselves.")
    if waiting.get("oldest_minutes", 0) > 30:
        add("warn", "processing", f"{waiting['count']} job(s) wait, the oldest for {waiting['oldest_minutes']:.0f} minutes. Another worker would help.")
    for m in {m["host"]: m for m in alive}.values():
        if m["disk_used_pct"] >= 90 or m["disk_free_gb"] < 3:
            add("bad" if m["disk_free_gb"] < 1 else "warn", "application", f"{m['host']} has only {m['disk_free_gb']} GB of storage left.")
        if m["free_mb"] and m["total_mb"] and m["free_mb"] < 0.07 * m["total_mb"]:
            add("warn", "application", f"{m['host']} has only {m['free_mb']:.0f} MB of memory left.")
    if not ai.get("language", {}).get("ready"):
        add("warn", "ai", "The language model does not answer. Ask and Investigate use counted answers until it is back, and written explanations wait.")
    if not ai.get("embedding", {}).get("ready"):
        add("warn", "ai", "The search model does not answer. Search works with words only.")
    for kind, source in (("request", "application"), ("image search", "service"), ("image read", "service"), ("radar read", "service"), ("language", "ai")):
        last = (work.get(kind) or [])[-1:]
        if last and last[0]["errors"] >= 5 and last[0]["errors"] > 0.05 * last[0]["n"]:
            add("warn", source, f"{KINDS[kind]}: {last[0]['errors']} of {last[0]['n']} failed in the last hour with activity.")
    return sorted(out, key=lambda p: p["level"] != "bad")
