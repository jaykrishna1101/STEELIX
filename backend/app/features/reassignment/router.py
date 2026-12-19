"""API routes for O11 Reassignment History & Reason Capture."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.reassignment import service
from app.features.reassignment.schemas import (
    ReassignGrievanceRequest,
    ReassignGrievanceResponse,
    ReassignmentHistoryResponse,
)

router = APIRouter(prefix="/officer/grievances", tags=["reassignment"])


@router.post("/{ref_or_id}/reassign", response_model=ReassignGrievanceResponse)
def reassign_case(
    ref_or_id: str,
    payload: ReassignGrievanceRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ReassignGrievanceResponse:
    """Reassign an open grievance to a different officer with mandatory reason capture."""
    return service.reassign_grievance(actor, ref_or_id, payload, settings)


@router.get("/{ref_or_id}/reassignments", response_model=ReassignmentHistoryResponse)
def read_reassignment_history(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ReassignmentHistoryResponse:
    """Return ordered chronological reassignment timeline for a grievance."""
    return service.get_reassignment_history(actor, ref_or_id, settings)
