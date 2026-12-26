"""Experiment D, search and AI text: retrieval quality, grounded answers, explanations and agent reports with the real local models.
usage: exp_d_rag.py retrieval|answers|explain|agent <out folder>      (TERRAMIND_DB_PATH points to the database of the region runs)

Relevance labels are not human opinions. For event questions they follow from the database: a document is relevant when its event lies in the
named place, overlaps the named period and has the named signal. For method questions the note that answers it was named by hand in this file."""

from __future__ import annotations

import json, os, random, sys, time
from pathlib import Path

import numpy as np

import paths  # noqa: E402,F401
from terramind import event_store, explain, gazetteer, llm, rag  # noqa: E402
from terramind.evidence import label  # noqa: E402
from terramind.geo import roi_centroid  # noqa: E402
from terramind.grounding import unsupported_facts  # noqa: E402

SIGNAL = {
    "vegetation_loss_signal": ["vegetation loss", "less green vegetation"],
    "vegetation_gain_signal": ["vegetation gain", "greener ground"],
    "builtup_or_bare_increase_signal": ["more built-up or bare ground"],
    "new_construction_signal": ["new buildings", "building construction"],
    "radar_backscatter_increase_signal": ["stronger radar echo"],
    "radar_backscatter_decrease_signal": ["weaker radar echo"],
}
METHOD = [
    ("What does NDVI measure?", "ndvi"),
    ("How should I read a higher NDBI value?", "ndbi"),
    ("Which index is used for water?", "mndwi"),
    ("Can radar see through clouds?", "radar"),
    ("What is the neural network trained to find?", "cnn"),
    ("How does the system decide that a new patch belongs to an old event?", "events"),
    ("Why is the beginning of a change given as two dates?", "onset"),
    ("What does the forecast range of an event tell me?", "forecast"),
    ("How is the growth of built-up land in the next years predicted?", "growth"),
    ("What happens if every image in a month is cloudy?", "clouds"),
    ("Is the evidence score a probability that the change is real?", "confidence"),
]
# The stored evidence cannot answer these. The right behaviour is to say so.
UNANSWERABLE = [
    "Who owns the land where vegetation was lost in Navi Mumbai?",
    "Which company built the new buildings in Akurdi?",
    "Was the change in Thane Creek illegal?",
    "How many people moved to Navi Mumbai in 2024?",
    "What did the new buildings in Akurdi cost?",
    "Which changes happened in Paris in 2023?",
    "What changed in Akurdi in 1995?",
    "What is the air quality in Manhattan?",
    "Why did the government clear the trees in Navi Mumbai?",
    "How tall are the new buildings in Akurdi?",
]


def events() -> list[dict]:
    out, off = [], 0
    while b := event_store.list_change_events(limit=500, offset=off, with_history=False):
        out += b
        off += 500
    return out


def questions() -> list[dict]:
    rng, E, Q = random.Random(11), events(), []
    for e in E:
        e["_s"], e["_e"] = (e.get("onset_window") or {}).get("after") or e["first_observed_at"], e["last_observed_at"]
    rois = {r["name"]: r for r in event_store.list_rois()}
    for name in sorted({e["roi_name"] for e in E if e.get("roi_name") in rois}):
        inside = [e for e in E if e.get("roi_name") == name]
        combos = sorted(
            {
                (y, e["change_category"])
                for e in inside
                for y in range(int(e["_s"][:4]), int(e["_e"][:4]) + 1)
                if e["change_category"] in SIGNAL
            }
        )
        for y, cat in rng.sample(combos, min(10, len(combos))):
            rel = [
                e["event_id"]
                for e in inside
                if e["change_category"] == cat and e["_s"] <= f"{y}-12-31" and e["_e"] >= f"{y}-01-01"
            ]
            Q.append(
                dict(
                    kind="place, period and signal",
                    q=f"Where was there {rng.choice(SIGNAL[cat])} in {name} in {y}?",
                    relevant=rel,
                    category=cat,
                )
            )
    pool = [e for e in E if (e.get("affected_area_ha") or 0) >= 0.3 and e["change_category"] in SIGNAL]
    for e in rng.sample(pool, min(40, len(pool))):  # one named event, asked with its position in words
        lon, lat = roi_centroid(e["geometry"])
        p = gazetteer.reverse(round(lat, 3), round(lon, 3))
        Q.append(
            dict(
                kind="one event",
                q=f"What is known about the {SIGNAL[e['change_category']][0]} at {lat:.4f}° N, {abs(lon):.4f}° {'E' if lon >= 0 else 'W'} first seen on {e['first_observed_at']}?",
                relevant=[e["event_id"]],
                place=p and p["label"],
            )
        )
    return Q + [dict(kind="method", q=q, relevant=[k]) for q, k in METHOD]


def retrieval(out: Path) -> None:
    Q, rows, res = questions(), [], {}
    modes = {
        "keyword only": dict(mode="keyword", understand_question=False),
        "vectors only": dict(mode="vector", understand_question=False),
        "both, no place and date filter": dict(mode="hybrid", understand_question=False),
        "GeoPulse 1.0 (both, with place and date filter)": dict(mode="hybrid"),
    }
    for m, kw in modes.items():
        for i, q in enumerate(Q):
            t = time.time()
            r = rag.retrieve(q["q"], 10, **kw)
            got = [d["ref_id"] in q["relevant"] for d in r["items"]]
            rows.append(
                dict(
                    mode=m,
                    question=i,
                    kind=q["kind"],
                    relevant=len(q["relevant"]),
                    p5=sum(got[:5]) / min(5, len(q["relevant"])),
                    r10=sum(got) / min(10, len(q["relevant"])),
                    rr=next((1 / (k + 1) for k, g in enumerate(got) if g), 0),
                    ms=1000 * (time.time() - t),
                    vector=r["vector_search"],
                )
            )
    for m in modes:
        for k in ("all", *dict.fromkeys(q["kind"] for q in Q)):
            R = [r for r in rows if r["mode"] == m and k in ("all", r["kind"])]
            res[f"{m} | {k}"] = dict(
                n=len(R),
                precision_at_5=np.mean([r["p5"] for r in R]),
                recall_at_10=np.mean([r["r10"] for r in R]),
                mean_reciprocal_rank=np.mean([r["rr"] for r in R]),
                median_ms=float(np.median([r["ms"] for r in R])),
            )
            print(f"{m:48s} {k:26s}", {a: round(float(b), 3) for a, b in res[f"{m} | {k}"].items()})
    json.dump(
        dict(
            note="Precision at 5 and recall at 10 are divided by the number that can be reached when a question has fewer than 5 or 10 relevant records.",
            documents=rag.stats(),
            summary=res,
            questions=Q,
            rows=rows,
        ),
        open(out / "retrieval.json", "w"),
        indent=1,
    )


def facts(text: str, items: list[dict]) -> list[str]:
    return unsupported_facts(text, " ".join(f"{e['text']} {e['date'] or ''}" for e in items))


def answers(out: Path) -> None:
    f = out / "answers.json"
    old = json.load(open(f)) if f.exists() else []
    done = {r["q"] for r in old}
    rng, Q = random.Random(6), questions()
    A = [q for q in Q if q["kind"] != "method"]
    byk = lambda k: [q for q in A if q["kind"] == k]
    pick = (
        rng.sample(byk("place, period and signal"), min(10, len(byk("place, period and signal"))))
        + rng.sample(byk("one event"), min(6, len(byk("one event"))))
        + [q for q in Q if q["kind"] == "method"][::2]
        + [dict(kind="cannot be answered", q=q, relevant=[]) for q in UNANSWERABLE]
    )
    for q in pick:
        if q["q"] in done:
            continue
        r = rag.ask(q["q"])
        base, info = llm.chat_text(
            "You are a helpful assistant for satellite change analysis. Answer the question in at most four short sentences.",
            q["q"],
            max_tokens=200,
        )  # the same model without evidence
        old.append(
            dict(
                q=q["q"],
                kind=q["kind"],
                relevant=q["relevant"],
                grounded=r,
                without_evidence=dict(
                    text=base, unsupported=facts(base, r["evidence"]) if r["evidence"] else None, model=info
                ),
            )
        )
        json.dump(old, open(f, "w"), indent=1)
        print(
            q["kind"],
            "|",
            q["q"],
            "| answered",
            r["answered"],
            "| shown",
            sum(len(r[k]) for k in ("observations", "predictions", "interpretations")),
            "removed",
            len(r["rejected"]),
            (r.get("model") or {}).get("seconds"),
            flush=True,
        )


DEVELOPMENT_EVENTS = set(
    filter(None, os.environ.get("DEV_EVENTS", "").split(","))
)  # events that were read while the text rules were written: never part of the evaluation


def explanations(out: Path) -> None:
    f = out / "explanations.json"
    old = json.load(open(f)) if f.exists() else []
    done = {r["event_id"] for r in old}
    E = [e for e in events() if e["event_id"] not in DEVELOPMENT_EVENTS and not e["roi_name"].endswith(" watch")]
    pick = []
    for name in sorted(
        {e["roi_name"] for e in E if e.get("roi_name")}
    ):  # per region: most dates, largest, and one small single-date event
        R = [e for e in E if e["roi_name"] == name]
        n = lambda e: (e.get("confidence") or {}).get("supporting_observation_dates") or 1
        pick += list(
            {
                e["event_id"]: e
                for e in (
                    max(R, key=lambda e: (n(e), e.get("affected_area_ha") or 0)),
                    max(R, key=lambda e: e.get("affected_area_ha") or 0),
                    min((e for e in R if n(e) == 1), key=lambda e: e.get("affected_area_ha") or 0, default=R[0]),
                )
            }.values()
        )
    for e in pick:
        if e["event_id"] in done:
            continue
        x = explain.explain_event(e["event_id"])
        free, info = llm.chat_text(
            "You explain changes seen in satellite images.",
            f"Explain this change event in five short sentences: what changed, where, how it developed, and why.\n{label(e['change_category'])} in {e['roi_name']}, {e.get('affected_area_ha') or 0:.2f} ha, first seen {e['first_observed_at']}, last seen {e['last_observed_at']}.",
            max_tokens=260,
        )
        old.append(
            x
            | dict(
                roi_name=e["roi_name"],
                without_evidence=dict(text=free, unsupported=facts(free, x["evidence"]), model=info),
            )
        )
        json.dump(old, open(f, "w"), indent=1)
        print(
            e["roi_name"],
            e["event_id"],
            {k: len(x[k]) for k in ("observations", "interpretations", "predictions", "rejected")},
            x["uncertainty"],
            x["model"]["seconds"],
            flush=True,
        )


def agent(out: Path) -> None:
    from terramind.geo import bbox_to_polygon
    from terramind.investigator import Investigation

    f = out / "agent.json"
    old = json.load(open(f)) if f.exists() else []
    done = {r["roi_name"] for r in old}
    st = json.load(open(out.parent / "exp_d_state.json"))
    ask = {
        "Akurdi / Pimpri": "Which places changed from open land to buildings, and how sure is that?",
        "Navi Mumbai": "What is the largest lasting change in this area and how did it develop?",
        "Thane Creek": "Did the plants along the creek change for good or only with the seasons?",
        "Manhattan": "Is there evidence of new buildings, and does an independent source agree?",
    }
    for name, q in ask.items():
        if name in done:
            continue
        t = time.time()
        r = Investigation(q, bbox_to_polygon(*st[name]["bbox"])).run()
        old.append(r | dict(roi_name=name, seconds=round(time.time() - t, 1)))
        json.dump(old, open(f, "w"), indent=1)
        print(
            name,
            [f"{s['action']}:{s['status']}" for s in r["steps"]],
            {k: len(r[k]) for k in ("observations", "interpretations", "predictions", "rejected")},
            r["uncertainty"],
            old[-1]["seconds"],
            flush=True,
        )


if __name__ == "__main__":
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    event_store.DB_PATH = Path(os.environ["TERRAMIND_DB_PATH"])
    {"retrieval": retrieval, "answers": answers, "explain": explanations, "agent": agent}[sys.argv[1]](out)
