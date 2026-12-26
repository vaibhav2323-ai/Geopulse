"""Search quality of GeoPulse 1.0 and 1.1 on newly drawn questions.   usage: exp_search.py <out folder> [seed]
Same kinds of questions as exp_d_rag.py, another random draw. "1.0 way" ignores positions written in the question, as version 1.0 did."""

import json, os, sys, time
from pathlib import Path

import numpy as np

import paths  # noqa: E402,F401
import exp_d_rag as D
from terramind import event_store, llm, rag

event_store.DB_PATH = Path(os.environ["TERRAMIND_DB_PATH"])
out, seed = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 23
R0 = D.random.Random
D.random.Random = lambda *_: R0(seed)
Q = D.questions()
cache: dict = {}
real = llm.embed


def embed(texts, *, query=False):
    k = texts[0]
    if k not in cache:
        cache[k] = real(texts, query=query)
    return cache[k]


llm.embed = embed
[embed([q["q"]], query=True) for q in Q]
res, rows = {}, []


def measure(name, fn):
    S = []
    for i, q in enumerate(Q):
        t = time.perf_counter()
        ids = fn(q["q"])
        ms = 1000 * (time.perf_counter() - t)
        got, n = [x in q["relevant"] for x in ids[:10]], len(q["relevant"])
        S.append(
            dict(
                way=name,
                question=i,
                kind=q["kind"],
                p5=sum(got[:5]) / min(5, n),
                r10=sum(got) / min(10, n),
                rr=next((1 / (k + 1) for k, g in enumerate(got) if g), 0),
                ms=ms,
            )
        )
    rows.extend(S)
    for k in ("all", *dict.fromkeys(q["kind"] for q in Q)):
        r = [x for x in S if k in ("all", x["kind"])]
        res[f"{name} | {k}"] = d = dict(
            n=len(r),
            precision_at_5=np.mean([x["p5"] for x in r]),
            recall_at_10=np.mean([x["r10"] for x in r]),
            mean_reciprocal_rank=np.mean([x["rr"] for x in r]),
            median_ms=float(np.median([x["ms"] for x in r])),
        )
        print(f"{name:34s} {k:26s}", {a: round(float(b), 3) for a, b in d.items()}, flush=True)


ids = lambda r: [d["ref_id"] for d in r["items"]]
pp, pr = rag.parse_point, rag.parse_radius
for dims in (768, 256):
    rag.DIMS, rag._index = dims, rag._Index()
    rag._load()
    measure(
        f"meaning only, {dims} numbers", lambda q: ids(rag.retrieve(q, 10, mode="vector", understand_question=False))
    )
    rag.parse_point = rag.parse_radius = lambda q: None
    measure(f"1.0 way, {dims} numbers", lambda q: ids(rag.retrieve(q, 10)))
    rag.parse_point, rag.parse_radius = pp, pr
    measure(f"1.1 with positions, {dims} numbers", lambda q: ids(rag.retrieve(q, 10)))
measure("words only", lambda q: ids(rag.retrieve(q, 10, mode="keyword", understand_question=False)))
if os.environ.get("RERANK_URL"):  # speed first: 3 questions, 20 records each
    import requests

    s = requests.Session()
    s.trust_env = False
    rag.DIMS, rag._index = 256, rag._Index()
    T = []
    for q in Q[:3]:
        it = rag.retrieve(q["q"], 20)["items"]
        t = time.time()
        s.post(
            os.environ["RERANK_URL"] + "/v1/rerank",
            json={"query": q["q"], "documents": [f"{d['title']}. {d['text']}"[:500] for d in it]},
            timeout=900,
        ).raise_for_status()
        T.append(time.time() - t)
    res["reranking 20 records, seconds per question (Qwen3-Reranker-0.6B, processor)"] = T
    print("rerank seconds", T)
json.dump(dict(seed=seed, summary=res, questions=Q, rows=rows), open(out / "search_1_1.json", "w"), indent=1)
