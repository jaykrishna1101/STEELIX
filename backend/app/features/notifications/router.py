"""Router for I3 Email Notification Outbox and Suppression."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings, get_settings
from app.features.notifications.schemas import (
    EnqueueNotificationRequest,
    OutboxDispatchResponse,
    OutboxListResponse,
    OutboxNotificationItem,
    SuppressionListResponse,
    SuppressionRequest,
    SuppressionResponse,
)
from app.features.notifications.service import (
    add_suppression_entry,
    dispatch_outbox_batch,
    enqueue_notification,
    list_outbox_items,
    list_suppression_entries,
)

router = APIRouter(prefix="/notifications", tags=["Email Notifications Outbox"])


@router.post("/enqueue", response_model=OutboxNotificationItem)
def enqueue_email(
    payload: EnqueueNotificationRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OutboxNotificationItem:
    """Safely enqueue an email into the transactional outbox."""
    return enqueue_notification(actor_id=actor.user_id, payload=payload, settings=settings)


@router.post("/dispatch-outbox", response_model=OutboxDispatchResponse)
def dispatch_outbox(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OutboxDispatchResponse:
    """Execute asynchronous dispatch cycle for pending outbox emails."""
    return dispatch_outbox_batch(actor_id=actor.user_id, settings=settings)


@router.get("/outbox", response_model=OutboxListResponse)
def get_outbox(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> OutboxListResponse:
    """Retrieve recent outbox notifications with delivery status."""
    return list_outbox_items(actor_id=actor.user_id, settings=settings)


@router.post("/suppress", response_model=SuppressionResponse)
def add_suppression(
    payload: SuppressionRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> SuppressionResponse:
    """Add recipient address to permanent suppression list."""
    return add_suppression_entry(actor_id=actor.user_id, payload=payload, settings=settings)


@router.get("/suppressions", response_model=SuppressionListResponse)
def get_suppressions(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    settings: Settings = Depends(get_settings),
) -> SuppressionListResponse:
    """List persisted recipient email suppressions."""
    return list_suppression_entries(actor_id=actor.user_id, settings=settings)
