"""Answers that the assistant writes from stored facts by fixed rules: about one change, about a word or a score, and numbers.

Every answer has the same parts, and each part is empty when the data has nothing for it:
  text      the direct answer, in one or two sentences
  shows     what the data shows, each line with its kind of statement (observed, measured, model, human)
  reading   what that may mean. Always a possibility, never a fact
  sources   the changes, images and notes behind it, each one can be opened
  limits    what this cannot say
  next      the suggested next step"""
from __future__ import annotations

import json
from typing import Any

from . import analytics, event_store, insights, intelligence, questions, rag

NEAR_KM = 1.0
LIMIT = "Satellites show that the ground changed. They do not show who did it, why, or whether it was allowed."


def _d(iso: str | None) -> str:
    return questions._day(iso[:10]) if iso else "an unknown day"


def _source(i: dict) -> list[dict[str, Any]]:
    out = [{"label": f"{i['headline']}, {i['where'] or i['area'] or ''}".strip(", "), "event_id": i["event_id"], "link": f"/event/?id={i['event_id']}"}]
    days = sorted({d for e in i["evidence"] for d in (e.get("ref") or {}).get("dates", [])})
    if days:
        out.append({"label": f"Satellite images of {', '.join(_d(d) for d in days[:4])}" + (f" and {len(days) - 4} more" if len(days) > 4 else ""), "event_id": i["event_id"], "link": f"/event/?id={i['event_id']}"})
    return out


def about(event_id: str, asked: str) -> dict[str, Any] | None:
    """One question about one change, answered from its card (insights.py). None when the change does not exist in this project."""
    i = insights.of_event(event_id)
    if i is None:
        return None
    name, where = i["headline"], i["where"] or i["area"]
    parts = {p["key"]: p for p in i["reliability"]}
    others = [f"{o['text']}. {o['because']}." for o in i["could_also_be"]]
    out: dict[str, Any] = {"event_id": event_id, "shows": [], "reading": [], "sources": _source(i), "limits": None, "next": i["action"]["text"], "suggest": ["How sure is this?", "What else could it be?", "What else changed close to this?"]}
    shows = [{"type": e["type"], "text": e["text"]} for e in i["evidence"]]
    summary = f"Strength of the signal: {parts['detection']['word'].lower()}. Quality of the pictures: {parts['pictures']['word'].lower()}. Sureness of the meaning: {parts['meaning']['word'].lower()}."
    if asked == "sure":
        out |= {"text": f"{i['status']}. {summary}", "shows": [{"type": "model", "text": f"{p['name']}: {p['word'].lower()}. {p['text']}."} for p in i["reliability"]], "reading": others, "limits": "These levels count evidence. GeoPulse gives no percentage, because none was measured for a single change.", "suggest": ["What else could it be?", "When did this start?", "What should I do next?"]}
    elif asked == "real":
        c = i["confidence"]
        lead = {"strong": "There is good evidence that this is real, but only a look at the pictures or the place can prove it.", "fair": "Some evidence speaks for it, but it is not proven.", "weak": "The evidence is weak. It may not be what it looks like."}[parts["meaning"]["level"]]
        out |= {"text": ("A person looked at the pictures and confirmed it." if i["review"] == "confirmed" else "A person marked it as not real." if i["review"] == "rejected" else lead) + (f" For it: {'. '.join(c['for'])}." if c["for"] else "") + (f" Against it: {'. '.join(c['against'])}." if c["against"] else ""), "shows": shows, "reading": others, "suggest": ["How sure is this?", "What else could it be?", "What should I do next?"]}
    elif asked == "else":
        out |= {"text": "It could also be one of these. " if others else "Nothing in the stored data speaks for another explanation. That does not rule one out.", "reading": others, "suggest": ["Why do you think this is real?", "What should I do next?"]}
        out["text"] = out["text"].strip()
    elif asked == "when":
        a, b, c = i["began_after"], i["first"], i["last"]
        text = (f"It began between {_d(a)} and {_d(b)}. " if a else f"It was first seen on {_d(b)}. ") + (f"It was last seen on {_d(c)}." if c != b else "It was seen on one date only.")
        out |= {"text": text, "shows": shows, "limits": "The start is a range, because nobody looked between two images.", "suggest": ["How big is this change?", "How sure is this?"]}
    elif asked == "size":
        size = insights.overview.size_text(i["area_ha"])
        out |= {"text": f"It covers {i['area_ha']:,.2f} ha{', ' + size.split(', ', 1)[1] if ', ' in size else ''}.", "shows": [s for s in shows if s["type"] == "measured"][:3], "limits": "The edge of a change can be off by about 10 m.", "suggest": ["When did this start?", "How sure is this?"]}
    elif asked == "next":
        out |= {"text": i["action"]["text"], "shows": [], "suggest": ["How sure is this?", "What else could it be?"]}
    elif asked == "cause":
        out |= {"text": f"That cannot be seen from space. The stored data does not show who did this, why, or whether there is a permit. It shows this: {i['what']}", "shows": shows, "reading": others, "limits": LIMIT, "next": "Ask the local planning office about the permit and the owner of this plot."}
    elif asked == "where":
        out |= {"text": f"It lies {where}, at {abs(i['lat']):.5f}° {'north' if i['lat'] >= 0 else 'south'}, {abs(i['lon']):.5f}° {'east' if i['lon'] >= 0 else 'west'}."}
    elif asked == "course":
        p = intelligence.describe(event_id) or {}
        out |= {"text": p.get("course") or i["what"], "shows": shows}
    elif asked == "near":
        got = intelligence.find(near=(i["lon"], i["lat"], NEAR_KM), limit=13)
        rest = [e for e in got["events"] if e["event_id"] != event_id][:12]
        n = got["total"] - (len(got["events"]) != len(rest) and any(e["event_id"] == event_id for e in got["events"]))
        kinds: dict[str, int] = {}
        for c in got["by_category"]:
            kinds[c["label"].split(" (")[0].lower()] = c["events"]
        out |= {"text": f"{n:,} other {'change is' if n == 1 else 'changes are'} stored within {NEAR_KM:g} km of it. The list starts with the most important." if n else f"No other change is stored within {NEAR_KM:g} km of it.", "events": rest, "next": "Open one of them to see whether both belong to the same site." if n else None, "suggest": ["How sure is this?", "Which one is the largest?"]}
    else:
        out |= {"text": f"{i['what']} {i['why']} {i['status']}.", "shows": shows, "reading": others, "limits": i["limits"]}
    out["event"] = {"event_id": event_id, "headline": name, "where": where, "family": i["family"], "status": i["status"]}
    return out


def explain(note_id: str) -> dict[str, Any] | None:
    """The method note behind a word. Notes are written by people and stand in data/knowledge.json."""
    k = next((k for k in json.loads(rag.KNOWLEDGE.read_text(encoding="utf-8")) if k["id"] == note_id), None)
    if k is None:
        return None
    return {"text": k["text"], "sources": [{"label": f"{k['title']}. {k['source']}", "link": k.get("url") or "/help/"}], "shows": [], "reading": [], "limits": None, "next": None, "suggest": [q for n, q in (("limits", "How small a building can you find?"), ("confidence", "Is the evidence score a probability?"), ("radar", "What does radar tell me?"), ("accuracy", "How accurate is GeoPulse?")) if n != note_id][:3]}


def register_link(flt: dict[str, Any], region: str | None, level: str | None = None) -> str:
    """The same changes as a list that can be checked line by line."""
    from urllib.parse import urlencode

    q = {"region": region, "family": ",".join(flt.get("families") or []), "category": ",".join(flt.get("categories") or []), "review": flt.get("review"), "start": (flt.get("seen") or flt.get("first_seen") or (None, None))[0], "end": (flt.get("seen") or flt.get("first_seen") or (None, None))[1], "level": level}
    q = {k: v for k, v in q.items() if v and v not in ("1900-01-01", "2999-12-31")}
    return "/events/" + (f"?{urlencode(q)}" if q else "")


def count(form: str, *, geometry: dict | None, region: dict | None, name: str, families=None, categories=None, what: str = "changes", start=None, end=None, new: bool = False, review=None, grade=None) -> dict[str, Any]:
    """Numbers for a frame: how many, how many hectares, per year or per kind. The database counts, on the real outlines of the chosen area."""
    flt: dict[str, Any] = {k: v for k, v in {"families": families, "categories": categories, "review": review, "sure": grade == "likely", "weak": grade == "possible"}.items() if v}
    if grade:
        from . import sites

        sites.settle()
    when = ""
    if start or end:
        flt["first_seen" if new else "seen"] = (start or "1900-01-01", end or "2999-12-31")
        from .dialog import _when

        when = _when({"start": start, "end": end})
    link = register_link(flt, region["name"] if region else None, {"likely": "sure", "possible": "low"}.get(grade)) if region or geometry is None else None
    if region:
        flt["roi_ids"] = region["roi_ids"]
    elif geometry:
        flt["event_ids"] = [e["event_id"] for e in intelligence.find(geometry=geometry, limit=1_000_000, **flt)["events"]]
    sql, a = intelligence.where_sql(**flt)
    with event_store._connect() as c:
        n, ha, ok, wait = c.execute(f"SELECT COUNT(*), COALESCE(SUM(i.area), 0), COUNT(*) FILTER (WHERE i.review='confirmed'), COUNT(*) FILTER (WHERE i.review='pending') FROM gp_event_index i WHERE {sql}", a).fetchone()
        last = None
        if form == "by_year":
            t, extra = ("", []) if not (start or end) else (" AND d.after BETWEEN ? AND ?", [start or "1900-01-01", end or "2999-12-31"])
            last = c.execute(f"SELECT substr(d.after, 1, 4) y, COUNT(DISTINCT d.event_id) n, SUM(d.area) ha FROM gp_detections d JOIN gp_event_index i ON i.event_id=d.event_id WHERE {sql}{t} GROUP BY 1 ORDER BY 1", (*a, *extra)).fetchall()
        if form == "by_area":
            last = [(r["name"], *c.execute(f"SELECT COUNT(*), COALESCE(SUM(i.area), 0) FROM gp_event_index i WHERE {intelligence.where_sql(**{**flt, 'roi_ids': r['roi_ids']})[0]}", intelligence.where_sql(**{**flt, "roi_ids": r["roi_ids"]})[1]).fetchone()) for r in analytics.regions()]
            last.sort(key=lambda r: -r[1])
    p = questions.Query("count", flt, what, name, when, region=region)
    if geometry and not region:
        from .geo import roi_bounds

        p.flt = {**flt, "bbox": roi_bounds(geometry)}
    says = {"confirmed": " that a person confirmed", "pending": " that nobody has checked yet", "rejected": " marked as not real"}.get(review or "", "")
    label = ("new " if new else "") + what
    noun = label if n != 1 else {"changes": "change"}.get(label, label.removesuffix("s") if label.endswith("changes") else label)
    unit = "" if noun.endswith(("change", "changes")) else " change" if n == 1 else " changes"
    counted = f"{n:,} {noun}{unit}{says}"
    table = None
    if form == "ha":
        text = f"{ha:,.1f} ha in {name}{when}, added up from {counted}."
    elif form == "by_year" and last:
        top = max(last, key=lambda r: r["n"])
        text = f"Most {label}{unit if unit else ''} in {name} were seen in {top['y']}: {top['n']:,}."
        table = {"columns": ["Year", "Changes seen", "Detected area (ha)"], "rows": [[int(r["y"]), r["n"], round(r["ha"], 1)] for r in last], "chart": "bar"}
    elif form == "by_area" and last:
        text = f"{last[0][0]} has the most {label}{unit}{says}{when}: {last[0][1]:,}." + (f" {last[-1][0]} has the fewest: {last[-1][1]:,}." if len(last) > 1 else "")
        table = {"columns": ["Area", "Changes", "Detected area (ha)"], "rows": [[r[0], r[1], round(r[2], 1)] for r in last], "chart": "bar"}
    elif form == "by_kind" and n:
        cats = analytics.categories(**flt)
        text, table = f"{counted} in {name}{when}. {cats[0]['name']} is the most frequent kind, with {cats[0]['events']:,}.", questions._cat_table(cats)
    else:
        text = f"{counted[:1].upper() + counted[1:]} {'is' if n == 1 else 'are'} stored in {name}{when}." if n else f"No {label}{says} {'is' if label == 'new construction' or label.endswith(('loss', 'gain')) else 'are'} stored in {name}{when}."
        if n and not review:
            text += f" They cover {ha:,.1f} ha added up. {ok:,} {'is' if ok == 1 else 'are'} confirmed by a person, {wait:,} wait for review."
    shows = [{"type": "measured", "text": f"{counted}, {ha:,.1f} ha added up."}] if form in ("by_year",) and last else []
    limits = analytics.OVERLAP_NOTE if form == "ha" else "The number of images differs between years, so this is not a growth rate." if form == "by_year" else "The areas differ in size and in their number of images, so the numbers alone do not show where more happens." if form == "by_area" else None
    return {"text": text, "table": table, "shows": shows, "reading": [], "sources": [{"label": "The same changes as a list", "link": link}] if link else [], "limits": limits, "note": questions._coverage(p), "counted": True, "next": None, "total": n}
