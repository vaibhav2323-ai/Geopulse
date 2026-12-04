"""Request models (pydantic) with validation. Responses are documented in the OpenAPI schema at /docs."""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Strategy = Literal["best_per_quarter", "best_per_month", "best_per_year", "all"]
PairMode = Literal["consecutive", "baseline", "first_last"]


class AreaIn(BaseModel):
    name: str = Field("Selected area", max_length=120)
    geometry: dict | None = Field(None, description="GeoJSON Polygon / MultiPolygon (WGS84) or Feature")
    bbox: list[float] | None = Field(None, min_length=4, max_length=4, description="[west, south, east, north]")
    study_area_id: str | None = None


class SearchIn(BaseModel):
    area: AreaIn
    start: date
    end: date
    sensor: str = "sentinel-2-l2a"
    max_cloud: float = Field(20.0, ge=0, le=100)
    max_items: int = Field(500, ge=1, le=500)


class SelectIn(BaseModel):
    strategy: Strategy = "best_per_quarter"
    max_observations: int = Field(8, ge=2, le=24)
    season_months: list[int] = Field(default_factory=list)

    @field_validator("season_months")
    @classmethod
    def _months(cls, v: list[int]) -> list[int]:
        if any(m < 1 or m > 12 for m in v):
            raise ValueError("months must be 1–12")
        return sorted(set(v))


class RunIn(BaseModel):
    search_id: str
    selected_ids: list[str] = Field(..., min_length=2)
    index: str = "ndvi"
    extra_indices: list[str] = Field(default_factory=list)
    threshold: float = Field(0.2, gt=0, le=1)
    pair_mode: PairMode = "consecutive"
    resolution_m: float | None = Field(None, gt=0, le=120)
    min_pixels: int = Field(6, ge=1, le=500)
    min_clear_fraction: float = Field(0.3, ge=0.05, le=1)
    strategy: Strategy = "best_per_quarter"
    max_observations: int = Field(8, ge=2, le=24)
    season_months: list[int] = Field(default_factory=list)
    force: bool = Field(False, description="Run again even if an identical completed run is still in memory")


class TransitionIn(BaseModel):
    new_state: str
    actor: str = Field("analyst", max_length=60)
    note: str = Field("", max_length=1000)


class ReviewIn(BaseModel):
    status: str
    actor: str = Field("analyst", max_length=60)
    note: str = Field("", max_length=1000)


class HypothesisIn(BaseModel):
    statement: str = Field(..., min_length=1, max_length=1000)
    actor: str = Field("analyst", max_length=60)


class MergeIn(BaseModel):
    other_event_id: str
    actor: str = Field("analyst", max_length=60)
    note: str = Field("", max_length=1000)


class SplitIn(BaseModel):
    detection_ids: list[str] = Field(..., min_length=1)
    actor: str = Field("analyst", max_length=60)
    note: str = Field("", max_length=1000)


class ActorIn(BaseModel):
    actor: str = Field("analyst", max_length=60)


class RoiIn(BaseModel):
    area: AreaIn
    watch: bool = False
    sensor: str = "sentinel-2-l2a"
    max_cloud: float = Field(20.0, ge=0, le=100)


class LandcoverIn(BaseModel):
    area: AreaIn
    year_a: int = Field(..., ge=2017, le=2023)
    year_b: int = Field(..., ge=2017, le=2023)


class RoadsIn(BaseModel):
    area: AreaIn
    start: date
    end: date


class S1SearchIn(BaseModel):
    area: AreaIn
    start: date
    end: date
    max_items: int = Field(200, ge=1, le=500)


class DownloadIn(BaseModel):
    search_id: str
    item_id: str
    totp: str | None = Field(None, max_length=12, description="Only if two-factor login is enabled; never stored")
