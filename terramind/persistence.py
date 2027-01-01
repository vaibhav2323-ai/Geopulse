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


# Water has two states, and how long a flood plain is wet differs much from year to year. So water is judged by how often the place was under water and not by the
# size of a difference. Chosen on 22 development places, tested on 20 others: experiments/accuracy_1_4/RESULTS.md.
WET = 0.0                   # MNDWI above this is open water
WET_SHIFT = 0.5             # change of the share of wet images, season by season, that makes it lasting
BOTH_STATES = 0.05          # a place that was both wet and dry in at least this share of the earlier images has a normal cycle


def _gap(a: np.ndarray, b: float) -> np.ndarray:
    d = np.abs(a - b)
    return np.minimum(d, YEAR - d)


def judge(dates: list[str], values: list[float], before: str, after: str, index: str | None = None) -> dict[str, Any]:
    """`before` and `after` are the two dates whose difference was detected."""
    out = _judge(dates, values, before, after)
    if index == "mndwi":
        return _judge_water(dates, values, before, after, out)
    if index == "ndvi" and out["kind"] == "returned" and (out.get("difference_seen") or 0) < 0:
        out["text"] += " Green again does not mean that the same plants are back: cut forest turns green with grass and shrubs within a year or two."
    return out


def _judge_water(dates: list[str], values: list[float], before: str, after: str, usual: dict[str, Any]) -> dict[str, Any]:
    pts = sorted((date.fromisoformat(d[:10]), float(v) > WET) for d, v in zip(dates, values) if v is not None and np.isfinite(v))
    t = np.array([d.toordinal() for d, _ in pts], float)
    doy = np.array([d.timetuple().tm_yday for d, _ in pts], float)
    wet = np.array([w for _, w in pts], float)
    t0, t1 = (date.fromisoformat(x[:10]).toordinal() for x in (before, after))
    old = t <= t0
    if old.sum() < 6:
        return usual
    shift = [wet[i] - wet[same].mean() for i in np.flatnonzero(t > max(t1 + 62, t[-1] - YEAR)) if (same := old & (_gap(doy, doy[i]) <= SEASON_DAYS)).sum() >= MIN_BEFORE]
    if len(shift) < MIN_AFTER:
        return usual
    was, now = float(wet[old].mean()), float(np.mean(shift))
    # The lasting shift must go the way that the pair of images showed.
    raw = np.array([float(v) for d, v in sorted((d[:10], v) for d, v in zip(dates, values) if v is not None and np.isfinite(v))])
    near_old, near_new = raw[old & (t0 - t <= 31)], raw[(t >= t1) & (t - t1 <= 31)]
    lasting = abs(now) >= WET_SHIFT and len(near_old) > 0 and len(near_new) > 0 and now * (np.median(near_new) - np.median(near_old)) > 0
    out = usual | {"wet_before": round(was, 2), "wet_shift": round(now, 2)}
    share = f"Before the change the place was under water on {100 * was:.0f} % of the images"
    if lasting:
        return out | {"kind": "lasting", "text": f"{share}. In the last year it was {'wet' if now > 0 else 'dry'} far more often than in the same seasons before, so the change lasted."}
    if BOTH_STATES <= was <= 1 - BOTH_STATES or usual["kind"] in ("yearly", "lasting") and abs(now) < WET_SHIFT / 2:
        return out | {"kind": "yearly", "text": f"{share}, so wet and dry times take turns here. The last year was not clearly different from the same seasons before."}
    return out | ({"kind": "returned", "text": TEXT["returned"]} if usual["kind"] == "lasting" else {})


def _judge(dates: list[str], values: list[float], before: str, after: str) -> dict[str, Any]:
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


def pair_of(event: dict) -> dict[str, str] | None:
    """The index and the two dates by which a stored event is judged: those of its largest detection. Radar and network events are seen through the built-up index."""
    dets = sorted(event.get("detection_records") or [], key=lambda d: d["after"]["date"])
    if not dets:
        return None
    d = max(dets, key=lambda x: x["area_ha"])
    return {"index": d["index"] if d["index"] in ("ndvi", "ndbi", "mndwi") else "ndbi", "before": d["before"]["date"], "after": d["after"]["date"]}


def of_event(event: dict) -> dict[str, Any] | None:
    """The judgement for a stored event, from the optical signal that fits it best and its stored series. A check of the whole area on many more images
    (area_history.py) stays, as long as it was made for the same pair of images."""
    p, old = pair_of(event), event.get("persistence") or {}
    series = event.get("observation_series") or {}
    if p is None:
        return None
    index = p["index"] if p["index"] in series else next((i for i in ("ndvi", "ndbi", "mndwi") if i in series), None)
    checked = old.get("source") == "area check" and all(old.get(k) == v for k, v in p.items())
    if index is None or checked and len(series[index]) < old.get("images", 0):
        return old if checked else None
    rows = series[index]
    got = judge([r["date"] for r in rows], [r["mean"] for r in rows], p["before"], p["after"], index=index)
    return got | {"index": index, "before": p["before"], "after": p["after"]}
