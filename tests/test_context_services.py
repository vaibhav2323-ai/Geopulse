import numpy as np
import pytest

from terramind.landcover_service import class_composition, landcover_evidence, nearest_year
from terramind.ohsome_service import OhsomeError, feature_length_series, parse_columnar


class Resp:
    def __init__(self, status, payload=None, text=""):
        self.status_code, self._p, self.text = status, payload, text

    def json(self):
        return self._p


class Sess:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return self.resp


def test_ohsome_v2_columnar_parsing_and_request(akurdi):
    payload = {"apiVersion": "2.0.0", "attribution": {"text": "© OpenStreetMap contributors"},
               "result": {"timestamp": ["2022-01-01T00:00:00Z", "2023-01-01T00:00:00Z"], "value": [1000.0, 1500.0]}}
    s = Sess(Resp(200, payload))
    from datetime import date
    res = feature_length_series(akurdi, date(2022, 1, 1), date(2023, 1, 1), api_key="KEY", session=s)
    assert res["series"][1] == {"timestamp": "2023-01-01T00:00:00Z", "value": 1500.0}
    url, kw = s.calls[0]
    assert url.endswith("/stats/features/length.json")
    assert kw["headers"]["Authorization"] == "KEY"
    assert kw["json"]["aoi"] == akurdi and kw["json"]["time"]["interval"] == "P1Y" and kw["json"]["clip"] is True


def test_ohsome_errors(akurdi):
    from datetime import date
    with pytest.raises(OhsomeError, match="API key"):
        feature_length_series(akurdi, date(2022, 1, 1), date(2023, 1, 1), api_key=None)
    with pytest.raises(OhsomeError, match="401"):
        feature_length_series(akurdi, date(2022, 1, 1), date(2023, 1, 1), api_key="bad", session=Sess(Resp(401)))
    assert parse_columnar({"result": [{"timestamp": "t", "value": 1}]}) == [{"timestamp": "t", "value": 1}]


def test_landcover_composition():
    classes = np.array([[7, 7, 2, 2], [7, 5, 5, 0]], dtype=np.uint8)
    mask = np.ones_like(classes, dtype=bool)
    comp = class_composition(classes, mask, 100.0)
    assert comp[0]["class_name"] == "Built area" and comp[0]["pct"] == pytest.approx(42.86, abs=0.01)
    assert sum(r["pct"] for r in comp) == pytest.approx(100, abs=0.05)
    ev = landcover_evidence(comp, 2023, "43Q-2023", "roi")
    assert ev["stance"] == "context" and ev["license"] == "CC-BY-4.0"
    assert nearest_year(2026) == 2023 and nearest_year(2010) == 2017
