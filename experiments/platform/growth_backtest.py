import json, time, warnings, pickle
import paths

warnings.simplefilter("ignore")
import numpy as np
from terramind.growth_prediction import *
from terramind.geo import bbox_to_polygon

R = {
    "akurdi": (73.75, 18.63, 73.80, 18.68),
    "navi_mumbai": (73.03, 18.97, 73.10, 19.03),
    "thane_creek": (72.9425, 19.0543, 72.9833, 19.1752),
    "manhattan": (-74.02, 40.70, -73.93, 40.82),
}
out = {}
H = (1, 2, 3)
paths.RUNS.mkdir(parents=True, exist_ok=True)
for n, b in R.items():
    t = time.time()
    d = load_region(bbox_to_polygon(*b))
    ha = d.grid.pixel_area_m2 / 1e4
    pickle.dump(d, open(paths.DATA / f"growth_{n}.pkl", "wb"))
    B = stable_built(d.maps, 2025)
    A = {y: float((B[y] & d.roi).sum() * ha) for y in B}
    print(
        n, d.grid.width, d.grid.height, {y: round(v) for y, v in A.items()}, "load", round(time.time() - t), flush=True
    )
    rows = []
    for cut in range(2020, 2025):
        hs = tuple(h for h in H if cut + h <= 2025)
        P = predict_region(d, cut, hs)
        bc = stable_built(d.maps, cut)
        for h in hs:
            # observed state of the test year, read with maps up to the test year only (no later clean-up)
            obs = stable_built(d.maps, cut + h)[cut + h]
            oa = float((obs & d.roi).sum() * ha)
            q = P["horizons"][h]
            gain = obs & ~bc[cut]
            pers = P["built_ha"][-1]
            nb = allocate(neighbour_baseline(d.maps, bc, cut, d.grid.resolution_m), q["new_cells"], d.roi)
            rng = np.random.default_rng(0)
            rnd = allocate(
                np.where(np.isfinite(q["likelihood"]), rng.random(d.roi.shape), np.nan), q["new_cells"], d.roi
            )
            k = int((gain & d.roi).sum())  # same comparison when the true amount is given (location skill alone)
            f = lambda x: figure_of_merit(x, gain, d.roi)
            m, bb, rr = f(q["allocation"]), f(nb), f(rnd)
            m2 = f(allocate(q["likelihood"], k, d.roi))
            b2 = f(allocate(neighbour_baseline(d.maps, bc, cut, d.grid.resolution_m), k, d.roi))
            r2 = f(allocate(np.where(np.isfinite(q["likelihood"]), rng.random(d.roi.shape), np.nan), k, d.roi))
            rows.append(
                dict(
                    cutoff=cut,
                    test_year=cut + h,
                    horizon=h,
                    observed_ha=oa,
                    persistence_ha=pers,
                    predicted_ha=q["area_ha"],
                    low=q["low_ha"],
                    high=q["high_ha"],
                    err_persistence=abs(oa - pers),
                    err_model=abs(oa - q["area_ha"]),
                    covered=bool(q["low_ha"] <= oa <= q["high_ha"]),
                    observed_gain_cells=k,
                    predicted_cells=q["new_cells"],
                    fom_model=m["figure_of_merit"],
                    fom_neighbour=bb["figure_of_merit"],
                    fom_random=rr["figure_of_merit"],
                    fom_model_true_amount=m2["figure_of_merit"],
                    fom_neighbour_true_amount=b2["figure_of_merit"],
                    fom_random_true_amount=r2["figure_of_merit"],
                    training=q["training"],
                )
            )
            r = rows[-1]
            print(
                f"  {cut}->{cut + h} obs {oa:.0f} pers {pers:.0f} pred {q['area_ha']:.0f} [{q['low_ha']:.0f},{q['high_ha']:.0f}] FoM m {r['fom_model']:.3f} nb {r['fom_neighbour']:.3f} | true-n m {r['fom_model_true_amount']:.3f} nb {r['fom_neighbour_true_amount']:.3f} rnd {r['fom_random_true_amount']:.3f}",
                flush=True,
            )
    out[n] = dict(series=A, rows=rows, seconds=time.time() - t)
json.dump(out, open(paths.RUNS / "growth.json", "w"), indent=1, default=str)
