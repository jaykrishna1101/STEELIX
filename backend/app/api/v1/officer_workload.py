"""Officer workload distribution analytics API route for LokSuno O8."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.officer_queue import CanonicalStatus, PriorityLevel
from app.schemas.officer_workload import (
    OfficerWorkloadResponse,
    SlaStateFilter,
    WorkloadSortOption,
)
from app.services import officer_workload_service
from app.services.officer_workload_service import OfficerWorkloadQuery

router = APIRouter(prefix="/officer", tags=["officer-workload"])


@router.get("/workload", response_model=OfficerWorkloadResponse)
def read_officer_workload_distribution(
    department_id: uuid.UUID | None = None,
    officer_id: uuid.UUID | None = None,
    officer_key: str | None = Query(default=None, max_length=64),
    priority: PriorityLevel | None = None,
    status_filter: CanonicalStatus | None = Query(default=None, alias="status"),
    jurisdiction_id: uuid.UUID | None = None,
    sla_state: SlaStateFilter = "all",
    date_from: date | None = None,
    date_to: date | None = None,
    sort: WorkloadSortOption = "highest_workload",
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OfficerWorkloadResponse:
    """Return SQL-aggregated workload distribution strictly scoped to actor permissions."""
    query = OfficerWorkloadQuery(
        department_id=department_id,
        officer_id=officer_id,
        officer_key=officer_key,
        priority=priority,
        status_filter=status_filter,
        jurisdiction_id=jurisdiction_id,
        sla_state=sla_state,
        date_from=date_from,
        date_to=date_to,
        sort=sort,
    )
    return officer_workload_service.get_officer_workload_distribution(
        actor, query, settings=settings
    )
