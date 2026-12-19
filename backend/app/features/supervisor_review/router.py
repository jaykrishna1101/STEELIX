"""API routes for O14 Supervisor Review Queue & Decision Controls."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.supervisor_review import service
from app.features.supervisor_review.schemas import (
    DisputeQueueFilterMode,
    ReviewQueueFilterMode,
    SupervisorDecisionRequest,
    SupervisorDecisionResponse,
    SupervisorDisputeDecisionRequest,
    SupervisorDisputeDecisionResponse,
    SupervisorDisputeQueueResponse,
    SupervisorReviewQueueResponse,
)

router = APIRouter(prefix="/supervisor", tags=["supervisor-review"])


@router.get("/review-queue", response_model=SupervisorReviewQueueResponse)
def read_supervisor_review_queue(
    filter_mode: ReviewQueueFilterMode = Query(default="pending_review"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> SupervisorReviewQueueResponse:
    """List non-sensitive grievances awaiting supervisor review or escalation action."""
    return service.list_supervisor_review_queue(
        actor,
        settings,
        filter_mode=filter_mode,
        limit=limit,
        offset=offset,
    )


@router.post("/grievances/{ref_or_id}/decision", response_model=SupervisorDecisionResponse)
def submit_supervisor_decision(
    ref_or_id: str,
    payload: SupervisorDecisionRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> SupervisorDecisionResponse:
    """Apply supervisor approval, return-to-officer, or closure decision."""
    return service.apply_supervisor_decision(actor, ref_or_id, payload, settings)


@router.get("/disputes", response_model=SupervisorDisputeQueueResponse)
def read_supervisor_disputes(
    filter_mode: DisputeQueueFilterMode = Query(default="pending"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> SupervisorDisputeQueueResponse:
    """List citizen resolution disputes within supervisor department scope (C9/O14)."""
    return service.list_supervisor_disputes(
        actor,
        settings,
        filter_mode=filter_mode,
        limit=limit,
        offset=offset,
    )


@router.post("/disputes/{dispute_id}/decision", response_model=SupervisorDisputeDecisionResponse)
def submit_supervisor_dispute_decision(
    dispute_id: uuid.UUID,
    payload: SupervisorDisputeDecisionRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> SupervisorDisputeDecisionResponse:
    """Accept (and atomically reopen) or reject a pending citizen resolution dispute."""
    return service.apply_supervisor_dispute_decision(actor, dispute_id, payload, settings)
