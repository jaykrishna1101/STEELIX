"""API routes for citizen-visible grievance activity timeline (LS-206 C10)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.activity_timeline import service as timeline_service
from app.features.activity_timeline.schemas import CitizenActivityTimelineResponse

router = APIRouter(tags=["activity_timeline"])


@router.get(
    "/grievances/{ref_or_id}/timeline",
    response_model=CitizenActivityTimelineResponse,
    summary="Get citizen-visible activity timeline for a grievance",
)
def read_my_grievance_activity_timeline(
    ref_or_id: str,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CitizenActivityTimelineResponse:
    """Return chronological citizen-safe status transitions and allowlisted milestones."""
    return timeline_service.get_citizen_activity_timeline(citizen, ref_or_id, settings)
