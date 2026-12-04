"""Copernicus Data Space: credential status, Sentinel-1 GRD search, product info and full product download."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from terramind import copernicus_service as cdse

from ..common import resolve_area
from ..schemas import DownloadIn, S1SearchIn
from ..serialize import jsonable
from ..state import get_state
from ..store import fingerprint
from .search import get_search

router = APIRouter(prefix="/copernicus", tags=["copernicus"])


@router.get("/status")
def status() -> dict:
    cs = cdse.credential_status()
    return {"catalogue_search": "public", "s3_keys": cs["s3_keys"], "account": cs["account"],
            "register_url": cdse.REGISTER_URL, "s3_keys_manager": cdse.S3_KEYS_MANAGER,
            "setup": "Put CDSE_S3_ACCESS_KEY / CDSE_S3_SECRET_KEY (and CDSE_USERNAME / CDSE_PASSWORD for downloads) in api/.env, then restart the API."}


@router.post("/s1-search")
def s1_search(body: S1SearchIn) -> dict:
    _, geom = resolve_area(body.area)
    try:
        items = cdse.search_sentinel1(cdse.open_catalog(), geom, body.start, body.end, max_items=body.max_items)
    except Exception as exc:
        raise HTTPException(502, f"Sentinel-1 search failed: {exc}") from exc
    return {"count": len(items), "scenes": jsonable(items),
            "note": "Sentinel-1 scenes are listed only; SAR change analysis is a pending feature."}


def _product_id(search_id: str, item_id: str) -> str:
    rec = get_search(search_id)
    obs = next((o for o in rec["found"]["observations"] if o.item_id == item_id and o.provider == "copernicus-dataspace"), None)
    if obs is None:
        raise HTTPException(404, "Pick a product from a search made with 'Sentinel-2 L2A via Copernicus Data Space'.")
    pid = cdse.product_id_from_item(obs.raw)
    if not pid:
        raise HTTPException(422, "This item has no Copernicus product id.")
    return pid


@router.get("/product")
def product(search_id: str, item_id: str) -> dict:
    try:
        return jsonable(cdse.product_info(_product_id(search_id, item_id)))
    except cdse.CDSEError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/download", status_code=202)
def download(body: DownloadIn) -> dict:
    cs = cdse.credential_status()
    if not cs["account"]:
        raise HTTPException(412, "Set CDSE_USERNAME and CDSE_PASSWORD in api/.env to enable downloads.")
    pid = _product_id(body.search_id, body.item_id)
    st = get_state()
    dest = st.settings.core.data_dir / "copernicus"
    totp = body.totp or None

    def work(progress):
        progress("Logging in", 0.0)
        token = cdse.token_from_env(totp=totp)
        meta = cdse.product_info(pid)

        def _p(done, total):
            if total:
                progress(f"{done / 1e6:,.0f} / {total / 1e6:,.0f} MB", done / total)

        path = cdse.download_product(pid, token, dest, expected_md5=meta.get("md5"), progress=_p)
        return {"path": str(path), "product": meta.get("name"), "md5_verified": bool(meta.get("md5"))}

    job, created = st.jobs.submit("download", fingerprint({"pid": pid}), work, summarize=lambda r: r,
                                  meta={"product_id": pid, "destination": str(dest)})
    return {**job.public(), "created": created}


@router.get("/download/{job_id}")
def download_status(job_id: str) -> dict:
    job = get_state().jobs.get(job_id)
    if job is None or job.kind != "download":
        raise HTTPException(404, "Unknown download job.")
    return job.public()
