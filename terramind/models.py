"""Provider-independent data models.

`Observation` is the common metadata record for any satellite acquisition,
whatever its provider (Planetary Computer STAC, Copernicus Data Space, local file...). It keeps
the raw provider record so provenance is never lost.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Observation:
    provider: str                      # e.g. "planetary-computer", "copernicus-dataspace"
    collection: str                    # e.g. "sentinel-2-l2a"
    item_id: str
    acquired_at: str                   # ISO 8601 acquisition time (UTC) as reported by provider
    platform: str = "unknown"
    sensor: str = "unknown"
    native_resolution_m: float | None = None
    cloud_cover_pct: float | None = None
    bands: list[str] = field(default_factory=list)
    crs: str | None = None
    footprint: dict | None = None      # GeoJSON geometry (WGS84)
    roi_coverage_pct: float | None = None
    tile_id: str | None = None
    processing_baseline: str | None = None
    access: str = "open"               # open | registration-required | commercial
    license: str | None = None
    processing_status: str = "catalogued"  # catalogued | loaded | analysed | failed
    quality_flags: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def date(self) -> str:
        return self.acquired_at[:10]

    def summary(self) -> dict[str, Any]:
        """Flat metadata suitable for tables, reports and event provenance (no raw record)."""
        data = asdict(self)
        data.pop("raw", None)
        data.pop("footprint", None)
        data["date"] = self.date
        data["bands"] = ",".join(self.bands)
        data["quality_flags"] = ";".join(self.quality_flags)
        return data


@dataclass
class ROI:
    name: str
    geometry: dict                     # GeoJSON Polygon/MultiPolygon, WGS84
    roi_id: str | None = None
    source: str = "bbox"               # bbox | drawn | geojson | preset | saved
