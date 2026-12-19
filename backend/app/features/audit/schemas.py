"""Pydantic v2 DTOs and metadata sanitization for immutable audit events (LS-204 P1)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AuditActorKind = Literal["citizen", "officer", "supervisor", "agent", "system"]
AuditOutcome = Literal["SUCCEEDED", "DENIED", "FAILED"]

_FORBIDDEN_METADATA_FRAGMENTS: tuple[str, ...] = (
    "password",
    "secret",
    "token",
    "authorization",
    "cookie",
    "email",
    "phone",
    "mobile",
    "raw_complaint_text",
    "complaint_text",
    "description",
    "exact_point",
    "latitude",
    "longitude",
    "reporter_display_name",
    "reporter_contact_hint",
)


def _strip_control_chars(value: str) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value).strip()


def _is_forbidden_key(key: str) -> bool:
    lowered = key.strip().lower()
    return any(fragment in lowered for fragment in _FORBIDDEN_METADATA_FRAGMENTS)


def _sanitize_value(value: Any, depth: int = 0) -> Any:
    if depth > 4:
        return "[TRUNCATED]"
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, str):
        return _strip_control_chars(value)[:240]
    if isinstance(value, list | tuple):
        return [_sanitize_value(item, depth + 1) for item in list(value)[:20]]
    if isinstance(value, dict):
        return sanitize_audit_metadata(value, _depth=depth + 1)
    return _strip_control_chars(str(value))[:240]


def sanitize_audit_metadata(
    raw: dict[str, Any] | None,
    *,
    _depth: int = 0,
) -> dict[str, Any]:
    """Strip sensitive/PII keys and control bytes so audit metadata stays safe."""
    if not raw or _depth > 4:
        return {}
    cleaned: dict[str, Any] = {}
    for raw_key, val in list(raw.items())[:30]:
        key = _strip_control_chars(str(raw_key))[:64]
        if not key or _is_forbidden_key(key):
            continue
        cleaned[key] = _sanitize_value(val, _depth)
    return cleaned


class AuditEventInput(BaseModel):
    """Server-side append-only audit event payload."""

    model_config = ConfigDict(extra="forbid")

    grievance_id: uuid.UUID | None = None
    actor_user_id: uuid.UUID | None = None
    actor_kind: AuditActorKind
    action: str = Field(..., min_length=3, max_length=80)
    target_table: str = Field(..., min_length=3, max_length=80)
    target_id: str = Field(..., min_length=1, max_length=120)
    policy_version: str | None = Field(default=None, max_length=64)
    outcome: AuditOutcome = "SUCCEEDED"
    safe_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("action", "target_table", "target_id")
    @classmethod
    def _validate_non_blank(cls, value: str) -> str:
        cleaned = _strip_control_chars(value)
        if not cleaned:
            raise ValueError("Audit identifier fields cannot be blank.")
        return cleaned

    @field_validator("safe_metadata", mode="before")
    @classmethod
    def _clean_metadata(cls, value: Any) -> dict[str, Any]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("safe_metadata must be a JSON object.")
        return sanitize_audit_metadata(value)


class AuditEventItem(BaseModel):
    """Read-only projection of an immutable app.audit_events record."""

    id: uuid.UUID
    grievance_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    actor_kind: AuditActorKind
    action: str
    target_table: str
    target_id: str
    policy_version: str | None
    outcome: AuditOutcome
    safe_metadata: dict[str, Any]
    occurred_at: datetime


class AuditEventListResponse(BaseModel):
    """Chronological read-only audit trail for a citizen-owned grievance."""

    grievance_id: uuid.UUID
    tracking_ref: str
    items: list[AuditEventItem]
