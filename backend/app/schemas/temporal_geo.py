"""Pydantic schemas for G10 Time-based Geographic Views."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

TimeGrain = Literal["daily", "weekly", "monthly"]
DataSourceKind = Literal["LIVE_OPERATIONAL", "SYNTHETIC_DEMO"]


class TemporalProvenance(BaseModel):
    """Explicit source-data and boundary provenance for G10 temporal views."""

    data_source: DataSourceKind
    source_label: str
    is_synthetic: bool
    timezone: str = "Asia/Kolkata"
    aggregation_level: str = "jurisdiction"
    k_suppression_threshold: int = 5
    boundary_disclaimer: str


class TemporalPeriodBucket(BaseModel):
    """Single time-period summary bucket in Asia/Kolkata."""

    period_start: date
    period_label: str
    total_count: int | None = None
    suppressed: bool = False
    jurisdiction_count: int = 0


class TemporalJurisdictionAggregate(BaseModel):
    """Privacy-safe jurisdiction aggregate for a given time period."""

    period_start: date
    jurisdiction_id: UUID
    jurisdiction_code: str
    jurisdiction_name: str
    jurisdiction_level: str
    count: int | None = None
    suppressed: bool = False
    intensity: float = 0.0
    boundary_available: bool
    geometry: dict[str, Any] | None = None


class MissingBoundaryJurisdiction(BaseModel):
    """Jurisdiction with valid aggregate records whose boundary polygon is NULL."""

    jurisdiction_id: UUID
    jurisdiction_code: str
    jurisdiction_name: str
    jurisdiction_level: str
    reason: str = "MISSING_BOUNDARY_GEOMETRY"


class TemporalComparisonSummary(BaseModel):
    """Period-over-period comparison between selected period and comparison period."""

    active_period: date
    compare_period: date
    active_total: int | None = None
    compare_total: int | None = None
    delta: int | None = None
    suppressed: bool = False


class TemporalLegendBucket(BaseModel):
    """Choropleth colour scale legend entry."""

    id: str
    label: str
    color: str
    min_intensity: float
    max_intensity: float


class TemporalGeoViewResponse(BaseModel):
    """Complete G10 spatial-temporal aggregation response."""

    grain: TimeGrain
    data_source: DataSourceKind
    date_from: date
    date_to: date
    department_id: UUID | None = None
    jurisdiction_id: UUID | None = None
    active_period: date | None = None
    compare_period: date | None = None
    periods: list[TemporalPeriodBucket] = Field(default_factory=list)
    jurisdiction_aggregates: list[TemporalJurisdictionAggregate] = Field(default_factory=list)
    missing_boundary_jurisdictions: list[MissingBoundaryJurisdiction] = Field(default_factory=list)
    comparison_summary: TemporalComparisonSummary | None = None
    legend: list[TemporalLegendBucket] = Field(default_factory=list)
    source_provenance: TemporalProvenance
