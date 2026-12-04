"""Quick connectivity check for the public Planetary Computer STAC catalogue (Sentinel-2 L2A + Landsat C2 L2)
including a signed read of one Cloud-Optimized GeoTIFF window."""
from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from terramind.raster_analysis import make_grid, read_band  # noqa: E402
from terramind.sensors import LANDSAT_C2_L2, SENTINEL2_L2A  # noqa: E402
from terramind.stac_service import open_catalog, search_observations  # noqa: E402

# Approximate sample box around Akurdi / Pimpri. Change to your ROI if needed.
GEOMETRY = {
    "type": "Polygon",
    "coordinates": [[[73.75, 18.63], [73.80, 18.63], [73.80, 18.68], [73.75, 18.68], [73.75, 18.63]]],
}

if __name__ == "__main__":
    print("Connecting to Microsoft Planetary Computer STAC...")
    catalog = open_catalog()
    for profile in (SENTINEL2_L2A, LANDSAT_C2_L2):
        res = search_observations(catalog, GEOMETRY, date(2025, 1, 1), date.today(), profile=profile, max_cloud=100, max_items=100)
        obs = res["observations"]
        print(f"\n{profile.display_name}: {res['catalogue_count']} catalogue items, {len(obs)} unique observations, {len(res['removed'])} removed/merged")
        for o in obs[-5:]:
            print(f"  {o.acquired_at} | cloud={o.cloud_cover_pct}% | coverage={o.roi_coverage_pct}% | {o.item_id}")
    print("\nReading a 10 m red-band window (signed COG access)...")
    s2 = search_observations(catalog, GEOMETRY, date(2025, 10, 1), date.today(), profile=SENTINEL2_L2A, max_cloud=10, max_items=20)["observations"]
    if s2:
        from terramind.stac_service import observation_to_item

        item = observation_to_item(s2[-1])
        arr = read_band(item.assets["B04"].href, make_grid(GEOMETRY, 10.0))
        print(f"  {s2[-1].item_id}: window {arr.shape}, finite pixels {int((arr == arr).sum())}, DN median {float(__import__('numpy').nanmedian(arr)):.0f}")
    else:
        print("  No low-cloud item found for the read test.")
