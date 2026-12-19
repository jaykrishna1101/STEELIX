"""Versioned P9 Complaint Correction History routes for citizens and officers."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.schemas.correction import (
    CitizenCorrectionHistoryResponse,
    CorrectionDecisionPayload,
    CorrectionRequestItem,
    CorrectionRequestStatus,
    CreateCorrectionRequestPayload,
    OfficerCorrectionQueueResponse,
)
from app.services import correction_service

router = APIRouter(tags=["corrections"])


@router.post(
    "/grievances/{ref_or_id}/correction-requests",
    response_model=CorrectionRequestItem,
    status_code=status.HTTP_201_CREATED,
)
def submit_correction_request(
    ref_or_id: str,
    payload: CreateCorrectionRequestPayload,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CorrectionRequestItem:
    """Submit a citizen correction request without altering the original submission."""
    return correction_service.create_correction_request(
        citizen, ref_or_id, payload, settings=settings
    )


@router.get(
    "/grievances/{ref_or_id}/correction-history",
    response_model=CitizenCorrectionHistoryResponse,
)
def read_citizen_correction_history(
    ref_or_id: str,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CitizenCorrectionHistoryResponse:
    """Return original submission, current accepted values, and correction history."""
    return correction_service.get_citizen_correction_history(citizen, ref_or_id, settings=settings)


@router.post(
    "/grievances/{ref_or_id}/correction-requests/{request_id}/cancel",
    response_model=CorrectionRequestItem,
)
def cancel_my_correction_request(
    ref_or_id: str,
    request_id: uuid.UUID,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CorrectionRequestItem:
    """Cancel a citizen's own pending correction request."""
    return correction_service.cancel_correction_request(
        citizen, ref_or_id, request_id, settings=settings
    )


@router.get(
    "/officer/correction-requests",
    response_model=OfficerCorrectionQueueResponse,
)
def list_officer_correction_requests(
    status_filter: CorrectionRequestStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OfficerCorrectionQueueResponse:
    """List correction requests scoped to the officer/supervisor's authorized departments."""
    return correction_service.list_officer_correction_requests(
        actor, status_filter=status_filter, limit=limit, offset=offset, settings=settings
    )


@router.post(
    "/officer/correction-requests/{request_id}/approve",
    response_model=CorrectionRequestItem,
)
def approve_correction_request(
    request_id: uuid.UUID,
    payload: CorrectionDecisionPayload,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CorrectionRequestItem:
    """Approve and atomically apply a correction request (requires P1 audit writer)."""
    return correction_service.review_correction_request(
        actor, request_id, approve=True, payload=payload, settings=settings
    )


@router.post(
    "/officer/correction-requests/{request_id}/reject",
    response_model=CorrectionRequestItem,
)
def reject_correction_request(
    request_id: uuid.UUID,
    payload: CorrectionDecisionPayload,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> CorrectionRequestItem:
    """Reject a pending correction request without modifying the grievance."""
    return correction_service.review_correction_request(
        actor, request_id, approve=False, payload=payload, settings=settings
    )
