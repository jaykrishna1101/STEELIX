"""API routes for O2 Single Grievance Assignment Foundation."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.assignments import service
from app.features.assignments.schemas import (
    AssignGrievanceRequest,
    AssignGrievanceResponse,
    DepartmentStaffDirectoryResponse,
    GrievanceAssignmentHistoryResponse,
)

router = APIRouter(prefix="/officer", tags=["assignments"])


@router.get(
    "/departments/{department_id}/staff",
    response_model=DepartmentStaffDirectoryResponse,
)
def read_department_staff(
    department_id: uuid.UUID,
    jurisdiction_id: uuid.UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> DepartmentStaffDirectoryResponse:
    """List assignable active officers in the department."""
    return service.list_department_staff(actor, department_id, jurisdiction_id, settings)


@router.post("/grievances/{ref_or_id}/assign", response_model=AssignGrievanceResponse)
def assign_single_grievance(
    ref_or_id: str,
    payload: AssignGrievanceRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AssignGrievanceResponse:
    """Assign an open grievance to a target officer."""
    return service.assign_grievance(actor, ref_or_id, payload, settings)


@router.get(
    "/grievances/{ref_or_id}/assignments",
    response_model=GrievanceAssignmentHistoryResponse,
)
def read_grievance_assignments(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> GrievanceAssignmentHistoryResponse:
    """Return chronological assignment history for a grievance."""
    return service.get_assignment_history(actor, ref_or_id, settings)
