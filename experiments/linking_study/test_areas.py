import os
import numpy as np, pytest
from areas import Area, index

ROOT = os.environ.get("GEOPULSE_SN7_DATA", "")  # folder written by build_sn7_s2.py; not part of the repository
pytestmark = pytest.mark.skipif(
    not os.path.exists(f"{ROOT}/index.json"), reason="set GEOPULSE_SN7_DATA to the prepared SpaceNet 7 stacks"
)


def test_label_matches_direct_count():
    idx = index(ROOT)
    for a in sorted(idx)[:3]:
        A = Area(ROOT, a, idx[a])
        f = A.first[A._sub10]
        for i, j in ((0, -1), (2, 5)):
            assert np.array_equal(((f > A.m[i]) & (f <= A.m[j])).mean(-1) >= 0.25, A.label(i, j))
