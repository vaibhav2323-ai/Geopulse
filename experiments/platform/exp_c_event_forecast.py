"""Experiment C, part 1: are the per-event forecasts better than simple guesses? Rolling cutoffs on past data.

usage: exp_c_event_forecast.py <folder with region .pkl from exp_c_build.py> <output folder>
Events come only from images before 2022-07-01. At every cutoff the model sees only the images up to that day. The truth is
the real image nearest to the forecast date (within 20 days), which was never an input."""

import csv, json, os, pickle, subprocess, sys, time
import paths  # noqa: E402,F401
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timezone
import numpy as np
from terramind.forecasting import MODEL_VERSION, forecast_series, m_persistence, m_seasonal_naive
from terramind.raster_analysis import roi_mask

SRC, OUT = sys.argv[1], sys.argv[2]
REGIONS = ["akurdi", "navi_mumbai", "thane_creek", "manhattan"]
CUTOFFS = [
    "2022-07-01",
    "2023-01-01",
    "2023-07-01",
    "2024-01-01",
    "2024-07-01",
    "2025-01-01",
    "2025-07-01",
    "2025-12-15",
]
HORIZONS = (91, 182, 365)


def region(name):
    d = pickle.load(open(f"{SRC}/{name}.pkl", "rb"))
    evs = sorted(
        (e for e in d["events"] if e.get("geometry") and (e["affected_area_ha"] or 0) >= 1.0),
        key=lambda e: e["event_id"],
    )
    if len(evs) > 150:
        evs = [evs[i] for i in np.random.default_rng(0).choice(len(evs), 150, replace=False)]
    days = np.array([date.fromisoformat(x).toordinal() for x in d["dates"]])
    rows, refused = [], 0
    for e in evs:
        k = e["index"]
        m = roi_mask(e["geometry"], d["grid"])
        n = m.sum()
        if n < 10:
            continue
        v = np.where(d["valid"][:, m], d["stack"][k][:, m].astype("f4"), np.nan)
        ok = np.isfinite(v).mean(1) >= 0.5
        x, y = days[ok], np.nanmean(v[ok], 1).astype(float)
        for c in CUTOFFS:
            c0 = date.fromisoformat(c).toordinal()
            past = x < c0
            ds = [date.fromordinal(int(q)).isoformat() for q in x[past]]
            f = forecast_series(ds, list(y[past]), HORIZONS)
            if f["status"] != "ok":
                refused += 1
                continue
            xp, yp = x[past].astype(float), y[past]
            for p in f["points"]:
                q = date.fromisoformat(p["date"]).toordinal()
                i = np.argmin(np.abs(x - q))
                if abs(x[i] - q) > 20 or x[i] < c0:
                    continue
                rows.append(
                    dict(
                        region=name,
                        event=e["event_id"],
                        index=k,
                        cutoff=c,
                        last_input=ds[-1],
                        horizon_days=p["horizon_days"],
                        target_date=date.fromordinal(int(x[i])).isoformat(),
                        truth=round(float(y[i]), 4),
                        model=f["model"],
                        forecast=p["value"],
                        low=p["low"],
                        high=p["high"],
                        persistence=round(float(m_persistence(xp, yp, [q])[0]), 4),
                        seasonal_naive=round(float(m_seasonal_naive(xp, yp, np.array([q]))[0]), 4),
                    )
                )
    return rows, dict(
        events=len(evs),
        images=len(d["dates"]),
        first=d["dates"][0],
        last=d["dates"][-1],
        refused=refused,
        scene_ids=d["items"],
    )


def summary(rows, rng):
    t = np.array([r["truth"] for r in rows])
    g = lambda k: np.array([r[k] for r in rows])
    out = dict(n=len(rows), events=len({r["event"] for r in rows}))
    for k in ("forecast", "persistence", "seasonal_naive"):
        e = g(k) - t
        out[k] = dict(mae=float(np.abs(e).mean()), rmse=float(np.sqrt((e**2).mean())), bias=float(e.mean()))
    out["coverage_80"] = float(((g("low") <= t) & (t <= g("high"))).mean())
    out["mean_range_width"] = float((g("high") - g("low")).mean())
    out["skill_vs_persistence"] = 1 - out["forecast"]["mae"] / out["persistence"]["mae"]
    out["skill_vs_seasonal"] = 1 - out["forecast"]["mae"] / out["seasonal_naive"]["mae"]
    # Forecasts of one event are not independent, so whole events are drawn.
    ids = sorted({r["event"] for r in rows})
    a, b, n = (np.zeros(len(ids)) for _ in range(3))
    pos = {k: i for i, k in enumerate(ids)}
    for r in rows:
        i = pos[r["event"]]
        a[i] += abs(r["forecast"] - r["truth"])
        b[i] += abs(r["persistence"] - r["truth"])
        n[i] += 1
    dr = rng.integers(0, len(ids), (2000, len(ids)))
    s = 1 - a[dr].sum(1) / b[dr].sum(1)
    out["skill_vs_persistence_95"] = [float(np.quantile(s, 0.025)), float(np.quantile(s, 0.975))]
    return out


if __name__ == "__main__":
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    rng = np.random.default_rng(0)
    have = [r for r in REGIONS if os.path.exists(f"{SRC}/{r}.pkl")]
    with ProcessPoolExecutor(3) as ex:
        res = dict(zip(have, ex.map(region, have)))
    rows = [r for v, _ in res.values() for r in v]
    R = dict(
        experiment="C1: per-event forecast on past cutoffs",
        model_version=MODEL_VERSION,
        cutoffs=CUTOFFS,
        horizons_days=HORIZONS,
        regions={k: m for k, (_, m) in res.items()},
        overall=summary(rows, rng),
        by_horizon={h: summary([r for r in rows if r["horizon_days"] == h], rng) for h in HORIZONS},
        by_region={
            k: {h: summary([r for r in v if r["horizon_days"] == h], rng) for h in HORIZONS} | {"all": summary(v, rng)}
            for k, (v, _) in res.items()
        },
        chosen_models={m: sum(r["model"] == m for r in rows) for m in {r["model"] for r in rows}},
        meta=dict(
            run_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            seconds=round(time.time() - t0),
            commit=subprocess.run(
                ["git", "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                cwd=os.path.dirname(os.path.abspath(__file__)),
            ).stdout.strip(),
            hardware=f"{os.cpu_count()} CPU cores",
            quantity="mean NDVI or NDBI inside the event outline",
        ),
    )
    json.dump(R, open(f"{OUT}/exp_c_event_forecast.json", "w"), indent=1)
    with open(f"{OUT}/exp_c_event_forecast_rows.csv", "w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    line = lambda n, s: print(
        f"{n:22s} n {s['n']:5d} MAE model {s['forecast']['mae']:.4f} persist {s['persistence']['mae']:.4f} seasonal {s['seasonal_naive']['mae']:.4f} skill {s['skill_vs_persistence']:+.2f} {np.round(s['skill_vs_persistence_95'], 2)} cover80 {s['coverage_80']:.2f}"
    )
    line("overall", R["overall"])
    [line(f"{h} days", s) for h, s in R["by_horizon"].items()]
    [line(k, v["all"]) for k, v in R["by_region"].items()]
    print(
        R["chosen_models"],
        {k: (m["events"], m["images"], m["refused"]) for k, (_, m) in res.items()},
        R["meta"]["seconds"],
        "s",
    )
