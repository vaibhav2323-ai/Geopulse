"""Settings & Status tools: the non-geospatial image-pair fallback (kept with its warning)."""
from __future__ import annotations

import base64
import io

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from terramind.raster_analysis import compare_uploaded_images
from terramind.visualization import png_bytes

router = APIRouter(prefix="/tools", tags=["tools"])
WARNING = ("Compares two ordinary images pixel by pixel. No georeferencing, satellite provenance, index or area: "
           "never present it as satellite analysis.")


@router.post("/image-pair")
async def image_pair(before: UploadFile = File(...), after: UploadFile = File(...), threshold: float = Form(0.18)) -> dict:
    if not (0.05 <= threshold <= 0.5):
        raise HTTPException(422, "threshold must be between 0.05 and 0.5")
    for f in (before, after):
        if (f.content_type or "") not in ("image/png", "image/jpeg"):
            raise HTTPException(415, "Only PNG or JPEG images are accepted.")
    b = io.BytesIO(await before.read())
    a = io.BytesIO(await after.read())
    try:
        r = compare_uploaded_images(b, a, threshold)
    except Exception as exc:
        raise HTTPException(422, f"Could not compare the images: {exc}") from exc
    enc = lambda arr: "data:image/png;base64," + base64.b64encode(png_bytes(arr)).decode()  # noqa: E731
    return {"warning": WARNING, "changed_pct": r["changed_pct"], "note": r.get("note"),
            "before": enc(r["before_rgb"]), "after": enc(r["after_rgb"]), "heatmap": enc(r["heatmap"])}
