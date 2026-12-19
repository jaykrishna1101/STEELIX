"""API routes for O5 Canonical SLA Calculation Engine."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.sla import service
from app.features.sla.schemas import SlaBreakdownResponse, SlaPreviewRequest

router = APIRouter(prefix="/officer", tags=["sla-engine"])


@router.get("/grievances/{ref_or_id}/sla", response_model=SlaBreakdownResponse)
def read_grievance_sla(
    ref_or_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> SlaBreakdownResponse:
    """Return SLA deadline breakdown and health status for a grievance."""
    return service.get_grievance_sla_breakdown(actor, ref_or_id, settings)


@router.post("/sla/preview", response_model=SlaBreakdownResponse)
def simulate_sla_deadline(
    payload: SlaPreviewRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> SlaBreakdownResponse:
    """Simulate department SLA calculation in Asia/Kolkata calendar time."""
    return service.preview_sla_calculation(actor, payload, settings)
