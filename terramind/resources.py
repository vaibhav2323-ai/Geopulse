"""How much of this computer a scan may use.

    GEOPULSE_PROFILE     auto (default) | low | balanced | fast
    TERRAMIND_JOB_WORKERS, GEOPULSE_RADAR_READERS, GEOPULSE_IMAGE_READERS, GEOPULSE_CNN_THREADS     set one value by hand; they win over the profile

"auto" looks at the memory and the processor cores that this program may use, also inside a container. No profile changes what is looked for:
the same images are read at the same resolution, and only the number of things done at the same time differs. No graphics card is used."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import gc
import os
from pathlib import Path
import threading
from typing import Any

# parts of a scan at the same time, radar images and optical bands read at the same time over all parts, processor threads of the building network (0 = all)
# Reading waits for the network and needs little memory: with 3 and 4 readers a scan on 2 cores took 159 s, with 8 and 8 it took 120 s, at the same peak memory. 12 and 12 were not faster (docs/reports/V1_9_REPORT.md).
PROFILES: dict[str, dict[str, int]] = {
    "low": {"workers": 1, "radar_readers": 8, "image_readers": 8, "cnn_threads": 2},
    "balanced": {"workers": 2, "radar_readers": 12, "image_readers": 16, "cnn_threads": 0},
    "fast": {"workers": 3, "radar_readers": 12, "image_readers": 16, "cnn_threads": 0},
}
NEEDS = {"workers": "TERRAMIND_JOB_WORKERS", "radar_readers": "GEOPULSE_RADAR_READERS", "image_readers": "GEOPULSE_IMAGE_READERS", "cnn_threads": "GEOPULSE_CNN_THREADS"}


def memory_gb() -> float:
    """Memory of this computer, or of the container when it is smaller."""
    found = []
    try:
        found.append(int(next(x for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemTotal")).split()[1]) * 1024)
    except (OSError, StopIteration, ValueError):
        try:
            found.append(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
        except (ValueError, OSError, AttributeError):       # Windows
            pass
    for f in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            found.append(int(Path(f).read_text()))
        except (OSError, ValueError):
            continue
    return min(found) / 2**30 if found else 8.0


def cores() -> int:
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:
        return os.cpu_count() or 2


def choose(gb: float, n: int) -> str:
    """The language model on the same computer needs several GB of its own, so the limits leave room for it."""
    return "low" if gb < 7.5 or n < 4 else "fast" if gb >= 24 and n >= 8 else "balanced"


def current() -> dict[str, Any]:
    asked = os.environ.get("GEOPULSE_PROFILE", "auto").strip().lower()
    name = asked if asked in PROFILES else choose(memory_gb(), cores())
    out: dict[str, Any] = {"profile": name, "asked": asked if asked in PROFILES else "auto", "memory_gb": round(memory_gb(), 1), "cores": cores(), **PROFILES[name]}
    for k, env in NEEDS.items():
        try:
            out[k] = max(0 if k == "cnn_threads" else 1, int(os.environ[env]))
        except (KeyError, ValueError):
            pass
    return out


def small() -> bool:
    """A computer with little memory: the steps of a part follow each other, and do not overlap."""
    return current()["profile"] == "low"


def give_back_memory() -> None:
    """Hands freed memory back to the system. Python and the image libraries otherwise keep the most they ever needed."""
    gc.collect()
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except (AttributeError, OSError, TypeError):        # only Linux with glibc has it
        pass


class _Gate:
    """At most so many at a time, over all analyses of this process. The limit is read on each entry, so a test can change it."""

    def __init__(self, key: str):
        self.key, self.cond, self.inside = key, threading.Condition(), 0

    @contextmanager
    def __call__(self):
        most = current()[self.key]
        with self.cond:
            self.cond.wait_for(lambda: self.inside < most)
            self.inside += 1
        try:
            yield
        finally:
            with self.cond:
                self.inside -= 1
                self.cond.notify()


RADAR, IMAGES = _Gate("radar_readers"), _Gate("image_readers")
