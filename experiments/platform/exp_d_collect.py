"""Collects experiment D per region from the database and the run folders of the region runs, plus one report page per region.
usage: exp_d_collect.py <data folder> <runs folder>      writes <runs folder>/expD/regions.json"""

import collections, json, sqlite3, sys
from pathlib import Path

D, R = Path(sys.argv[1]), Path(sys.argv[2])
(R / "expD").mkdir(exist_ok=True)
c = sqlite3.connect(D / "events.sqlite")
c.row_factory = sqlite3.Row
out = {}
for name, s in json.load(open(R / "exp_d_state.json")).items():
    m = json.load(open(D / "runs" / s["investigation"] / "manifest.json"))
    o = m["overview"]
    dec = m["association_decisions"]
    E = [
        json.loads(r[0])
        for r in c.execute(
            "SELECT doc_json FROM tm_events WHERE json_extract(doc_json,'$.roi_name') IN (?,?)", (name, f"{name} watch")
        )
    ]
    dets = [d for e in E for d in e["detection_records"]]
    p = json.load(open(D / "runs" / s["prediction"] / "manifest.json"))
    mr = c.execute("SELECT * FROM gp_monitor_runs WHERE monitor_id=? ORDER BY started_at", (s["monitor"],)).fetchall()
    multi = [e for e in E if len({d["after"]["date"] for d in e["detection_records"]}) > 1]
    both = [e for e in E if len(e["confidence"].get("detectors") or []) > 1]
    out[name] = dict(
        bbox=s["bbox"],
        season_months=s["season_months"],
        investigation=s["investigation"],
        prediction=s["prediction"],
        monitor=s["monitor"],
        software=m["software"],
        images=dict(
            catalogue=o["catalogue_items"],
            used=o["processed_observations"],
            not_read=o["excluded_observations"],
            dates=[x["date"] for x in m["scenes"]],
            area_ha=o["analysed_area_ha"],
            comparable_pct=o["comparable_pct_of_roi"],
        ),
        detectors={
            k: dict(status=v["status"], track=v.get("track"), pairs=len(v["pairs"]), missing=v["missing_dates"])
            for k, v in m["detectors"].items()
        },
        patches=dict(collections.Counter(d["index"] for d in dets)),
        events=len(E),
        event_signals=dict(collections.Counter(e["change_category"] for e in E)),
        events_with_several_dates=len(multi),
        events_with_several_detectors=len(both),
        possible_merges=sum(bool((e.get("uncertainty") or {}).get("association_ambiguity")) for e in E),
        linked=o["detections_linked"],
        events_with_forecast=sum(bool((e.get("forecast") or {}).get("status") == "ok") for e in E),
        largest=[
            dict(
                event_id=e["event_id"],
                signal=e["change_category"],
                ha=e["affected_area_ha"],
                first=e["first_observed_at"],
                last=e["last_observed_at"],
                dates=len({d["after"]["date"] for d in e["detection_records"]}),
            )
            for e in sorted(E, key=lambda e: -(e["affected_area_ha"] or 0))[:5]
        ],
        growth={k: p[k] for k in ("cutoff_year", "history", "horizons", "status") if k in p},
        monitoring=[
            dict(
                trigger=r["trigger"],
                status=r["status"],
                started=r["started_at"],
                finished=r["finished_at"],
                images=r["new_observations"],
                patches=r["detections"],
                created=r["events_created"],
                updated=r["events_updated"],
            )
            for r in mr
        ],
    )
json.dump(out, open(R / "expD/regions.json", "w"), indent=1)
for k, v in out.items():
    print(
        k,
        {
            a: v[a]
            for a in (
                "patches",
                "events",
                "events_with_several_dates",
                "events_with_several_detectors",
                "possible_merges",
                "linked",
                "events_with_forecast",
            )
        },
        v["images"]["used"],
        v["detectors"],
        list(v["growth"]),
    )
