"""V7 Historical Trend Analysis & V8 Department Scorecards API routes."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.officer_pivot import PivotDataSource
from app.schemas.officer_queue import CanonicalStatus, PriorityLevel
from app.schemas.officer_trends_scorecards import (
    DepartmentScorecardsResponse,
    HistoricalTrendsResponse,
    TrendGrain,
)
from app.services import officer_trends_scorecards_service
from app.services.officer_trends_scorecards_service import HistoricalTrendsQuery

router = APIRouter(prefix="/officer/analytics", tags=["officer-trends-scorecards"])


@router.get("/trends", response_model=HistoricalTrendsResponse)
def read_historical_trends(
    grain: TrendGrain = "month",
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
) -> HistoricalTrendsResponse:
    """Return time-bucketed operational or synthetic trend series under RLS (V7)."""
    query = HistoricalTrendsQuery(
        grain=grain,
        data_source=data_source,
        department_id=department_id,
        jurisdiction_id=jurisdiction_id,
        category=category,
        priority=priority,
        status_filter=status_filter,
        date_from=date_from,
        date_to=date_to,
    )
    return officer_trends_scorecards_service.get_historical_trends(actor, query, settings=settings)


@router.get("/scorecards", response_model=DepartmentScorecardsResponse)
def read_department_scorecards(
    department_ids: list[uuid.UUID] | None = Query(default=None),
    date_from: date | None = None,
    date_to: date | None = None,
    category: str | None = Query(default=None, max_length=120),
    jurisdiction_id: uuid.UUID | None = None,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> DepartmentScorecardsResponse:
    """Return explainable department scorecards reusing O15 metric definitions (V8)."""
    return officer_trends_scorecards_service.get_department_scorecards(
        actor,
        department_ids=tuple(department_ids or ()),
        date_from=date_from,
        date_to=date_to,
        category=category,
        jurisdiction_id=jurisdiction_id,
        settings=settings,
    )
