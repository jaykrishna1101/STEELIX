"""Pydantic v2 DTOs and privacy filters for citizen-visible activity timeline (LS-206 C10)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

TimelineEventSource = Literal["status_history", "audit_event"]
TimelineActorRole = Literal["citizen", "officer", "supervisor", "agent", "system"]
TimelineEventType = Literal["STATUS_TRANSITION", "AUDIT_MILESTONE"]

ALLOWED_CITIZEN_AUDIT_ACTIONS: frozenset[str] = frozenset(
    {
        "CITIZEN_SUBMITTED",
        "GRIEVANCE_SUBMITTED",
        "RECEIPT_DOWNLOADED",
        "ASSIGNMENT_UPDATED",
        "STATUS_UPDATED",
        "CLARIFICATION_REQUESTED",
        "CITIZEN_CLARIFICATION_ADDED",
        "RESOLUTION_RECORDED",
        "CASE_REOPENED",
        "CASE_CLOSED",
    }
)

_BLOCKED_METADATA_FRAGMENTS: tuple[str, ...] = (
    "internal",
    "private",
    "officer_note",
    "staff_note",
    "supervisor_note",
    "password",
    "secret",
    "token",
    "authorization",
    "email",
    "phone",
    "mobile",
    "raw_complaint_text",
    "exact_point",
    "latitude",
    "longitude",
    "reporter_display_name",
)


def sanitize_timeline_details(raw: dict[str, Any] | None) -> dict[str, str | bool | int | float]:
    """Filter audit metadata strictly to non-sensitive scalar details for citizens."""
    if not raw:
        return {}
    safe: dict[str, str | bool | int | float] = {}
    for raw_key, val in list(raw.items())[:15]:
        key = str(raw_key).strip()
        lowered = key.lower()
        if not key or any(frag in lowered for frag in _BLOCKED_METADATA_FRAGMENTS):
            continue
        if isinstance(val, bool | int | float):
            safe[key] = val
        elif isinstance(val, str):
            cleaned = " ".join(val.split()).strip()
            if cleaned:
                safe[key] = cleaned[:160]
    return safe


class CitizenActivityEventItem(BaseModel):
    """Single chronological event safe for citizen display (never includes internal notes)."""

    id: str
    source: TimelineEventSource
    occurred_at: datetime
    event_type: TimelineEventType
    status_code: str | None = None
    status_label: str | None = None
    actor_role: TimelineActorRole
    reason_code: str
    safe_note: str | None = None
    safe_details: dict[str, str | bool | int | float] = Field(default_factory=dict)


class CitizenActivityTimelineResponse(BaseModel):
    """Ordered citizen-safe timeline for one citizen-owned grievance."""

    grievance_id: uuid.UUID
    tracking_ref: str
    current_status: str
    current_status_label: str
    items: list[CitizenActivityEventItem]
