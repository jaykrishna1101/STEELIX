"""Router for I1 Open311 GeoReport v2 Integration Adapter."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.open311.schemas import (
    Open311CreatedResponse,
    Open311CreateRequest,
    Open311RequestStatusResponse,
    Open311ServiceItem,
)
from app.features.open311.service import (
    get_service_request_status,
    ingest_service_request,
    list_open311_services,
)

router = APIRouter(prefix="/open311", tags=["Open311 GeoReport v2 Adapter"])


@router.get("/services.json", response_model=list[Open311ServiceItem])
def get_services() -> list[Open311ServiceItem]:
    """Return available municipal service types compliant with GeoReport v2."""
    return list_open311_services()


@router.post("/requests.json", response_model=list[Open311CreatedResponse])
def create_service_request(
    payload: Open311CreateRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> list[Open311CreatedResponse]:
    """Submit a civic service request via the standard Open311 GeoReport v2 format."""
    return ingest_service_request(actor_id=actor.user_id, payload=payload, settings=settings)


@router.get("/requests/{service_request_id}.json", response_model=Open311RequestStatusResponse)
def get_request_status(
    service_request_id: str,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> Open311RequestStatusResponse:
    """Query current status of an Open311 service request."""
    return get_service_request_status(
        actor_id=actor.user_id,
        service_request_id=service_request_id,
        settings=settings,
    )
