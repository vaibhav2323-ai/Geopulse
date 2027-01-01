"""One change told for a decision: what happened, where, when, why it matters, what shows it, how reliable that is, what else it could be, and what to do next.

Every sentence is written by rules from stored numbers. Nothing comes from a language model, and no percentage of certainty is invented: reliability
is told in three parts (how clear the signal is, how good the pictures are, how sure the meaning is), each with its reasons.

Every piece of evidence says what kind of statement it is:
  observed   a detection or an image that is stored
  measured   a number calculated from the images
  model      the opinion of the building network
  human      the decision of a person
The explanations under `could_also_be` are possibilities. They are only listed when something in the stored data speaks for them, and that reason is named."""
from __future__ import annotations

from datetime import date
import json
from typing import Any

from . import event_store, intelligence, memo, overview, sites
from .sites import BARE, BUILD, GREEN_DOWN, GREEN_UP, LESS_BARE, ROUGH, SMOOTH, WATERY, WET_DOWN, WET_UP

SEEN = {"ndvi": "plant cover", "ndbi": "sign of bare or built-up ground", "mndwi": "sign of open water", "ndwi": "sign of open water", "sar": "radar echo"}
PARTS = {"detection": "How clear the signal is", "pictures": "How good the pictures are", "meaning": "How sure the meaning is"}
WORD = {"strong": "Strong", "fair": "Fair", "weak": "Weak"}
FLAG_TEXT = {"low_clear_fraction": "Clouds or shadow cover more than 30% of one of the images", "cross_platform_pair": "The two images come from different satellites of the same family",
             "small_relative_to_pixel_size": "The change covers only a few cells of the image", "river_bed": "It lies in a river bed or on a shore", "landsat7_slc_off_stripes": "One image has the missing stripes of Landsat 7",
             "scene_mostly_nodata": "A large part of one image is empty", "partial_roi_coverage": "One image covers only a part of the area"}
STATUS = {"pending": "Not checked by a person yet", "confirmed": "Confirmed by a person", "rejected": "Marked as not real by a person", "needs_more_evidence": "A person wants more evidence"}


def _month(d: str) -> str:
    return f"{date.fromisoformat(d[:10]):%B %Y}"


def _flag(f: str) -> str | None:
    if f.startswith("season_mismatch_"):
        return f"The two images are {f.split('_')[-1].rstrip('d')} days apart in the calendar of the year, so plants and soil differ by season"
    if f == "same_in_an_earlier_year":
        return "Radar saw the same echo in this month of an earlier year"
    return FLAG_TEXT.get(f)


def _strength(dets: list[dict]) -> tuple[str, str]:
    """Distance of the clearest detection from the limit it had to pass."""
    best, text = 0.0, "No detection is stored any more"
    for d in dets:
        t, v = d.get("threshold"), abs(d.get("mean_delta") or 0)
        if d["index"] == "cnn":
            x = 1.9 if v >= sites.SCORE_HITS[0][0] else 1.0        # six of ten right is not strong
            say = f"The building network gives {v:.2f} of 1. In a test, {next(h for s, h in sites.SCORE_HITS if v >= s)} such marks were new buildings"
        elif t:
            x = v / t
            say = f"The {SEEN.get(d['index'], d['index'])} changed {x:.1f} times as much as the limit for a detection"
        else:
            continue
        if x > best:
            best, text = x, say
    return ("strong" if best >= 2 else "fair" if best >= 1.4 else "weak"), text


def _pictures(dets: list[dict], times: int) -> tuple[str, str]:
    flags = {f for d in dets for f in d.get("uncertainty_flags") or []}
    said = [t for f in sorted(flags) if (t := _flag(f)) and f != "cross_platform_pair"]
    n = len({x["item_id"] for d in dets for x in (d["before"], d["after"])})
    if said:
        return ("weak" if len(said) > 1 or any(f.startswith(("season", "low_clear", "scene")) for f in flags) else "fair"), ". ".join(said)
    return ("strong" if times > 1 and n > 2 else "fair"), f"{n} images used, none with much cloud, a different season or missing parts" + ("" if times > 1 else ". Only one pair of dates shows it")


def _meaning(s: dict) -> tuple[str, str]:
    c = s["confidence"]
    if s["review"] == "confirmed":
        return "strong", "A person looked at the pictures and confirmed it"
    if s["category"] in (ROUGH, SMOOTH):
        return "weak", "Only radar shows this. Radar sees that the surface changed, and cannot tell what was built, removed or grown"
    level = {"high": "strong", "medium": "fair", "low": "weak"}[c["level"]]
    return level, ". ".join((c["for"] if level != "weak" else c["against"])[:2] or c["for"][:1] or c["against"][:1])


def _else(s: dict, dets: list[dict]) -> list[dict[str, str]]:
    """Other explanations, each with the stored fact that speaks for it."""
    c, cat, out = s["confidence"], s["category"], []
    if WATERY in c["against"]:
        out.append({"text": "Moving water or sand", "because": WATERY})
    if c["seasonal"]:
        out.append({"text": "The normal change of the seasons", "because": next((a for a in c["against"] if "season" in a or "yearly" in a), "The images are from different times of the year")})
    elif cat in (GREEN_DOWN, GREEN_UP, BARE, LESS_BARE) and c.get("stays") != "lasting" and s["review"] != "confirmed":
        out.append({"text": "A harvest, a new crop or a dry year" if cat in (GREEN_DOWN, BARE) else "A crop or a wet year", "because": "It is not proven yet that the change lasted"})
    if c.get("stays") == "returned":
        out.append({"text": "A change that has gone back", "because": "The newest images are near the old values again"})
    if cat == BUILD and "sar" not in c["methods"]:
        out.append({"text": "Bare soil, a bright roof or a field that looks like a building", "because": "Radar did not see a change here in the same period"})
    if cat in (ROUGH, SMOOTH) and c["methods"] == ["sar"]:
        out.append({"text": "Wet or ploughed soil, or taller plants", "because": "No optical image shows a change here"})
    if cat in (WET_UP, WET_DOWN) and c["times"] < 2:
        out.append({"text": "The water level of that one day", "because": "Only one pair of dates shows it"})
    if any("low_clear_fraction" in (d.get("uncertainty_flags") or []) for d in dets):
        out.append({"text": "Cloud or cloud shadow", "because": FLAG_TEXT["low_clear_fraction"]})
    return out


def factors(s: dict) -> list[dict[str, Any]]:
    """Why this place comes early or late in the list. `effect` is up, down or none. The same parts are multiplied in `overview.importance`."""
    c, n = s["confidence"], len(s["confidence"]["methods"])
    both = any(t.startswith("Radar and optical satellites show it on") for t in c["for"])
    matters = overview.MATTERS.get(s["category"], 0.3)
    out = [{"key": "evidence", "name": "Evidence", "effect": {"high": "up", "medium": "none", "low": "down"}[c["level"]], "text": overview.SURE_TEXT[c["level"]]},
           {"key": "agreement", "name": "Independent signals", "effect": "up" if both else "none" if n > 1 else "down", "text": "Radar and optical images agree" if both else f"{n} methods show it" if n > 1 else "One method shows it"},
           {"key": "persistence", "name": "Does it last", "effect": "down" if overview._passing(s) else "up" if c.get("stays") == "lasting" or c["times"] > 1 else "none",
            "text": "Looks like the season, went back, or lies on water" if overview._passing(s) else "Still there in the newest images" if c.get("stays") == "lasting" else f"Seen in {c['times']} separate periods" if c["times"] > 1 else "Seen in one period"},
           {"key": "size", "name": "Size", "effect": "up" if s["area_ha"] >= 1 else "none" if s["area_ha"] >= 0.1 else "down", "text": overview.size_text(s["area_ha"])},
           {"key": "recency", "name": "How recent", "effect": "up" if s.get("recent") else "down", "text": "It shows in the newest images of this area" if s.get("recent") else f"Last seen in {_month(s['last'])}"},
           {"key": "kind", "name": "Kind of change", "effect": "up" if matters >= 0.8 else "none" if matters >= 0.5 else "down", "text": overview.NAMES.get(s["category"], ("change", ""))[0].capitalize()}]
    if s.get("watched"):
        out.append({"key": "watched", "name": "Watched area", "effect": "up", "text": "You have this area checked regularly"})
    if s["review"] == "confirmed":
        out.append({"key": "review", "name": "Checked", "effect": "up", "text": "A person confirmed it"})
    return out


def _evidence(ev: dict, s: dict) -> list[dict[str, Any]]:
    out = []
    dets = sorted(ev.get("detection_records") or [], key=lambda d: d["after"]["date"])
    shown = dets if len(dets) <= 4 else [dets[0], *sorted(dets[1:-1], key=lambda d: -d["area_ha"])[:2], dets[-1]]
    for d in shown:
        when = f"Between {_month(d['before']['date'])} and {_month(d['after']['date'])}"
        ref = {"detection_id": d["detection_id"], "images": [d["before"]["item_id"], d["after"]["item_id"]], "dates": [d["before"]["date"], d["after"]["date"]]}
        if d["index"] == "cnn":
            out.append({"type": "model", "text": f"{when}, the building network marked new building on {overview.size_text(d['area_ha'])}, with a score of {abs(d['mean_delta']):.2f} of 1.", "ref": ref})
        elif d["index"] == "sar":
            out.append({"type": "measured", "text": f"{when}, the radar echo became {'stronger' if d['mean_delta'] > 0 else 'weaker'} on {overview.size_text(d['area_ha'])}.", "ref": ref})
        else:
            out.append({"type": "measured", "text": f"{when}, the {SEEN.get(d['index'], d['index'])} {'rose' if d['mean_delta'] > 0 else 'fell'} clearly on {overview.size_text(d['area_ha'])}.", "ref": ref})
    p = ev.get("persistence") or {}
    if p.get("text") and p.get("kind") in ("lasting", "yearly", "returned"):
        out.append({"type": "measured", "text": p["text"]})
    last = next((h for h in reversed(ev.get("history") or []) if h.get("action") == "REVIEW"), None)
    if ev["review_status"] in ("confirmed", "rejected", "needs_more_evidence"):
        out.append({"type": "human", "text": STATUS[ev["review_status"]] + (f", {last['actor']}, {last['at'][:10]}" if last else "") + "."})
    return out


def _tell(s: dict, ev: dict, rank: int) -> dict[str, Any]:
    dets = ev.get("detection_records") or []
    look = overview._look(s, rank)
    rel = {"detection": _strength(dets), "pictures": _pictures(dets, s["confidence"]["times"]), "meaning": _meaning(s)}
    if s["review"] == "confirmed":
        act = {"do": "watch", "text": "Watch the place to hear about further change."}
    elif s["confidence"]["level"] == "low":
        act = {"do": "compare", "text": overview.CHECK_FIRST}
    else:
        act = {"do": "compare", "text": look["next"]}
    return {**{k: look[k] for k in ("event_id", "headline", "category", "family", "lon", "lat", "area_ha", "review", "began_after", "first", "last", "rank", "where", "what", "why", "confidence")},
            "area": intelligence.base_name(ev.get("roi_name") or ""), "roi_id": ev.get("roi_id"), "events": s.get("events", 1), "bbox": ev.get("bbox"), "geometry": s.get("outline") or ev.get("geometry"), "status": STATUS.get(s["review"], s["review"]), "verified": s["review"] == "confirmed",
            "evidence": _evidence(ev, s), "reliability": [{"key": k, "name": PARTS[k], "level": lv, "word": WORD[lv], "text": t} for k, (lv, t) in rel.items()],
            "could_also_be": _else(s, dets), "action": act, "factors": factors(s), "recent": bool(s.get("recent")), "watched": bool(s.get("watched")), "dismissed": bool(s.get("dismissed")), "assigned_to": s.get("assigned_to"), "limits": overview.LIMITS}


def of_event(event_id: str) -> dict[str, Any] | None:
    s = sites.of_event(event_id)
    ev = event_store.get_change_event(event_id) if s else None
    return _tell(s, ev, 1) | {"flags": s.get("flags")} if ev else None


SHOW = ("open", "assigned", "dismissed", "all")


def feed(*, show: str = "open", person: str | None = None, limit: int = 10, offset: int = 0, roi_ids: list[str] | None = None, families: list[str] | None = None, start: str | None = None, end: str | None = None, geometry: dict | None = None) -> dict[str, Any]:
    """The places that deserve a look, most important first. Seasonal changes and weak small ones stay at the end and are counted apart."""
    flt = {k: v for k, v in {"roi_ids": roi_ids, "families": families, "start": start, "end": end, "geometry": geometry}.items() if v is not None}

    def make():
        found, places = sites.ranked(**flt)
        for s in places:
            s["matters"] = overview.importance(s)
        return found["total"], found["total"] > len(found["events"]), sorted(places, key=lambda s: (-s["matters"], s["event_id"]))

    total, partial, places = memo.remember("insight feed", (json.dumps(flt, sort_keys=True),), make)
    keep = {"open": lambda s: not s["dismissed"] and s["review"] not in ("confirmed", "rejected"), "assigned": lambda s: not s["dismissed"] and (s["assigned_to"] or "").lower() == (person or "").lower() and s["assigned_to"],
            "dismissed": lambda s: s["dismissed"], "all": lambda s: not s["dismissed"]}[show]
    rows = [s for s in places if keep(s)]
    page = sites.finish(rows[offset:offset + limit])
    docs = event_store.get_change_events([s["event_id"] for s in page])
    return {"items": [_tell(s, docs[s["event_id"]], offset + n) for n, s in enumerate(page, 1) if s["event_id"] in docs], "total": len(rows), "changes": total, "partial": partial,
            "counts": {"important": sum(s["matters"] >= overview.IMPORTANT for s in rows), "passing": sum(overview._passing(s) for s in rows)}}


def decide(event_id: str, by: str, *, dismissed: bool | None = None, reason: str = "", assign: str | None = None, unassign: bool = False) -> dict[str, Any]:
    """Puts a change aside or gives it to a person. Both stand in the history of the change, and nothing about its evidence is altered."""
    now = event_store._now()
    with event_store._connect() as c:
        c.begin_write()
        c.execute("INSERT INTO gp_event_flags(event_id) VALUES (?) ON CONFLICT(event_id) DO NOTHING", (event_id,))
        said = []
        if dismissed is not None:
            c.execute("UPDATE gp_event_flags SET dismissed_at=?, dismissed_by=?, reason=? WHERE event_id=?", (now if dismissed else None, by if dismissed else None, reason[:500] if dismissed else None, event_id))
            said.append(("PUT_ASIDE" if dismissed else "TAKEN_BACK", {"reason": reason[:500]} if dismissed else {}))
        if assign or unassign:
            c.execute("UPDATE gp_event_flags SET assigned_to=?, assigned_by=?, assigned_at=? WHERE event_id=?", (assign, by if assign else None, now if assign else None, event_id))
            said.append(("ASSIGNED" if assign else "UNASSIGNED", {"to": assign} if assign else {}))
        for action, detail in said:
            c.execute("INSERT OR IGNORE INTO tm_event_history(event_id, at, action, actor, details_json) VALUES (?,?,?,?,?)", (event_id, now, action, by, json.dumps(detail)))
        c.commit()
        return sites.flags_of(c, event_id).get(event_id, {})

