"""Sensor profiles: band roles, radiometric scaling, masking and supported indices.

Each profile records what the sensor can and cannot support so that the rest of
the system never assumes a Sentinel-2 band layout for another sensor.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

# Spectral index definitions: (name, numerator_plus, numerator_minus, description, signal semantics)
INDEX_DEFINITIONS: dict[str, dict[str, Any]] = {
    "ndvi": {
        "label": "NDVI",
        "bands": ("nir", "red"),
        "description": "Normalized Difference Vegetation Index (NIR-Red)/(NIR+Red)",
        "decrease": "vegetation_loss_signal",
        "increase": "vegetation_gain_signal",
    },
    "ndwi": {
        "label": "NDWI (McFeeters)",
        "bands": ("green", "nir"),
        "description": "Normalized Difference Water Index (Green-NIR)/(Green+NIR)",
        "decrease": "water_decrease_signal",
        "increase": "water_increase_signal",
    },
    "mndwi": {
        "label": "MNDWI",
        "bands": ("green", "swir16"),
        "description": "Modified NDWI (Green-SWIR1)/(Green+SWIR1)",
        "decrease": "water_decrease_signal",
        "increase": "water_increase_signal",
    },
    "ndbi": {
        "label": "NDBI",
        "bands": ("swir16", "nir"),
        "description": "Normalized Difference Built-up Index (SWIR1-NIR)/(SWIR1+NIR); also responds to bare soil",
        "decrease": "builtup_or_bare_decrease_signal",
        "increase": "builtup_or_bare_increase_signal",
    },
}

SIGNAL_LABELS = {
    "vegetation_loss_signal": "Vegetation-loss signal (NDVI decrease)",
    "vegetation_gain_signal": "Vegetation-gain signal (NDVI increase)",
    "water_decrease_signal": "Water-decrease signal",
    "water_increase_signal": "Water-increase signal",
    "builtup_or_bare_increase_signal": "Built-up / bare-surface increase signal (NDBI)",
    "builtup_or_bare_decrease_signal": "Built-up / bare-surface decrease signal (NDBI)",
    # v0.7.0 detectors
    "new_construction_signal": "New-construction signal (neural network)",
    "radar_backscatter_increase_signal": "Radar backscatter increase (Sentinel-1)",
    "radar_backscatter_decrease_signal": "Radar backscatter decrease (Sentinel-1)",
}
# Signals of different detectors that can describe the same change on the ground. Only cross-detector pairs are listed, so
# associations between index signals are exactly those of v0.6.0.
COMPATIBLE_SIGNALS: set[frozenset[str]] = {
    frozenset(p) for p in (
        ("new_construction_signal", "builtup_or_bare_increase_signal"), ("new_construction_signal", "vegetation_loss_signal"),
        ("new_construction_signal", "radar_backscatter_increase_signal"),
        ("radar_backscatter_increase_signal", "builtup_or_bare_increase_signal"),
        ("radar_backscatter_decrease_signal", "water_increase_signal"),
    )
}


def signals_compatible(a: str, b: str) -> bool:
    return a == b or frozenset((a, b)) in COMPATIBLE_SIGNALS


@dataclass(frozen=True)
class SensorProfile:
    key: str
    provider: str
    collection: str
    display_name: str
    platform_hint: str
    native_resolution_m: float
    band_assets: dict[str, str]          # role -> asset key
    band_resolution_m: dict[str, float]  # role -> native GSD
    mask_asset: str | None
    mask_method: str                     # "s2_scl" | "landsat_qa_pixel" | "none"
    access: str = "open"
    license: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def supported_indices(self) -> list[str]:
        return [k for k, d in INDEX_DEFINITIONS.items() if all(b in self.band_assets for b in d["bands"])]

    def scale_offset(self, item_properties: dict, role: str) -> tuple[float, float]:
        """Return (scale, offset) so that reflectance = DN * scale + offset."""
        if self.key == "sentinel-2-l2a-aws" and item_properties.get("earthsearch:boa_offset_applied"):
            return 1.0 / 10000.0, 0.0  # the archive already subtracted the baseline 04.00 offset from the DNs
        if self.key.startswith("sentinel-2-l2a"):
            # ESA processing baseline >= 04.00 (from 25 Jan 2022) adds BOA_ADD_OFFSET = -1000.
            # Planetary Computer exposes it as s2:processing_baseline, CDSE as processing:version.
            baseline = _parse_baseline(item_properties.get("s2:processing_baseline") or item_properties.get("processing:version"))
            offset_dn = -1000.0 if baseline is not None and baseline >= 4.0 else 0.0
            return 1.0 / 10000.0, offset_dn / 10000.0
        if self.key == "landsat-c2-l2":
            return 0.0000275, -0.2
        return 1.0, 0.0

    def quality_flags(self, item_properties: dict, acquired: date | None) -> list[str]:
        flags: list[str] = []
        if self.key == "landsat-c2-l2":
            platform = str(item_properties.get("platform", "")).lower()
            if platform == "landsat-7" and acquired and acquired >= date(2003, 5, 31):
                flags.append("landsat7_slc_off_stripes")
        if self.key.startswith("sentinel-2-l2a"):
            nodata = item_properties.get("s2:nodata_pixel_percentage")
            try:
                if nodata is not None and float(nodata) > 50:
                    flags.append("scene_mostly_nodata")
            except (TypeError, ValueError):
                pass
        return flags


def _parse_baseline(value: Any) -> float | None:
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


SENTINEL2_L2A = SensorProfile(
    key="sentinel-2-l2a",
    provider="planetary-computer",
    collection="sentinel-2-l2a",
    display_name="Sentinel-2 L2A (MSI, surface reflectance)",
    platform_hint="Sentinel-2A/2B/2C",
    native_resolution_m=10.0,
    band_assets={"blue": "B02", "green": "B03", "red": "B04", "nir": "B08", "swir16": "B11"},
    band_resolution_m={"blue": 10, "green": 10, "red": 10, "nir": 10, "swir16": 20},
    mask_asset="SCL",
    mask_method="s2_scl",
    license="Copernicus Sentinel data terms (free, full and open)",
    notes=[
        "10 m visible/NIR, 20 m SWIR; suited to regional land-cover patterns, not individual buildings or narrow roads.",
        "Revisit of ~5 days (constellation) is a sensor capability; clear observations depend on cloud cover.",
        "Processing baseline >= 04.00 reflectance offset (-1000 DN) is corrected automatically.",
    ],
)

SENTINEL2_L2A_CDSE = SensorProfile(
    key="sentinel-2-l2a-cdse",
    provider="copernicus-dataspace",
    collection="sentinel-2-l2a",
    display_name="Sentinel-2 L2A via Copernicus Data Space (needs free CDSE S3 keys to read pixels)",
    platform_hint="Sentinel-2A/2B/2C",
    native_resolution_m=10.0,
    band_assets={"blue": "B02_10m", "green": "B03_10m", "red": "B04_10m", "nir": "B08_10m", "swir16": "B11_20m"},
    band_resolution_m={"blue": 10, "green": 10, "red": 10, "nir": 10, "swir16": 20},
    mask_asset="SCL_20m",
    mask_method="s2_scl",
    access="free-registration",
    license="Copernicus Sentinel data terms (free, full and open)",
    notes=[
        "Same ESA Sentinel-2 L2A products as Planetary Computer, served by the official Copernicus Data Space Ecosystem (CDSE).",
        "Catalogue search is public. Band files are JPEG2000 on the CDSE 'eodata' S3 store and need free S3 keys (CDSE_S3_ACCESS_KEY / CDSE_S3_SECRET_KEY in .env).",
        "Processing baseline (processing:version) >= 04.00 reflectance offset (-1000 DN) is corrected automatically.",
    ],
)

SENTINEL2_L2A_AWS = SensorProfile(
    key="sentinel-2-l2a-aws",
    provider="aws-open-data",
    collection="sentinel-2-l2a",
    display_name="Sentinel-2 L2A via AWS Open Data (no account needed)",
    platform_hint="Sentinel-2A/2B/2C",
    native_resolution_m=10.0,
    band_assets={"blue": "blue", "green": "green", "red": "red", "nir": "nir", "swir16": "swir16"},
    band_resolution_m={"blue": 10, "green": 10, "red": 10, "nir": 10, "swir16": 20},
    mask_asset="scl",
    mask_method="s2_scl",
    license="Copernicus Sentinel data terms (free, full and open)",
    notes=[
        "Same ESA Sentinel-2 L2A products, stored as Cloud-Optimised GeoTIFFs in the public bucket sentinel-cogs (Element 84).",
        "The reflectance offset of processing baseline >= 04.00 is already applied where the item says so (earthsearch:boa_offset_applied).",
    ],
)

LANDSAT_C2_L2 = SensorProfile(
    key="landsat-c2-l2",
    provider="planetary-computer",
    collection="landsat-c2-l2",
    display_name="Landsat Collection 2 Level-2 (surface reflectance)",
    platform_hint="Landsat 4/5/7/8/9",
    native_resolution_m=30.0,
    band_assets={"blue": "blue", "green": "green", "red": "red", "nir": "nir08", "swir16": "swir16"},
    band_resolution_m={"blue": 30, "green": 30, "red": 30, "nir": 30, "swir16": 30},
    mask_asset="qa_pixel",
    mask_method="landsat_qa_pixel",
    license="USGS Landsat data: public domain",
    notes=[
        "30 m; useful for long historical baselines (1980s onward), coarse for urban detail.",
        "Landsat 7 scenes after 31 May 2003 contain SLC-off data gaps (stripes).",
        "TM/ETM+/OLI band responses differ; cross-platform comparisons carry extra uncertainty.",
    ],
)

PROFILES: dict[str, SensorProfile] = {p.key: p for p in (SENTINEL2_L2A, LANDSAT_C2_L2, SENTINEL2_L2A_CDSE, SENTINEL2_L2A_AWS)}
# Optical profiles reachable through a STAC catalogue (Planetary Computer or Copernicus Data Space).
STAC_PROVIDERS = ("planetary-computer", "copernicus-dataspace", "aws-open-data")
STAC_PROFILES: dict[str, SensorProfile] = {k: v for k, v in PROFILES.items() if v.provider in STAC_PROVIDERS}


def get_profile(key: str) -> SensorProfile:
    try:
        return PROFILES[key]
    except KeyError as exc:
        raise KeyError(f"Unknown sensor profile '{key}'. Known: {', '.join(PROFILES)}") from exc
