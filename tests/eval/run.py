"""Measures the assistant on the made-up world: right numbers, right changes, kept context, honest refusals, and time.

    python tests/eval/run.py --out result.json                 # the code in this repository
    python tests/eval/run.py --repo ../GeoPulse-1.5.0 --out old.json      # an older version, with the same questions
    python tests/eval/run.py --llm                              # with the local AI models of GEOPULSE_LLM_URL / GEOPULSE_EMBED_URL

Without --llm the models count as switched off, which shows what the rules, the database and the keyword search can do alone."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def texts(x) -> list[str]:
    """Every text and number a person sees in an answer."""
    if x is None or isinstance(x, bool):
        return []
    if isinstance(x, (str, int, float)):
        return [str(x)]
    if isinstance(x, list):
        return [t for v in x for t in texts(v)]
    return [t for k, v in x.items() if k not in ("map", "args", "geometry", "ref", "id", "confirm", "model", "understood_by", "lon", "lat", "job_id", "tool", "event_id", "event_ids", "trace", "rejected", "query", "frame") for t in texts(v)]


def has_number(text: str, want) -> bool:
    if isinstance(want, (tuple, list)):
        return all(has_number(text, w) for w in want)
    found = [float(m.replace(",", "")) for m in re.findall(r"(?<![\w.])\d[\d,]*(?:\.\d+)?", text) if m.strip(",")]
    tol = 0.051 if isinstance(want, float) and want >= 10 else 0.006 if isinstance(want, float) else 0
    return any(abs(f - want) <= max(tol, 0.5 if isinstance(want, float) and want >= 100 else 0) for f in found)


def shown_ids(doc: dict) -> list[str]:
    out = []
    for s in doc.get("steps") or []:
        out += [e["event_id"] for e in s.get("events") or []]
        out += [p["event_id"] for p in ((s.get("overview") or {}).get("look_first") or [])]
        out += [c["event_id"] for c in s.get("cards") or [] if c.get("event_id")]
    return list(dict.fromkeys(out))


def main() -> None:
    from questions import _NO, CASES, T

    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(HERE.parents[1]))
    ap.add_argument("--out")
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--only", help="group or case")
    ap.add_argument("--set", choices=["questions", "holdout", "holdout2"], default="questions")
    ap.add_argument("--wait", type=float, default=300)
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    if a.set == "holdout2":
        from holdout2 import CASES
    elif a.set == "holdout":
        from holdout import CASES
    data = Path(tempfile.mkdtemp(prefix="gp-eval-"))
    os.environ.update(TERRAMIND_DB_PATH=str(data / "e.sqlite"), TERRAMIND_DATA_DIR=str(data / "d"), GEOPULSE_AUTH="off", GEOPULSE_AREA_CHECK="0", GEOPULSE_ONLINE_GEOCODER="0", GEOPULSE_RATE_LIMIT="0", TERRAMIND_LOG_LEVEL="ERROR")
    if not a.llm:
        os.environ.update(GEOPULSE_LLM_URL="http://127.0.0.1:9", GEOPULSE_EMBED_URL="http://127.0.0.1:9")
    sys.path.insert(0, str(Path(a.repo).resolve()))
    import logging

    from terramind import __version__, event_store, rag

    event_store.DB_PATH = data / "e.sqlite"
    import world

    truth = T(world.build())
    from fastapi.testclient import TestClient
    from terramind_api import main as api
    from terramind_api.jobs import RUNNER

    logging.disable(logging.WARNING)
    rag.index_all()
    areas = {r["name"]: r["geometry"] for r in event_store.list_rois()}
    rows = []
    with TestClient(api.app) as c:
        RUNNER.submit = lambda *k, **kw: None           # work is counted, not done
        for case in CASES:
            if a.only and a.only not in (case.group, case.id):
                continue
            tid = None
            for n, t in enumerate(case.turns):
                body = {"text": t.text, "thread_id": tid}
                if t.here:
                    body |= {"area": {"geometry": areas[t.here]}, "area_name": t.here}
                if t.event:
                    body["event_id"] = t.event(truth)
                want_first = t.first(truth) if t.first else None
                body["text"] = body["text"].replace("{id}", want_first or "")
                jobs = len(event_store.list_jobs(None, limit=500))
                t0 = time.perf_counter()
                r = c.post("/api/assistant/messages", json=body)
                first_words = None
                if r.status_code != 202:
                    rows.append({"case": case.id, "group": case.group, "turn": n, "ok": False, "why": [f"HTTP {r.status_code}"], "seconds": 0, "text": r.text[:300]})
                    continue
                tid = r.json()["thread_id"]
                while True:
                    m = c.get(f"/api/assistant/threads/{tid}").json()["messages"][-1]
                    if first_words is None and (m["text"] or any(s.get("text") or s.get("overview") for s in m["doc"].get("steps") or [])):
                        first_words = time.perf_counter() - t0
                    if m["status"] != "working" or time.perf_counter() - t0 > a.wait:
                        break
                    time.sleep(0.02)
                sec = time.perf_counter() - t0
                doc = m["doc"]
                said = m["text"] + "\n" + "\n".join(texts(doc))
                ids, why = shown_ids(doc), []
                new_jobs = len(event_store.list_jobs(None, limit=500)) - jobs
                if t.number and not has_number(said, v := t.number(truth)):
                    why.append(f"number {v} missing")
                if t.says and not re.search(t.says, said):
                    why.append("expected words missing")
                if t.never and re.search(t.never, said):
                    why.append("says what it must not")
                if t.only:
                    good = t.only(truth)
                    if not ids:
                        why.append("no change shown")
                    elif set(ids) - good:
                        why.append(f"{len(set(ids) - good)} of {len(ids)} shown changes do not fit")
                if want_first and want_first not in ids:
                    why.append("the right change is not shown")
                if t.asks and not (any(s.get("status") == "ask" for s in doc.get("steps") or []) or "?" in m["text"] + " ".join(s.get("text") or "" for s in doc.get("steps") or [])):
                    why.append("did not ask back")
                if t.refuses and (ids or not re.search(_NO, said) or any(s.get("table") or s.get("overview") for s in doc.get("steps") or [])):
                    why.append("answers something it cannot know")
                if t.starts_nothing and new_jobs:
                    why.append("started work without a yes")
                cites = [x for s in doc.get("steps") or [] for k in ("observations", "interpretations", "predictions") for x in ((s.get("claims") or {}).get(k) or [])]
                ev = {e["id"] for s in doc.get("steps") or [] for e in ((s.get("claims") or {}).get("evidence") or [])}
                bad_cites = sum(1 for x in cites if not x.get("evidence") or set(x["evidence"]) - ev)
                rows.append({"case": case.id, "group": case.group, "turn": n, "follow": t.follow, "numeric": bool(t.number), "retrieval": bool(t.only or t.first), "ok": not why, "why": why, "seconds": round(sec, 2), "first_words": round(first_words, 2) if first_words else None, "claims": len(cites), "bad_citations": bad_cites,
                             "shown": len(ids), "fitting": len(set(ids) & t.only(truth)) if t.only else None, "question": body["text"], "text": said.strip()[:700]})
                if a.v or why:
                    print(("ok   " if not why else "FAIL ") + f"{case.id}.{n} {sec:.1f}s {body['text']!r} {why}\n        {said.strip()[:230]!r}")
    shutil.rmtree(data, ignore_errors=True)
    share = lambda xs: round(100 * sum(x["ok"] for x in xs) / len(xs), 1) if xs else None
    by = lambda k: [r for r in rows if r.get(k)]
    secs = sorted(r["seconds"] for r in rows)
    shown = [r for r in rows if r.get("fitting") is not None]
    unsafe = [r for r in rows if any(w.startswith(("answers something", "says what it must not", "started work")) or "do not fit" in w for w in r["why"])]
    groups = {g: f"{sum(r['ok'] for r in rows if r['group'] == g)}/{sum(r['group'] == g for r in rows)}" for g in dict.fromkeys(r["group"] for r in rows)}
    summary = {"version": __version__, "ai": a.llm, "turns": len(rows), "correct_pct": share(rows), "numbers_pct": share(by("numeric")), "right_changes_pct": share(by("retrieval")), "context_kept_pct": share(by("follow")),
               "shown_changes_that_fit_pct": round(100 * sum(r["fitting"] for r in shown) / max(1, sum(r["shown"] for r in shown)), 1), "wrong_or_unasked_pct": round(100 * len(unsafe) / max(1, len(rows)), 1),
               "claims": sum(r.get("claims", 0) for r in rows), "claims_with_bad_citation": sum(r.get("bad_citations", 0) for r in rows), "median_s": secs[len(secs) // 2] if secs else None, "p95_s": secs[int(0.95 * (len(secs) - 1))] if secs else None, "groups": groups}
    print(json.dumps(summary, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))


if __name__ == "__main__":
    main()
