"""The insight cards, the list "Look here first", the decisions about a change, and the small answers that the frame of the app asks for."""
import re

import pytest

from terramind import event_store, insights, projects
from test_intelligence import add, box
from test_overview import ROUGH, Y1, town
from test_platform import _setup, secured  # noqa: F401  (fixture)
from test_projects import client_for, own_project


def test_a_card_tells_what_shows_it_and_what_kind_of_statement_that_is(temp_db):
    a, b, _ = town(temp_db)
    i = insights.of_event(a)
    assert i["headline"].startswith("Likely") and i["status"] == "Not checked by a person yet" and not i["verified"]
    assert {e["type"] for e in i["evidence"]} == {"model"}                                            # the radar change is an event of its own, so it speaks through the reliability
    assert [p["key"] for p in i["reliability"]] == ["detection", "pictures", "meaning"] and all(p["text"] for p in i["reliability"])
    assert not any("%" in p["text"] and "sure" in p["text"] for p in i["reliability"])                # no invented certainty
    weak = insights.of_event(b)
    assert any("Radar did not see" in o["because"] for o in weak["could_also_be"])                    # a possible explanation names the stored fact behind it
    assert weak["reliability"][2]["level"] == "weak"
    assert insights.of_event("TM-NOTHERE") is None


def test_radar_alone_never_becomes_a_building(temp_db):
    r = add(temp_db, "R", box(10.0, 50.0), *Y1, cat=ROUGH, index="sar", area=2)["event_id"]
    i = insights.of_event(r)
    assert not re.search("construction|new building", i["headline"], re.I) and i["reliability"][2]["level"] == "weak"
    assert any("soil" in o["text"] for o in i["could_also_be"])


def test_the_list_is_ordered_with_reasons_and_keeps_dismissed_places_out(temp_db):
    a, b, field = town(temp_db)
    f = insights.feed()
    ids = [i["event_id"] for i in f["items"]]
    assert ids[0] == a and ids.index(a) < ids.index(b) and [i["rank"] for i in f["items"]] == list(range(1, len(ids) + 1))
    assert all(x["text"] for i in f["items"] for x in i["factors"])
    insights.decide(a, "ann", dismissed=True, reason="Known school")
    assert a not in [i["event_id"] for i in insights.feed()["items"]] and [i["event_id"] for i in insights.feed(show="dismissed")["items"]] == [a]
    assert insights.of_event(a)["flags"]["reason"] == "Known school"
    assert event_store.get_change_event(a)["review_status"] == "pending"                              # putting aside is no verdict
    insights.decide(a, "ann", dismissed=False)
    assert insights.feed()["items"][0]["event_id"] == a
    insights.decide(b, "ann", assign="bob")
    assert [i["event_id"] for i in insights.feed(show="assigned", person="bob")["items"]] == [b] and not insights.feed(show="assigned", person="ann")["items"]
    assert [h["action"] for h in event_store.get_change_event(a)["history"]][-2:] == ["PUT_ASIDE", "TAKEN_BACK"]


@pytest.fixture
def server(secured):  # noqa: F811
    _setup(secured)
    with projects.use(None):
        ids = town(event_store)
    return secured, ids


def test_frame_search_and_filters_over_http(server):
    c, (a, b, field) = server
    act = c.get("/api/activity").json()
    assert act["waiting_for_review"] == 5 and act["running"] == [] and act["assigned_to_me"] == 0
    event_store.create_job("LA-1", "large_area", {"roi_name": "Big Town"}, created_by="boss")
    event_store.update_job("LA-1", status="running")
    for n, st in enumerate(("succeeded", "succeeded", "failed", "queued")):
        event_store.create_job(f"T-{n}", "investigation", {"roi_name": "tile"}, created_by="boss", parent_id="LA-1")
        event_store.update_job(f"T-{n}", status=st)
    assert c.get("/api/activity").json()["running"][0]["tiles"] == {"total": 4, "done": 2, "failed": 1, "waiting": 1, "running": 0}
    groups = {g["key"]: g for g in c.get("/api/search?q=" + a).json()["groups"]}
    assert groups["changes"]["items"][0]["id"] == a
    assert c.get("/api/search?q=big").json()["groups"][0]["items"][0]["title"] == "Big Town"
    assert c.get("/api/search?q=%25").status_code == 200 and c.get("/api/search?q=" + "x" * 101).status_code == 422
    levels = {k: c.get(f"/api/events?level={k}").json()["total"] for k in ("low", "medium", "high", "sure")}
    assert levels["sure"] == levels["medium"] + levels["high"] and levels["low"] + levels["sure"] == 5
    assert c.get("/api/events?level=great").status_code == 422
    c.patch(f"/api/events/{b}", json={"review_status": "rejected"})
    assert c.get("/api/events?include_rejected=false").json()["total"] == 4 and c.get("/api/events").json()["total"] == 5
    assert len(c.get("/api/events/export/csv?include_rejected=false").text.strip().splitlines()) == 5


def test_outlines_for_a_picture(server):
    c, (a, _b, _f) = server
    d = c.get("/api/map/outlines?bbox=9.99,49.99,10.01,50.01").json()
    assert d["total"] == 2 and a in [x["event_id"] for x in d["items"]] and d["items"][0]["geometry"]["type"] in ("Polygon", "MultiPolygon")
    assert c.get("/api/map/outlines?bbox=9.99,49.99,10.01,50.01&start=2025-01-01").json()["total"] == 0
    for bad in ("1,2,3", "a,b,c,d", "10,50,9,51", "nan,0,1,1"):
        assert c.get(f"/api/map/outlines?bbox={bad}").status_code == 422


def test_who_may_decide(server):
    c, (a, _b, _f) = server
    ann, vic = client_for(c, "ann", "analyst"), client_for(c, "vic", "viewer")
    for p in (ann, vic):
        p.post("/api/projects/shared/select")
    assert vic.put(f"/api/events/{a}/decision", json={"dismissed": True}).status_code == 403 and vic.get("/api/people").status_code == 403
    r = ann.put(f"/api/events/{a}/decision", json={"assign_to": "VIC"})
    assert r.status_code == 200 and r.json()["assigned_to"] == "vic"
    assert vic.get("/api/activity").json()["assigned_to_me"] == 1 and vic.get("/api/insights?show=assigned").json()["items"][0]["event_id"] == a
    assert any(n["link"] == f"/event/?id={a}" for n in vic.get("/api/activity").json()["news"])
    assert ann.put(f"/api/events/{a}/decision", json={"assign_to": "nobody-here"}).status_code == 400
    assert ann.put(f"/api/events/{a}/decision", json={}).status_code == 400 and ann.put(f"/api/events/{a}/decision", json={"dismissed": True, "review": "x"}).status_code == 422
    assert ann.put("/api/events/TM-NOTHERE/decision", json={"dismissed": True}).status_code == 404
    own_project(ann)          # in her own project the change of the shared one does not exist
    assert ann.get(f"/api/events/{a}/insight").status_code == 404 and ann.put(f"/api/events/{a}/decision", json={"dismissed": True}).status_code == 404
    assert ann.get("/api/insights").json()["items"] == [] and ann.get(f"/api/search?q={a}").json()["groups"] == [] and ann.get("/api/people").json()["items"] == ["ann"]
