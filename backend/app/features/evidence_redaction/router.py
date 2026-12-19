"""Router for P5 Evidence Redaction Workflow and Audit."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.evidence_redaction.schemas import (
    AttachmentRedactionHistoryResponse,
    EvidencePreviewResponse,
    EvidenceRedactionRequest,
    EvidenceRedactionResponse,
)
from app.features.evidence_redaction.service import (
    get_attachment_redactions,
    get_staff_attachment_preview,
    process_redaction,
)

router = APIRouter(prefix="/evidence", tags=["Evidence Redaction"])


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    return None


@router.post("/redact", response_model=EvidenceRedactionResponse)
def redact_evidence(
    payload: EvidenceRedactionRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> EvidenceRedactionResponse:
    """Apply privacy redaction against the authoritative stored attachment and log audit trail."""
    return process_redaction(
        user_id=actor.user_id,
        payload=payload,
        settings=settings,
        actor_token=_extract_bearer(authorization),
    )


@router.get("/{attachment_id}/preview", response_model=EvidencePreviewResponse)
def get_attachment_preview_route(
    attachment_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> EvidencePreviewResponse:
    """Fetch authorized stored attachment preview with verified pixel dimensions for redaction."""
    return get_staff_attachment_preview(
        user_id=actor.user_id,
        attachment_id=attachment_id,
        settings=settings,
        actor_token=_extract_bearer(authorization),
    )


@router.get("/{attachment_id}/redactions", response_model=AttachmentRedactionHistoryResponse)
def list_redactions(
    attachment_id: uuid.UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> AttachmentRedactionHistoryResponse:
    """Retrieve audit history of visual redaction operations on this attachment."""
    return get_attachment_redactions(
        user_id=actor.user_id,
        attachment_id=attachment_id,
        settings=settings,
    )
