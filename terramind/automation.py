"""What GeoPulse notices and does by itself. Every rule is a plain comparison of stored numbers, and every result says which numbers led to it.

`refresh()` looks for areas and changes that deserve attention and keeps them as suggestions. A suggestion never starts anything;
a person accepts or dismisses it. `explain_alert()` writes the text of a monitoring alert: what, where and why it matters."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from statistics import median
from typing import Any

from . import db, event_store, intelligence

UNUSUAL_TIMES, UNUSUAL_HA, UNUSUAL_YEARS = 2.0, 5.0, 3
STALE_DAYS, HIGH_PRIORITY, MAX_AREAS = 200, 70.0, 200
RULES = {"min_priority": 20.0, "investigate_from": None, "report": False}
WORDS = {"building": "New building and bare ground", "vegetation": "Vegetation change", "water": "Water change", "radar": "Radar change"}
REASON = {"size": "it is large", "lasting": "it was seen again at later dates", "independent": "different methods agree", "evidence": "the signal is strong"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ha(v: float) -> str:
    return f"{v:,.1f} ha" if v < 100 else f"{v:,.0f} ha"


# ------------------------------------------------------------------------------------------------------------ alerts

def explain_alert(area: str, created: list[str], updated: list[str], rules: dict[str, Any] | None = None, top: int = 3) -> dict[str, Any] | None:
    """Title and text for the changes of one check, or None when none of them reaches the alert level. `events` holds the ones named, most important first."""
    lowest = (RULES | (rules or {}))["min_priority"] or 0
    seen = [d for e in dict.fromkeys([*created, *updated]) if (d := intelligence.describe(e))]
    good = sorted((d for d in seen if d["priority"] >= lowest), key=lambda d: -d["priority"])
    if not good:
        return None
    new = set(created)
    lines = []
    for d in good[:top]:
        why = sorted((p for p in d["priority_parts"] if p["points"] >= 0.6 * p["of"] > 0), key=lambda p: -p["points"])
        lines.append(f"{d['name']}, {_ha(d['area_ha'])}, {'new' if d['event_id'] in new else 'went on'}, at {d['lat']:.4f}, {d['lon']:.4f}. {d['course']} Priority {d['priority']:.0f} of 100"
                     + (f", mainly because {' and '.join(REASON[p['part']] for p in why[:2])}." if why else "."))
    n_new = sum(d["event_id"] in new for d in good)
    low = len(seen) - len(good)
    title = f"{area}: {good[0]['name'][0].lower() + good[0]['name'][1:]} of {_ha(good[0]['area_ha'])}" + (f" and {len(good) - 1} more" if len(good) > 1 else "")
    body = f"{n_new} new and {len(good) - n_new} continued change{'s' if len(good) != 1 else ''} reach your alert level." + (f" {low} less important one{'s' if low != 1 else ''} stayed below it." if low else "")
    return {"title": title, "body": body + "\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(lines, 1)), "events": [d["event_id"] for d in good]}


# ------------------------------------------------------------------------------------------------------------ suggestions

def _id(*parts) -> str:
    return "SUG-" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:10].upper()


def discover(today: date | None = None) -> list[dict[str, Any]]:
    """All current suggestions. Each has the numbers it rests on in `why`."""
    today = today or date.today()
    out: list[dict[str, Any]] = []
    with event_store._connect() as c:
        found = intelligence.areas(c)
        group = {rid: i for i, a in enumerate(found) for rid in a["roi_ids"]}       # the tiles of a large area belong together
        fresh = dict.fromkeys(range(len(found)), 0)
        for r in c.execute("SELECT roi_id, COUNT(*) FILTER (WHERE first>=?) FROM gp_event_index WHERE state!='resolved' AND review!='rejected' AND roi_id IS NOT NULL GROUP BY roi_id", (f"{today.year - 1}-01-01",)):
            if r[0] in group:
                fresh[group[r[0]]] += r[1]
        per_year = c.execute(
            # Only images about one year apart are counted, once per place and year. Otherwise a year that was looked at more often would seem to have more change.
            "SELECT roi_id, family, y, SUM(area) ha, COUNT(*) n FROM (SELECT i.roi_id, i.family, CAST(substr(d.after, 1, 4) AS INTEGER) y, d.event_id, MAX(d.area) area FROM gp_detections d JOIN gp_event_index i ON i.event_id=d.event_id "
            "WHERE i.state!='resolved' AND i.review!='rejected' AND i.roi_id IS NOT NULL AND " + db.days_between("substr(d.before, 1, 10)", "substr(d.after, 1, 10)") + " BETWEEN 270 AND 460 GROUP BY 1, 2, 3, 4) x GROUP BY 1, 2, 3").fetchall()
        looked: dict[int, tuple[set[int], str]] = {}
        for r in c.execute("SELECT roi_id, observations_json FROM tm_runs WHERE roi_id IS NOT NULL"):
            if r["roi_id"] not in group:
                continue
            days = [str(o.get("acquired_at") or o.get("date"))[:10] for o in json.loads(r["observations_json"])]
            ys, last = looked.get(group[r["roi_id"]], (set(), ""))
            looked[group[r["roi_id"]]] = (ys | {int(d[:4]) for d in days if d[:2] == "20"}, max([last, *days]))
        watched = [json.loads(r[0]) for r in c.execute("SELECT geometry_geojson FROM gp_monitors WHERE enabled=1")]
        predicted = [json.loads(r[0]).get("geometry") for r in c.execute("SELECT params_json FROM tm_jobs WHERE kind='prediction' AND status IN ('succeeded','running','queued')")]
        top = c.execute("SELECT i.* FROM gp_event_index i WHERE i.state!='resolved' AND i.review='pending' AND i.open_water=0 AND i.priority>=? AND NOT EXISTS (SELECT 1 FROM gp_reports r WHERE r.kind='agent' AND r.ref_id=i.event_id) "
                        "ORDER BY i.priority DESC, i.area DESC LIMIT 5", (HIGH_PRIORITY,)).fetchall()
        top = intelligence.places_of(c, [intelligence.row_out(r) for r in top])
    hist: dict[tuple[int, str], dict[int, tuple[float, int]]] = {}
    for r in per_year:
        if r["roi_id"] in group:
            h = hist.setdefault((group[r["roi_id"]], r["family"]), {})
            ha, n = h.get(r["y"], (0.0, 0))
            h[r["y"]] = (ha + r["ha"], n + r["n"])

    def add(kind: str, score: float, title: str, why: str, action: dict, *key) -> None:
        out.append({"id": _id(kind, *key), "kind": kind, "score": round(score, 1), "title": title, "why": why, "action": action})

    def inside(geometry: dict, others: list[dict]) -> bool:
        from shapely.geometry import shape

        g = shape(geometry)
        return any(o and shape(o).intersection(g).area >= 0.5 * g.area for o in others)

    for i in sorted(fresh, key=lambda k: -fresh[k])[:MAX_AREAS]:
        roi, n_fresh, key = found[i], fresh[i], found[i]["roi_ids"][0]
        where = {"name": roi["name"], "geometry": roi["geometry"]}
        years, last_image = looked.get(i, (set(), ""))
        for fam in ("building", "vegetation", "water", "radar"):
            h = hist.get((i, fam))
            if not h or len(years) < UNUSUAL_YEARS + 1:
                continue
            y = max(years)
            first = min(years)         # nothing can be seen in the first year, because there is no image before it
            before = [h.get(k, (0.0, 0))[0] for k in sorted(years) if first < k < y]
            now, n = h.get(y, (0.0, 0))
            usual = median(before) if before else 0
            if len(before) >= UNUSUAL_YEARS and now >= UNUSUAL_HA and now >= UNUSUAL_TIMES * max(usual, 0.5):
                add("unusual", 60 + min(40, 10 * now / max(usual, 0.5)), f"Unusual year in {roi['name']}: {WORDS[fam].lower()}", f"{_ha(now)} changed in {y} at {n} place{'s' if n != 1 else ''}. Counted on images about one year apart. The usual yearly value from {first + 1} to {y - 1} is {_ha(usual)}, so this is {now / max(usual, 0.5):.1f} times as much.",
                    {"do": "look", "area": where, "families": [fam], "from": y, "to": y}, key, fam, y)
        if n_fresh and not inside(roi["geometry"], watched):
            add("monitor", 30 + min(25, n_fresh / 4), f"{roi['name']} keeps changing and nobody watches it", f"{n_fresh} change{'s' if n_fresh != 1 else ''} began here since {today.year - 1}. A regular check would report the next ones.", {"do": "monitor", "area": where}, key)
        if last_image and (today - date.fromisoformat(last_image)).days > STALE_DAYS:
            add("refresh", 25, f"{roi['name']} was last looked at long ago", f"The newest image that was compared is from {last_image}. Newer images are probably available.", {"do": "analyse", "area": where}, key, last_image)
        grown = {k: v[0] for k, v in hist.get((i, "building"), {}).items() if k >= today.year - 3}
        if sum(grown.values()) >= 20 and not inside(roi["geometry"], predicted):
            add("predict", 28, f"{roi['name']} is growing, but has no prediction", f"{_ha(sum(grown.values()))} of new building or bare ground was found since {today.year - 3}. A prediction would show where growth may go on.", {"do": "predict", "area": where}, key)
    for e in top:
        add("investigate", e["priority"] * 0.7, f"{e['name']} of {_ha(e['area_ha'])} in {e.get('place') or 'an analysed area'} has not been checked by anyone", f"Priority {e['priority']:.0f} of 100. Found by {e['detectors']} method{'s' if e['detectors'] != 1 else ''} on {e['dates']} date{'s' if e['dates'] != 1 else ''}, first seen {e['first']}.", {"do": "investigate", "event_id": e["event_id"]}, e["event_id"])
    return sorted(out, key=lambda s: -s["score"])


def refresh(today: date | None = None) -> dict[str, Any]:
    """Stores the current suggestions. Dismissed ones stay dismissed; ones whose reason is gone are removed. `new_unusual` are those nobody was told about."""
    now, rows = _now(), discover(today)
    with event_store._connect() as c:
        old = {r["id"]: r["state"] for r in c.execute("SELECT id, state FROM gp_suggestions")}
        for s in rows:
            c.execute("INSERT INTO gp_suggestions(id, kind, score, doc_json, state, first_seen, last_seen) VALUES (?,?,?,?, 'open', ?, ?) ON CONFLICT(id) DO UPDATE SET score=excluded.score, doc_json=excluded.doc_json, last_seen=excluded.last_seen",
                      (s["id"], s["kind"], s["score"], json.dumps(s), now, now))
        c.execute("DELETE FROM gp_suggestions WHERE state='open' AND id NOT IN (SELECT value FROM json_each(?))", (json.dumps([s["id"] for s in rows]),))
        c.execute("INSERT INTO tm_meta(key, value) VALUES ('suggestions_at', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (now,))
    return {"count": len(rows), "new_unusual": [s for s in rows if s["kind"] == "unusual" and s["id"] not in old]}


def suggestions(limit: int = 20) -> dict[str, Any]:
    with event_store._connect() as c:
        at = c.execute("SELECT value FROM tm_meta WHERE key='suggestions_at'").fetchone()
        rows = [json.loads(r[0]) | {"first_seen": r[1]} for r in c.execute("SELECT doc_json, first_seen FROM gp_suggestions WHERE state='open' ORDER BY score DESC LIMIT ?", (limit,))]
    return {"items": rows, "updated_at": at[0] if at else None}


def dismiss(sid: str) -> bool:
    with event_store._connect() as c:
        return c.execute("UPDATE gp_suggestions SET state='dismissed' WHERE id=?", (sid,)).rowcount > 0


def due(hours: float = 6) -> bool:
    """True for one process only, when the suggestions are older than `hours` or something was analysed since."""
    with event_store._connect() as c:
        at = c.execute("SELECT value FROM tm_meta WHERE key='suggestions_at'").fetchone()
        newest = c.execute("SELECT MAX(created_at) FROM tm_runs").fetchone()[0] or ""
        if at and (datetime.now(timezone.utc) - datetime.fromisoformat(at[0])).total_seconds() < (120 if newest > at[0] else hours * 3600):
            return False
        return c.execute("INSERT INTO tm_meta(key, value) VALUES ('suggestions_at', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value WHERE tm_meta.value=?", (_now(), at[0] if at else "")).rowcount == 1
