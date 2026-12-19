"""Citizen consent capture, listing, and revocation API routes (LS-205 P3)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.consent import service as consent_service
from app.features.consent.schemas import (
    ConsentListResponse,
    ConsentRecordResponse,
    GrantConsentRequest,
    RevokeConsentRequest,
)

router = APIRouter(tags=["consent"])


@router.get(
    "/me/consents",
    response_model=ConsentListResponse,
    summary="List consent purposes and citizen consent history",
)
def read_my_consents(
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ConsentListResponse:
    """Return authoritative consent purposes and persisted records for the caller."""
    return consent_service.list_citizen_consents(citizen, settings)


@router.post(
    "/me/consents",
    response_model=ConsentRecordResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record an explicit citizen consent decision",
)
def create_my_consent(
    payload: GrantConsentRequest,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ConsentRecordResponse:
    """Persist an explicit GRANTED consent record for the authenticated citizen."""
    return consent_service.grant_citizen_consent(citizen, payload, settings)


@router.post(
    "/me/consents/{consent_id}/revoke",
    response_model=ConsentRecordResponse,
    summary="Revoke an active revocable consent record",
)
def revoke_my_consent(
    consent_id: uuid.UUID,
    payload: RevokeConsentRequest | None = None,
    citizen: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> ConsentRecordResponse:
    """Revoke a previously granted revocable consent record owned by the caller."""
    return consent_service.revoke_citizen_consent(
        citizen,
        consent_id,
        payload or RevokeConsentRequest(),
        settings,
    )
