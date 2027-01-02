"""Client for the language and embedding models. The local ones (llama.cpp `llama-server`, OpenAI-compatible) always work without the internet.

When the operator has set up a hosted model (`providers.py`), it writes first and the local model answers whenever it cannot. Without that, nothing leaves the server.
GEOPULSE_LLM_URL and GEOPULSE_EMBED_URL point to the two servers. When a server is down, callers get `ModelOffline`; there is
no canned replacement text anywhere."""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import urlsplit

import numpy as np
import requests

from . import providers, vitals

log = logging.getLogger("terramind.llm")


class ModelOffline(RuntimeError):
    pass


class ModelBusy(ModelOffline):
    """Too many questions at once. The answer is the same as for a stopped model: everything that needs no AI still works."""


def llm_url() -> str:
    return os.environ.get("GEOPULSE_LLM_URL", "http://127.0.0.1:8081").rstrip("/")


def embed_url() -> str:
    return os.environ.get("GEOPULSE_EMBED_URL", "http://127.0.0.1:8082").rstrip("/")


def _check(url: str) -> None:
    """Questions and evidence of a private project only go to a model on this computer or in its own network, unless the operator says otherwise."""
    host = (urlsplit(url).hostname or "").lower()
    try:
        ip = ipaddress.ip_address(host)
        near = ip.is_loopback or ip.is_private
    except ValueError:
        near = "." not in host or host.endswith((".local", ".internal", ".localhost"))         # "llm" is a service of the same compose network
    if not near and os.environ.get("GEOPULSE_AI_ALLOW_REMOTE") != "1":
        raise ModelOffline(f"The AI address {host} is outside of this network. Project data is not sent there unless GEOPULSE_AI_ALLOW_REMOTE=1 is set.")


class _Queue:
    """Few answers at a time, a short line behind them, and a clear "busy" for everybody else. Without this, five questions at once would all take five times as long."""

    def __init__(self) -> None:
        self.cond, self.running, self.waiting = threading.Condition(), 0, 0

    def __enter__(self) -> None:
        slots, line, patience = (int(os.environ.get(k, d)) for k, d in (("GEOPULSE_LLM_SLOTS", "1"), ("GEOPULSE_LLM_QUEUE", "4"), ("GEOPULSE_LLM_QUEUE_SECONDS", "180")))
        with self.cond:
            if self.running >= slots:
                if self.waiting >= line:
                    raise ModelBusy("The AI is busy with other questions. Try again in a few minutes. Everything that needs no AI still works.")
                self.waiting += 1
                try:
                    if not self.cond.wait_for(lambda: self.running < slots, patience):
                        raise ModelBusy("The AI was busy with other questions for too long. Try again in a few minutes.")
                finally:
                    self.waiting -= 1
            self.running += 1

    def __exit__(self, *_) -> None:
        with self.cond:
            self.running -= 1
            self.cond.notify()


QUEUE = _Queue()
_session = requests.Session()
_session.trust_env = False  # the models are local: never send evidence through a proxy


def _post(url: str, body: dict, timeout: float) -> dict:
    _check(url)
    if url.startswith(embed_url()):
        with vitals.timed("embedding"):
            return _send(url, body, timeout)
    with QUEUE, vitals.timed("language"):
        return _send(url, body, timeout)


def _send(url: str, body: dict, timeout: float) -> dict:
    headers = {"Authorization": f"Bearer {os.environ['GEOPULSE_LLM_KEY']}"} if os.environ.get("GEOPULSE_LLM_KEY") else {}
    try:
        r = _session.post(url, json=body, headers=headers, timeout=(5, timeout))
    except requests.ConnectionError as exc:
        raise ModelOffline("The local AI model is not running. Start it (see DEPLOYMENT_GUIDE.md, AI models) and try again.") from exc
    except requests.Timeout as exc:
        raise ModelOffline("The local AI model did not answer in time.") from exc
    if r.status_code == 503:
        raise ModelOffline("The local AI model is still loading. Try again in a minute.")
    if not r.ok:
        raise RuntimeError(f"The local AI model returned HTTP {r.status_code}: {r.text[:300]}")
    return r.json()


def status() -> dict[str, Any]:
    out = {}
    for name, url in (("language", llm_url()), ("embedding", embed_url())):
        try:
            r = _session.get(f"{url}/health", timeout=3)
            ok = r.ok
            model = _session.get(f"{url}/v1/models", timeout=3).json()["data"][0]["id"] if ok else None
            out[name] = {"ready": ok, "model": os.path.basename(model) if model else None}
        except Exception:
            out[name] = {"ready": False, "model": None}
    if hosted := providers.status():
        out["language"] = {"ready": hosted["ready"] or out["language"]["ready"], "model": hosted.get("models", [None])[0] if hosted["ready"] else out["language"]["model"], "hosted": hosted, "local": out["language"]}
    return out


def _hosted(system: str, user: str, schema: dict | None, **kw) -> tuple[Any, dict] | None:
    """The answer of the hosted model, or None when the local one shall write."""
    if providers.provider() is None:
        return None
    try:
        return providers.chat(system, user, schema, **kw)
    except providers.HostedUnavailable as exc:
        log.info("The local model answers instead: %s", exc)
        return None


def chat_json(system: str, user: str, schema: dict, *, max_tokens: int = 700, temperature: float = 0.0, timeout: float = 600, on_part: Callable[[dict], None] | None = None) -> tuple[dict, dict]:
    """One answer constrained to a JSON schema (grammar-enforced by the server). Returns (object, run information).
    `on_part` gets the answer so far whenever another list entry is complete. When it raises, the model stops writing at once."""
    if got := _hosted(system, user, schema, max_tokens=max_tokens, temperature=temperature, timeout=timeout):
        if on_part:
            on_part(got[0])
        return got
    t = time.time()
    body = {
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": temperature, "seed": 7, "max_tokens": max_tokens, "cache_prompt": True,
        "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema, "strict": True}}}
    url = f"{llm_url()}/v1/chat/completions"
    if on_part:
        _check(url)
        with QUEUE:
            r = _stream(url, body, timeout, on_part)
    else:
        r = _post(url, body, timeout)
    c = r["choices"][0]
    info = {"model": os.path.basename(r.get("model") or ""), "seconds": round(time.time() - t, 1), "prompt_tokens": r["usage"]["prompt_tokens"],
            "completion_tokens": r["usage"]["completion_tokens"], "finish": c["finish_reason"]}
    text = c["message"]["content"]
    try:
        return json.loads(text), info
    except json.JSONDecodeError as exc:
        part = _complete_part(text)
        if part:
            return part, info
        raise RuntimeError(f"The local AI model stopped before its answer was complete ({c['finish_reason']}).") from exc


@vitals.timed("language", only=(ModelOffline, requests.RequestException))
def _stream(url: str, body: dict, timeout: float, on_part: Callable[[dict], None]) -> dict:
    """The same answer as `_post`, read while it is written. Closing the connection tells the model server to stop."""
    headers = {"Authorization": f"Bearer {os.environ['GEOPULSE_LLM_KEY']}"} if os.environ.get("GEOPULSE_LLM_KEY") else {}
    text, out, seen = "", {"choices": [{"message": {"content": ""}, "finish_reason": None}], "usage": {"prompt_tokens": 0, "completion_tokens": 0}}, 0
    try:
        with _session.post(url, json=body | {"stream": True, "stream_options": {"include_usage": True}}, headers=headers, timeout=(5, timeout), stream=True) as r:
            if r.status_code == 503:
                raise ModelOffline("The local AI model is still loading. Try again in a minute.")
            if not r.ok:
                raise RuntimeError(f"The local AI model returned HTTP {r.status_code}: {r.text[:300]}")
            for line in r.iter_lines():
                if not line.startswith(b"data: ") or line == b"data: [DONE]":
                    continue
                d = json.loads(line[6:])
                out["model"], out["usage"] = d.get("model") or out.get("model"), d.get("usage") or out["usage"]
                for c in d.get("choices") or []:
                    new = (c.get("delta") or {}).get("content") or ""
                    text += new
                    out["choices"][0]["finish_reason"] = c.get("finish_reason") or out["choices"][0]["finish_reason"]
                    if "}" in new and (part := _complete_part(text)) and (n := len(next((v for v in part.values() if isinstance(v, list)), []))) > seen:
                        seen = n
                        on_part(part)
    except requests.ConnectionError as exc:
        raise ModelOffline("The local AI model is not running. Start it (see DEPLOYMENT_GUIDE.md, AI models) and try again.") from exc
    except requests.Timeout as exc:
        raise ModelOffline("The local AI model did not answer in time.") from exc
    out["choices"][0]["message"]["content"] = text
    return out


def _complete_part(text: str) -> dict | None:
    """An answer that ran into the token limit inside a list: keep the finished list items, drop the unfinished one."""
    for m in reversed(list(re.finditer(r"\}", text))):
        try:
            return json.loads(text[:m.end()] + "]}")
        except json.JSONDecodeError:
            continue
    return None


def chat_text(system: str, user: str, *, max_tokens: int = 500, temperature: float = 0.0, timeout: float = 600) -> tuple[str, dict]:
    if got := _hosted(system, user, None, max_tokens=max_tokens, temperature=temperature, timeout=timeout):
        return got
    t = time.time()
    r = _post(f"{llm_url()}/v1/chat/completions", {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                                                    "temperature": temperature, "seed": 7, "max_tokens": max_tokens}, timeout)
    return re.sub(r"<think>.*?</think>", "", r["choices"][0]["message"]["content"], flags=re.S).strip(), {"seconds": round(time.time() - t, 1), "completion_tokens": r["usage"]["completion_tokens"]}


def writing() -> bool:
    """True while the language model is answering. Background work then waits: two models that share the same cores slow each other down many times over."""
    try:
        return any(x.get("is_processing") for x in _session.get(f"{llm_url()}/slots", timeout=2).json())
    except Exception:
        return False


def embed(texts: list[str], *, query: bool = False) -> np.ndarray:
    """Unit-length vectors. EmbeddingGemma expects different prefixes for questions and documents."""
    pre = "task: search result | query: " if query else "title: none | text: "
    out = []
    for i in range(0, len(texts), 16):
        r = _post(f"{embed_url()}/v1/embeddings", {"input": [pre + t[:6000] for t in texts[i:i + 16]]}, 300)
        out += [d["embedding"] for d in sorted(r["data"], key=lambda d: d["index"])]
    v = np.array(out, np.float32).reshape(len(texts), -1)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
