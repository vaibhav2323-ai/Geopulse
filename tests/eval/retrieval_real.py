"""How good are the records that the search finds in a real, finished scan? Words and facts only, no model.

    python tests/eval/retrieval_real.py --db /path/to/events.sqlite [--repo ../other-version]

For each question: fit (kind and dates as the question says, taken from the plain columns of the database), supported (share of the found
changes with some or strong evidence, where the question asks for what matters), and repeats (found changes within 150 m of a better one)."""
import argparse
import json
import math
import os
from pathlib import Path
import sqlite3
import sys

K = 8
B, VL, VG, R = "building", ("vegetation_loss_signal",), ("vegetation_gain_signal",), "radar"
ASK = [("Where were new buildings built?", dict(family=B)), ("Show construction in Hinjawadi", dict(family=B)), ("new buildings in 2024", dict(family=B, year=2024)), ("Which places lost vegetation?", dict(cats=VL)), ("where did trees disappear in 2023", dict(cats=VL, year=2023)),
       ("places where plants grew back", dict(cats=VG)), ("What changed on radar in 2026?", dict(family=R, year=2026)), ("building sites near Pirangut", dict(family=B)), ("largest vegetation loss", dict(cats=VL)), ("construction since 2025", dict(family=B, since=2025)),
       ("urban expansion in Hinjawadi", dict(family=B)), ("deforestation in Hinjawadi", dict(cats=VL)), ("What are the most important changes in Hinjawadi?", {}), ("What changed here?", {}), ("Which areas changed most?", {})]
NOTES = [("How sure are these results?", {"confidence"}), ("Is this definitely new construction?", {"confidence", "cnn"}), ("Why can small houses be missed?", {"cnn", "ndvi", "limits"}), ("What does the radar measure?", {"radar"}), ("Explain the vegetation index", {"ndvi"}), ("Can clouds hide a change?", {"clouds"}),
         ("What is an event in GeoPulse?", {"events"}), ("how do you forecast growth", {"growth"}), ("what is ndbi", {"ndbi"}), ("How do you detect water?", {"mndwi", "water"})]

# written by the same author as the rules for notes, in the same hour, and not looked at while writing them: a weak test, but not the one they were fitted to
NEW_NOTES = [("Can I trust this result?", {"confidence", "accuracy"}), ("Why is the start date a range?", {"onset"}), ("What does the outline show?", {"outline"}), ("How small can a change be?", {"limits"}), ("Which satellites do you use?", {"satellites"}), ("How accurate is the building detection?", {"accuracy", "cnn"}),
             ("Is the forecast reliable?", {"forecast", "growth"}), ("What is mndwi?", {"mndwi"}), ("How big is a hectare?", {"hectare"}), ("How are detections linked together?", {"events"}), ("Does radar work at night?", {"radar"}), ("Are you certain it is a building?", {"confidence", "cnn", "accuracy"}),
             ("Could this be a mistake?", {"accuracy", "confidence"}), ("Why don't I see my house?", {"limits"}), ("Do shadows matter?", {"clouds", "limits", "ndvi"})]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    os.environ.update(GEOPULSE_EMBED_URL="http://127.0.0.1:9", GEOPULSE_AREA_CHECK="0", GEOPULSE_ONLINE_GEOCODER="0", TERRAMIND_LOG_LEVEL="ERROR", TERRAMIND_DB_PATH=a.db)
    sys.path.insert(0, a.repo)
    from terramind import event_store, rag

    event_store.DB_PATH = Path(a.db)
    c = sqlite3.connect(a.db)
    c.row_factory = sqlite3.Row
    row = {r["event_id"]: dict(r) for r in c.execute("SELECT * FROM gp_event_index")}
    fits = lambda e, f: (not f.get("family") or e["family"] == f["family"]) and (not f.get("cats") or e["category"] in f["cats"]) and (not f.get("year") or e["first"][:4] <= str(f["year"]) <= e["last"][:4]) and (not f.get("since") or e["last"][:4] >= str(f["since"]))
    far = lambda a_, b: math.hypot((a_["lon"] - b["lon"]) * 105_500, (a_["lat"] - b["lat"]) * 110_900)
    rag.retrieve("warm up", 1, mode="keyword")
    res, ms, mean = [], [], lambda v: round(sum(v) / max(len(v), 1), 3)
    for q, f in ASK:
        g = rag.retrieve(q, K, mode="keyword")
        ms.append(g["diagnostics"]["ms"])
        ev = [row[d["ref_id"]] for d in g["items"] if d["kind"] == "event"]
        rep = sum(any(far(e, x) < 150 for x in ev[:i]) for i, e in enumerate(ev))
        res.append({"q": q, "n": len(g["items"]), "changes": len(ev), "fit": mean([fits(e, f) for e in ev]), "supported": mean([(e["level"] or 0) >= 1 for e in ev]), "repeats": rep})
    notes = []
    for q, ok in NOTES + NEW_NOTES:
        g = rag.retrieve(q, K, mode="keyword")
        refs = [d["ref_id"] for d in g["items"] if d["kind"] == "method"]
        notes.append({"q": q, "found": bool(ok & set(refs)), "first": bool(g["items"]) and g["items"][0]["ref_id"] in ok, "refs": refs[:3], "n": len(g["items"])})
    if a.v:
        for x in (*res, *notes):
            print(x)
    old, notes = notes[:len(NOTES)], notes[len(NOTES):]
    print("new note questions:", json.dumps({"note_found": mean([x["found"] for x in notes]), "note_first": mean([x["first"] for x in notes])}))
    notes = old
    print(json.dumps({"answered_with_changes": mean([x["changes"] > 0 for x in res]), "fit": mean([x["fit"] for x in res]), "supported": mean([x["supported"] for x in res]), "repeats_per_question": mean([x["repeats"] for x in res]), "note_found": mean([x["found"] for x in notes]), "note_first": mean([x["first"] for x in notes]), "median_ms": sorted(ms)[len(ms) // 2]}))


if __name__ == "__main__":
    main()
