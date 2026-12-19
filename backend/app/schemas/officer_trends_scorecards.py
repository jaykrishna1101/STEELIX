"""Pydantic v2 DTOs for V7 Historical Trend Analysis & V8 Department Scorecards."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.officer_performance import (
    SMALL_COUNT_SUPPRESSION_THRESHOLD,
    DataQualitySummary,
    MetricDefinitionInfo,
    SlaMetricSlot,
)
from app.schemas.officer_pivot import PivotDataSource
from app.schemas.officer_queue import CanonicalStatus, OfficerQueueFilterOptions, PriorityLevel

TrendGrain = Literal["day", "week", "month"]


class TrendPeriodBucket(BaseModel):
    """Single observed time-bucket in V7 trend analysis (no fabricated empty points)."""

    period_start: date
    period_label: str
    intake_count: int = 0
    active_backlog_cohort: int = 0
    resolved_only_count: int = 0
    closed_count: int = 0
    resolved_or_closed_count: int = 0
    reopened_count: int = 0
    resolution_rate_pct: float | None = None
    suppressed: bool = False


class CategoryTrendItem(BaseModel):
    """Per-category intake summary across the trend window (with k=5 suppression)."""

    category_id: str
    category_name: str
    intake_count: int | None = None
    suppressed: bool = False


class DepartmentTrendSeries(BaseModel):
    """Per-department trend series (supervisor cross-department authorized only)."""

    department_id: uuid.UUID
    department_name: str
    buckets: list[TrendPeriodBucket]


class TrendsAppliedFilters(BaseModel):
    """Echo of validated V7 trend filters."""

    grain: TrendGrain = "month"
    data_source: PivotDataSource = "LIVE_OPERATIONAL"
    department_id: uuid.UUID | None = None
    jurisdiction_id: uuid.UUID | None = None
    category: str | None = None
    priority: PriorityLevel | None = None
    status: CanonicalStatus | None = None
    date_from: date | None = None
    date_to: date | None = None


class HistoricalTrendsResponse(BaseModel):
    """V7 Historical Trend Analysis response strictly scoped by RLS."""

    generated_at: datetime
    grain: TrendGrain
    data_source: PivotDataSource
    can_compare_departments: bool
    suppression_threshold: int = SMALL_COUNT_SUPPRESSION_THRESHOLD
    series: list[TrendPeriodBucket]
    department_series: list[DepartmentTrendSeries]
    category_breakdown: list[CategoryTrendItem]
    unavailable_metrics: list[SlaMetricSlot]
    metric_definitions: list[MetricDefinitionInfo]
    filter_options: OfficerQueueFilterOptions
    applied_filters: TrendsAppliedFilters
    is_empty: bool = False


class ScorecardMetricEntry(BaseModel):
    """Explainable metric entry on a V8 department scorecard."""

    metric_id: str
    label: str
    definition: str
    numerator: str
    denominator: str
    value: float | int | None = None
    unit: str = ""
    availability: Literal["live", "unavailable"]
    unavailable_reason: str | None = None
    data_provenance: Literal["LIVE_OPERATIONAL", "UNAVAILABLE"] = "LIVE_OPERATIONAL"


class DepartmentScorecard(BaseModel):
    """V8 Department Scorecard built from verified O15 metrics (no arbitrary composite grades)."""

    department_id: uuid.UUID
    department_code: str
    department_name: str
    reporting_period_from: date | None = None
    reporting_period_to: date | None = None
    data_provenance: Literal["LIVE_OPERATIONAL"] = "LIVE_OPERATIONAL"
    metrics: list[ScorecardMetricEntry]
    data_quality: DataQualitySummary


class DepartmentScorecardsResponse(BaseModel):
    """V8 Department Scorecards response reusing O15 authoritative metrics."""

    generated_at: datetime
    can_compare_departments: bool
    department_attribution: Literal["current_department_assignment"] = (
        "current_department_assignment"
    )
    reporting_period_from: date | None = None
    reporting_period_to: date | None = None
    scorecards: list[DepartmentScorecard]
    unavailable_metrics: list[SlaMetricSlot]
    data_quality_warnings: list[str]
    filter_options: OfficerQueueFilterOptions
    is_empty: bool = False
