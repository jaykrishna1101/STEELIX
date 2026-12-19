"""Department performance comparison analytics API route for LokSuno O15."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.officer_performance import (
    DepartmentPerformanceResponse,
    PerformanceMetricId,
)
from app.services import officer_performance_service
from app.services.officer_performance_service import DepartmentPerformanceQuery

router = APIRouter(prefix="/officer/analytics", tags=["officer-performance"])


@router.get("/department-performance", response_model=DepartmentPerformanceResponse)
def read_department_performance_comparison(
    date_from: date | None = None,
    date_to: date | None = None,
    department_ids: list[uuid.UUID] | None = Query(default=None),
    metrics: list[PerformanceMetricId] | None = Query(default=None),
    category: str | None = Query(default=None, max_length=120),
    jurisdiction_id: uuid.UUID | None = None,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> DepartmentPerformanceResponse:
    """Return SQL-aggregated department performance metrics strictly scoped by RLS."""
    query = DepartmentPerformanceQuery(
        date_from=date_from,
        date_to=date_to,
        department_ids=tuple(department_ids or ()),
        metrics=tuple(metrics or ()),
        category=category,
        jurisdiction_id=jurisdiction_id,
    )
    return officer_performance_service.get_department_performance_comparison(
        actor, query, settings=settings
    )
