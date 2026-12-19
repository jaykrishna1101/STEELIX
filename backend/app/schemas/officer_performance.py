"""Pydantic v2 DTOs for O15 Department Performance Comparison analytics."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.officer_queue import OfficerQueueFilterOptions, PriorityCountsSummary

DataProvenance = Literal["LIVE_OPERATIONAL", "SYNTHETIC_DEMO", "UNAVAILABLE"]
PerformanceMetricId = Literal[
    "total_intake",
    "active_backlog",
    "unassigned_backlog",
    "resolved_or_closed_count",
    "resolution_rate_pct",
    "median_resolution_hours",
    "avg_resolution_hours",
    "p90_resolution_hours",
    "sla_compliance_rate_pct",
]

SMALL_COUNT_SUPPRESSION_THRESHOLD = 5


class SuppressedCountBucket(BaseModel):
    """Aggregate breakdown cell with statistical disclosure control for small counts."""

    key: str
    label: str
    count: int | None = None
    suppressed: bool = False


class SlaMetricSlot(BaseModel):
    """Typed SLA metric placeholder until O5 working-day SLA engine is integrated."""

    metric_id: str
    label: str
    status: Literal["unavailable", "available"] = "unavailable"
    value: float | int | None = None
    reason: str
    dependency: str = "O5 Working-Day SLA Engine & Department Calendar"


class DataQualitySummary(BaseModel):
    """Per-scope data quality and sample-sufficiency indicators."""

    missing_resolved_timestamp_count: int = 0
    invalid_timestamp_count: int = 0
    missing_jurisdiction_count: int = 0
    reopened_count: int = 0
    p90_sample_size: int = 0
    warnings: list[str] = []


class DepartmentPerformanceMetrics(BaseModel):
    """SQL-aggregated live operational performance metrics for one authorized department."""

    department_id: uuid.UUID
    department_code: str
    department_name: str
    data_provenance: Literal["LIVE_OPERATIONAL"] = "LIVE_OPERATIONAL"
    total_intake: int = 0
    active_backlog: int = 0
    assigned_active_count: int = 0
    unassigned_backlog: int = 0
    resolved_only_count: int = 0
    closed_count: int = 0
    resolved_or_closed_count: int = 0
    reopened_count: int = 0
    resolution_rate_pct: float | None = None
    avg_resolution_hours: float | None = None
    median_resolution_hours: float | None = None
    p90_resolution_hours: float | None = None
    overdue_timestamp_count: int = 0
    priority_backlog: PriorityCountsSummary
    category_distribution: list[SuppressedCountBucket] = []
    jurisdiction_backlog: list[SuppressedCountBucket] = []
    sla_compliance: SlaMetricSlot
    sla_breach_count: SlaMetricSlot
    data_quality: DataQualitySummary


class DepartmentPerformanceSummary(BaseModel):
    """Combined live operational summary across all authorized selected departments."""

    data_provenance: Literal["LIVE_OPERATIONAL"] = "LIVE_OPERATIONAL"
    total_intake: int = 0
    active_backlog: int = 0
    assigned_active_count: int = 0
    unassigned_backlog: int = 0
    resolved_only_count: int = 0
    closed_count: int = 0
    resolved_or_closed_count: int = 0
    reopened_count: int = 0
    resolution_rate_pct: float | None = None
    median_resolution_hours: float | None = None
    overdue_timestamp_count: int = 0
    department_count: int = 0


class SyntheticHistoricalDepartmentSummary(BaseModel):
    """Separate synthetic historical baseline from app.historical_grievances."""

    department_id: uuid.UUID
    department_code: str
    department_name: str
    data_provenance: Literal["SYNTHETIC_DEMO"] = "SYNTHETIC_DEMO"
    total_records: int = 0
    resolved_or_closed_count: int = 0
    active_count: int = 0
    avg_resolution_days: float | None = None


class MetricDefinitionInfo(BaseModel):
    """Explainable metric contract metadata returned with analytics responses."""

    metric_id: str
    label: str
    definition: str
    numerator: str
    denominator: str
    availability: Literal["live", "unavailable"]
    attribution_rule: str = "current_department_assignment"


class DepartmentPerformanceAppliedFilters(BaseModel):
    """Echo of validated filters applied to the performance analytics query."""

    date_from: date | None = None
    date_to: date | None = None
    department_ids: list[uuid.UUID] = []
    metrics: list[PerformanceMetricId] = []
    category: str | None = None
    jurisdiction_id: uuid.UUID | None = None


class DepartmentPerformanceResponse(BaseModel):
    """O15 department performance comparison response strictly scoped by RLS."""

    generated_at: datetime
    actor_user_id: uuid.UUID
    actor_roles: list[str]
    can_compare_departments: bool
    department_attribution: Literal["current_department_assignment"] = (
        "current_department_assignment"
    )
    suppression_threshold: int = SMALL_COUNT_SUPPRESSION_THRESHOLD
    data_provenance: Literal["LIVE_OPERATIONAL"] = "LIVE_OPERATIONAL"
    summary: DepartmentPerformanceSummary
    departments: list[DepartmentPerformanceMetrics]
    synthetic_historical: list[SyntheticHistoricalDepartmentSummary]
    metric_definitions: list[MetricDefinitionInfo]
    unavailable_metrics: list[SlaMetricSlot]
    data_quality_warnings: list[str]
    filter_options: OfficerQueueFilterOptions
    applied_filters: DepartmentPerformanceAppliedFilters
    is_empty: bool = False
