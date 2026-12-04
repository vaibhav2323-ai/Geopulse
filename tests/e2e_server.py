"""API server for the browser end-to-end test ONLY (frontend/e2e). Not for normal use.

The catalogue search and pixel reads are replaced by the synthetic test rasters from tests/synthetic.py, so the
whole UI workflow can be exercised offline. These rasters are not satellite imagery; nothing produced by this
server may be presented as an analytical result. The database is a throw-away file in a temp directory.

    python tests/e2e_server.py  # serves http://127.0.0.1:8011, prints the synthetic area bbox
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

tmp = Path(tempfile.mkdtemp(prefix="terramind-e2e-"))
os.environ["TERRAMIND_DB_PATH"] = str(tmp / "e2e.sqlite")

import uvicorn  # noqa: E402

from api import main, settings  # noqa: E402
from api.state import get_state  # noqa: E402
from synthetic import local_loader, local_same_day, make_scene, roi_geometry  # noqa: E402

obs = [make_scene(tmp, "SYN-1", "2023-01-10T05:30:00", []),
       make_scene(tmp, "SYN-2", "2024-01-12T05:30:00", [(60, 100, 60, 100)]),
       make_scene(tmp, "SYN-3", "2025-01-15T05:30:00", [(60, 120, 60, 120)], cloud_box=(150, 190, 150, 190))]

app = main.create_app(settings.load_settings(env_file=None))
st = get_state()
st.extra["discover"] = lambda params, max_items=500: {
    "observations": obs, "removed": [], "catalogue_count": len(obs), "truncated": False, "gaps_quarter": [],
    "sensor": "sentinel-2-l2a", "provider": "planetary-computer"}
st.extra["item_loader"] = local_loader
st.extra["same_day_loader"] = local_same_day

if __name__ == "__main__":
    ring = roi_geometry()["coordinates"][0]
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    (tmp / "bbox.json").write_text(json.dumps([min(xs), min(ys), max(xs), max(ys)]))
    print("E2E_BBOX", json.dumps([min(xs), min(ys), max(xs), max(ys)]), flush=True)
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("E2E_API_PORT", "8011")), log_level="warning")
