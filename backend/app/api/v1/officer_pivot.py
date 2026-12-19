"""V6 Interactive Pivot Reports & V9 Analytics Drill-down API routes."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.officer_pivot import (
    PivotAggregation,
    PivotDataSource,
    PivotDimension,
    PivotDrilldownResponse,
    PivotMeasure,
    PivotReportResponse,
)
from app.schemas.officer_queue import CanonicalStatus, PriorityLevel
from app.services import officer_pivot_service
from app.services.officer_pivot_service import PivotDrilldownQuery, PivotQuery

router = APIRouter(prefix="/officer/analytics", tags=["officer-pivot"])


@router.get("/pivot", response_model=PivotReportResponse)
def read_pivot_report(
    row_dimension: PivotDimension = "department",
    col_dimension: PivotDimension | None = "priority",
    measure: PivotMeasure = "total_intake",
    aggregation: PivotAggregation = "count",
    data_source: PivotDataSource = "LIVE_OPERATIONAL",
    department_id: uuid.UUID | None = None,
    jurisdiction_id: uuid.UUID | None = None,
    category: str | None = Query(default=None, max_length=120),
    priority: PriorityLevel | None = None,
    status_filter: CanonicalStatus | None = Query(default=None, alias="status"),
    date_from: date | None = None,
    date_to: date | None = None,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> PivotReportResponse:
    """Execute validated, RLS-scoped server-side pivot aggregation (V6)."""
    query = PivotQuery(
        row_dimension=row_dimension,
        col_dimension=col_dimension,
        measure=measure,
        aggregation=aggregation,
        data_source=data_source,
        department_id=department_id,
        jurisdiction_id=jurisdiction_id,
        category=category,
        priority=priority,
        status_filter=status_filter,
        date_from=date_from,
        date_to=date_to,
    )
    return officer_pivot_service.get_pivot_report(actor, query, settings=settings)


@router.get("/pivot/drilldown", response_model=PivotDrilldownResponse)
def read_pivot_drilldown(
    row_dimension: PivotDimension,
    row_key: str = Query(..., min_length=1, max_length=80),
    col_dimension: PivotDimension | None = None,
    col_key: str | None = Query(default=None, max_length=80),
    measure: PivotMeasure = "total_intake",
    data_source: PivotDataSource = "LIVE_OPERATIONAL",
    department_id: uuid.UUID | None = None,
    jurisdiction_id: uuid.UUID | None = None,
    category: str | None = Query(default=None, max_length=120),
    priority: PriorityLevel | None = None,
    status_filter: CanonicalStatus | None = Query(default=None, alias="status"),
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> PivotDrilldownResponse:
    """Return bounded non-PII records contributing to a non-suppressed pivot cell (V9)."""
    query = PivotDrilldownQuery(
        row_dimension=row_dimension,
        row_key=row_key,
        col_dimension=col_dimension,
        col_key=col_key,
        measure=measure,
        data_source=data_source,
        department_id=department_id,
        jurisdiction_id=jurisdiction_id,
        category=category,
        priority=priority,
        status_filter=status_filter,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return officer_pivot_service.get_pivot_drilldown(actor, query, settings=settings)
