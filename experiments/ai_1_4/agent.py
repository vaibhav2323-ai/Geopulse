"""Investigations and word questions: time by stage, and whether the answer holds the fact that the question asked for. Every expected fact is computed from the stored data.
usage: agent.py CODE_FOLDER OUT.json agent|words [case,case]     (reads TERRAMIND_DB_PATH; language model at GEOPULSE_LLM_URL, embedding at GEOPULSE_EMBED_URL)"""
import json
import os
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, sys.argv[1])
os.environ["GEOPULSE_AUTH"] = "off"
from terramind import event_store, intelligence as I, llm, rag  # noqa: E402

event_store.DB_PATH = Path(os.environ["TERRAMIND_DB_PATH"])
AREA = {r["name"]: r["geometry"] for r in reversed(event_store.list_rois())}


def cases():
    def years(name, fam):
        t = {y["year"]: sum(v["area_ha"] for v in y["by_category"].values()) for y in I.timeline(geometry=AREA[name], families=[fam])}
        return [str(y) for y in sorted(t, key=t.get, reverse=True)]
    largest = I.find(geometry=AREA["Ulwe"], families=["building"], sort="largest", limit=1)["events"][0]
    one = I.find(geometry=AREA["Akurdi / Pimpri"], families=["building"], limit=1)["events"][0]
    like = [x["event_id"] for x in I.similar(one["event_id"], elsewhere=True)]
    out = [("peak year", "In which year was the most vegetation lost here?", AREA["Hinjawadi, Pune"], None, [years("Hinjawadi, Pune", "vegetation")[0]]),
           ("largest", "What is the largest building change here and when did it happen?", AREA["Ulwe"], None, [largest["event_id"] + "|" + re.escape(f"{largest['area_ha']:.2f}")]),
           ("radar", "Do the radar images confirm what the optical images show in this area?", AREA["Navi Mumbai airport"], None, [r"[Rr]adar", r"\b\d+ (of|out of) |\b\d+ ?%"]),
           ("similar", "Has something similar happened somewhere else?", None, one["event_id"], ["|".join(like)]),
           ("open", "What happened at this place and how sure is it?", None, one["event_id"], [one["event_id"] + "|" + re.escape(f"{one['area_ha']:.2f}"), one["first"][:4]])]
    return out


WORDS = [("Why did vegetation disappear in Hinjawadi?", r"\d"), ("What does a radar signal say about new buildings?", r"rough|structure|build"),
         ("What could explain the changes at the Navi Mumbai airport?", r"may|might|could|possib"), ("How are the new buildings in Ulwe connected with the loss of vegetation?", r"TM-|may|might|could|possib|\d")]


def timed():
    """Collects the seconds and tokens of every request to a model."""
    log = []
    real = llm._session.post

    def post(url, **k):
        t = time.time()
        r = real(url, **k)
        row = {"what": "embedding" if "embed" in url else "language", "start": t, "seconds": time.time() - t}
        log.append(row)
        if k.get("stream"):
            lines = r.iter_lines

            def iter_lines(*a, **kw):
                for n, x in enumerate(lines(*a, **kw)):
                    if n == 0:
                        row["first"] = time.time() - t
                    row["seconds"] = time.time() - t
                    if b'"timings"' in x:
                        row["timings"] = json.loads(x[6:]).get("timings")
                    yield x
            r.iter_lines = iter_lines
        elif "chat" in url:
            row["timings"] = r.json().get("timings")
        return r
    llm._session.post = post
    return log


def stages(log, t0):
    """Seconds spent reading and writing by the language model, and by the embedding model."""
    s = {"model calls": sum(x["what"] == "language" for x in log), "read tokens": 0, "read s": 0.0, "written tokens": 0, "write s": 0.0, "embedding s": round(sum(x["seconds"] for x in log if x["what"] == "embedding"), 2)}
    for x in log:
        if t := x.get("timings"):
            s["read tokens"] += t["prompt_n"]
            s["read s"] += t["prompt_ms"] / 1000
            s["written tokens"] += t["predicted_n"]
            s["write s"] += t["predicted_ms"] / 1000
    return {k: round(v, 1) for k, v in s.items()}


if __name__ == "__main__":
    code, out, what = sys.argv[1:4]
    only = sys.argv[4].split(",") if len(sys.argv) > 4 else None
    log, rows = timed(), []
    todo = [c for c in cases() if not only or c[0] in only] if what == "agent" else [(q, q, None, None, [w]) for q, w in WORDS if not only or str(WORDS.index((q, w))) in only]
    for name, q, g, eid, want in todo:
        log.clear()
        first, t = {}, time.time()

        def part(d):
            if any(d.get(k) for k in ("observations", "predictions", "interpretations")):
                first.setdefault("s", time.time() - t)
        if what == "agent":
            from terramind.investigator import Investigation
            r = Investigation(q, g, eid, partial=part).run()
        else:
            r = rag.ask(q, partial=part)
        sec = time.time() - t
        said = " ".join(c["text"] for k in ("observations", "predictions", "interpretations") for c in r.get(k, []))
        m = stages(log, t)
        rows.append({"case": name, "seconds": round(sec, 1), "first statement s": round(first.get("s", sec), 1), **m, "other s": round(sec - m["read s"] - m["write s"] - m["embedding s"], 1), "fact": all(re.search(w, said) for w in want), "wanted": want,
                     "statements": sum(len(r.get(k, [])) for k in ("observations", "predictions", "interpretations")), "refused": [x["text"] + " | " + x["reason"] for x in r.get("rejected", [])], "steps": [f"{s['action']} {s['status']} {s.get('seconds', '')} ({s['planned_by']})" for s in r.get("steps", [])],
                     "route": r.get("route"), "said": said})
        print(json.dumps({k: v for k, v in rows[-1].items() if k not in ("wanted", "refused", "said")}), flush=True)
        Path(out).write_text(json.dumps(rows, indent=1))
    print("total", round(sum(r["seconds"] for r in rows), 1), "facts", sum(r["fact"] for r in rows), "of", len(rows))
