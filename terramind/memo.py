"""Results that stay valid until something is written to the database of the active project.

The key holds the size and time of the database files, which change with every commit of any process. Every entry also ends after a minute."""
from __future__ import annotations

from collections import OrderedDict
import threading
import time
from typing import Any, Callable

from . import event_store

KEEP, SECONDS = 400, 60.0
_store: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()
_lock = threading.Lock()
_making: dict[tuple, threading.Lock] = {}


def stamp() -> tuple:
    """Changes with every write to the active project's database."""
    p, out = event_store.db_path(), []
    for f in (p, p.with_name(p.name + "-wal")):
        try:
            s = f.stat()
            out += [s.st_mtime_ns, s.st_size]
        except OSError:
            out += [0, 0]
    return (str(p), *out)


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
