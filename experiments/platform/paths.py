"""Where the experiment scripts find the repository and their data.

Large inputs (Sentinel-1/2 stacks, SpaceNet 7 labels) are not part of the repository. They are expected in the folder named by
GEOPULSE_RESEARCH_DATA; the default is data/research in the repository, which git ignores."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("GEOPULSE_RESEARCH_DATA", ROOT / "data" / "research"))
RUNS = Path(os.environ.get("GEOPULSE_RESEARCH_RUNS", DATA / "runs"))
SN7_S2 = str(DATA / "sn7s2")  # built by build_sn7_s2.py
SN7_S1 = str(DATA / "sn7s1")  # built by build_sn7_s1.py
LINK_MODEL = ROOT / "terramind" / "models_store" / "link_model.json"

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent), str(ROOT)) if p not in sys.path]
