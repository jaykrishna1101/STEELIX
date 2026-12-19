"""Router for V10 Operational Event Replay and Historical State Reconstruction."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.event_replay.schemas import (
    HistoricalStateReconstruction,
    OperationalReplayResponse,
)
from app.features.event_replay.service import (
    get_operational_timeline,
    reconstruct_historical_state,
)

router = APIRouter(prefix="/replay", tags=["Operational Event Replay"])


@router.get("/timeline/{grievance_id}", response_model=OperationalReplayResponse)
def get_timeline(
    grievance_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OperationalReplayResponse:
    """Return deterministically sorted operational events for a grievance."""
    return get_operational_timeline(
        actor_id=actor.user_id,
        grievance_id=grievance_id,
        settings=settings,
    )


@router.get("/state/{grievance_id}", response_model=HistoricalStateReconstruction)
def get_historical_state(
    grievance_id: uuid.UUID,
    as_of: datetime = Query(..., description="Target point-in-time ISO timestamp"),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> HistoricalStateReconstruction:
    """Reconstruct exact status, department, and assignment state as of a historical moment."""
    return reconstruct_historical_state(
        actor_id=actor.user_id,
        grievance_id=grievance_id,
        as_of=as_of,
        settings=settings,
    )
