"""API routes for O10 Automatic SLA Escalation Rules."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.sla_escalation import service
from app.features.sla_escalation.schemas import (
    EscalationEvaluateResponse,
    EscalationListResponse,
)

router = APIRouter(prefix="/officer/escalations", tags=["sla-escalation"])


@router.get("", response_model=EscalationListResponse)
def read_escalations(
    tier: str | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> EscalationListResponse:
    """List open grievances meeting SLA warning or breach escalation criteria."""
    return service.list_escalations(actor, settings, tier_filter=tier)


@router.post("/evaluate", response_model=EscalationEvaluateResponse)
def evaluate_escalations(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> EscalationEvaluateResponse:
    """Run escalation threshold evaluation and idempotent notification emission."""
    return service.evaluate_and_emit_escalations(actor, settings)
