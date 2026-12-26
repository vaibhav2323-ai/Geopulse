"""Round 2: choose one recipe for the learned method on SpaceNet 7 and the first 25 SMART regions.
usage: run_round2.py REPO SN7.pkl SMART.pkl OUT_STEM [WORKERS]"""

import sys, run_linking as L

if __name__ == "__main__":
    L.MODELS = {
        "trees, all": ("trees", "all"),
        "trees, all, even": ("trees+even", "all"),
        "trees, all, constrained": ("trees+mono", "all"),
        "trees, all, even, constrained": ("trees+even+mono", "all"),
        "trees, geometry, even, constrained": ("trees+even+mono", "geometry"),
        "logistic, all, even": ("logistic+even", "all"),
    }
    n = int(sys.argv[5]) if len(sys.argv) > 5 else 4
    L.main(sys.argv[2], sys.argv[3], sys.argv[4], ["sn7", "local"], n)
