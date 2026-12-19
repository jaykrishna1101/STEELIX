"""Officer-facing department work queue API routes for LokSuno O7."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.officer_queue import (
    AssignmentFilterScope,
    CanonicalStatus,
    OfficerWorkQueueResponse,
    PriorityLevel,
    QueueSortOption,
)
from app.services import officer_queue_service
from app.services.officer_queue_service import OfficerQueueQuery

router = APIRouter(prefix="/officer", tags=["officer-queue"])


@router.get("/grievances", response_model=OfficerWorkQueueResponse)
def read_department_work_queue(
    department_id: uuid.UUID | None = None,
    status_filter: CanonicalStatus | None = Query(default=None, alias="status"),
    category: str | None = Query(default=None, max_length=120),
    subcategory: str | None = Query(default=None, max_length=120),
    jurisdiction_id: uuid.UUID | None = None,
    assigned_officer_id: uuid.UUID | None = None,
    unassigned: bool = False,
    assigned_scope: AssignmentFilterScope = "all",
    priority: PriorityLevel | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    search: str | None = Query(default=None, max_length=120),
    sort: QueueSortOption = "newest",
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OfficerWorkQueueResponse:
    """List paginated, filterable grievances strictly scoped to verified staff scope."""
    query = OfficerQueueQuery(
        department_id=department_id,
        status_filter=status_filter,
        category=category,
        subcategory=subcategory,
        jurisdiction_id=jurisdiction_id,
        assigned_officer_id=assigned_officer_id,
        unassigned=unassigned,
        assigned_scope=assigned_scope,
        priority=priority,
        date_from=date_from,
        date_to=date_to,
        search=search,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return officer_queue_service.list_department_work_queue(actor, query, settings=settings)
