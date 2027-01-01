"""How good are the records that the search hands to the AI model? Precision, recall and the handling of questions without an answer.

    python tests/eval/retrieval.py                       # words only
    python tests/eval/retrieval.py --embed               # words and meaning, needs the embedding server
    python tests/eval/retrieval.py --repo ../GeoPulse-1.5.0

The right records of a question come from the plain rows of `world.truth` and from the note that explains the word, never from the code under test."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
K = 8
NOTES = [("What does NDVI mean?", "ndvi"), ("Which index shows built-up land?", "ndbi"), ("How does radar see through clouds?", "radar"), ("Is the evidence score a probability?", "confidence"), ("How are changes joined into one event?", "events"), ("How is urban growth predicted?", "growth"), ("How does the building network work?", "cnn"), ("What happens on cloudy days?", "clouds")]
FILTERS = [("vegetation loss in Jammu", dict(area="Jammu", category="vegetation_loss_signal")), ("new construction in Mysuru", dict(area="Mysuru", category="new_construction_signal")), ("more water near Jammu", dict(area="Jammu", category="water_increase_signal")),
           ("places in Hinjawadi where plants disappeared", dict(area="Hinjawadi", category="vegetation_loss_signal")), ("lakes that got smaller in Jammu", dict(area="Jammu", category="water_decrease_signal")), ("buildings that appeared in Mysuru", dict(area="Mysuru", family="building"))]
NOTHING = ["Who won the cricket world cup?", "Give me a recipe for biryani", "What is the capital of France?", "Write a poem about love", "How do I repair a bicycle tyre?", "bitcoin price forecast"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(HERE.parents[1]))
    ap.add_argument("--embed", action="store_true")
    ap.add_argument("--db", help="keep the prepared database here, so that the vectors are calculated once")
    ap.add_argument("--out")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    data = Path(a.db or tempfile.mkdtemp(prefix="gp-ret-"))
    data.mkdir(parents=True, exist_ok=True)
    os.environ.update(TERRAMIND_DB_PATH=str(data / "e.sqlite"), TERRAMIND_DATA_DIR=str(data / "d"), GEOPULSE_AREA_CHECK="0", GEOPULSE_ONLINE_GEOCODER="0", TERRAMIND_LOG_LEVEL="ERROR")
    if not a.embed:
        os.environ["GEOPULSE_EMBED_URL"] = "http://127.0.0.1:9"
    sys.path.insert(0, str(Path(a.repo).resolve()))
    from terramind import event_store, rag

    event_store.DB_PATH = data / "e.sqlite"
    import world
    from questions import T

    keep = data / "truth.json"
    if keep.exists():
        rows = json.loads(keep.read_text())
    else:
        rows = world.build()
        rag.index_all()
        keep.write_text(json.dumps(rows, default=str))
    truth = T(rows)
    if a.embed:
        rag.embed_missing()
    mode, out = "hybrid" if a.embed else "keyword", []
    rag.retrieve("warm up", 1, mode=mode)
    for q, note in NOTES:
        t = time.time()
        got = rag.retrieve(q, K, mode=mode)["items"]
        refs = [d["ref_id"] for d in got if d["kind"] == "method"]
        out.append({"q": q, "type": "note", "found": note in refs, "rank": next((i + 1 for i, d in enumerate(got) if d["kind"] == "method" and d["ref_id"] == note), None), "n": len(got), "s": time.time() - t})
    for q, f in FILTERS:
        t, right = time.time(), truth.f(**f).ids
        got = [d["ref_id"] for d in rag.retrieve(q, K, mode=mode)["items"]]
        hit = sum(r in right for r in got)
        out.append({"q": q, "type": "records", "precision": hit / max(len(got), 1), "recall": hit / min(K, len(right)), "n": len(got), "s": time.time() - t})
    for q in NOTHING:
        t = time.time()
        out.append({"q": q, "type": "nothing", "n": len(rag.retrieve(q, K, mode=mode)["items"]), "s": time.time() - t})
    by = lambda k: [x for x in out if x["type"] == k]
    mean = lambda v: round(sum(v) / max(len(v), 1), 3)
    res = {"mode": mode, "note_found": mean([x["found"] for x in by("note")]), "note_first": mean([x["rank"] == 1 for x in by("note")]), "precision_at_8": mean([x["precision"] for x in by("records")]), "recall_at_8": mean([x["recall"] for x in by("records")]),
           "nothing_returned_when_nothing_fits": mean([x["n"] == 0 for x in by("nothing")]), "records_for_unfitting_questions": mean([x["n"] for x in by("nothing")]), "median_ms": round(sorted(x["s"] for x in out)[len(out) // 2] * 1000, 1)}
    print(json.dumps(res, indent=1))
    if a.v:
        for x in out:
            print(x)
    if a.out:
        Path(a.out).write_text(json.dumps(res | {"questions": out}, indent=1))


if __name__ == "__main__":
    main()
