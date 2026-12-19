"""Pydantic v2 DTOs and typed P1 contract for P2 Before/After Audit Comparison."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

AuditActorType = Literal["citizen", "officer", "supervisor", "agent", "system"]
AuditProviderStatus = Literal["available", "unavailable"]
AuditDiffChangeKind = Literal["added", "removed", "modified"]

# Strict backend allowlist of fields permitted in before/after audit diffs.
# Sensitive, private, credential, and raw-GPS fields are intentionally excluded.
ALLOWED_AUDIT_DIFF_FIELDS: dict[str, str] = {
    "category_id": "Category",
    "subcategory": "Subcategory",
    "department_id": "Department",
    "jurisdiction_id": "Jurisdiction",
    "priority": "Priority",
    "status": "Canonical Status",
    "public_summary": "Public Summary",
}


class P1AuditEventRecord(BaseModel):
    """Typed P1 immutable audit event contract consumed by P2."""

    event_id: str = Field(min_length=1, max_length=128)
    grievance_id: uuid.UUID
    event_type: str = Field(min_length=1, max_length=80)
    actor_id: str | None = Field(default=None, max_length=128)
    actor_type: AuditActorType
    occurred_at: datetime
    changed_fields: list[str] = Field(default_factory=list)
    previous_values: dict[str, str | None] = Field(default_factory=dict)
    new_values: dict[str, str | None] = Field(default_factory=dict)
    change_reason: str | None = Field(default=None, max_length=500)
    source: str = Field(default="p1_audit_stream", max_length=64)
    correlation_id: str | None = Field(default=None, max_length=128)


class AuditFieldDiff(BaseModel):
    """Allowlisted, sanitized before/after comparison for one changed field."""

    field_name: str
    field_label: str
    before_value: str | None = None
    after_value: str | None = None
    change_kind: AuditDiffChangeKind


class AuditComparisonEvent(BaseModel):
    """Authorized read-only audit event with allowlisted field-level diffs."""

    event_id: str
    grievance_id: uuid.UUID
    tracking_ref: str
    event_type: str
    actor_key: str | None = None
    actor_label: str
    actor_type: AuditActorType
    occurred_at: datetime
    change_reason: str | None = None
    source: str
    correlation_id: str | None = None
    changed_fields: list[str]
    field_diffs: list[AuditFieldDiff]


class AuditComparisonPagination(BaseModel):
    """Pagination metadata for bounded audit event retrieval."""

    limit: int
    offset: int
    total: int
    has_more: bool


class AuditComparisonAppliedFilters(BaseModel):
    """Echo of validated filters applied to the audit comparison query."""

    event_type: str | None = None
    actor_type: AuditActorType | None = None
    field_name: str | None = None
    date_from: date | None = None
    date_to: date | None = None


class AuditComparisonResponse(BaseModel):
    """P2 before/after audit comparison response strictly scoped by RLS."""

    grievance_id: uuid.UUID
    tracking_ref: str
    provider_status: AuditProviderStatus
    unavailable_reason: str | None = None
    events: list[AuditComparisonEvent]
    pagination: AuditComparisonPagination
    available_event_types: list[str]
    allowed_fields: dict[str, str]
    applied_filters: AuditComparisonAppliedFilters
    malformed_event_count: int = 0
    is_empty: bool = False
