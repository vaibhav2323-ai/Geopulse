"""Pydantic request/response models (also the source of the OpenAPI document at /api/docs)."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from terramind.event_engine import CATEGORY_FAMILY, AssociationConfig
from terramind.sensors import INDEX_DEFINITIONS, PROFILES


class ErrorInfo(BaseModel):
    code: str
    message: str
    hint: str | None = None
    detail: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorInfo


class GeometryIn(BaseModel):
    """Either a GeoJSON geometry/Feature/FeatureCollection (WGS84) or a bounding box [west, south, east, north]."""
    geometry: dict | None = None
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)

    @model_validator(mode="after")
    def one_of(self):
        if (self.geometry is None) == (self.bbox is None):
            raise ValueError("Provide exactly one of 'geometry' or 'bbox'.")
        return self


class GeometryInfo(BaseModel):
    geometry: dict
    area_km2: float
    bbox: list[float]
    centroid: list[float]
    utm_epsg: int
    warnings: list[str] = []


class RoiCreate(GeometryIn):
    name: str = Field(min_length=1, max_length=120)
    watch: bool = False
    sensor: str | None = None
    max_cloud: float | None = Field(default=None, ge=0, le=100)


class Roi(BaseModel):
    roi_id: str
    name: str
    geometry: dict
    created_at: str
    watch: bool
    collection: str | None = None
    max_cloud: float | None = None
    last_checked_at: str | None = None
    last_seen_acquisition: str | None = None
    area_km2: float | None = None


class SearchRequest(GeometryIn):
    start: date
    end: date
    sensor: str = "sentinel-2-l2a-aws"
    max_cloud: float = Field(default=30.0, ge=0, le=100)
    strategy: Literal["all", "best_per_month", "best_per_quarter", "best_per_year"] = "best_per_quarter"
    max_observations: int = Field(default=8, ge=2, le=40)
    season_months: list[int] = []
    max_items: int = Field(default=500, ge=10, le=1000)

    @field_validator("sensor")
    @classmethod
    def known_sensor(cls, v):
        if v not in PROFILES:
            raise ValueError(f"Unknown data source '{v}'. Known: {', '.join(PROFILES)}")
        return v

    @field_validator("season_months")
    @classmethod
    def months(cls, v):
        if any(m < 1 or m > 12 for m in v):
            raise ValueError("Months must be between 1 and 12.")
        return sorted(set(v))


class AssociationIn(BaseModel):
    min_iou: float = Field(default=0.10, ge=0, le=1)
    min_overlap_of_smaller: float = Field(default=0.50, ge=0, le=1)
    max_gap_days: int | None = Field(default=None, ge=1, le=3650)     # empty uses the limit of each kind of change (event_engine.GAP_LIMITS)
    ambiguity_margin: float = Field(default=0.10, ge=0, le=1)
    adjacency_m: float = Field(default=25.0, ge=0, le=1000)
    simplify_m: float = Field(default=0.0, ge=0, le=100)
    method: Literal["distance", "geometry", "confidence", "rules"] = "distance"
    place: Literal["building", "site"] = "building"
    distance_m: dict[str, float] | None = None     # distance limit per change category; empty uses the profile of `place`
    min_geometry_score: float = Field(default=AssociationConfig.min_geometry_score, ge=0, le=1)
    min_link_confidence: float = Field(default=AssociationConfig.min_link_confidence, ge=0, le=1)
    search_m: float = Field(default=AssociationConfig.search_m, ge=0, le=1000)
    auto_merge: bool | None = None     # empty: on for construction sites, where it was measured to help
    merge_confidence: float = Field(default=AssociationConfig.merge_confidence, ge=0, le=1)
    max_extent_m: float = Field(default=AssociationConfig.max_extent_m, ge=50, le=20000)
    auto_demerge: bool = True

    @field_validator("distance_m")
    @classmethod
    def _limits(cls, v):
        for k, d in (v or {}).items():
            if k not in CATEGORY_FAMILY:
                raise ValueError(f"Unknown change category '{k}'.")
            if not 0 <= d <= 1000:
                raise ValueError("Distance limits must be between 0 and 1000 m.")
        return v


class InvestigationCreate(GeometryIn):
    roi_name: str = Field(default="Unnamed area", min_length=1, max_length=120)
    start: date
    end: date
    sensor: str = "sentinel-2-l2a-aws"
    max_cloud: float = Field(default=30.0, ge=0, le=100)
    strategy: Literal["all", "best_per_month", "best_per_quarter", "best_per_year"] = "best_per_quarter"
    max_observations: int = Field(default=8, ge=2, le=40)
    season_months: list[int] = []
    auto_season: bool = Field(default=False, description="Find the three clearest months of the year here and compare only those")
    index: str = "ndvi"
    extra_indices: list[str] = []
    threshold: float = Field(default=0.2, gt=0, le=2)
    moderate_threshold: float | None = Field(default=None, gt=0, le=2)
    resolution_m: float | None = Field(default=None, ge=5, le=1000)
    pair_mode: Literal["consecutive", "baseline", "first_last"] = "consecutive"
    min_pixels: int = Field(default=6, ge=1, le=10000)
    min_clear_fraction: float = Field(default=0.3, ge=0, le=1)
    max_grid_dimension: int = Field(default=1000, ge=100, le=4000)
    search_id: str | None = None
    selected_ids: list[str] | None = None
    association: AssociationIn | None = None
    palette: str | None = None
    analysis_type: str | None = None
    detectors: list[Literal["index", "cnn", "sar"]] = Field(default=["index"], min_length=1, max_length=3)

    @field_validator("sensor")
    @classmethod
    def known_sensor(cls, v):
        if v not in PROFILES:
            raise ValueError(f"Unknown data source '{v}'.")
        return v

    @field_validator("index")
    @classmethod
    def known_index(cls, v):
        if v not in INDEX_DEFINITIONS:
            raise ValueError(f"Unknown index '{v}'. Known: {', '.join(INDEX_DEFINITIONS)}")
        return v

    @field_validator("extra_indices")
    @classmethod
    def known_extra(cls, v):
        bad = [x for x in v if x not in INDEX_DEFINITIONS]
        if bad:
            raise ValueError(f"Unknown index {bad}.")
        return v

    @model_validator(mode="after")
    def moderate_below(self):
        if self.moderate_threshold is not None and not (self.moderate_threshold < self.threshold):
            raise ValueError("The moderate level must be smaller than the change threshold.")
        return self


class Job(BaseModel):
    investigation_id: str
    status: Literal["queued", "running", "succeeded", "failed", "interrupted", "cancelled"]
    progress: float
    message: str | None = None
    run_id: str | None = None
    roi_id: str | None = None
    roi_name: str | None = None
    created_at: str
    updated_at: str
    finished_at: str | None = None
    error: dict | None = None
    attempts: int = 0
    next_try_at: str | None = None
    params: dict[str, Any] = {}
    results_available: bool = False


class Page(BaseModel):
    items: list[Any]
    total: int
    page: int
    page_size: int


class EventPatch(BaseModel):
    actor: str = Field(default="analyst", min_length=1, max_length=60)
    lifecycle_state: str | None = None
    review_status: str | None = None
    note: str | None = Field(default=None, max_length=2000)
    hypothesis: str | None = Field(default=None, max_length=2000)


class MergeRequest(BaseModel):
    other_event_id: str
    actor: str = "analyst"
    note: str = ""


class SplitRequest(BaseModel):
    detection_ids: list[str] = Field(min_length=1)
    actor: str = "analyst"
    note: str = ""


class LandcoverRequest(GeometryIn):
    years: list[int] = Field(min_length=1, max_length=2)


class OsmRequest(GeometryIn):
    start: date
    end: date


class S1SearchRequest(GeometryIn):
    start: date
    end: date
    max_items: int = Field(default=50, ge=1, le=200)
