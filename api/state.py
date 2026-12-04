"""Process-wide state of the API: settings, job manager, search store and small render caches."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .settings import ApiSettings
from .store import LRU, JobManager


@dataclass
class AppState:
    settings: ApiSettings
    jobs: JobManager
    searches: LRU
    compare_cache: LRU = field(default_factory=lambda: LRU(24))
    timeline_cache: LRU = field(default_factory=lambda: LRU(12))
    layer_cache: LRU = field(default_factory=lambda: LRU(96))
    extra: dict[str, Any] = field(default_factory=dict)


STATE: AppState | None = None


def get_state() -> AppState:
    if STATE is None:
        raise RuntimeError("API state not initialised")
    return STATE
