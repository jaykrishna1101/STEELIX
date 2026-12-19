"""Pydantic schemas for I3 Email Notification Outbox and Retry."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DeliveryStatus = Literal["PENDING", "SENT", "FAILED", "SUPPRESSED"]


class EnqueueNotificationRequest(BaseModel):
    """Payload to safely enqueue an email notification."""

    recipient_email: str = Field(..., min_length=5, max_length=255)
    subject: str = Field(..., min_length=1, max_length=255)
    body_text: str = Field(..., min_length=1)
    body_html: str | None = None
    idempotency_key: str = Field(..., min_length=5, max_length=128)
    department_id: uuid.UUID | None = None
    grievance_id: uuid.UUID | None = None


class OutboxNotificationItem(BaseModel):
    """Outbox email record."""

    id: uuid.UUID
    recipient_email: str
    subject: str
    body_text: str
    status: DeliveryStatus
    retry_count: int
    max_retries: int
    last_error: str | None = None
    idempotency_key: str
    next_retry_at: datetime
    sent_at: datetime | None = None
    created_at: datetime


class OutboxListResponse(BaseModel):
    """List of recent outbox messages."""

    items: list[OutboxNotificationItem]
    total: int
    storage_mode: Literal["persisted", "migration_pending"]


class OutboxDispatchResponse(BaseModel):
    """Result of an outbox processing run."""

    dispatched_count: int
    failed_count: int
    suppressed_count: int
    storage_mode: Literal["persisted", "migration_pending"]


class SuppressionRequest(BaseModel):
    """Add email address to suppression list."""

    email: str = Field(..., min_length=5, max_length=255)
    reason: str = Field(..., min_length=3, max_length=255)


class SuppressionResponse(BaseModel):
    """Status of suppression record creation."""

    email: str
    reason: str
    is_suppressed: bool
    storage_mode: Literal["persisted", "migration_pending"]


class SuppressionRecord(BaseModel):
    """Persisted suppression list entry."""

    email: str
    reason: str
    created_at: datetime


class SuppressionListResponse(BaseModel):
    """List of active suppressed addresses."""

    items: list[SuppressionRecord]
    total: int
    storage_mode: Literal["persisted", "migration_pending"]
