"""Pydantic contracts for Phase 3 database-backed classification, policy review & dispatch."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ClassificationStatus = Literal["PENDING", "VALIDATED", "NEEDS_REVIEW", "FAILED"]
ValidationOutcome = Literal[
    "VALIDATED",
    "INVALID_MAPPING",
    "AMBIGUOUS",
    "POLICY_RESTRICTED",
    "PROVIDER_FAILURE",
]
DispatchStatus = Literal[
    "NOT_ELIGIBLE",
    "DISPATCHED_TO_EMPLOYEE",
    "EMPLOYEE_MISSING",
    "EMPLOYEE_UNPUBLISHED",
    "EMPLOYEE_PAUSED",
    "EMPLOYEE_SCOPE_MISMATCH",
    "FAILED",
]
HumanReviewStatus = Literal["NONE", "PENDING", "CONFIRMED", "CORRECTED"]
PriorityLevel = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]


class CatalogueCategoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: str
    category_name: str
    subcategory: str
    responsible_department_id: UUID
    source_department_id: str
    department_name: str
    service_scope: str = ""
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    default_priority: PriorityLevel
    auto_resolution_allowed: bool
    policy_note: str = ""


class CatalogueDepartmentEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_id: UUID
    source_department_id: str
    department_name: str
    service_scope: str = ""
    jurisdiction_ids: list[UUID] = Field(default_factory=list)


class CatalogueJurisdictionEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    jurisdiction_code: str
    name: str
    jurisdiction_level: str


class CatalogueRoutingOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: str
    jurisdiction_id: UUID | None = None
    target_department_id: UUID
    effective_from: datetime


class ClassificationCatalogue(BaseModel):
    """Authoritative live catalogue loaded from PostgreSQL reference tables."""

    model_config = ConfigDict(extra="forbid")

    catalogue_version: str
    categories: list[CatalogueCategoryEntry]
    departments: list[CatalogueDepartmentEntry]
    jurisdictions: list[CatalogueJurisdictionEntry]
    routing_overrides: list[CatalogueRoutingOverride] = Field(default_factory=list)

    def category_map(self) -> dict[str, CatalogueCategoryEntry]:
        return {c.category_id: c for c in self.categories}

    def department_by_code(self) -> dict[str, CatalogueDepartmentEntry]:
        return {d.source_department_id: d for d in self.departments}

    def department_by_id(self) -> dict[UUID, CatalogueDepartmentEntry]:
        return {d.department_id: d for d in self.departments}

    def jurisdiction_by_code(self) -> dict[str, CatalogueJurisdictionEntry]:
        return {j.jurisdiction_code: j for j in self.jurisdictions}

    def jurisdiction_by_id(self) -> dict[UUID, CatalogueJurisdictionEntry]:
        return {j.id: j for j in self.jurisdictions}

    def resolve_department_id(
        self, category_id: str, jurisdiction_id: UUID | None = None
    ) -> UUID | None:
        now_ts = datetime.now(UTC)
        if jurisdiction_id is not None:
            jur_matches = [
                ov
                for ov in self.routing_overrides
                if ov.category_id == category_id
                and ov.jurisdiction_id == jurisdiction_id
                and (
                    ov.effective_from
                    if ov.effective_from.tzinfo
                    else ov.effective_from.replace(tzinfo=UTC)
                )
                <= now_ts
            ]
            if jur_matches:
                jur_matches.sort(key=lambda ov: ov.effective_from, reverse=True)
                return jur_matches[0].target_department_id
        cat_matches = [
            ov
            for ov in self.routing_overrides
            if ov.category_id == category_id
            and ov.jurisdiction_id is None
            and (
                ov.effective_from
                if ov.effective_from.tzinfo
                else ov.effective_from.replace(tzinfo=UTC)
            )
            <= now_ts
        ]
        if cat_matches:
            cat_matches.sort(key=lambda ov: ov.effective_from, reverse=True)
            return cat_matches[0].target_department_id
        cat = self.category_map().get(category_id)
        return cat.responsible_department_id if cat else None


class GrievanceClassificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grievance_id: UUID
    tracking_ref: str
    grievance_version: int = 1
    title: str
    description: str
    broad_taluka: str | None = None
    broad_locality: str | None = None
    submitted_category_id: str | None = None
    submitted_department_id: UUID | None = None
    submitted_jurisdiction_id: UUID | None = None
    is_sensitive: bool = False
    identity_hiding: bool = False
    preferred_language: str = "en"


class ClassifierModelOutput(BaseModel):
    """Strict schema validated on raw model JSON output."""

    model_config = ConfigDict(extra="forbid")

    recommended_category_id: str | None = Field(default=None, max_length=64)
    recommended_subcategory: str | None = Field(default=None, max_length=120)
    recommended_department_code: str | None = Field(default=None, max_length=64)
    recommended_jurisdiction_code: str | None = Field(default=None, max_length=64)
    recommended_priority: PriorityLevel = "MEDIUM"
    rationale: str = Field(..., min_length=3, max_length=1000)
    uncertainty_reasons: list[str] = Field(default_factory=list)
    missing_details: list[str] = Field(default_factory=list)
    service_guidelines: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None)

    @field_validator("confidence", mode="before")
    @classmethod
    def _validate_confidence_without_fabrication(cls, v: Any) -> float | None:
        if v is None or isinstance(v, bool):
            return None
        try:
            num = float(v)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(num) or num < 0.0 or num > 1.0:
            return None
        return num


class GrievanceTriageRunRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    grievance_id: UUID
    tracking_ref: str
    grievance_title: str
    grievance_status: str
    grievance_version: int
    current_category_id: str
    current_department_id: UUID
    current_department_code: str | None = None
    current_department_name: str | None = None
    current_jurisdiction_id: UUID | None = None
    current_jurisdiction_name: str | None = None
    is_sensitive: bool
    identity_hiding: bool
    workflow_run_id: UUID
    workflow_job_id: UUID | None = None
    correlation_id: UUID
    idempotency_key: str
    classification_status: ClassificationStatus
    provider_name: str | None = None
    model_name: str | None = None
    prompt_version: str
    catalogue_version: str
    policy_version: str
    recommended_category_id: str | None = None
    recommended_subcategory: str | None = None
    recommended_department_id: UUID | None = None
    recommended_department_code: str | None = None
    recommended_jurisdiction_id: UUID | None = None
    recommended_jurisdiction_code: str | None = None
    recommended_priority: PriorityLevel | None = None
    confidence: float | None = None
    confidence_band: Literal["high", "medium", "low"] | None = None
    rationale: str = ""
    uncertainty_reasons: list[str] = Field(default_factory=list)
    missing_details: list[str] = Field(default_factory=list)
    validation_outcome: ValidationOutcome
    validation_errors: list[str] = Field(default_factory=list)
    requires_human_review: bool
    review_reasons: list[str] = Field(default_factory=list)
    dispatch_status: DispatchStatus
    target_department_agent_id: UUID | None = None
    target_agent_revision_id: UUID | None = None
    dispatched_work_item_id: UUID | None = None
    human_review_status: HumanReviewStatus
    reviewed_by_user_id: UUID | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    error_code: str | None = None
    error_detail: str | None = None
    created_at: datetime
    updated_at: datetime


class DepartmentWorkItemRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    grievance_id: UUID
    triage_run_id: UUID | None = None
    department_id: UUID
    department_agent_id: UUID | None = None
    pinned_revision_id: UUID | None = None
    workflow_run_id: UUID
    workflow_job_id: UUID | None = None
    jurisdiction_id: UUID | None = None
    priority: PriorityLevel
    status: Literal[
        "QUEUED_FOR_EMPLOYEE",
        "ACKNOWLEDGED_BY_STAFF",
        "HANDLED",
        "BLOCKED_EMPLOYEE_UNAVAILABLE",
        "RUNNING",
        "WAITING_FOR_REVIEW",
        "COMPLETED",
        "FAILED",
    ]
    blocked_reason: str | None = None
    safe_summary: str = ""
    created_at: datetime
    updated_at: datetime


class TriageExecutionEventSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seq_id: int
    event_type: str
    actor_kind: str
    occurred_at: datetime
    safe_payload: dict[str, object] = Field(default_factory=dict)


class StaffTriageQueueResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[GrievanceTriageRunRecord]
    work_items: list[DepartmentWorkItemRecord] = Field(default_factory=list)
    catalogue: ClassificationCatalogue


class StaffTriageDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    triage_run: GrievanceTriageRunRecord | None = None
    work_item: DepartmentWorkItemRecord | None = None
    execution_events: list[TriageExecutionEventSummary] = Field(default_factory=list)
    catalogue: ClassificationCatalogue


class TriggerClassificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str | None = Field(default=None, max_length=120)
    force_reclassify: bool = False


class ConfirmOrCorrectRoutingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["confirm", "correct"]
    category_id: str | None = Field(default=None, max_length=64)
    jurisdiction_id: UUID | None = None
    priority: PriorityLevel | None = None
    review_note: str = Field(..., min_length=3, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("review_note")
    @classmethod
    def _clean_note(cls, v: str) -> str:
        cleaned = " ".join(v.split()).strip()
        if len(cleaned) < 3:
            raise ValueError("review_note must contain at least 3 non-whitespace characters.")
        return cleaned


class ConfirmOrCorrectRoutingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grievance_id: UUID
    tracking_ref: str
    category_id: str
    department_id: UUID
    jurisdiction_id: UUID | None = None
    priority: PriorityLevel
    is_sensitive: bool
    identity_hiding: bool
    status: str
    version: int
    dispatch_status: DispatchStatus
    work_item_id: UUID | None = None
