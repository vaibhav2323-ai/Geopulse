"""How many questions are read rightly by the fixed rules and then counted by the database.   usage: ask_rules.py owner|dev|held_out [CODE_FOLDER]   (reads TERRAMIND_DB_PATH)
A question counts as right when kind of question, kind of change, places, period and lasting/yearly are all as written in questions.json."""
from datetime import date
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, sys.argv[2] if len(sys.argv) > 2 else str(HERE.parents[1]))
from terramind import event_store, questions  # noqa: E402

TODAY = date.today()
event_store.DB_PATH = Path(os.environ["TERRAMIND_DB_PATH"])


def wrong(c, p):
    if c.get("model"):
        return None if p is None else f"read as {p.intent}, but needs the evidence search"
    if p is None:
        return "not understood"
    f, out = p.flt, []
    if c.get("ask_area"):
        return None if getattr(p, "need_area", False) else f"counted in {p.where} without saying that no area is selected"
    if p.intent != c["intent"]:
        out.append(f"read as {p.intent}")
    kind = (f.get("families") or f.get("categories") or [None])[0]
    if kind != c.get("what") and not (c.get("what") == "building" and kind == "new_construction_signal"):
        out.append(f"kind {kind}")
    if f.get("stays") != c.get("stays"):
        out.append(f"stays {f.get('stays')}")
    if c.get("places"):
        got = [r["name"] for r in getattr(p, "regions", None) or ([p.region] if p.region else [])]
        if sorted(got) != sorted(c["places"]):
            out.append(f"places {got}")
    if c.get("near") and not (f.get("bbox") or f.get("event_ids") is not None):
        out.append("no surroundings")
    want = c.get("period")
    got = p.period or f.get("seen")
    if isinstance(want, str):
        y = TODAY.year - int(want[4:])
        if not (got and abs((date.fromisoformat(got[0]) - date(y, TODAY.month, 1)).days) <= 366):
            out.append(f"period {got}")
    elif want and list(got or []) != want:
        out.append(f"period {got}")
    return "; ".join(out) or None


cases = json.loads((HERE / "questions.json").read_text())[sys.argv[1]]
ok = 0
for c in cases:
    w = wrong(c, questions.parse(c["q"]))
    ok += w is None
    print("ok   " if w is None else "WRONG", c["q"], "" if w is None else f"   [{w}]")
print(f"{ok} of {len(cases)}")
