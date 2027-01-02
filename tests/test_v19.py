"""Version 1.9: faster lists and downloads with the same answers, the quality of the images in reports, evidence of the assistant, no report made twice."""
from __future__ import annotations

import csv
import io
import json
import math
import random
import time

from test_assistant import AREA, app, seed  # noqa: F401  (fixture)
from test_intelligence import add, box

from terramind import data_quality, event_store, intelligence, memo, rag, research_report as R, sites
from terramind_api import platform, results


def many(n=7):
    seed()
    return [add(event_store, f"M{i}", box(10 + 0.02 * (i + 1), 50 + 0.01 * i), "2022-01-01", f"202{3 + i % 3}-01-01") for i in range(n)]


def test_a_list_row_read_in_parts_equals_the_whole_document(app):  # noqa: F811
    for e in many(3):
        from terramind import db
        with event_store._connect() as c:
            r = c.execute(f"SELECT doc_json, {db.json_parts('doc_json', results.SUMMARY_PARTS)} parts FROM tm_events WHERE event_id=?", (e["event_id"],)).fetchone()
        assert results.summary_of_parts(r["parts"]) == results.event_summary(json.loads(r["doc_json"]))


def test_a_download_holds_every_change_once_in_the_order_of_the_list(app, monkeypatch):  # noqa: F811
    many()
    rows = list(csv.DictReader(io.StringIO(app.get("/api/events/export/csv").text.lstrip("\ufeff"))))
    ids = [r["event_id"] for r in rows]
    shown = {e["event_id"] for e in app.get("/api/events?page_size=500").json()["items"]}
    assert len(ids) == len(set(ids)) and set(ids) == shown
    assert [r["last_observed"] for r in rows] == sorted((r["last_observed"] for r in rows), reverse=True)


def test_sites_are_grouped_as_by_testing_every_pair():
    """The tree only saves work. `slow` is the rule as it was written before, without the tree."""
    random.seed(4)
    for lat0, spread in ((18, 0.03), (-62, 1.5), (0, 75)):
        ev = [{"event_id": i, "lat": lat0 + random.uniform(-spread, spread), "lon": 73 + random.uniform(-spread, spread), "area_ha": random.expovariate(0.1)} for i in range(500)]

        def slow():
            free, out = set(range(len(ev))), []
            for i, e in enumerate(ev):
                if i in free:
                    reach = sites.REACH_M + min(math.sqrt(e["area_ha"] * 10_000 / math.pi), 500.0)
                    take = [j for j in sorted(free) if math.hypot((ev[j]["lon"] - e["lon"]) * 111_320 * math.cos(math.radians(e["lat"])), ev[j]["lat"] * 110_900 - e["lat"] * 110_900) <= reach]
                    free -= {i, *take}
                    out.append([i, *(j for j in take if j != i)])
            return out
        assert [[m["event_id"] for m in g] for g in sites.group(ev)] == slow()


def test_important_changes_have_evidence_first(app):  # noqa: F811
    ev = many(4)
    sites.settle()
    with event_store._connect() as c:
        c.execute("UPDATE gp_event_index SET level=0, priority=99 WHERE event_id=?", (ev[0]["event_id"],))
        c.execute("UPDATE gp_event_index SET level=1, priority=5 WHERE event_id=?", (ev[1]["event_id"],))
        c.execute("UPDATE gp_event_index SET level=0, priority=10 WHERE event_id NOT IN (?,?)", (ev[0]["event_id"], ev[1]["event_id"]))
    got = app.get("/api/events?sort=important").json()["items"]
    assert [e["event_id"] for e in got[:2]] == [ev[1]["event_id"], ev[0]["event_id"]] and got[0]["name"] == intelligence.PLAIN[ev[1]["change_category"]]


def test_the_check_of_the_database_file_keeps_nobody_waiting(app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(platform, "_checks", {})
    monkeypatch.setattr(type(event_store._connect()), "healthy", lambda self: time.sleep(1.2) or True)
    t = time.time()
    assert app.get("/api/system/status").json()["database"]["ok"] is None and time.time() - t < 1.1
    for _ in range(40):
        time.sleep(0.1)
        if app.get("/api/system/status").json()["database"]["ok"]:
            break
    else:
        raise AssertionError("the check never ended")


def test_a_second_click_does_not_make_a_second_report(app, monkeypatch):  # noqa: F811
    ev = seed()
    monkeypatch.setattr(platform.RUNNER, "submit", lambda *a, **k: None)       # the first one still waits
    body = {"name": "Testville", "geometry": AREA, "type": "area"}
    a, b = app.post("/api/actions/report", json=body).json(), app.post("/api/actions/report", json=body).json()
    assert a["report_id"] == b["report_id"] and b["already_running"]
    assert app.post("/api/actions/report", json=body | {"type": "urban"}).json()["report_id"] != a["report_id"]
    u = f"/api/events/{ev['event_id']}/report"
    assert app.post(u, json={}).json()["report_id"] == app.post(u, json={}).json()["report_id"]
    assert len(app.get("/api/area-reports").json()) == 3


def run(date, status="loaded", clear=1.0, item=None):
    i = item or f"S2A_{date}"
    return {"item_id": i, "acquired_at": date + "T05:00:00Z", "platform": "sentinel-2a", "cloud_cover_pct": 12.0, "roi_coverage_pct": 100.0, "processing_baseline": "05.09", "processing_status": status}, {"item_id": i, "date": date, "status": status, "clear_fraction": clear}


def test_the_quality_of_the_images_is_told_from_the_stored_runs(app):  # noqa: F811
    o = [run("2020-01-05", clear=0.8), run("2022-01-04"), run("2023-01-09", "excluded_low_clear_fraction", 0.1)]
    with event_store._connect() as c:
        c.execute("INSERT INTO tm_runs VALUES (?,?,?,?,?,?)", ("RUN-Q", None, "2026-01-01T00:00:00+00:00", json.dumps({"geometry": AREA, "index": "ndvi", "detectors": ["index"]}), json.dumps([x[0] for x in o]),
                                                            json.dumps({"catalogue_count": 40, "processed": 2, "log": [x[1] for x in o], "detectors_run": ["index"]})))
    q = data_quality.of(AREA, [], ["index"])
    assert [i["date"] for i in q["images"]] == ["2020-01-05", "2022-01-04"] and q["images"][0]["clear_pct"] == 80.0
    assert q["left_out"] == [{"date": "2023-01-09", "why": "too many clouds over the area", "parts": 1}] and q["years_without_image"] == [2021] and q["gaps"][0]["days"] == 730
    d = R.collect("area", "Testville", AREA, landcover=False)
    page = R.render(d, pictures=False)
    assert "too many clouds over the area" in page and "Add an image of 2021" in page and "Run the radar analysis" in page and "Recommendations for further investigation" in page


def test_explanations_are_found_without_their_own_words(app):  # noqa: F811
    rag.index_all()
    for q, note in {"Can I trust this result?": "confidence", "Why is the start date a range?": "onset", "How do you detect water?": "mndwi", "What does the radar measure?": "radar"}.items():
        got = rag.retrieve(q, 8, mode="keyword")["items"]
        assert got and got[0]["ref_id"] == note, (q, [g["ref_id"] for g in got])
    memo.clear()


def test_every_note_has_words_it_is_asked_with():
    notes = json.loads(rag.KNOWLEDGE.read_text(encoding="utf-8"))
    assert {k["id"] for k in notes} == {i for i, _ in rag._asked_as()}
