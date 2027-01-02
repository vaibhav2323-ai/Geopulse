"""How good the images behind a report are: which were read, how clear they were, how far apart they lie and which cautions the detections carry.

Everything here is read from the stored analyses. Nothing is turned into a single score, because no such score has been checked against the ground."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
import json
from typing import Any

from . import db, event_store

FLAGS = {        # flag -> (name in the table, what it means for a reader)
    "single_pair_support": ("Seen between one pair of images only", "No later image repeats it, so a short event or an error cannot be ruled out."),
    "small_relative_to_pixel_size": ("Only a few pixels large", "The outline and the area are rough. A shift of half a pixel matters."),
    "cross_platform_pair": ("The two images come from different satellites", "Small differences between the instruments can look like weak change."),
    "same_in_an_earlier_year": ("Radar showed the same step in an earlier year", "This points to a yearly cycle or to noise of the radar signal."),
    "river_bed": ("Lies in a river bed", "Water level and sand move every year."),
    "low_clear_fraction": ("Clouds or shadow cover more than 30 % of one image", "The outline may be cut off."),
    "season_mismatch": ("The two images are from different seasons", "Plants and soil differ by season without any real change."),
}


WHY = {"excluded_low_clear_fraction": "too many clouds over the area"}


def _day(d: str) -> int:
    return date.fromisoformat(d[:10]).toordinal()


def of(geometry: dict, event_ids: list[str] | None = None, detectors: list[str] | None = None) -> dict[str, Any]:
    """Quality of the stored images that touch the area, and the cautions of the given changes."""
    from shapely.geometry import shape

    area, seen, tried, runs = shape(geometry), defaultdict(list), Counter(), 0
    left_out: dict[tuple, int] = Counter()
    with event_store._connect() as c:
        rows = c.execute("SELECT params_json, observations_json, summary_json FROM tm_runs ORDER BY created_at").fetchall()
    for r in rows:
        p = json.loads(r["params_json"])
        if not p.get("geometry") or not shape(p["geometry"]).intersects(area):
            continue
        runs += 1
        s = json.loads(r["summary_json"] or "{}")
        for k in ("catalogue_count", "unique", "processed"):
            tried[k] += s.get(k) or 0
        log = {x.get("item_id"): x for x in s.get("log") or []}
        for o in json.loads(r["observations_json"]):
            x = log.pop(o.get("item_id"), {})
            day = str(o.get("acquired_at") or o.get("date"))[:10]
            if (x.get("status") or o.get("processing_status")) not in (None, "loaded", "cached"):
                left_out[(day, str(x.get("status") or o.get("processing_status")))] += 1
                continue
            seen[day].append({"satellite": str(o.get("platform") or "").replace("sentinel-", "Sentinel-").upper().replace("SENTINEL", "Sentinel"), "scene_cloud": o.get("cloud_cover_pct"), "clear": x.get("clear_fraction"), "covered": o.get("roi_coverage_pct"), "baseline": o.get("processing_baseline")})
        for x in log.values():
            if x.get("status") not in (None, "loaded", "cached"):
                left_out[(str(x.get("date"))[:10], str(x.get("status")))] += 1
    images = []
    for day, xs in sorted(seen.items()):
        num = lambda k: [v[k] for v in xs if isinstance(v.get(k), (int, float))]
        clear, cloud, cover = num("clear"), num("scene_cloud"), num("covered")
        images.append({"date": day, "satellites": sorted({v["satellite"] for v in xs if v["satellite"]}), "parts": len(xs), "scene_cloud_pct": round(max(cloud), 1) if cloud else None,
                       "clear_pct": round(100 * sum(clear) / len(clear), 1) if clear else None, "clear_pct_worst": round(100 * min(clear), 1) if clear else None, "covered_pct": round(min(cover), 1) if cover else None,
                       "baselines": sorted({v["baseline"] for v in xs if v["baseline"]})})
    days = [i["date"] for i in images]
    gaps = sorted(({"from": a, "to": b, "days": _day(b) - _day(a)} for a, b in zip(days, days[1:])), key=lambda g: -g["days"])
    years = {int(d[:4]) for d in days}
    flags, radar, total = Counter(), defaultdict(set), 0
    if event_ids:
        with event_store._connect() as c:
            for i in range(0, len(event_ids), 2000):
                for r in c.execute(f"SELECT {db.json_parts('doc_json', ['uncertainty.flags'])} f FROM tm_events WHERE event_id IN (SELECT value FROM json_each(?))", (json.dumps(event_ids[i:i + 2000]),)).fetchall():
                    got = json.loads(r["f"])
                    got = got[0] if got and isinstance(got[0], list) else got if got and isinstance(got[0], str) else []
                    flags.update({"season_mismatch" if f.startswith("season_mismatch_") else f for f in got})
                    total += 1
            for r in c.execute("SELECT DISTINCT before, after FROM gp_detections WHERE detector='sar' AND event_id IN (SELECT value FROM json_each(?))", (json.dumps(event_ids),)).fetchall():
                radar["dates"] |= {r["before"][:10], r["after"][:10]}
    named: dict[str, list] = {}
    for f, n in flags.most_common():
        if f in FLAGS:
            name, means = FLAGS[f]
            named.setdefault(name, [0, means])[0] += n
    d = {"runs": runs, "searched": dict(tried), "images": images, "left_out": [{"date": a, "why": WHY.get(b, b.replace("_", " ")), "parts": n} for (a, b), n in sorted(left_out.items())], "gaps": gaps[:3],
         "years_without_image": [y for y in range(min(years), max(years) + 1) if y not in years] if years else [], "cautions": [{"name": k, "changes": n, "means": m} for k, (n, m) in named.items()], "changes": total, "radar_dates": sorted(radar["dates"])}
    return d | {"reading": reading(d, detectors or [])}


def reading(d: dict[str, Any], detectors: list[str]) -> list[str]:
    """What the numbers mean for the results, one sentence each."""
    out, im = [], d["images"]
    if not im:
        return ["No optical image is stored for this area."]
    clear = [i for i in im if i["clear_pct"] is not None]
    if clear:
        poor = [i for i in clear if i["clear_pct_worst"] < 90]
        out.append(f"On {len(clear) - len(poor)} of {len(clear)} dates at least 90 % of every analysed part was free of clouds and their shadows, as far as the cloud mask of the image can tell." + (f" The clouded dates are {', '.join(i['date'] for i in poor[:6])}: change under the clouds cannot be seen there." if poor else ""))
    if d["gaps"]:
        g = d["gaps"][0]
        out.append(f"The longest time without an image is {g['days']} days, from {g['from']} to {g['to']}. Change that began and ended inside it is not visible.")
    if d["years_without_image"]:
        out.append(f"No image was analysed for {', '.join(map(str, d['years_without_image']))}.")
    months = {int(i["date"][5:7]) for i in im}
    if len(months) <= 4 and len(im) > 2:
        out.append("All images come from the same few months of the year. This keeps seasons from looking like change, but what happens in the other months is not covered.")
    if len({b for i in im for b in i["baselines"]}) > 1:
        out.append("The space agency changed its processing between the images. The known offset of its newer versions is removed before images are compared.")
    one = next((c for c in d["cautions"] if c["name"] == FLAGS["single_pair_support"][0]), None)
    if one and d["changes"]:
        out.append(f"{100 * one['changes'] / d['changes']:.0f} % of the changes were seen between one pair of images only. This is the most important reason for weak evidence.")
    if "sar" not in detectors:
        out.append("Radar was not used here, so no source independent of sunlight and clouds supports the results.")
    return out


def next_steps(d: dict[str, Any]) -> list[dict[str, str]]:
    """What would make the results of a report surer, most useful first. Every step names the gap in the data that it would close."""
    q, c, out = d["quality"], d["coverage"], []
    add = lambda what, why: out.append({"what": what, "why": why})
    if d["kind"] == "event":
        t = d["told"]
        if t["review"] != "confirmed":
            add(f"Compare the place at {t['lat']:.5f}, {t['lon']:.5f} with pictures of higher resolution of {d['detections'][0]['before']} and {d['detections'][-1]['after']}, or visit it." if d["detections"] else "Look at the place on pictures of higher resolution.", "Nobody has confirmed the change yet.")
        for x in t["confidence"]["against"][:3]:
            if "one" in x.lower() and ("period" in x.lower() or "method" in x.lower()):
                add("Analyse one more image of the same season from a later year.", x.rstrip(".") + ".")
                break
    else:
        n = len(d.get("check_first") or [])
        if n:
            add(f"Look at the {n} places of the check list on pictures of higher resolution, and record each decision on the change.", f"They are large and their evidence is not strong. Of {d['places']} places, {d['reviewed'].get('confirmed', 0)} are confirmed by a person so far.")
        conf = d.get("confirm_first") or []
        if conf:
            add(f"Visit or confirm {', '.join(x['event_id'] for x in conf)} first if the report is used for building or land use.", "These are the largest places with strong evidence. Confirming them gives the findings a base that software alone cannot give.")
        if c["share"] < 0.98:
            add("Scan the rest of the study area.", f"{100 - 100 * c['share']:.0f} % of it has not been analysed.")
    if q["years_without_image"]:
        add(f"Add an image of {', '.join(map(str, q['years_without_image'][:4]))}.", "Without it, changes around these years cannot be dated better.")
    elif q["gaps"] and q["gaps"][0]["days"] > 500:
        g = q["gaps"][0]
        add(f"Add a clear image between {g['from']} and {g['to']}.", f"The gap is {g['days']} days long. One more date would halve the time window of the changes in it.")
    if "sar" not in (c["detectors"] or []):
        add("Run the radar analysis.", "It is independent of clouds and sunlight and would test the optical results.")
    if "cnn" not in (c["detectors"] or []) and d["kind"] in ("area", "urban", "temporal"):
        add("Run the building network.", "Only then can new buildings be told from other bright ground.")
    if d["kind"] == "environment" and not any(str(r.get("index")).lower() == "mndwi" for r in c["runs"]):
        add("Run an analysis of water.", "The stored analyses did not use the water index, so this report can say nothing about water.")
    months = {int(i["date"][5:7]) for i in q["images"]}
    if d["kind"] in ("environment", "area") and 0 < len(months) <= 4:
        add("Analyse a second season, for example the months after the rains.", "Vegetation and water results from one season do not describe the whole year.")
    return out
