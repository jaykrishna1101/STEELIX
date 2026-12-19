"""Pydantic schemas for I1 Open311 GeoReport v2 Adapter."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class Open311ServiceItem(BaseModel):
    """Open311 GeoReport v2 Service Definition."""

    service_code: str
    service_name: str
    description: str
    metadata: bool = False
    type: str = "realtime"
    group: str = "Civic Infrastructure"


class Open311CreateRequest(BaseModel):
    """Open311 Service Request Ingestion Payload."""

    service_code: str = Field(..., min_length=2, max_length=64)
    description: str = Field(..., min_length=5, max_length=2000)
    lat: float | None = None
    long: float | None = None
    address_string: str | None = None
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
    api_key: str | None = None
    idempotency_token: str | None = None


class Open311CreatedResponse(BaseModel):
    """Open311 Service Request Acknowledgment."""

    service_request_id: str
    service_notice: str
    account_id: str | None = None


class Open311RequestStatusResponse(BaseModel):
    """Open311 Request Inspection Result."""

    service_request_id: str
    status: Literal["open", "closed"]
    status_notes: str | None = None
    service_name: str
    service_code: str
    description: str
    agency_responsible: str
    service_notice: str | None = None
    requested_datetime: datetime
    updated_datetime: datetime
    lat: float | None = None
    long: float | None = None
    address: str | None = None


class Open311AuditItem(BaseModel):
    """Delivery and interchange audit log entry."""

    id: uuid.UUID
    service_request_id: str
    direction: Literal["INBOUND", "OUTBOUND"]
    endpoint: str
    payload: dict[str, Any]
    status_code: int
    created_at: datetime
