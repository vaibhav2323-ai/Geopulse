"""Client for the local language and embedding models (llama.cpp `llama-server`, OpenAI-compatible). Nothing leaves the server.

GEOPULSE_LLM_URL and GEOPULSE_EMBED_URL point to the two servers. When a server is down, callers get `ModelOffline`; there is
no canned replacement text anywhere."""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any

import numpy as np
import requests


class ModelOffline(RuntimeError):
    pass


def llm_url() -> str:
    return os.environ.get("GEOPULSE_LLM_URL", "http://127.0.0.1:8081").rstrip("/")


def embed_url() -> str:
    return os.environ.get("GEOPULSE_EMBED_URL", "http://127.0.0.1:8082").rstrip("/")


_session = requests.Session()
_session.trust_env = False  # the models are local: never send evidence through a proxy


def _post(url: str, body: dict, timeout: float) -> dict:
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
    return out


def chat_json(system: str, user: str, schema: dict, *, max_tokens: int = 700, temperature: float = 0.0, timeout: float = 600) -> tuple[dict, dict]:
    """One answer constrained to a JSON schema (grammar-enforced by the server). Returns (object, run information)."""
    t = time.time()
    r = _post(f"{llm_url()}/v1/chat/completions", {
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": temperature, "seed": 7, "max_tokens": max_tokens, "cache_prompt": True,
        "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema, "strict": True}}}, timeout)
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


def _complete_part(text: str) -> dict | None:
    """An answer that ran into the token limit inside a list: keep the finished list items, drop the unfinished one."""
    for m in reversed(list(re.finditer(r"\}", text))):
        try:
            return json.loads(text[:m.end()] + "]}")
        except json.JSONDecodeError:
            continue
    return None


def chat_text(system: str, user: str, *, max_tokens: int = 500, temperature: float = 0.0, timeout: float = 600) -> tuple[str, dict]:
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
