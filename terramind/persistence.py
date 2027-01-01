"""Did a change stay, come back, or does it happen every year? Read from the image series of the place, not from a single pair of images.

Every value after the change is compared with the values of the same season in the years before it. The result is derived from images. It is not a label
given by a person, and it says nothing about the cause."""
from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np

SEASON_DAYS = 45            # two dates belong to the same season when their days of the year differ by no more than this
MIN_BEFORE, MIN_AFTER = 2, 3
KEPT = 0.5                  # share of the first difference that must still be there to call it lasting
NOISE = 0.08                # differences of an index below this also occur without any change
SPREAD = 3.0                # a place whose same season differs much from year to year needs a larger difference (times the median deviation)
YEAR = 365.25

TEXT = {"yearly": "The same values were seen at this time of the year before, so this looks like the normal yearly cycle.",
        "lasting": "Compared with the same season before, the difference is still there in the newest images.",
        "returned": "Compared with the same season before, the difference was real, but the newest images are back near the old values.",
        "unclear": "There are too few images of the same season before or after the change to say whether it stays."}


def _gap(a: np.ndarray, b: float) -> np.ndarray:
    d = np.abs(a - b)
    return np.minimum(d, YEAR - d)


def judge(dates: list[str], values: list[float], before: str, after: str) -> dict[str, Any]:
    """`before` and `after` are the two dates whose difference was detected."""
    pts = sorted((date.fromisoformat(d[:10]), float(v)) for d, v in zip(dates, values) if v is not None and np.isfinite(v))
    t = np.array([d.toordinal() for d, _ in pts], float)
    doy = np.array([d.timetuple().tm_yday for d, _ in pts], float)
    y = np.array([v for _, v in pts], float)
    t0, t1 = (date.fromisoformat(x[:10]).toordinal() for x in (before, after))
    old, new = t <= t0, t >= t1
    out = {"kind": "unclear", "images_before": int(old.sum()), "images_after": int(new.sum())}

    def against_season(i: int) -> float | None:
        same = old & (_gap(doy, doy[i]) <= SEASON_DAYS)
        return float(y[i] - np.median(y[same])) if same.sum() >= MIN_BEFORE and np.ptp(t[same]) > YEAR / 2 else None
    rows = [(t[i], d) for i in np.flatnonzero(new) if (d := against_season(i)) is not None]
    near_old, near_new = y[old & (t0 - t <= 31)], y[new & (t - t1 <= 31)]
    if not len(near_old) or not len(near_new) or not rows:
        return out | {"text": TEXT["unclear"]}
    seen = float(np.median(near_new) - np.median(near_old))         # what the pair of images showed
    sign = 1.0 if seen > 0 else -1.0
    first = [sign * d for s, d in rows if s - t1 <= 62]
    if not first:
        return out | {"text": TEXT["unclear"]}
    first_d = float(np.median(first))
    i1 = int(np.flatnonzero(new)[0])
    usual = y[old & (_gap(doy, doy[i1]) <= SEASON_DAYS)]
    wide = float(np.median(np.abs(usual - np.median(usual))))       # how much this season differs from year to year here
    out |= {"difference_seen": round(seen, 3), "difference_to_same_season": round(sign * first_d, 3)}
    if first_d < max(NOISE, KEPT * abs(seen), SPREAD * wide):
        kind = "yearly"
    else:
        last = [sign * d for s, d in rows if s > max(t1 + 62, t[-1] - YEAR)]
        if len(last) < MIN_AFTER or t[-1] - t1 < 120:
            return out | {"text": TEXT["unclear"] if len(rows) < 2 else "The difference is more than the normal season, but it is too new to say whether it stays."} | {"kind": "new"}
        now = float(np.median(last))
        out["difference_now"] = round(sign * now, 3)
        kind = "lasting" if now >= max(NOISE, KEPT * first_d) else "returned"
    return out | {"kind": kind, "text": TEXT[kind]}


def of_event(event: dict) -> dict[str, Any] | None:
    """The judgement for a stored event, from the optical signal that fits it best and its stored series."""
    dets = sorted(event.get("detection_records") or [], key=lambda d: d["after"]["date"])
    series = event.get("observation_series") or {}
    if not dets:
        return None
    d = max(dets, key=lambda x: x["area_ha"])
    index = d["index"] if d["index"] in series else next((i for i in ("ndvi", "ndbi", "mndwi") if i in series), None)
    if index is None:
        return None
    rows = series[index]
    got = judge([r["date"] for r in rows], [r["mean"] for r in rows], d["before"]["date"], d["after"]["date"])
    return got | {"index": index, "before": d["before"]["date"], "after": d["after"]["date"]}
