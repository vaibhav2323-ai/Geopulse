"""Investigation agent: does the finished report hold the fact that the question asked for? Every expected fact is computed from the stored data, not by a model.
usage: exp_agent.py OUT.json [path of another investigator.py to compare with, or -] [names of questions, separated by commas]     (reads TERRAMIND_DB_PATH, needs the language model)"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import time

import paths  # noqa: F401
from terramind import event_store, intelligence as I


def area(name):
    return next(r["geometry"] for r in event_store.list_rois() if r["name"] == name)


def cases():
    out = []

    def year(g, fam):
        t = {
            y["year"]: sum(v["area_ha"] for v in y["by_category"].values())
            for y in I.timeline(geometry=g, families=[fam])
        }
        return str(max(t, key=t.get)), t

    g = area("Hinjawadi test")
    y, _ = year(g, "vegetation")
    out.append(("peak year", "In which year was the most vegetation lost here?", g, None, [y]))
    g = area("Akurdi / Pimpri")
    y, t = year(g, "building")
    out.append(
        (
            "development",
            "How did construction develop over the years here?",
            g,
            None,
            [str(k) for k in sorted(t, key=t.get)[-2:]],
        )
    )
    g = area("Navi Mumbai")
    n = I.find(geometry=g, families=["radar"], limit=1)["total"]
    out.append(
        (
            "optical against radar",
            "Do the radar images confirm what the optical images show in this area?",
            g,
            None,
            [r"[Rr]adar", r"\b\d+ (of|out of) |\b\d+ ?%"],
        )
    )
    g = area("Manhattan")
    e = max(I.find(geometry=g, families=["building"], limit=100000)["events"], key=lambda e: e["area_ha"])
    out.append(
        (
            "largest",
            "What is the largest building change here and when did it happen?",
            g,
            None,
            [e["event_id"] + "|" + re.escape(f"{e['area_ha']:.2f}")],
        )
    )
    e = I.find(geometry=area("Hinjawadi test"), families=["building"], limit=1)["events"][0]
    out.append(
        (
            "similar",
            "Has something similar happened somewhere else?",
            None,
            e["event_id"],
            ["|".join(x["event_id"] for x in I.similar(e["event_id"], elsewhere=True))],
        )
    )
    out.append(
        (
            "future",
            "How much built-up land will there be here in 2029?",
            area("Jammu"),
            None,
            [r"2029", r"\d\d[, ]?\d{3}"],
        )
    )
    out.append(("nothing to go on", "Did a flood cover this area?", area("Manhattan"), None, ["NOT_ENOUGH"]))
    return out


def main(out, other=None, only=None):
    from terramind_api.main import _configure_db

    _configure_db()
    if other not in (None, "-"):
        spec = importlib.util.spec_from_file_location("other", other)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    else:
        from terramind import investigator as m
    from terramind_api.handlers import stored_prediction

    extra = {} if other not in (None, "-") else {"prediction": stored_prediction}
    rows = []
    for name, q, g, eid, want in cases():
        if only and name not in only.split(","):
            continue
        t = time.time()
        try:
            r = m.Investigation(q, g, eid, **extra).run()
        except Exception as exc:
            r = {"error": f"{type(exc).__name__}: {exc}"}
        said = " ".join(c["text"] for k in ("observations", "predictions", "interpretations") for c in r.get(k, []))
        ok = (
            (r.get("enough") is False and not r.get("observations"))
            or bool(re.search(r"\b(no|not)\b[^.]{0,60}(water|flood)", said))
            if want == ["NOT_ENOUGH"]
            else all(re.search(w, said) for w in want)
        )
        row = {
            "case": name,
            "fact_in_report": ok,
            "seconds": round(time.time() - t, 1),
            "steps": [f"{s['action']}:{s['status']}" for s in r.get("steps", [])],
            "statements": sum(len(r.get(k, [])) for k in ("observations", "predictions", "interpretations")),
            "removed_by_check": len(r.get("rejected", [])),
            "uncertainty": r.get("uncertainty"),
            "message": r.get("message") or r.get("error"),
            "said": said,
            "wanted": want,
        }
        rows.append(row)
        print(
            name,
            ok,
            row["seconds"],
            row["steps"],
            row["removed_by_check"],
            row["message"] or "",
            "\n   ",
            said[:700],
            flush=True,
        )
        json.dump(
            {
                "cases": rows,
                "facts_right": sum(r["fact_in_report"] for r in rows),
                "n": len(rows),
                "median_seconds": sorted(r["seconds"] for r in rows)[len(rows) // 2],
            },
            open(out, "w"),
            indent=1,
        )


if __name__ == "__main__":
    main(*sys.argv[1:])
