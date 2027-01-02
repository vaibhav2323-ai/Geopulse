"""A hosted language model as a faster, stronger writer, with the local model as the fallback.

Nothing here is used until the operator sets GEOPULSE_AI_PROVIDER and a key on the server. The browser never sees the key and never talks to the provider.
Sent are the instructions of GeoPulse, the numbered evidence (kinds of change, dates, areas, coordinates, place names, notes) and the question.
Never sent are accounts, e-mail addresses, passwords, keys and pictures.

Every service below speaks the same protocol (OpenAI chat completions), so another one is a new line in PROVIDERS, or `custom` with an address of its own."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any
from urllib.parse import urlsplit

import requests

from . import vitals

log = logging.getLogger("terramind.providers")


class HostedUnavailable(RuntimeError):
    """The hosted model cannot answer now. The caller goes on with the local model. The text is safe to show and holds no answer of the provider."""


@dataclass(frozen=True)
class Provider:
    label: str
    url: str
    models: tuple[str, ...]
    rpm: int                # limits of the free plan; what the service itself reports wins
    rpd: int
    tpm: int
    trains: bool            # the free plan may use what is sent to improve products
    extra: dict[str, Any] = field(default_factory=dict)
    strict: bool = True


# Limits read on 2 January 2027, see docs/setup/AI_PROVIDERS.md for the sources. They change, so they can all be set on the server.
PROVIDERS = {
    "groq": Provider("Groq", "https://api.groq.com/openai/v1", ("openai/gpt-oss-120b", "openai/gpt-oss-20b"), 10, 100, 8_000, False, {"reasoning_effort": "low", "include_reasoning": False, "seed": 7}),
    "gemini": Provider("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite"), 15, 500, 250_000, True, {}, strict=False),
    "openrouter": Provider("OpenRouter", "https://openrouter.ai/api/v1", ("openrouter/free",), 20, 50, 100_000, True, {"provider": {"require_parameters": True}}, strict=False),
    "custom": Provider("Hosted model", "", (), 10, 100, 8_000, True),
}
THINKING = 700              # extra tokens for models that think before they write
MAX_WAIT_S = 20.0           # waiting this long for the next minute of a rate limit is still far quicker than the local model on a processor


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def name() -> str:
    return _env("GEOPULSE_AI_PROVIDER").lower()


def _key() -> str:
    if f := _env("GEOPULSE_AI_KEY_FILE"):
        try:
            return Path(f).read_text(encoding="utf-8").strip()
        except OSError:
            log.warning("The file of GEOPULSE_AI_KEY_FILE cannot be read")
            return ""
    return _env("GEOPULSE_AI_KEY")


def provider() -> Provider | None:
    """The chosen service, or None when everything stays on this server."""
    n = name()
    if n in ("", "local", "off", "none"):
        return None
    p = PROVIDERS.get(n)
    if p is None:
        log.warning("GEOPULSE_AI_PROVIDER=%s is not known. Known: %s", n[:30], ", ".join(PROVIDERS))
        return None
    url = _env("GEOPULSE_AI_URL", p.url).rstrip("/")
    models = tuple(m.strip() for m in _env("GEOPULSE_AI_MODEL").split(",") if m.strip()) or p.models
    if not _key() or not models or urlsplit(url).scheme != "https":
        return None
    num = lambda k, d: int(_env(k) or d)
    return Provider(p.label, url, models, num("GEOPULSE_AI_RPM", p.rpm), num("GEOPULSE_AI_RPD", p.rpd), num("GEOPULSE_AI_TPM", p.tpm), p.trains, p.extra, p.strict)


def allowed_here(p: Provider) -> bool:
    """Private projects do not go to a service that may learn from them, unless the operator says so."""
    from . import event_store

    rule = _env("GEOPULSE_AI_PRIVATE_PROJECTS", "local" if p.trains else "send")
    return rule == "send" or not event_store.PROJECT.get()


# ---------------------------------------------------------------- usage and stored answers

_db_lock = threading.Lock()


def _db() -> sqlite3.Connection:
    folder = Path(os.environ.get("TERRAMIND_DATA_DIR", "data"))
    folder.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(folder / "ai_usage.sqlite", timeout=10)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("CREATE TABLE IF NOT EXISTS calls (at REAL, day TEXT, provider TEXT, model TEXT, ok INTEGER, tokens_in INTEGER, tokens_out INTEGER, ms INTEGER, problem TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS calls_day ON calls(day, provider)")
    c.execute("CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, at REAL, body TEXT)")
    return c


def _day() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _note(model: str, ok: bool, usage: dict, ms: float, problem: str | None = None) -> None:
    try:
        with _db_lock, _db() as c:
            c.execute("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?)", (time.time(), _day(), name(), model, int(ok), usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0, round(ms), problem))
            c.execute("DELETE FROM calls WHERE at < ?", (time.time() - 40 * 86400,))
    except sqlite3.Error:
        log.warning("The use of the hosted AI could not be written down")


def usage() -> dict[str, Any]:
    try:
        with _db_lock, _db() as c:
            r = c.execute("SELECT COUNT(*), COALESCE(SUM(ok),0), COALESCE(SUM(tokens_in),0), COALESCE(SUM(tokens_out),0), COALESCE(AVG(CASE WHEN ok THEN ms END),0) FROM calls WHERE day=? AND provider=?", (_day(), name())).fetchone()
    except sqlite3.Error:
        return {"requests": 0, "answered": 0, "tokens_in": 0, "tokens_out": 0, "average_seconds": None}
    return {"requests": r[0], "answered": r[1], "tokens_in": r[2], "tokens_out": r[3], "average_seconds": round(r[4] / 1000, 1) if r[1] else None}


def _keep_s() -> float:
    return float(_env("GEOPULSE_AI_CACHE_DAYS", "7")) * 86400


def _stored(key: str) -> dict | None:
    try:
        with _db_lock, _db() as c:
            r = c.execute("SELECT body FROM answers WHERE key=? AND at>?", (key, time.time() - _keep_s())).fetchone()
        return json.loads(r[0]) if r else None
    except (sqlite3.Error, ValueError):
        return None


def _store(key: str, body: dict) -> None:
    if _keep_s() <= 0:
        return
    try:
        with _db_lock, _db() as c:
            c.execute("INSERT OR REPLACE INTO answers VALUES (?,?,?)", (key, time.time(), json.dumps(body)))
            c.execute("DELETE FROM answers WHERE at<? OR key NOT IN (SELECT key FROM answers ORDER BY at DESC LIMIT 2000)", (time.time() - _keep_s(),))
    except sqlite3.Error:
        pass


# ---------------------------------------------------------------- rate limits

class _Gate:
    """Keeps inside the free plan: requests and tokens of the last minute, requests of the day, and a rest after the service said no."""

    def __init__(self) -> None:
        self.lock, self.sent, self.rest, self.why = threading.Lock(), deque(), {}, {}

    def reset(self) -> None:
        with self.lock:
            self.sent.clear(), self.rest.clear(), self.why.clear()

    def blocked(self, model: str) -> str | None:
        return self.why.get(model) if self.rest.get(model, 0) > time.time() else None

    def pause(self, model: str, seconds: float, why: str) -> None:
        self.rest[model], self.why[model] = time.time() + seconds, why

    def enter(self, p: Provider, model: str, tokens: int, sleep=time.sleep) -> list:
        if tokens > p.tpm:
            raise HostedUnavailable(f"The request is larger than the {p.tpm:,} tokens a minute of the free plan.")
        if usage()["requests"] >= p.rpd:
            raise HostedUnavailable(f"The {p.rpd} requests of today are used up.")
        end = time.time() + MAX_WAIT_S
        while True:
            with self.lock:
                now = time.time()
                while self.sent and now - self.sent[0][0] > 60:
                    self.sent.popleft()
                mine = [x for x in self.sent if x[1] == model]
                if len(mine) < p.rpm and sum(x[2] for x in mine) + tokens <= p.tpm:
                    row = [now, model, tokens]
                    self.sent.append(row)
                    return row
                wait = 60.5 - (now - mine[0][0])
            if now + wait > end:
                raise HostedUnavailable("The requests of this minute are used up.")
            sleep(max(0.1, wait))


GATE = _Gate()
_session = requests.Session()


# ---------------------------------------------------------------- answers that follow a schema

_DROP = {"minLength", "maxLength", "pattern", "minItems", "maxItems", "minimum", "maximum", "format", "default", "title", "description"}


def strict_schema(s: Any) -> Any:
    """Strict mode knows fewer words: every property is required, a property that may be missing may be null, and limits are checked here afterwards."""
    if isinstance(s, list):
        return [strict_schema(x) for x in s]
    if not isinstance(s, dict):
        return s
    out = {k: strict_schema(v) for k, v in s.items() if k not in _DROP and k != "properties"}
    if "properties" in s:
        need, out["properties"] = set(s.get("required") or []), {}
        for k, v in s["properties"].items():
            w = strict_schema(v)
            out["properties"][k] = w if k in need else {"anyOf": [w, {"type": "null"}]}
        out["required"], out["additionalProperties"] = list(s["properties"]), False
    return out


_KINDS = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def _is(v: Any, kind: str) -> bool:
    if kind in ("number", "integer"):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and (kind == "number" or float(v).is_integer())
    return isinstance(v, _KINDS.get(kind, object))


def fit(v: Any, s: dict) -> Any:
    """The answer in the promised form, or ValueError. Lists and texts that are too long are cut, nothing is filled in."""
    for k in ("anyOf", "oneOf"):
        if k in s:
            for option in s[k]:
                try:
                    return fit(v, option)
                except ValueError:
                    continue
            raise ValueError("no form fits")
    kinds = s.get("type")
    if kinds and not any(_is(v, k) for k in ([kinds] if isinstance(kinds, str) else kinds)):
        raise ValueError(f"{type(v).__name__} instead of {kinds}")
    if "enum" in s and v not in s["enum"]:
        raise ValueError("a value that is not in the list")
    if isinstance(v, dict) and "properties" in s:
        need = set(s.get("required") or [])
        v = {k: w for k, w in v.items() if k in s["properties"] and not (w is None and k not in need)}
        if missing := need - set(v):
            raise ValueError(f"missing {sorted(missing)}")
        return {k: fit(w, s["properties"][k]) for k, w in v.items()}
    if isinstance(v, list):
        if len(v) < s.get("minItems", 0):
            raise ValueError("too few entries")
        return [fit(x, s["items"]) if isinstance(s.get("items"), dict) else x for x in v[:s.get("maxItems")]]
    if isinstance(v, str) and "maxLength" in s:
        return v[:s["maxLength"]]
    return v


def _object(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    d = json.loads(text)
    if not isinstance(d, dict):
        raise ValueError("no object")
    return d


# ---------------------------------------------------------------- one question

def _ask(p: Provider, model: str, body: dict, timeout: float) -> dict:
    """One request. Problems become short words of our own: the text of the provider can hold parts of the question or the key."""
    tokens = int(sum(len(m["content"]) for m in body["messages"]) / 3.2) + body["max_completion_tokens"]
    row, t = GATE.enter(p, model, tokens), time.time()
    problem, pause = None, 0.0
    try:
        r = _session.post(f"{p.url}/chat/completions", json=body, headers={"Authorization": f"Bearer {_key()}", "User-Agent": "GeoPulse"}, timeout=(8, timeout), allow_redirects=False)
        if r.status_code == 200:
            d = r.json()
            used = d.get("usage") or {}
            row[2] = used.get("total_tokens") or tokens
            _note(model, True, used, 1000 * (time.time() - t))
            return d
        if r.status_code == 429:
            try:
                pause = min(3600.0, max(5.0, float(r.headers.get("retry-after") or 60)))
            except ValueError:
                pause = 60.0
            problem = "its free limit is reached"
        elif r.status_code in (401, 403):
            problem, pause = "it refuses the key or this server", 600.0
        elif r.status_code == 404:
            problem, pause = "it does not know this model any more", 3600.0
        elif r.status_code == 413:
            problem = "the request is too large for it"
        elif r.status_code >= 500:
            problem, pause = "it has a problem of its own", 60.0
        else:
            problem = f"it did not accept the request (HTTP {r.status_code})"
    except requests.Timeout:
        problem, pause = "it did not answer in time", 30.0
    except (requests.RequestException, ValueError):
        problem, pause = "it cannot be reached", 60.0
    _note(model, False, {}, 1000 * (time.time() - t), problem)
    if pause:
        GATE.pause(model, pause, problem)
    log.warning("Hosted AI %s, %s: %s", name(), model, problem)
    raise HostedUnavailable(f"{p.label}: {problem}.")


def chat(system: str, user: str, schema: dict | None, *, max_tokens: int, temperature: float = 0.0, timeout: float = 600) -> tuple[Any, dict]:
    """An object that fits the schema, or a text without one. Raises HostedUnavailable when no model of the service gives a usable answer."""
    p = provider()
    if p is None:
        raise HostedUnavailable("No hosted AI is set up.")
    if not allowed_here(p):
        raise HostedUnavailable("Questions of private projects stay on this server.")
    last = "No model of the service is ready."
    for model in p.models:
        if why := GATE.blocked(model):
            last = f"{p.label}: {why}."
            continue
        key = hashlib.sha256(json.dumps([name(), model, system, user, schema, max_tokens, temperature], sort_keys=True).encode()).hexdigest()
        if hit := _stored(key):
            return hit["out"], hit["info"] | {"seconds": 0.0, "stored": True}
        body: dict[str, Any] = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "temperature": temperature, "max_completion_tokens": max_tokens + THINKING} | p.extra
        if "gpt-oss" not in model and "qwen3" not in model:
            body = {k: v for k, v in body.items() if k not in ("reasoning_effort", "include_reasoning")}
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": p.strict, "schema": strict_schema(schema) if p.strict else schema}}
        for _ in range(2):          # a second try when the form of the answer is wrong, which happens now and then
            t = time.time()
            try:
                with vitals.timed("hosted language", expected=(HostedUnavailable,)):
                    d = _ask(p, model, body, min(timeout, float(_env("GEOPULSE_AI_TIMEOUT", "45"))))
                c = d["choices"][0]
                text = c["message"].get("content") or ""
                out = fit(_object(text), schema) if schema is not None else re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
                if not out:
                    raise ValueError("empty")
            except HostedUnavailable as exc:
                last = str(exc)
                if "did not accept" in last:
                    continue
                break
            except (ValueError, KeyError, IndexError, TypeError):
                last = f"{p.label}: its answer did not have the agreed form."
                continue
            u = d.get("usage") or {}
            info = {"model": str(d.get("model") or model)[:80], "provider": p.label, "seconds": round(time.time() - t, 1), "prompt_tokens": u.get("prompt_tokens") or 0, "completion_tokens": u.get("completion_tokens") or 0, "finish": c.get("finish_reason")}
            _store(key, {"out": out, "info": info})
            return out, info
    raise HostedUnavailable(last)


def status() -> dict[str, Any] | None:
    """For the health page. Asks nothing of the service, and never shows any part of the key."""
    chosen, p = name(), provider()
    if p is None:
        return None if chosen in ("", "local", "off", "none") else {"ready": False, "provider": chosen[:30], "problem": "The provider, its key or its address is missing or wrong in the settings of the server."}
    used = usage()
    why = [GATE.blocked(m) for m in p.models]
    full = used["requests"] >= p.rpd
    return {"ready": not full and not all(why), "provider": p.label, "models": list(p.models), "used_today": used, "limits": {"requests_per_minute": p.rpm, "requests_per_day": p.rpd, "tokens_per_minute": p.tpm},
            "may_learn_from_data": p.trains, "private_projects": _env("GEOPULSE_AI_PRIVATE_PROJECTS", "local" if p.trains else "send"), "problem": "The requests of today are used up." if full else next((w for w in why if w), None)}
