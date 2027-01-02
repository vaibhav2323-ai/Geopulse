"""Event intelligence: what kind of event this is, how it compares with others and how events are connected.

Every number here is calculated from stored detections. Nothing comes from a language model, and nothing says why something changed.
Small index rows are written together with each event, so maps, rankings and exact questions stay fast with very many events."""
from __future__ import annotations

from datetime import date
import json
import math
import re
from typing import Any

from . import db
from .sensors import SIGNAL_LABELS

FAMILY = {"new_construction_signal": "building", "builtup_or_bare_increase_signal": "building", "builtup_or_bare_decrease_signal": "building", "vegetation_loss_signal": "vegetation",
          "vegetation_gain_signal": "vegetation", "water_increase_signal": "water", "water_decrease_signal": "water", "radar_backscatter_increase_signal": "radar", "radar_backscatter_decrease_signal": "radar"}
FAMILY_LABEL = {"building": "Buildings and bare ground", "vegetation": "Plants", "water": "Water", "radar": "Surface (radar)", "other": "Other"}
OPPOSITE = {a: b for x, y in (("vegetation_loss_signal", "vegetation_gain_signal"), ("water_increase_signal", "water_decrease_signal"), ("radar_backscatter_increase_signal", "radar_backscatter_decrease_signal"),
                              ("builtup_or_bare_increase_signal", "builtup_or_bare_decrease_signal")) for a, b in ((x, y), (y, x))}
WEIGHTS = {"size": 35.0, "lasting": 30.0, "independent": 25.0, "evidence": 10.0}
WEIGHT_TEXT = {"size": "Affected area, 0.1 ha counts nothing and 100 ha counts fully", "lasting": "Seen at several times more than 45 days apart, four or more count fully",
               "independent": "Found by different methods (index, neural network, radar)", "evidence": "Strength of the clearest detection"}
NEAR_M, SAME_PLACE_OVERLAP, FOLLOWS_DAYS = 500.0, 0.3, 3 * 366
def _stays(event: dict) -> str | None:
    """Whether the change lasts (persistence.py). An event that only radar saw is judged by the radar images of the same month of an earlier year."""
    dets = event.get("detection_records") or []
    if dets and all(d["index"] == "sar" for d in dets):
        return "yearly" if all("same_in_an_earlier_year" in d.get("uncertainty_flags", []) for d in dets) else None
    return (event.get("persistence") or {}).get("kind")


COLUMNS = ("id", "event_id", "category", "family", "roi_id", "state", "review", "lon", "lat", "mx", "my", "first", "last", "area", "evidence", "dates", "span_days", "detectors", "episodes", "open_water", "priority", "stays")
_RUN = re.compile(r'"(RUN-[A-Z0-9-]+)"')


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


# ---------------------------------------------------------------- one event

def episodes(dets: list[dict]) -> int:
    """How often the place changed with a quiet time in between. Detections whose image intervals touch belong to one episode."""
    n, end = 0, ""
    for b, a in sorted((d["before"]["date"], d["after"]["date"]) for d in dets):
        n += b > end or not n
        end = max(end, a)
    return n


def moments(dates: list[str], apart_days: int = 45) -> int:
    """Number of separate moments: an optical and a radar image a few weeks apart confirm each other but are not two times."""
    n, ref = 0, None
    for d in sorted(set(dates)):
        if ref is None or _days(ref, d) > apart_days:
            n, ref = n + 1, d
    return n


def open_water(event: dict) -> bool:
    """Radar alone, on ground that never showed plants or soil: waves, tides and ships change the echo there. Or most of it in a river bed or on a shore, see `riverbed`."""
    dets = event.get("detection_records", [])
    if sum(d.get("area_ha") or 0 for d in dets if "river_bed" in (d.get("uncertainty_flags") or [])) > 0.5 * sum(d.get("area_ha") or 0 for d in dets):
        return True
    if any(d["index"] != "sar" for d in event.get("detection_records", [])):
        return False
    s = [r["mean"] for r in (event.get("observation_series") or {}).get("ndvi", [])]
    return len(s) >= 3 and sorted(s)[len(s) // 2] < 0


def parts(area: float, dates: int, detectors: int, evidence: float) -> dict[str, float]:
    """Each part runs from 0 to 1."""
    return {"size": min(1.0, max(0.0, math.log10(max(area, 1e-6) / 0.1) / 3)), "lasting": min(1.0, max(0, dates - 1) / 3), "independent": {0: 0.0, 1: 0.0, 2: 0.7}.get(detectors, 1.0),
            "evidence": min(1.0, max(0.0, evidence))}


def priority(p: dict[str, float], weights: dict[str, float], *, review: str = "pending", water: bool = False) -> float:
    if review == "rejected":
        return 0.0
    v = 100 * sum(weights[k] * p[k] for k in p) / (sum(weights.values()) or 1)
    return round(v * (0.3 if water else 1.0), 1)


def weights(conn) -> dict[str, float]:
    r = conn.execute("SELECT value FROM tm_meta WHERE key='priority_weights'").fetchone()
    return WEIGHTS | (json.loads(r[0]) if r else {})


def mercator(lon: float, lat: float) -> tuple[float, float]:
    """Position on the square web map, 0 to 1 from west to east and from north to south."""
    s = math.sin(math.radians(max(-85.0511, min(85.0511, lat))))
    return (lon + 180) / 360, 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)


def profile(event: dict) -> dict[str, Any]:
    dets = event.get("detection_records") or []
    first, last = event.get("first_observed_at"), event.get("last_observed_at")
    conf = event.get("confidence") or {}
    return {"dates": moments([d["after"]["date"] for d in dets]), "span_days": _days(first, last) if first and last else 0, "detectors": len({"index" if d["index"] not in ("cnn", "sar") else d["index"] for d in dets}),
            "episodes": episodes(dets) if dets else 0, "area": float(event.get("affected_area_ha") or 0), "evidence": float(conf.get("evidence_score") or 0), "open_water": open_water(event)}


def index_event(conn, event: dict, w: dict | None = None, *, relate: bool = True) -> None:
    """Runs in the transaction that saves the event, so the index can never disagree with it."""
    eid = event["event_id"]
    row = conn.execute("SELECT rowid FROM tm_events WHERE event_id=?", (eid,)).fetchone()
    text = json.dumps([event.get("provenance"), event.get("history"), [d.get("run_id") for d in event.get("detection_records") or []]], default=str)
    conn.executemany("INSERT OR IGNORE INTO gp_run_events VALUES (?,?)", [(r, eid) for r in set(_RUN.findall(text)) | {(event.get("provenance") or {}).get("run_id")} - {None}])
    conn.execute("DELETE FROM gp_detections WHERE event_id=?", (eid,))
    conn.executemany("INSERT INTO gp_detections VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(event_id, detection_id) DO UPDATE SET detector=excluded.detector, category=excluded.category, before=excluded.before, after=excluded.after, area=excluded.area, delta=excluded.delta",
                     [(eid, d["detection_id"], d["index"], d["change_category"], d["before"]["date"], d["after"]["date"], d["area_ha"], d.get("mean_delta")) for d in event.get("detection_records") or []])
    c = (event.get("centroid") or {}).get("coordinates") or ([(event["bbox"][0] + event["bbox"][2]) / 2, (event["bbox"][1] + event["bbox"][3]) / 2] if event.get("bbox") else None)
    if c:
        p, cat = profile(event), event["change_category"]
        pr = priority(parts(p["area"], p["dates"], p["detectors"], p["evidence"]), w or weights(conn), review=event["review_status"], water=p["open_water"])
        conn.execute(f"INSERT INTO gp_event_index({', '.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))}) ON CONFLICT(event_id) DO UPDATE SET {', '.join(f'{c}=excluded.{c}' for c in COLUMNS if c != 'event_id')}, level=NULL",
                     (row[0], eid, cat, FAMILY.get(cat, "other"), event.get("roi_id"), event["lifecycle_state"], event["review_status"], *c, *mercator(*c), event.get("first_observed_at"), event.get("last_observed_at"),
                      p["area"], p["evidence"], p["dates"], p["span_days"], p["detectors"], p["episodes"], int(p["open_water"]), pr, _stays(event)))
        if relate:
            relate_event(conn, event)
    conn.execute("INSERT INTO tm_meta(key, value) VALUES ('events_version', '1') ON CONFLICT(key) DO UPDATE SET value=CAST(tm_meta.value AS INTEGER)+1")


def rebuild(*, only_missing: bool = False) -> int:
    """Fills the index for events saved by an older version. Safe to repeat."""
    from . import event_store

    n = 0
    with event_store._connect() as conn:
        where = " WHERE NOT EXISTS (SELECT 1 FROM gp_event_index i WHERE i.id=e.rowid) AND e.min_lon IS NOT NULL" if only_missing else ""
        ids = [r[0] for r in conn.execute(f"SELECT e.event_id FROM tm_events e{where}")]
        if not ids:
            return 0
        w = weights(conn)
        for step in (False, True):   # all positions first, then the relations between them
            for i in range(0, len(ids), 500):
                for eid in ids[i:i + 500]:
                    ev = json.loads(conn.execute("SELECT doc_json FROM tm_events WHERE event_id=?", (eid,)).fetchone()[0])
                    if step:
                        relate_event(conn, ev)
                    else:
                        ev["history"] = [json.loads(h[0]) for h in conn.execute("SELECT details_json FROM tm_event_history WHERE event_id=?", (eid,))]
                        index_event(conn, ev, w, relate=False)
                        n += 1
                conn.commit()
    return n


def set_weights(new: dict[str, float]) -> dict[str, float]:
    from . import event_store

    if set(new) - set(WEIGHTS) or any(not 0 <= v <= 100 for v in new.values()):
        raise ValueError(f"Use weights from 0 to 100 for {', '.join(WEIGHTS)}.")
    with event_store._connect() as conn:
        conn.begin_write()
        w = weights(conn) | new
        if not sum(w.values()):
            raise ValueError("At least one weight must be above 0.")
        conn.execute("INSERT INTO tm_meta(key, value) VALUES ('priority_weights', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(w),))
        rows = conn.execute("SELECT id, area, dates, detectors, evidence, review, open_water FROM gp_event_index").fetchall()
        conn.executemany("UPDATE gp_event_index SET priority=? WHERE id=?", [(priority(parts(r["area"], r["dates"], r["detectors"], r["evidence"]), w, review=r["review"], water=bool(r["open_water"])), r["id"]) for r in rows])
        conn.execute("UPDATE tm_meta SET value=CAST(value AS INTEGER)+1 WHERE key='events_version'")
    return w


# ---------------------------------------------------------------- connections between events

def relate_event(conn, event: dict, keep: int = 12) -> None:
    """near: within 500 m. followed_by: touching, and b was first seen after a was last seen. same_place: the outlines share at least
    30 % of the smaller one. reversed: same place with the opposite signal later. All are positions in space and time, not causes."""
    import shapely

    eid, (w, s, e, n) = event["event_id"], event["bbox"]
    m = NEAR_M / 111_000
    mx = m / max(0.05, math.cos(math.radians((s + n) / 2)))
    unjudge = "UPDATE gp_event_index SET level=NULL WHERE event_id IN (SELECT CASE WHEN a=? THEN b ELSE a END FROM gp_relations WHERE (a=? OR b=?) AND kind='same_place')"
    conn.execute(unjudge, (eid,) * 3)       # changes on the same ground are evidence for each other, so theirs is counted again, too
    conn.execute("DELETE FROM gp_relations WHERE a=? OR b=?", (eid, eid))
    if event["lifecycle_state"] == "resolved":
        return
    q, box = db.in_box("i.id", (w - mx, s - m, e + mx, n + m))
    cand = conn.execute(f"SELECT i.*, t.geometry_geojson FROM gp_event_index i JOIN tm_events t ON t.rowid=i.id WHERE {q} "
                        "AND i.event_id!=? AND i.state!='resolved' ORDER BY (i.lon-?)*(i.lon-?)+(i.lat-?)*(i.lat-?) , i.id LIMIT 80", (*box, eid, *(event["centroid"]["coordinates"][0],) * 2, *(event["centroid"]["coordinates"][1],) * 2)).fetchall()
    if not cand:
        return
    # Metres on a local flat map around the event: exact to well under 1 % at 500 m, and much faster than a projection for each pair.
    k = [111_320 * math.cos(math.radians((s + n) / 2)), 110_900]
    flat = lambda g: shapely.make_valid(shapely.transform(g, lambda xy: xy * k))
    mine, others = flat(shapely.from_geojson(json.dumps(event["geometry"]))), flat(shapely.from_geojson([c["geometry_geojson"] for c in cand]))
    dist = shapely.distance(mine, others)
    rows = []
    for c, other_shape, d in zip(cand, others, dist):
        if d > NEAR_M:
            continue
        ov = min(1.0, mine.intersection(other_shape).area / (min(mine.area, other_shape.area) or 1)) if d == 0 else 0.0
        me = (event["first_observed_at"], event["last_observed_at"], event["change_category"], eid)
        other = (c["first"], c["last"], c["category"], c["event_id"])
        a, b = (me, other) if me[0] <= other[0] else (other, me)
        days = _days(a[0], b[0])
        later = b[0] > a[1]
        if ov >= SAME_PLACE_OVERLAP:
            rows.append((a[3], b[3], "reversed" if later and OPPOSITE.get(a[2]) == b[2] else "same_place", d, days, ov))
        if d <= 30 and later and _days(a[1], b[0]) <= FOLLOWS_DAYS:
            rows.append((a[3], b[3], "followed_by", d, _days(a[1], b[0]), ov))
        rows.append((a[3], b[3], "near", d, days, ov))
    near = sorted((r for r in rows if r[2] == "near"), key=lambda r: r[3])[:keep]
    conn.executemany("INSERT INTO gp_relations VALUES (?,?,?,?,?,?) ON CONFLICT(a, kind, b) DO UPDATE SET distance_m=excluded.distance_m, days=excluded.days, overlap=excluded.overlap", near + [r for r in rows if r[2] != "near"])
    conn.execute(unjudge, (eid,) * 3)


RELATION_TEXT = {"near": "nearby", "followed_by_out": "came after this one, touching it", "followed_by_in": "came before this one, touching it", "same_place": "same ground", "reversed_out": "later the opposite signal on the same ground",
                 "reversed_in": "earlier the opposite signal on the same ground"}


# How often two building events at this distance were parts of one site, by the outlines that people drew (IARPA SMART, 65 areas, 5,505 pairs; experiments/accuracy_1_4/RESULTS.md).
# No rule told the two cases apart well enough to join such events by itself, so a person decides.
ONE_SITE = ((60, 6), (80, 4), (110, 3))


def relations(event_id: str) -> list[dict]:
    from . import event_store

    with event_store._connect() as c:
        mine = c.execute("SELECT category FROM gp_event_index WHERE event_id=?", (event_id,)).fetchone()
        rows = c.execute("SELECT r.*, i.* FROM gp_relations r JOIN gp_event_index i ON i.event_id = CASE WHEN r.a=? THEN r.b ELSE r.a END WHERE r.a=? OR r.b=?", (event_id,) * 3).fetchall()
    out: dict[str, dict] = {}
    order = ["followed_by", "reversed", "same_place", "near"]
    for r in sorted(rows, key=lambda r: (order.index(r["kind"]), r["distance_m"], r["event_id"])):
        way = "_out" if r["a"] == event_id else "_in"
        text = RELATION_TEXT.get(r["kind"]) or RELATION_TEXT[r["kind"] + way]
        o = out.setdefault(r["event_id"], row_out(r) | {"distance_m": round(r["distance_m"]), "relations": []})
        if r["kind"] != "near" or not o["relations"]:
            o["relations"].append({"kind": r["kind"], "text": text, "days": r["days"], "overlap": round(r["overlap"], 2)})
        if mine and mine["category"] == r["category"] == "new_construction_signal":
            o["one_site"] = next((n for m, n in ONE_SITE if r["distance_m"] < m), None)
    with event_store._connect() as c:
        return places_of(c, list(out.values()))


# ---------------------------------------------------------------- what is known about a place, in a few sentences

STAYS_TEXT = {"lasting": "lasted", "yearly": "part of the yearly cycle", "returned": "went back to the old state", "new": "too new to judge", "unclear": "unclear"}


def _n(n: int) -> str:
    return f"{n} change{'s' * (n != 1)}"


def brief(bbox=None, families: list[str] | None = None, start: str | None = None, end: str | None = None, *, losses: bool = False, events: int = 4, place: str | None = None) -> tuple[list[str], list[dict]]:
    """(sentences counted from the database, the largest changes). A model that explains a place reads these instead of a few records picked by their words."""
    from . import event_store

    flt = {"bbox": bbox, "families": families or None, "start": start, "end": end}
    if losses and families and "vegetation" in families:        # somebody who asks why plants disappeared is not helped by the places where they came back
        flt["categories"] = ["vegetation_loss_signal"] + [c for c, f in FAMILY.items() if f in families and f != "vegetation"]
    sql, a = where_sql(**flt)
    other, b = (f"o.family IN ({','.join('?' * len(families))})", list(families)) if families and len(families) > 1 else ("TRUE", [])
    out = []
    with event_store._connect() as c:
        kinds = c.execute(f"SELECT i.category, COUNT(*) n, SUM(i.area) ha FROM gp_event_index i WHERE {sql} GROUP BY 1 ORDER BY ha DESC, 1", a).fetchall()
        if not kinds:
            return [], []
        out.append(f"Counted in all stored changes in {place or 'this place'}: " + "; ".join(f"{PLAIN.get(k['category'], k['category'])}, {_n(k['n'])}, {k['ha']:.1f} ha" for k in kinds[:6]) + ".")
        years = c.execute(f"SELECT substr(i.first, 1, 4) y, COUNT(*) n, SUM(i.area) ha FROM gp_event_index i WHERE {sql} GROUP BY 1 ORDER BY 1", a).fetchall()
        if len(years) > 1:
            out.append("First seen per year: " + "; ".join(f"{y['y']}: {_n(y['n'])} with {y['ha']:.1f} ha together" for y in years) + ". A year begins with the first image after the change.")
        stays = {r["stays"]: r["n"] for r in c.execute(f"SELECT i.stays, COUNT(*) n FROM gp_event_index i WHERE {sql} GROUP BY 1", a)}
        known = {k: stays[k] for k in STAYS_TEXT if stays.get(k)}
        if known:
            out.append("Compared with the same season in other years: " + "; ".join(f"{_n(n)}: {STAYS_TEXT[k]}" for k, n in known.items()) + (f"; {n} were not checked" if (n := sum(stays.values()) - sum(known.values())) else "") + ".")
        both = c.execute(f"""SELECT i.category a, o.category b, COUNT(DISTINCT i.event_id) n FROM gp_event_index i JOIN gp_relations r ON r.a=i.event_id OR r.b=i.event_id
            JOIN gp_event_index o ON o.event_id = CASE WHEN r.a=i.event_id THEN r.b ELSE r.a END WHERE {sql} AND {other} AND r.kind IN ('same_place', 'followed_by') AND o.family!=i.family AND o.state!='resolved'
            GROUP BY 1, 2 ORDER BY n DESC, 1, 2 LIMIT 3""", [*a, *b]).fetchall()
        if both:
            out.append("On the same ground or touching: " + "; ".join(f"{r['n']} of the changes “{PLAIN.get(r['a'], r['a'])}” meet “{PLAIN.get(r['b'], r['b'])}”" for r in both) + ". This is a position in space and time, not a cause.")
    if not families or len(families) == 1:
        return out, find(sort="largest", limit=events, **flt)["events"]
    return out, [e for f in families for e in find(sort="largest", limit=max(1, events // len(families)), **flt | {"families": [f]})["events"]]


def sentence(e: dict) -> str:
    """One change as one short sentence."""
    return (f"{e['event_id']}: {e['name']}, {e['area_ha']:.2f} ha, at {abs(e['lat']):.4f}° {'N' if e['lat'] >= 0 else 'S'}, {abs(e['lon']):.4f}° {'E' if e['lon'] >= 0 else 'W'}, first seen {e['first']}, last seen {e['last']}, "
            f"on {e['dates']} image date{'s' * (e['dates'] != 1)}." + (f" Compared with other years it {STAYS_ONE[e['stays']]}." if e.get("stays") in STAYS_ONE else ""))


STAYS_ONE = {"lasting": "lasted", "yearly": "is part of the yearly cycle", "returned": "went back to the old state"}


# ---------------------------------------------------------------- exact questions

# Plain names for people who do not know the indices. Radar sees structure and roughness, not the kind of object.
PLAIN = {"new_construction_signal": "New construction", "vegetation_loss_signal": "Vegetation loss", "vegetation_gain_signal": "Vegetation gain", "water_decrease_signal": "Less water", "water_increase_signal": "More water",
         "builtup_or_bare_increase_signal": "More built-up or bare ground", "builtup_or_bare_decrease_signal": "Less built-up or bare ground",
         "radar_backscatter_increase_signal": "New structures or rougher ground (radar)", "radar_backscatter_decrease_signal": "Structures gone or smoother ground (radar)"}


def places_of(conn, rows: list[dict]) -> list[dict]:
    """Adds the name of the analysed area to each row."""
    ids = list({r["roi_id"] for r in rows if r.get("roi_id")})
    names = dict((x[0], base_name(x[1])) for x in conn.execute(f"SELECT roi_id, name FROM tm_rois WHERE roi_id IN ({','.join('?' * len(ids))})", ids)) if ids else {}
    for r in rows:
        r["place"] = names.get(r.pop("roi_id", None))
    return rows


def base_name(name: str) -> str:
    """The tiles of a large area carry its name."""
    return name.split(" · tile ")[0]


def areas(conn) -> list[dict]:
    """Analysed areas that hold changes: {name, geometry, roi_ids}. The tiles of a large area count as one."""
    from shapely.geometry import mapping, shape
    from shapely.ops import unary_union

    groups: dict[str, list] = {}
    for r in conn.execute("SELECT roi_id, name, geometry_geojson FROM tm_rois WHERE roi_id IN (SELECT DISTINCT roi_id FROM gp_event_index)"):
        groups.setdefault(base_name(r["name"]) if " · tile " in r["name"] else r["roi_id"], []).append(r)
    out = []
    for rows in groups.values():
        g = json.loads(rows[0]["geometry_geojson"]) if len(rows) == 1 else mapping(unary_union([shape(json.loads(r["geometry_geojson"])) for r in rows]))
        out.append({"name": base_name(rows[0]["name"]), "geometry": json.loads(json.dumps(g)), "roi_ids": [r["roi_id"] for r in rows]})
    return out


def row_out(r) -> dict:
    return {"event_id": r["event_id"], "category": r["category"], "label": SIGNAL_LABELS.get(r["category"], r["category"]), "name": PLAIN.get(r["category"], r["category"]), "roi_id": r["roi_id"], "family": r["family"], "lon": round(r["lon"], 5), "lat": round(r["lat"], 5), "first": r["first"], "last": r["last"],
            "area_ha": round(r["area"], 2), "dates": r["dates"], "span_days": r["span_days"], "detectors": r["detectors"], "episodes": r["episodes"], "priority": r["priority"], "review": r["review"], "state": r["state"], "open_water": bool(r["open_water"]), "stays": r["stays"], "level": LEVELS[r["level"] or 0]}


LEVELS = ("low", "medium", "high")        # strength of the evidence; `sites.confidence` counts it
SORT = {"supported": "(CASE WHEN COALESCE(i.level, 0)>=1 THEN 1 ELSE 0 END) DESC, i.priority DESC, i.area DESC", "priority": "i.priority DESC, i.area DESC", "largest": "i.area DESC", "first": "i.first NULLS FIRST, i.priority DESC", "newest": "i.last DESC, i.priority DESC", "longest": "i.span_days DESC, i.dates DESC, i.area DESC", "latest_start": "i.first DESC NULLS LAST, i.id"}


def where_sql(*, bbox=None, families=None, categories=None, start=None, end=None, min_priority=None, min_area=None, min_dates=None, min_detectors=None, repeated=False, run_id=None, roi_id=None, roi_ids=None, seen=None, first_seen=None, review=None, stays=None, event_ids=None, sure=False, weak=False, include_rejected=False) -> tuple[str, list]:
    """`seen`: a change was detected on an image of this period. `first_seen`: the event began in it. `start` and `end` only ask whether the life of the event touches the period."""
    q, a = ["i.state!='resolved'"], []
    if not include_rejected:
        q.append("i.review!='rejected'")
    if bbox:
        sql, box = db.in_box("i.id", bbox)
        q.append(sql)
        a += box
    for col, vals in (("family", families), ("category", categories)):
        if vals:
            q.append(f"i.{col} IN ({','.join('?' * len(vals))})")
            a += vals
    for sql, v in (("i.last>=?", start), ("i.first<=?", end), ("i.priority>=?", min_priority), ("i.area>=?", min_area), ("i.dates>=?", min_dates), ("i.detectors>=?", min_detectors), ("i.roi_id=?", roi_id),
                   ("i.event_id IN (SELECT event_id FROM gp_run_events WHERE run_id=?)", run_id)):
        if v is not None:
            q.append(sql)
            a.append(v)
    if repeated:
        q.append("i.episodes>1")
    if sure:
        q.append("i.level>=1")
    if weak:
        q.append("COALESCE(i.level, 0)=0")
    if roi_ids is not None:
        q.append("i.roi_id IN (SELECT value FROM json_each(?))")
        a.append(json.dumps(roi_ids))
    if seen:
        q.append("i.event_id IN (SELECT event_id FROM gp_detections WHERE after BETWEEN ? AND ?)")
        a += seen
    if first_seen:
        q.append("i.first BETWEEN ? AND ?")
        a += first_seen
    if event_ids is not None:       # the events inside an outline that `find` has tested on the real shapes
        q.append("i.event_id IN (SELECT value FROM json_each(?))")
        a.append(json.dumps(list(event_ids)))
    for col, v in (("review", review), ("stays", stays)):
        if v:
            q.append(f"i.{col}=?")
            a.append(v)
    return " AND ".join(q), a


def circle(lon: float, lat: float, km: float) -> dict:
    """A circle on the ground as a polygon, correct at every latitude and across the 180° line it is cut."""
    from pyproj import Geod

    g = Geod(ellps="WGS84")
    pts = [g.fwd(lon, lat, az, km * 1000)[:2] for az in range(0, 360, 5)]
    pts = [[max(-180.0, min(180.0, x if abs(x - lon) < 180 else x + math.copysign(360, lon))), y] for x, y in pts]
    return {"type": "Polygon", "coordinates": [[*pts, pts[0]]]}


def find(*, geometry: dict | None = None, near: tuple[float, float, float] | None = None, sort: str = "priority", limit: int = 20, **flt) -> dict[str, Any]:
    """Events by exact conditions. near = (lon, lat, km). Distance and outlines are tested on the real shapes, not on boxes."""
    from . import event_store
    from .geo import roi_bounds
    from shapely import prepare
    from shapely.geometry import shape

    if near:
        geometry = circle(*near)
    bbox = roi_bounds(geometry) if geometry else flt.pop("bbox", None)
    flt.pop("bbox", None)
    sql, args = where_sql(bbox=bbox, **flt)
    box = geometry is None or (len(geometry["coordinates"][0]) == 5 and geometry["type"] == "Polygon" and abs(shape(geometry).area - shape(geometry).envelope.area) < 1e-12)
    with event_store._connect() as c:
        if box:
            rows = c.execute(f"SELECT i.* FROM gp_event_index i WHERE {sql} ORDER BY {SORT[sort]}, i.id LIMIT ?", (*args, limit)).fetchall()
            tot = c.execute(f"SELECT COUNT(*), COALESCE(SUM(i.area), 0), MIN(i.first), MAX(i.last), COUNT(*) FILTER (WHERE i.episodes>1) FROM gp_event_index i WHERE {sql}", args).fetchone()
            fam = c.execute(f"SELECT i.category, COUNT(*) n, SUM(i.area) ha FROM gp_event_index i WHERE {sql} GROUP BY 1 ORDER BY n DESC, 1", args).fetchall()
        else:
            g = shape(geometry)
            prepare(g)
            hits = [r for r in c.execute(f"SELECT i.*, t.geometry_geojson FROM gp_event_index i JOIN tm_events t ON t.rowid=i.id WHERE {sql} ORDER BY {SORT[sort]}, i.id", args) if g.intersects(shape(json.loads(r["geometry_geojson"])))]
            rows, by = hits[:limit], {}
            for r in hits:
                n, ha = by.get(r["category"], (0, 0.0))
                by[r["category"]] = (n + 1, ha + r["area"])
            tot = (len(hits), sum(r["area"] for r in hits), min((r["first"] for r in hits), default=None), max((r["last"] for r in hits), default=None), sum(r["episodes"] > 1 for r in hits))
            fam = [{"category": k, "n": v[0], "ha": v[1]} for k, v in sorted(by.items(), key=lambda kv: -kv[1][0])]
        found = places_of(c, [row_out(r) for r in rows])
    return {"events": found, "total": tot[0], "area_ha": round(tot[1], 1), "first": tot[2], "last": tot[3], "repeated": tot[4] or 0,
            "by_category": [{"category": r["category"], "label": SIGNAL_LABELS.get(r["category"], r["category"]), "events": r["n"], "area_ha": round(r["ha"], 1)} for r in fam]}


def timeline(*, families: list[str] | None = None, bbox=None, geometry: dict | None = None, **flt) -> list[dict]:
    """Changed patches per year and kind. A patch counts in the year of its later image, so an event that went on counts in several years."""
    from . import event_store

    if geometry is not None:
        src, a = "(SELECT value FROM json_each(?))", [json.dumps([e["event_id"] for e in find(geometry=geometry, families=families, limit=1_000_000, **flt)["events"]])]
    else:
        sql, a = where_sql(bbox=bbox, families=families, **flt)
        src = f"(SELECT i.event_id FROM gp_event_index i WHERE {sql})"
    cats = [c for c, f in FAMILY.items() if not families or f in families]
    with event_store._connect() as c:       # the detections are looked up once and counted twice: by kind, and together
        got = c.execute(f"WITH x AS MATERIALIZED (SELECT substr(d.after, 1, 4) y, d.category, d.event_id, d.area FROM gp_detections d WHERE d.event_id IN {src} AND d.category IN ({','.join('?' * len(cats))})) "
                        "SELECT y, category, COUNT(DISTINCT event_id) events, SUM(area) ha FROM x GROUP BY 1, 2 UNION ALL SELECT y, '' AS category, COUNT(DISTINCT event_id), 0 FROM x GROUP BY 1 ORDER BY 1, 2", (*a, *cats)).fetchall()
    rows, years = [r for r in got if r["category"]], {r["y"]: r["events"] for r in got if not r["category"]}
    return [{"year": int(y), "events": n, "by_category": {r["category"]: {"events": r["events"], "area_ha": round(r["ha"], 2)} for r in rows if r["y"] == y}} for y, n in years.items()]


# ---------------------------------------------------------------- similar events

def similar(event_id: str, limit: int = 5, *, elsewhere: bool = False) -> list[dict]:
    """Events of the same kind with a like size, duration, number of dates and time of year. `elsewhere` leaves out the surroundings (50 km)."""
    from . import event_store
    import numpy as np

    with event_store._connect() as c:
        me = c.execute("SELECT * FROM gp_event_index WHERE event_id=?", (event_id,)).fetchone()
        if not me:
            return []
        rows = c.execute("SELECT i.id, i.event_id, i.area, i.span_days, i.dates, i.detectors, i.episodes, i.first, i.lon, i.lat FROM gp_event_index i WHERE i.category=? AND i.state!='resolved' AND i.review!='rejected' AND i.event_id!=?", (me["category"], event_id)).fetchall()
        if elsewhere:
            rows = [r for r in rows if abs(r["lat"] - me["lat"]) > 0.45 or abs(r["lon"] - me["lon"]) * math.cos(math.radians(me["lat"])) > 0.45]
        if not rows:
            return []

        def vec(r):
            mon = 2 * math.pi * int(r["first"][5:7]) / 12
            return [math.log10(max(r["area"], 0.01)), r["span_days"] / 730, min(r["dates"], 8) / 2, r["detectors"] * 0.8, min(r["episodes"], 4) * 0.5, 0.3 * math.sin(mon), 0.3 * math.cos(mon)]
        d = np.linalg.norm(np.array([vec(r) for r in rows]) - np.array(vec(me)), axis=1)
        best = np.argsort(d, kind="stable")[:limit]
        got = {r["event_id"]: r for r in c.execute(f"SELECT * FROM gp_event_index WHERE id IN ({','.join('?' * len(best))})", [rows[i]["id"] for i in best])}
        return places_of(c, [row_out(got[rows[i]["event_id"]]) | {"likeness": round(float(math.exp(-d[i])), 2)} for i in best])


# ---------------------------------------------------------------- everything about one event

def describe(event_id: str) -> dict | None:
    from . import event_store

    with event_store._connect() as c:
        r = c.execute("SELECT * FROM gp_event_index WHERE event_id=?", (event_id,)).fetchone()
        if not r:
            return None
        w = weights(c)
        reports = [dict(x) for x in c.execute("SELECT report_id, title, created_at FROM gp_reports WHERE status='succeeded' AND kind!='ask' AND (ref_id=? OR doc_json LIKE ?) ORDER BY created_at DESC LIMIT 5", (event_id, f'%"{event_id}"%'))]
        rank = c.execute("SELECT COUNT(*) FROM gp_event_index WHERE priority>? AND roi_id IS ? AND state!='resolved'", (r["priority"], r["roi_id"])).fetchone()[0] + 1
        me = places_of(c, [row_out(r)])[0]
        shape_ = json.loads(c.execute("SELECT geometry_geojson FROM tm_events WHERE event_id=?", (event_id,)).fetchone()[0])
        of = c.execute("SELECT COUNT(*) FROM gp_event_index WHERE roi_id IS ? AND state!='resolved'", (r["roi_id"],)).fetchone()[0]
    from shapely.geometry import mapping, shape

    p, tw = parts(r["area"], r["dates"], r["detectors"], r["evidence"]), sum(w.values())
    outline = mapping(shape(shape_).simplify(0.00011))      # for drawing only: about 12 m, so that lines do not follow every pixel edge
    return me | {"outline": outline, "priority_parts": [{"part": k, "text": WEIGHT_TEXT[k], "points": round(100 * w[k] * v / tw, 1), "of": round(100 * w[k] / tw, 1)} for k, v in p.items()],
                         "rank_in_area": rank, "events_in_area": of, "course": course(r), "related": relations(event_id), "similar": similar(event_id), "reports": reports}


def course(r) -> str:
    """One plain sentence on how the event went on over time."""
    if r["episodes"] > 1:
        return f"The place changed {r['episodes']} times with quiet periods in between."
    if r["dates"] >= 3:
        return f"The change went on or was confirmed at {r['dates']} different times over {r['span_days'] / 365.25:.1f} years."
    if r["dates"] == 2:
        return "The change was seen at two different times."
    return "The change was seen at one time only, so it may be short-lived or a mistake."


# ---------------------------------------------------------------- what has been looked at

def methods_run(params: dict, summary: dict) -> list[str]:
    """Methods that really ran. Runs stored before version 1.1 did not note it, so their cell size decides for the building detector."""
    if "detectors_run" in summary:
        return summary["detectors_run"]
    from .detectors import CNN_MAX_CELL_M
    from .raster_analysis import make_grid

    asked = params.get("detectors") or ["index"]
    coarse = make_grid(params["geometry"], params.get("resolution_m") or 10.0, params.get("max_grid_dimension") or 1000).resolution_m > CNN_MAX_CELL_M
    return [d for d in asked if d != "cnn" or not coarse]


def coverage(geometry: dict) -> dict[str, Any]:
    """Which part of an area was analysed, and on images of which years. Without this "no change" and "never looked" look the same."""
    from shapely.geometry import shape
    from shapely.ops import unary_union

    from . import event_store

    area, parts_, runs = shape(geometry), [], []
    with event_store._connect() as c:
        rows = c.execute("SELECT r.run_id, r.created_at, r.params_json, r.observations_json, r.summary_json FROM tm_runs r ORDER BY r.created_at DESC").fetchall()
    for r in rows:
        p = json.loads(r["params_json"])
        g = shape(p["geometry"]) if p.get("geometry") else None
        if g is None or not g.intersects(area):
            continue
        parts_.append(g)
        days = sorted({str(o.get("acquired_at") or o.get("date"))[:10] for o in json.loads(r["observations_json"])})
        runs.append({"run_id": r["run_id"], "name": p.get("roi_name"), "created_at": r["created_at"], "detectors": methods_run(p, json.loads(r["summary_json"] or "{}")), "index": p.get("index"), "dates": [d for d in days if d[:2] == "20"]})
    share = unary_union(parts_).intersection(area).area / area.area if parts_ and area.area else 0.0
    years = sorted({int(d[:4]) for r in runs for d in r["dates"]})
    return {"share": round(min(1.0, share), 3), "runs": runs, "years": years, "first": min((d for r in runs for d in r["dates"]), default=None), "last": max((d for r in runs for d in r["dates"]), default=None),
            "detectors": sorted({d for r in runs for d in r["detectors"]})}


