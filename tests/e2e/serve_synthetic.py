"""Start the GeoPulse API + built frontend with SYNTHETIC test rasters, for UI end-to-end tests only.

    python tests/e2e/serve_synthetic.py --port 8765 --data /tmp/tm-e2e

The catalogue search and the pixel reads are replaced by locally generated GeoTIFFs (tests/synthetic.py), so the
whole browser flow can be exercised without network access. Every number shown while this server runs comes from
fabricated test rasters: screenshots taken from it are UI verification only and must be labelled as such.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--data", default="/tmp/terramind-e2e")
    ap.add_argument("--seed", action="store_true", help="Run one synthetic investigation before serving.")
    a = ap.parse_args()
    data = Path(a.data)
    data.mkdir(parents=True, exist_ok=True)
    # Sign-in is off: this server holds only test data and listens on this computer only.
    os.environ.update(TERRAMIND_DB_PATH=str(data / "e2e.sqlite"), TERRAMIND_DATA_DIR=str(data / "data"), GEOPULSE_AUTH="off", GEOPULSE_AREA_CHECK="0")

    import uvicorn
    from synthetic import local_loader, local_same_day, make_scene, roi_geometry

    from terramind.sensors import SENTINEL2_L2A_AWS
    from terramind_api import main as api
    from terramind_api.jobs import RUNNER

    scenes_dir = data / "scenes"
    scenes = [
        make_scene(scenes_dir, "SYNTH-2023-01", "2023-01-10T05:30:00", [], profile=SENTINEL2_L2A_AWS),
        make_scene(scenes_dir, "SYNTH-2023-06", "2023-06-14T05:30:00", [(60, 90, 60, 90)], profile=SENTINEL2_L2A_AWS),
        make_scene(scenes_dir, "SYNTH-2024-01", "2024-01-12T05:30:00", [(60, 100, 60, 100)], profile=SENTINEL2_L2A_AWS),
        make_scene(scenes_dir, "SYNTH-2024-07", "2024-07-16T05:30:00", [(60, 110, 60, 110)], cloud_box=(150, 190, 0, 60), profile=SENTINEL2_L2A_AWS),
        make_scene(scenes_dir, "SYNTH-2025-01", "2025-01-15T05:30:00", [(60, 120, 60, 120), (20, 40, 140, 180)], cloud_box=(150, 190, 150, 190), profile=SENTINEL2_L2A_AWS),
    ]
    RUNNER.item_loader = local_loader
    RUNNER.same_day_loader = local_same_day
    # Land-cover transition with a fake catalogue and synthetic class rasters (labelled data_origin "test").
    from test_landcover_transition import FakeCatalog, fake_reader
    RUNNER.landcover_catalog = FakeCatalog()
    RUNNER.landcover_reader = fake_reader

    def fake_discover(params, catalog=None, max_items=500):
        obs = [o for o in scenes if params.start.isoformat() <= str(o.acquired_at)[:10] <= params.end.isoformat()]
        return {"observations": obs, "removed": [], "catalogue_count": len(obs), "truncated": False,
                "gaps_quarter": [], "sensor": params.sensor, "provider": "synthetic-test-data"}

    import terramind.workflow as wf

    api.discover = fake_discover
    wf.discover = fake_discover
    print("SYNTHETIC TEST SERVER - data are generated rasters, not satellite imagery.")
    print("Synthetic ROI:", roi_geometry())
    if a.seed:
        from fastapi.testclient import TestClient

        with TestClient(api.app) as c:
            r = c.post("/api/rois", json={"name": "Synthetic test area (not real imagery)", "geometry": roi_geometry(), "watch": True})
            assert r.status_code == 201, r.text
            body = {"roi_name": "Synthetic test area (not real imagery)", "geometry": roi_geometry(), "start": "2023-01-01",
                    "end": "2025-02-01", "strategy": "all", "max_observations": 8, "extra_indices": ["ndbi", "mndwi"],
                    "moderate_threshold": 0.1, "analysis_type": "vegetation"}
            r = c.post("/api/investigations?sync=true", json=body)
            print("seed:", r.status_code, r.json().get("status"), r.json().get("investigation_id"))
    uvicorn.run(api.app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
