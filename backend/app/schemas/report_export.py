"""Pydantic v2 schemas for I5 Authorised PDF, XLSX, and CSV Report Export Service."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.officer_pivot import PivotDataSource, PivotDimension, PivotMeasure
from app.schemas.officer_queue import CanonicalStatus, PriorityLevel
from app.schemas.officer_trends_scorecards import TrendGrain

ExportFormat = Literal["csv", "xlsx", "pdf"]

ExportReportId = Literal[
    "o15_department_performance",
    "v6_pivot_report",
    "v7_historical_trends",
    "v8_department_scorecards",
]


class ReportExportFilters(BaseModel):
    """Validated, bounded filter contract reused from V6-V9 and O15."""

    data_source: PivotDataSource = "LIVE_OPERATIONAL"
    department_id: uuid.UUID | None = None
    jurisdiction_id: uuid.UUID | None = None
    category: str | None = Field(default=None, max_length=120)
    priority: PriorityLevel | None = None
    status: CanonicalStatus | None = None
    date_from: date | None = None
    date_to: date | None = None
    # V6 Pivot specific
    row_dim: PivotDimension = "department"
    col_dim: PivotDimension = "status"
    measure: PivotMeasure = "count"
    # V7 Trends specific
    grain: TrendGrain = "month"


class CreateReportExportRequest(BaseModel):
    """Request payload for creating an authorised report export."""

    report_id: ExportReportId
    export_format: ExportFormat
    selected_fields: list[str] | None = Field(default=None, max_length=20)
    filename_prefix: str | None = Field(default=None, max_length=64)
    filters: ReportExportFilters = Field(default_factory=ReportExportFilters)


class ReportExportMetadataResponse(BaseModel):
    """Metadata returned on export creation or status check (never exposes file paths)."""

    export_id: uuid.UUID
    report_id: ExportReportId
    export_format: ExportFormat
    data_source: PivotDataSource
    filename: str
    mime_type: str
    row_count: int
    byte_size: int
    sha256: str
    selected_fields: list[str]
    p1_audit_event_id: uuid.UUID | None
    correlation_id: str
    created_at: datetime
    expires_at: datetime
    download_path: str
