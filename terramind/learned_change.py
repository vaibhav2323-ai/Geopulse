"""Learned construction-change detection (`cnn-v1`): run the trained Siamese U-Net on two Sentinel-2 observations.

The weights, their training data, licence and measured accuracy are described in models_store/MODEL_CARD.md. The output is a
score per pixel for "new building footprint between the two dates"; it says nothing about vegetation or water change."""
from __future__ import annotations

from functools import lru_cache
import json
import os
from pathlib import Path
from typing import Any

import numpy as np

from .config import MAX_PATCHES
from .mask_detections import detections_from_mask
from .models import Observation
from .raster_analysis import Grid, clear_mask, read_reflectance, roi_mask
from .sensors import SensorProfile

MODEL_DIR = Path(__file__).parent / "models_store"
DETECTOR = "cnn-v1"
CATEGORY = "new_construction_signal"
BANDS = ("blue", "green", "red", "nir", "swir16")


class ModelUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def load_models() -> tuple[list, dict]:
    """The ensemble members (one per training run) and their shared metadata. `ensemble.json` names the files."""
    try:
        os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")   # must be set before the import: no usage reports to the library's maker
        import onnxruntime
    except ImportError as exc:
        raise ModelUnavailable("The learned detector needs onnxruntime (pip install onnxruntime).") from exc
    p = MODEL_DIR / "ensemble.json"
    if not p.exists():
        raise ModelUnavailable(f"No trained network in {MODEL_DIR}.")
    meta = json.loads(p.read_text(encoding="utf-8"))
    getattr(onnxruntime, "disable_telemetry_events", lambda: None)()   # no usage reports to the library's maker
    opt = onnxruntime.SessionOptions()
    opt.intra_op_num_threads = int(os.environ.get("GEOPULSE_CNN_THREADS", "0"))   # 0 = all cores
    opt.enable_cpu_mem_arena = False      # the arena kept 860 MB after the first image pair for as long as the program ran; without it a pair takes 0.05 s longer
    nets = [(onnxruntime.InferenceSession(str(MODEL_DIR / m["file"]), opt, providers=["CPUExecutionProvider"]),
             np.array(m["mean"], np.float32)[:, None, None], np.array(m["std"], np.float32)[:, None, None]) for m in meta["members"]]
    return nets, meta


def installed() -> list[str]:
    """Names of the installed members (without loading them)."""
    p = MODEL_DIR / "ensemble.json"
    return [m["file"] for m in json.loads(p.read_text(encoding="utf-8"))["members"] if (MODEL_DIR / m["file"]).exists()] if p.exists() else []


def predict(before: np.ndarray, after: np.ndarray) -> np.ndarray:
    """Mean ensemble score per pixel. Inputs: reflectance (0..1) arrays of shape (5, H, W): blue, green, red, nir, swir16."""
    nets, _ = load_models()
    h, w = before.shape[1:]
    total = np.zeros((h, w), np.float32)
    for net, mean, std in nets:
        def prep(x):
            z = ((np.nan_to_num(x, nan=0.0) - mean) / std).astype(np.float32)
            return np.pad(z, ((0, 0), (0, -h % 8), (0, -w % 8)), mode="edge")[None]

        logit = net.run(None, {"before": prep(before), "after": prep(after)})[0][0, :h, :w]
        total += 1 / (1 + np.exp(-logit))
    return total / len(nets)


def read_stack(item: Any, grid: Grid, profile: SensorProfile, roi_geometry: dict | None) -> tuple[np.ndarray, np.ndarray]:
    x = np.stack([read_reflectance(item, r, grid, profile) for r in BANDS])
    clear, _ = clear_mask(item, grid, profile)
    inside = roi_mask(roi_geometry, grid) if roi_geometry else True
    return np.clip(x, 0, 2), clear & np.isfinite(x).all(0) & inside


def stack_from_scene(scene: dict) -> tuple[np.ndarray, np.ndarray] | None:
    """The same arrays as `read_stack`, from the bands `load_scene(keep_bands=True)` has already read. None = a band is missing."""
    bands = scene.get("bands") or {}
    if any(r not in bands for r in BANDS):
        return None
    x = np.stack([bands[r] for r in BANDS])
    return np.clip(x, 0, 2), scene["clear"] & np.isfinite(x).all(0) & scene["inside"]


def detect(before: Observation, after: Observation, grid: Grid, profile: SensorProfile, roi_geometry: dict, *,
           threshold: float | None = None, min_pixels: int = 4, max_detections: int = MAX_PATCHES, item_loader=None, stacks: dict | None = None) -> dict:
    """Score map and detections for one pair of observations."""
    if item_loader is None:
        from .stac_service import observation_to_item as item_loader  # noqa: N813
    _, meta = load_models()
    thr = float(threshold if threshold is not None else meta["threshold"])
    stacks = stacks if stacks is not None else {}
    for o in (before, after):
        if o.item_id not in stacks:
            stacks[o.item_id] = read_stack(item_loader(o), grid, profile, roi_geometry)
    (xb, vb), (xa, va) = stacks[before.item_id], stacks[after.item_id]
    prob = predict(xb, xa)
    valid = vb & va
    ref = lambda o: {"item_id": o.item_id, "date": o.date, "cloud_cover_pct": o.cloud_cover_pct, "collection": o.collection, "platform": o.platform}
    dets = detections_from_mask(valid & (prob >= thr), prob, grid, category=CATEGORY, direction="increase", detector=DETECTOR, index="cnn",
                                threshold=thr, before=ref(before), after=ref(after), min_pixels=min_pixels, max_detections=max_detections,
                                clear_before=float(vb.mean()), clear_after=float(va.mean()),
                                score_fn=lambda m, n: 0.7 * m + 0.3 * min(1, n / (4 * min_pixels)), score_method="cnn_mean_score_v1 (uncalibrated)")
    return {"probability": prob, "valid": valid, "detections": dets, "threshold": thr}
