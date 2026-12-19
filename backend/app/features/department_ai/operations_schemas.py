"""Pydantic contracts for Phase 7 Operational Controls, Rollback, Health & Department Splits."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.features.department_ai.classification_schemas import PriorityLevel
from app.features.department_ai.schemas import (
    CategoryPolicySummary,
    DepartmentAgentRecord,
    DepartmentReferenceOption,
    JurisdictionReferenceOption,
)


class EmployeeLifecycleActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["pause", "resume"]
    reason: str = Field(min_length=3, max_length=500)
    expected_draft_version: int | None = Field(default=None, ge=1)


class RollbackRevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_revision_id: UUID
    note: str = Field(
        default="Operator rollback to verified revision", min_length=3, max_length=500
    )
    expected_draft_version: int | None = Field(default=None, ge=1)


class CancelRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="Cancelled by administrator", min_length=3, max_length=500)


class RetryJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = False
    reason: str = Field(default="Manual operator retry", min_length=3, max_length=500)


class DeadLetterJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)


class ProviderHealthView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_id: str
    configured: bool
    model_name: str | None = None
    status: Literal["configured", "unconfigured"]
    detail: str


class EmployeeOperationsItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_id: UUID
    source_department_id: str
    department_name: str
    lifecycle_status: str = "active"
    employee_id: UUID | None = None
    employee_name: str | None = None
    status: str = "unconfigured"
    draft_version: int | None = None
    active_published_revision_id: UUID | None = None
    active_published_revision_number: int | None = None
    daily_runs_used: int = 0
    max_daily_runs: int | None = None
    max_steps_per_run: int | None = None
    max_tool_calls_per_run: int | None = None
    timeout_seconds: int | None = None


class QueueHealthSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pending_jobs: int = 0
    leased_jobs: int = 0
    stale_leased_jobs: int = 0
    failed_jobs: int = 0
    dead_letter_jobs: int = 0
    completed_jobs: int = 0
    status: Literal["healthy", "degraded", "unavailable"]


class WorkflowJobView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    job_type: str
    grievance_id: UUID | None = None
    tracking_ref: str | None = None
    department_id: UUID | None = None
    department_name: str | None = None
    status: str
    attempt_count: int = 0
    last_error_code: str | None = None
    lease_until: datetime | None = None
    is_stale_lease: bool = False
    updated_at: datetime


class ActiveRunOperationsView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    run_kind: str
    department_id: UUID
    department_name: str | None = None
    grievance_id: UUID | None = None
    tracking_ref: str | None = None
    status: str
    pinned_revision_id: UUID
    pinned_revision_number: int
    steps_used: int
    tool_calls_used: int
    error_code: str | None = None
    error_detail: str | None = None
    started_at: datetime | None = None
    created_at: datetime


class KnowledgeHealthSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_sources: int = 0
    indexed_sources: int = 0
    stale_sources: int = 0
    failed_sources: int = 0
    revoked_sources: int = 0
    status: Literal["healthy", "degraded", "empty"]


class ConnectorHealthSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_connectors: int = 0
    verified_connectors: int = 0
    failed_connectors: int = 0
    unverified_connectors: int = 0
    non_operational_connectors: int = 0
    mailboxes_connected: int = 0
    mailboxes_error: int = 0


class RecentAuditItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    actor_kind: str
    action: str
    target_table: str
    target_id: str
    outcome: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class OperationsDashboardResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["platform_admin", "department_staff"]
    providers: list[ProviderHealthView] = Field(default_factory=list)
    queue_health: QueueHealthSummary
    knowledge_health: KnowledgeHealthSummary
    connector_health: ConnectorHealthSummary
    employees: list[EmployeeOperationsItem] = Field(default_factory=list)
    failed_or_dead_letter_jobs: list[WorkflowJobView] = Field(default_factory=list)
    active_or_blocked_runs: list[ActiveRunOperationsView] = Field(default_factory=list)
    pending_approvals_count: int = 0
    recent_audit_events: list[RecentAuditItem] = Field(default_factory=list)


# -----------------------------------------------------------------------------
# Department Provisioning & Reviewed Split Workflow
# -----------------------------------------------------------------------------


class CreateJurisdictionMappingSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jurisdiction_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=120)
    jurisdiction_level: Literal["DISTRICT", "TALUKA", "WARD", "ZONE"] = "WARD"


class CreateCategoryPolicySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: str = Field(min_length=3, max_length=64, pattern=r"^CAT-[A-Z0-9_-]+$")
    category_name: str = Field(min_length=2, max_length=120)
    subcategory: str = Field(min_length=2, max_length=120)
    default_assignee_label: str = Field(
        default="Department Inspector", min_length=2, max_length=120
    )
    sla_days: int = Field(default=7, ge=1, le=90)
    sensitive: bool = False
    identity_hiding: bool = False
    default_priority: PriorityLevel = "MEDIUM"
    auto_resolution_allowed: bool = False
    policy_note: str = Field(default="Standard department policy", max_length=400)


class CreateDepartmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_department_id: str = Field(min_length=3, max_length=64, pattern=r"^DEPT-[A-Z0-9_-]+$")
    department_name: str = Field(min_length=2, max_length=160)
    service_scope: str = Field(min_length=4, max_length=500)
    jurisdiction_type: str = Field(default="WARD", min_length=2, max_length=40)
    is_exempt_24x7: bool = False
    existing_jurisdiction_ids: list[UUID] = Field(default_factory=list)
    new_jurisdictions: list[CreateJurisdictionMappingSpec] = Field(default_factory=list)
    categories: list[CreateCategoryPolicySpec] = Field(default_factory=list)
    provision_template_id: UUID | None = None
    employee_name: str | None = Field(default=None, min_length=2, max_length=160)
    auto_publish_employee: bool = False


class CreateDepartmentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department: DepartmentReferenceOption
    jurisdictions: list[JurisdictionReferenceOption] = Field(default_factory=list)
    categories: list[CategoryPolicySummary] = Field(default_factory=list)
    provisioned_employee: DepartmentAgentRecord | None = None


class SplitSuccessorSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_department_id: str = Field(min_length=3, max_length=64, pattern=r"^DEPT-[A-Z0-9_-]+$")
    department_name: str = Field(min_length=2, max_length=160)
    service_scope: str = Field(min_length=4, max_length=500)
    jurisdiction_ids: list[UUID] = Field(default_factory=list)
    template_id: UUID | None = None
    employee_name: str | None = Field(default=None, min_length=2, max_length=160)


class SplitCategoryRoutingRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: str = Field(min_length=3, max_length=64)
    target_source_department_id: str = Field(min_length=3, max_length=64)
    jurisdiction_id: UUID | None = None


class WorkItemMigrationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work_item_id: UUID
    action: Literal["keep_pinned_on_source", "migrate_to_successor", "cancel"]
    target_source_department_id: str | None = None


class SplitConflictItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    severity: Literal["error", "warning"]
    entity_id: str | None = None
    message: str


class PreviewDepartmentSplitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_department_id: UUID
    effective_at: datetime
    successors: list[SplitSuccessorSpec] = Field(min_length=2, max_length=6)
    routing_rules: list[SplitCategoryRoutingRule] = Field(default_factory=list)
    work_decisions: list[WorkItemMigrationDecision] = Field(default_factory=list)


class DepartmentSplitPlanView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    source_department_id: UUID
    source_department_code: str | None = None
    source_department_name: str | None = None
    effective_at: datetime
    plan_status: Literal["DRAFT", "VALIDATED", "SCHEDULED", "APPLIED", "FAILED", "CANCELLED"]
    plan_version: int
    successors: list[SplitSuccessorSpec] = Field(default_factory=list)
    routing_rules: list[SplitCategoryRoutingRule] = Field(default_factory=list)
    work_decisions: list[WorkItemMigrationDecision] = Field(default_factory=list)
    open_work_inventory: dict[str, Any] = Field(default_factory=dict)
    conflicts: list[SplitConflictItem] = Field(default_factory=list)
    applied_summary: dict[str, Any] | None = None
    applied_at: datetime | None = None
    created_at: datetime


class ApplyDepartmentSplitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_plan_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=4, max_length=120)
    work_decisions: list[WorkItemMigrationDecision] = Field(default_factory=list)
    retire_source_department: bool = True
