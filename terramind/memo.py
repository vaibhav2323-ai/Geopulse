"""Results that stay valid until something is written to the database of the active project.

The key changes with every commit of any process (`db.stamp`), on every server that shares the database. Every entry also ends after a minute."""
from __future__ import annotations

from collections import OrderedDict
import threading
import time
from typing import Any, Callable

from . import db, event_store

KEEP, SECONDS = 400, 60.0
_store: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()
_lock = threading.Lock()
_making: dict[tuple, threading.Lock] = {}


def stamp() -> tuple:
    """Changes with every write to the active project's database."""
    return db.stamp(event_store.db_path(), event_store.PROJECT.get())


def _get(key: tuple) -> tuple[bool, Any]:
    with _lock:
        hit = _store.get(key)
        if hit and hit[0] > time.monotonic():
            _store.move_to_end(key)
            return True, hit[1]
    return False, None


def remember(name: str, args: tuple, make: Callable[[], Any], *, seconds: float = SECONDS, depends: bool = True) -> Any:
    """make() once per state of the database. Callers that ask at the same moment wait for one calculation. The value must not be changed afterwards.
    With depends=False only the time counts."""
    key = (name, args, stamp() if depends else None)
    ok, v = _get(key)
    if ok:
        return v
    with _lock:
        lock = _making.setdefault((name, args), threading.Lock())
    try:
        with lock:
            ok, v = _get(key)
            if ok:
                return v
            v = make()
            with _lock:
                _store[key] = (time.monotonic() + seconds, v)
                while len(_store) > KEEP:
                    _store.popitem(last=False)
            return v
    finally:
        with _lock:
            _making.pop((name, args), None)


def clear() -> None:
    with _lock:
        _store.clear()
