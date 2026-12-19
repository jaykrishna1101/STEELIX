"""Pydantic schemas for P8 Data Retention and Archival Policies."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DataCategory = Literal[
    "GRIEVANCE_CASE_DATA",
    "EVIDENCE_ATTACHMENTS",
    "CITIZEN_PII_PRIVATE_DETAILS",
    "AUDIT_LOGS",
]

RetentionAction = Literal["ARCHIVE", "PURGE_PII", "SOFT_DELETE", "IMMUTABLE_PRESERVE"]


class RetentionPolicyItem(BaseModel):
    """Specification of an active retention rule."""

    data_category: DataCategory
    retention_days: int
    retention_years_approx: float
    action_on_expiry: RetentionAction
    is_active: bool
    legal_basis: str


class RetentionPoliciesListResponse(BaseModel):
    """Listing of all statutory retention schedules."""

    policies: list[RetentionPolicyItem]
    active_holds_count: int


class RetentionSimulationRequest(BaseModel):
    """Dry-run simulation request."""

    data_category: DataCategory = "EVIDENCE_ATTACHMENTS"


class RetentionSimulationResponse(BaseModel):
    """Result of retention preview."""

    data_category: DataCategory
    retention_days: int
    items_evaluated: int
    items_eligible_for_archival: int
    items_protected_by_hold: int
    simulation_timestamp: datetime


class RetentionExecutionRequest(BaseModel):
    """Request to trigger automated archival/purge."""

    data_category: DataCategory


class RetentionExecutionResponse(BaseModel):
    """Summary of executed retention run."""

    execution_id: uuid.UUID
    data_category: DataCategory
    items_archived: int
    items_held: int
    audit_storage_mode: Literal["persisted", "migration_pending"]


class LegalHoldRequest(BaseModel):
    """Request to place or lift a legal hold."""

    grievance_id: uuid.UUID
    attachment_id: uuid.UUID | None = None
    hold_id: uuid.UUID | None = None
    hold_reason: str = Field(..., min_length=5, max_length=500)
    is_active: bool = True


class LegalHoldResponse(BaseModel):
    """Status of legal hold placement."""

    hold_id: uuid.UUID
    grievance_id: uuid.UUID
    attachment_id: uuid.UUID | None
    is_active: bool
    storage_mode: Literal["persisted", "migration_pending"]


class LegalHoldRecord(BaseModel):
    """Persisted retention legal-hold record returned by governance listing."""

    id: uuid.UUID
    grievance_id: uuid.UUID
    tracking_ref: str | None = None
    attachment_id: uuid.UUID | None = None
    hold_reason: str
    placed_by_user_id: uuid.UUID
    is_active: bool
    created_at: datetime
    released_at: datetime | None = None


class LegalHoldListResponse(BaseModel):
    """List of legal holds persisted in app.retention_holds."""

    items: list[LegalHoldRecord]
    total: int


class StagedCleanupExecutionResponse(BaseModel):
    """Result of an authorized staged lifecycle evidence cleanup sweep."""

    cleaned_count: int
    skipped_hold_count: int
    storage_errors: int
