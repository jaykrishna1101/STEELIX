"""API routes for O3 Canonical Status Transition Engine."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.status_transitions import service
from app.features.status_transitions.schemas import (
    AllowedTransitionsResponse,
    TransitionRequest,
    TransitionResponse,
)

router = APIRouter(prefix="/officer/grievances", tags=["status-transitions"])


@router.get("/{ref_or_id}/allowed-transitions", response_model=AllowedTransitionsResponse)
def read_allowed_transitions(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AllowedTransitionsResponse:
    """List canonical next transitions allowed for the current actor on this grievance."""
    return service.get_allowed_transitions(actor, ref_or_id, settings)


@router.post("/{ref_or_id}/status", response_model=TransitionResponse)
def commit_status_transition(
    ref_or_id: str,
    payload: TransitionRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> TransitionResponse:
    """Transition grievance canonical status and record status history + audit log."""
    return service.transition_grievance_status(actor, ref_or_id, payload, settings)
