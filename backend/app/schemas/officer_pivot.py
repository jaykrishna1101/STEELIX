"""Pydantic v2 DTOs and allowlists for V6 Interactive Pivot & V9 Drill-down."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.officer_performance import SMALL_COUNT_SUPPRESSION_THRESHOLD
from app.schemas.officer_queue import (
    CanonicalStatus,
    OfficerQueueFilterOptions,
    PriorityLevel,
)

PivotDimension = Literal["department", "category", "jurisdiction", "priority", "status"]
PivotMeasure = Literal[
    "total_intake",
    "active_backlog",
    "unassigned_backlog",
    "resolved_only_count",
    "closed_count",
    "resolved_or_closed_count",
    "resolution_rate_pct",
    "resolution_hours",
    "sla_compliance_rate_pct",
]
PivotAggregation = Literal["count", "avg", "median", "rate"]
PivotDataSource = Literal["LIVE_OPERATIONAL", "SYNTHETIC_DEMO"]

VALID_MEASURE_AGGREGATIONS: dict[PivotMeasure, tuple[PivotAggregation, ...]] = {
    "total_intake": ("count",),
    "active_backlog": ("count",),
    "unassigned_backlog": ("count",),
    "resolved_only_count": ("count",),
    "closed_count": ("count",),
    "resolved_or_closed_count": ("count",),
    "resolution_rate_pct": ("rate",),
    "resolution_hours": ("avg", "median"),
    "sla_compliance_rate_pct": ("rate",),
}


class PivotAxisHeader(BaseModel):
    """Column header in a V6 pivot matrix."""

    key: str
    label: str


class PivotCell(BaseModel):
    """Single cell in a V6 pivot matrix with SDC suppression & V9 drillability."""

    row_key: str
    col_key: str
    value: float | int | None = None
    raw_count: int | None = None
    suppressed: bool = False
    drillable: bool = False
    unavailable: bool = False


class PivotRow(BaseModel):
    """Row in a V6 pivot matrix."""

    row_key: str
    row_label: str
    cells: list[PivotCell]
    row_total: float | int | None = None
    row_total_suppressed: bool = False


class PivotAppliedFilters(BaseModel):
    """Echo of validated parent filters applied to both V6 pivot & V9 drill-down."""

    data_source: PivotDataSource = "LIVE_OPERATIONAL"
    department_id: uuid.UUID | None = None
    jurisdiction_id: uuid.UUID | None = None
    category: str | None = None
    priority: PriorityLevel | None = None
    status: CanonicalStatus | None = None
    date_from: date | None = None
    date_to: date | None = None


class PivotReportResponse(BaseModel):
    """V6 interactive pivot report response strictly scoped by RLS."""

    generated_at: datetime
    data_source: PivotDataSource
    row_dimension: PivotDimension
    col_dimension: PivotDimension | None = None
    measure: PivotMeasure
    aggregation: PivotAggregation
    measure_available: bool = True
    unavailable_reason: str | None = None
    suppression_threshold: int = SMALL_COUNT_SUPPRESSION_THRESHOLD
    columns: list[PivotAxisHeader]
    rows: list[PivotRow]
    grand_total: float | int | None = None
    filter_options: OfficerQueueFilterOptions
    applied_filters: PivotAppliedFilters
    valid_measure_aggregations: dict[str, list[str]]
    is_empty: bool = False


class PivotDrilldownCaseItem(BaseModel):
    """Non-PII bounded case summary returned by V9 analytics drill-down."""

    id: uuid.UUID
    tracking_ref: str
    title: str
    category_name: str
    department_name: str
    jurisdiction_name: str | None = None
    priority: PriorityLevel | None = None
    canonical_status: CanonicalStatus
    status_label: str
    is_assigned: bool
    sla_due_at: datetime | None = None
    created_at: datetime


class PivotDrilldownResponse(BaseModel):
    """V9 bounded drill-down response preserving parent pivot filters."""

    row_dimension: PivotDimension
    row_key: str
    col_dimension: PivotDimension | None = None
    col_key: str | None = None
    measure: PivotMeasure
    total: int
    limit: int
    offset: int
    has_more: bool
    items: list[PivotDrilldownCaseItem]
