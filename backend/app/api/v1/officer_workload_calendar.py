"""Officer workload calendar API route for LokSuno O16."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.officer_queue import AssignmentFilterScope, CanonicalStatus, PriorityLevel
from app.schemas.officer_workload_calendar import (
    CalendarViewMode,
    OfficerWorkloadCalendarResponse,
)
from app.services import officer_workload_calendar_service
from app.services.officer_workload_calendar_service import OfficerWorkloadCalendarQuery

router = APIRouter(prefix="/officer", tags=["officer-workload-calendar"])


@router.get("/workload-calendar", response_model=OfficerWorkloadCalendarResponse)
def read_officer_workload_calendar(
    start_date: date | None = None,
    end_date: date | None = None,
    view: CalendarViewMode = "month",
    department_id: uuid.UUID | None = None,
    officer_id: uuid.UUID | None = None,
    officer_key: str | None = Query(default=None, max_length=64),
    priority: PriorityLevel | None = None,
    status_filter: CanonicalStatus | None = Query(default=None, alias="status"),
    jurisdiction_id: uuid.UUID | None = None,
    assigned_scope: AssignmentFilterScope = "all",
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OfficerWorkloadCalendarResponse:
    """Return bounded, RLS-scoped officer workload calendar events and summaries."""
    query = OfficerWorkloadCalendarQuery(
        start_date=start_date,
        end_date=end_date,
        view=view,
        department_id=department_id,
        officer_id=officer_id,
        officer_key=officer_key,
        priority=priority,
        status_filter=status_filter,
        jurisdiction_id=jurisdiction_id,
        assigned_scope=assigned_scope,
    )
    return officer_workload_calendar_service.get_officer_workload_calendar(
        actor, query, settings=settings
    )
