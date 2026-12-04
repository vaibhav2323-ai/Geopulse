import os

import numpy as np
import pytest

from terramind.raster_analysis import make_grid
from terramind.visualization import geotiff_bytes, mask_to_rgba, overlay_for_folium, png_bytes


def test_overlay_bounds_cover_roi(akurdi):
    grid = make_grid(akurdi, 30.0)
    img = np.zeros((grid.height, grid.width, 3), dtype=np.uint8)
    rgba, bounds = overlay_for_folium(img, grid)
    (s, w), (n, e) = bounds
    assert w <= 73.75 + 1e-3 and e >= 73.80 - 1e-3 and s <= 18.63 + 1e-3 and n >= 18.68 - 1e-3
    assert rgba.shape[2] == 4
    assert png_bytes(img)[:8] == b"\x89PNG\r\n\x1a\n"
    tif = geotiff_bytes(mask_to_rgba(np.ones((grid.height, grid.width), bool), (255, 0, 0))[..., 0], grid)
    assert tif[:2] in (b"II", b"MM")


def test_streamlit_app_renders_without_exceptions(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "app.sqlite"))
    app = os.path.join(os.path.dirname(__file__), "..", "app.py")
    at = AppTest.from_file(app, default_timeout=120).run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.tabs) == 9
    assert any(t.label == "🇪🇺 Copernicus" for t in at.tabs)


def test_streamlit_app_with_copernicus_sensor(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "app.sqlite"))
    for k in ("CDSE_S3_ACCESS_KEY", "CDSE_S3_SECRET_KEY", "CDSE_USERNAME", "CDSE_PASSWORD"):
        monkeypatch.setenv(k, "")
    app = os.path.join(os.path.dirname(__file__), "..", "app.py")
    at = AppTest.from_file(app, default_timeout=120).run()
    box = next(sb for sb in at.sidebar.selectbox if sb.label == "Sensor / collection")
    at = box.select("sentinel-2-l2a-cdse").run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("CDSE S3 keys" in w.value for w in at.sidebar.warning)


def test_app_renders_timeline_and_comparison_with_a_completed_run(tmp_path, monkeypatch):
    """Inject a completed (synthetic) run and render the Map timeline / Compare two dates / Pair details views."""
    pytest.importorskip("streamlit")
    import json
    from datetime import date

    from streamlit.testing.v1 import AppTest
    from synthetic import local_loader, local_same_day, make_scene, roi_geometry
    from terramind.workflow import InvestigationParams, run_investigation

    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "app.sqlite"))
    o1 = make_scene(tmp_path, "A", "2023-01-10T05:30:00", [])
    o2 = make_scene(tmp_path, "B", "2024-01-12T05:30:00", [(60, 100, 60, 100)])
    o3 = make_scene(tmp_path, "C", "2025-01-15T05:30:00", [(60, 100, 60, 140)])
    found = {"observations": [o1, o2, o3], "removed": [], "catalogue_count": 3, "truncated": False, "gaps_quarter": [],
             "sensor": "sentinel-2-l2a"}
    p = InvestigationParams("Synthetic", roi_geometry(), date(2023, 1, 1), date(2025, 2, 1), strategy="all", extra_indices=["ndbi"])
    run = run_investigation(p, discovered=found, persist=False, item_loader=local_loader, same_day_loader=local_same_day)
    app = os.path.join(os.path.dirname(__file__), "..", "app.py")
    at = AppTest.from_file(app, default_timeout=180)
    at.session_state["found"] = found
    at.session_state["run"] = run
    at.session_state["chosen_ids"] = [o.item_id for o in found["observations"]]
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    labels = [t.label for t in at.tabs]
    from terramind.results_view import SECTION_LABELS
    for name in SECTION_LABELS:
        assert name in labels, name
    text = " ".join(m.value for m in at.markdown)
    assert "Key findings" in text
    assert "decreased by at least" in text
    assert "moderately" in text  # the moderate (yellow) class is on by default
    assert "Limitations and uncertainty" in text
    # every view, layer, colour scheme and region grid re-renders without errors
    for view in ("Swipe slider", "Difference map", "Change intensity heatmap", "Classified change + boundaries", "Side-by-side (synced)"):
        at.radio(key="cmp_view").set_value(view).run()
        assert not at.exception, (view, [e.value for e in at.exception])
    at.radio(key="cmp_layer").set_value("NDVI map").run()
    at.radio(key="tl_layer").set_value("NDVI map").run()
    at.radio(key="tl_change").set_value("Since period A (2023-01-10)").run()
    at.radio(key="tl_mode").set_value("Number of periods with change").run()
    at.selectbox(key="cmp_palette").set_value("Colour-blind safe (orange / blue / yellow / grey)").run()
    at.radio(key="cmp_grid").set_value("5 × 5").run()
    at.toggle(key="cmp_mod_on").set_value(False).run()
    assert not at.exception, [e.value for e in at.exception]
    at.toggle(key="cmp_mod_on").set_value(True).run()
    # click-to-inspect via the coordinate form (same code path as a map click), place-name lookup off (offline test)
    at.checkbox(key="tl_names").set_value(False).run()
    at.number_input(key="insp_lat").set_value(float(at.number_input(key="insp_lat").value))
    at.button(key="insp_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert "Location inspector" in " ".join(m.value for m in at.markdown)
    # region selection and playback
    at.selectbox(key="reg_sel").set_value(at.selectbox(key="reg_sel").options[0]).run()
    at.button(key="play_build").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["play_gif"][:3] == b"GIF"
    at.button(key="tl_prev").click().run()
    assert at.select_slider(key="tl_date").value == "2024-01-12"
    assert not at.exception, [e.value for e in at.exception]
    # the run button is disabled because the stored search does not match the sidebar (stale source guard)
    btn = next(b for b in at.button if b.label == "Run multi-temporal analysis")
    assert btn.disabled
