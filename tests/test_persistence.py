"""Lasting, returned or yearly. The rule itself was measured on real series (experiments/detection_1_3); here its logic is checked on made-up ones."""
from datetime import date, timedelta
import math

import pytest

from terramind.persistence import judge

DAYS = [date(2019, 1, 15) + timedelta(days=30 * i) for i in range(60)]


def series(f):
    return [d.isoformat() for d in DAYS], [f(d) for d in DAYS]


def crop(d):
    return 0.5 + 0.3 * math.sin(2 * math.pi * d.timetuple().tm_yday / 365)


@pytest.mark.parametrize("f,before,after,kind", [
    (crop, "2022-04-01", "2022-10-01", "yearly"),                                               # green in spring, bare in autumn, every year
    (lambda d: 0.8 if d < date(2022, 3, 1) else 0.3, "2022-02-20", "2022-03-20", "lasting"),
    (lambda d: crop(d) - (0.4 if d >= date(2022, 3, 1) else 0), "2022-02-20", "2022-10-01", "lasting"),      # other season AND really changed
    (lambda d: 0.3 if date(2021, 3, 1) <= d < date(2022, 3, 1) else 0.8, "2021-02-20", "2021-03-20", "returned"),
    (lambda d: 0.8 if d < date(2023, 10, 1) else 0.3, "2023-09-20", "2023-10-20", "new"),
    (lambda d: 0.8 if d < date(2019, 6, 1) else 0.3, "2019-05-20", "2019-06-20", "unclear"),     # no earlier year to compare with
])
def test_kinds(f, before, after, kind):
    got = judge(*series(f), before, after)
    assert got["kind"] == kind, got
    assert got["text"]


def flood(months, level=0.4):
    return lambda d: level if d.month in months else -0.4


@pytest.mark.parametrize("f,before,after,kind", [
    (flood((8, 9, 10)), "2022-05-10", "2022-09-10", "yearly"),                                                    # wet after every monsoon
    (lambda d: -0.4 if d < date(2022, 3, 1) else 0.4, "2022-02-20", "2022-03-20", "lasting"),                      # a new lake
    (lambda d: flood((8, 9, 10))(d) if d < date(2022, 3, 1) else 0.4, "2022-02-20", "2022-03-20", "lasting"),      # a flood plain that is under water all year now
    (lambda d: 0.4 if d < date(2022, 3, 1) else -0.4, "2022-02-20", "2022-03-20", "lasting"),                      # a lake that dried up
    (lambda d: 0.4 if date(2022, 3, 1) <= d < date(2022, 9, 1) else -0.4, "2022-02-20", "2022-03-20", "returned"),   # one flood
    (lambda d: 0.5 + 0.2 * math.sin(2 * math.pi * d.timetuple().tm_yday / 365), "2022-04-01", "2022-10-01", "yearly"),  # always water, only its colour changes
])
def test_water_is_judged_by_how_often_it_is_there(f, before, after, kind):
    got = judge(*series(f), before, after, index="mndwi")
    assert got["kind"] == kind, got


def test_cut_forest_that_turned_green_is_explained():
    got = judge(*series(lambda d: 0.3 if date(2021, 3, 1) <= d < date(2022, 3, 1) else 0.8), "2021-02-20", "2021-03-20", index="ndvi")
    assert got["kind"] == "returned" and "same plants" in got["text"]


def test_the_judgement_reaches_the_card_of_the_site(temp_db):
    from terramind import sites
    from terramind.event_engine import new_event
    from test_linking_methods import det

    def card(kind, before="2024-03-01", after="2024-09-01"):
        d = det(0, 0) | {"change_category": "vegetation_loss_signal", "mean_delta": -0.3, "threshold": 0.2}
        d["before"], d["after"] = {"item_id": "a", "date": before}, {"item_id": "b", "date": after}
        ev = new_event(d, "ROI-1", "Field", {"run_id": "RUN-1"}) | ({"persistence": {"kind": kind}} if kind else {})
        temp_db.upsert_change_event(ev)
        return sites.of_event(ev["event_id"])
    assert card(None)["confidence"]["seasonal"] and "maybe the season" in card(None)["headline"]
    assert "yearly cycle" in card("yearly")["headline"] and card("yearly")["confidence"]["level"] == "low"
    c = card("lasting")
    assert not c["confidence"]["seasonal"] and c["confidence"]["level"] != "low" and any("same season" in x for x in c["confidence"]["for"])
    assert "came back" in card("returned")["headline"]
