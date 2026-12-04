"""Live check for the Copernicus Data Space Ecosystem (CDSE) connector.

Runs in stages and tells you exactly which stage needs what:
  1. Public STAC search (Sentinel-2 L2A + Sentinel-1 GRD)      -> no account needed
  2. Public OData product metadata                             -> no account needed
  3. Pixel read of one 10 m red-band window from the S3 store  -> CDSE_S3_ACCESS_KEY / CDSE_S3_SECRET_KEY in .env
  4. Login (access token)                                      -> CDSE_USERNAME / CDSE_PASSWORD in .env
     If two-factor login is on, run with --totp and type the 6-digit code at the hidden prompt.
Credentials are read from your local .env only and are never printed.
Optional: --download DIR also downloads the full original product (~1.2 GB) to DIR.
"""
from __future__ import annotations

import argparse
from datetime import date
import getpass
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from terramind import copernicus_service as cdse  # noqa: E402
from terramind.config import load_dotenv  # noqa: E402
from terramind.sensors import SENTINEL2_L2A_CDSE  # noqa: E402
from terramind.stac_service import observation_to_item, search_observations  # noqa: E402

GEOMETRY = {"type": "Polygon", "coordinates": [[[73.75, 18.63], [73.80, 18.63], [73.80, 18.68], [73.75, 18.68], [73.75, 18.63]]]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--totp", action="store_true", help="prompt (hidden) for a 2FA code during login")
    ap.add_argument("--download", metavar="DIR", help="also download the full original product to DIR")
    args = ap.parse_args()
    load_dotenv()
    status = cdse.credential_status()
    print(f"Credentials in .env: account={'set' if status['account'] else 'not set'}, S3 keys={'set' if status['s3_keys'] else 'not set'}")

    print("\n[1] Searching the public CDSE STAC catalogue...")
    cat = cdse.open_catalog()
    res = search_observations(cat, GEOMETRY, date(2025, 1, 1), date.today(), profile=SENTINEL2_L2A_CDSE, max_cloud=100, max_items=100)
    obs = res["observations"]
    print(f"  Sentinel-2 L2A: {res['catalogue_count']} catalogue items, {len(obs)} unique, {len(res['removed'])} removed/merged")
    for o in obs[-3:]:
        print(f"    {o.acquired_at} | cloud={o.cloud_cover_pct}% | baseline={o.processing_baseline} | {o.item_id}")
    s1 = cdse.search_sentinel1(cat, GEOMETRY, date(2025, 1, 1), date(2025, 3, 31), max_items=50)
    print(f"  Sentinel-1 GRD (IW), Jan-Mar 2025: {len(s1)} scenes" + (f", e.g. {s1[0]['item_id']}" if s1 else ""))
    clear = [o for o in obs if (o.cloud_cover_pct or 100) <= 10]
    if not clear:
        print("  No low-cloud Sentinel-2 item found; stopping.")
        return 1
    pick = clear[-1]
    pid = cdse.product_id_from_item(pick.raw)

    print("\n[2] Public product metadata (OData)...")
    info = cdse.product_info(pid)
    print(f"  {info['name']} | {info['size_bytes'] / 1e9:.2f} GB | online={info['online']}")

    print("\n[3] Reading a red-band window from the CDSE S3 store...")
    if not status["s3_keys"]:
        print(f"  SKIPPED: create free S3 keys at {cdse.S3_KEYS_MANAGER} and set CDSE_S3_ACCESS_KEY / CDSE_S3_SECRET_KEY in .env")
    else:
        from terramind.raster_analysis import make_grid, read_band

        item = observation_to_item(pick)
        arr = read_band(item.assets["B04_10m"].href, make_grid(GEOMETRY, 10.0))
        print(f"  {pick.item_id}: window {arr.shape}, finite pixels {int(np.isfinite(arr).sum())}, DN median {float(np.nanmedian(arr)):.0f}")

    print("\n[4] Logging in (access token)...")
    if not status["account"]:
        print(f"  SKIPPED: set CDSE_USERNAME / CDSE_PASSWORD in .env (free account at {cdse.REGISTER_URL})")
        return 0
    code = getpass.getpass("  2FA code (hidden): ") if args.totp else None
    token = cdse.token_from_env(totp=code)
    print(f"  Login OK, token valid for ~{int(token.expires_at - __import__('time').time())} s (token not shown)")
    if args.download:
        def show(done, total):
            if total:
                print(f"\r  {done / 1e6:,.0f} / {total / 1e6:,.0f} MB", end="", flush=True)
        path = cdse.download_product(pid, token, Path(args.download), expected_md5=info.get("md5"), progress=show)
        print(f"\n  Downloaded and MD5-verified: {path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except cdse.CDSEError as exc:
        print(f"\nCDSE error: {exc}")
        raise SystemExit(2)
