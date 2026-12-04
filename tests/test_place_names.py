"""Reverse geocoding wrapper (mocked HTTP; no live calls in the default suite)."""
from unittest import mock

from terramind import place_names


def test_reverse_geocode_parses_and_identifies_software_only():
    place_names._reverse_cached.cache_clear()
    resp = mock.Mock(status_code=200)
    resp.json.return_value = {"display_name": "Akurdi, Pimpri-Chinchwad, Pune, Maharashtra, India", "osm_type": "way",
                              "address": {"suburb": "Akurdi", "city": "Pimpri-Chinchwad", "state": "Maharashtra", "country": "India"}}
    with mock.patch.object(place_names.requests, "get", return_value=resp) as get, mock.patch.object(place_names, "_throttle"):
        out = place_names.reverse_geocode(18.6483, 73.7699)
        again = place_names.reverse_geocode(18.6483, 73.7699)
    assert out["locality"] == "Akurdi" and out["country"] == "India" and again == out
    assert get.call_count == 1  # cached
    ua = get.call_args.kwargs["headers"]["User-Agent"]
    assert ua.startswith("TerraMind") and "@" not in ua


def test_reverse_geocode_failure_returns_none():
    place_names._reverse_cached.cache_clear()
    with mock.patch.object(place_names.requests, "get", side_effect=place_names.requests.ConnectionError("offline")), \
            mock.patch.object(place_names, "_throttle"):
        assert place_names.reverse_geocode(10.0, 20.0) is None
    assert place_names.reverse_geocode(123.0, 0.0) is None
