"""The investigation workspace of 1.6: it works without the AI model, keeps guesses apart, and can be run again and deleted."""
import time

from fastapi.testclient import TestClient
import pytest
import test_intelligence
from test_intelligence import add, box, det

from terramind import event_store, investigator, llm


@pytest.fixture
def events(monkeypatch):
    plain = det
    monkeypatch.setattr(test_intelligence, "det", lambda *a, **k: plain(*a, **k) | {"threshold": 0.15})

    def offline(*a, **k):
        raise llm.ModelOffline("The local AI model is not running.")
    monkeypatch.setattr(llm, "chat_json", offline)


def test_without_the_model_the_facts_and_guesses_stand(temp_db, events):
    ev = add(temp_db, "A", box(10, 50), "2022-01-01", "2023-01-01")
    r = investigator.Investigation("What happened here?", box(9.99, 49.99, 0.03), landcover=lambda g: []).run()
    assert r["enough"] and r["without_ai"] and r["observations"] and all(o["counted"] for o in r["observations"]) and not r["interpretations"]
    assert r["open_guesses"] and all(g["because"] and g["test"] for g in r["open_guesses"]), "a guess names the fact that speaks for it and how to check it"
    from terramind import event_engine

    event_engine.review(ev, "confirmed", "anna", "")
    temp_db.upsert_change_event(ev)
    r = investigator.Investigation("What happened here?", box(9.99, 49.99, 0.03), landcover=lambda g: []).run()
    assert r["open_guesses"] == [], "what a person confirmed is no open guess"


def test_run_again_and_delete(tmp_path, monkeypatch, events):
    monkeypatch.setenv("GEOPULSE_AUTH", "off")
    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "p.sqlite"))
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(investigator, "landcover_years", lambda g: [])
    from terramind_api import main

    with TestClient(main.app) as c:
        add(event_store, "A", box(10, 50), "2022-01-01", "2023-01-01")

        def done(rid):
            for _ in range(100):
                r = c.get(f"/api/agent/investigations/{rid}").json()
                if r["status"] != "running":
                    return r
                time.sleep(0.1)
        one = c.post("/api/agent/investigations", json={"question": "What happened here?", "bbox": [9.99, 49.99, 10.02, 50.02]}).json()["report_id"]
        assert done(one)["status"] == "succeeded"
        two = c.post(f"/api/agent/investigations/{one}/again").json()["report_id"]
        assert two != one and done(two)["question"] == "What happened here?"
        assert c.delete(f"/api/agent/investigations/{one}").status_code == 200 and c.get(f"/api/agent/investigations/{one}").status_code == 404
        assert c.post("/api/agent/investigations/REP-NO/again").status_code == 404
