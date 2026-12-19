"""Strict Pydantic v2 schemas for Department AI Employee Configuration & Capability Views."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.features.department_ai.catalog import CapabilityId, ModelProviderId

ScopeMode = Literal["department_all", "selected_jurisdictions"]
AgentStatus = Literal["draft", "active", "paused"]
PermissionMode = Literal["allow", "require_approval", "deny"]
ConnectorType = Literal["mcp", "gmail", "webhook", "knowledge_base", "database"]
VerificationStatus = Literal["unverified", "verified", "failed", "unavailable"]
ApprovalMode = Literal["strict_human_approval", "low_risk_auto_propose"]
EscalationRole = Literal["supervisor", "admin"]


class OperationalLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_steps_per_run: int = Field(default=8, ge=1, le=25)
    max_tool_calls_per_run: int = Field(default=12, ge=1, le=50)
    max_daily_runs: int = Field(default=200, ge=1, le=5000)
    max_tokens_per_run: int = Field(default=8192, ge=512, le=64000)
    timeout_seconds: int = Field(default=45, ge=5, le=300)


class EscalationPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_mode: ApprovalMode = "strict_human_approval"
    require_human_approval_for: list[str] = Field(
        default_factory=lambda: [
            "status.propose",
            "assignment.propose",
            "copilot_draft_reply",
        ]
    )
    escalation_role: EscalationRole = "supervisor"
    sla_breach_escalate_minutes: int = Field(default=120, ge=5, le=1440)
    allow_auto_close_sensitive: bool = False
    allow_auto_reject: bool = False
    bypass_human_review_on_sensitive: bool = False


class ToolGrantInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=120)
    permission_mode: PermissionMode = "require_approval"
    scope_patterns: list[str] = Field(default_factory=list, max_length=32)
    constraints: dict[str, Any] = Field(default_factory=dict)


class ToolGrantRecord(ToolGrantInput):
    id: UUID | None = None


class ConnectorBindingInput(BaseModel):
    """Non-secret connector reference. Never accepts raw credentials or client-forged health."""

    model_config = ConfigDict(extra="forbid")

    connector_key: str = Field(min_length=2, max_length=80)
    connector_type: ConnectorType
    display_name: str = Field(min_length=1, max_length=120)
    endpoint_ref: str = Field(default="", max_length=256)
    secret_ref: str | None = Field(default=None, max_length=180)
    scopes: list[str] = Field(default_factory=list, max_length=24)
    is_enabled: bool = True


class ConnectorBindingRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID | None = None
    connector_key: str
    connector_type: ConnectorType
    display_name: str
    endpoint_ref: str = ""
    secret_ref: str | None = None
    scopes: list[str] = Field(default_factory=list)
    is_enabled: bool = True
    verification_status: VerificationStatus = "unverified"
    last_health_check_at: datetime | None = None
    last_health_detail: str | None = None


class DepartmentReferenceOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    source_department_id: str
    department_name: str
    service_scope: str | None = None
    jurisdiction_type: str | None = None
    is_exempt_24x7: bool = False
    jurisdiction_ids: list[UUID] = Field(default_factory=list)


class JurisdictionReferenceOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    jurisdiction_code: str
    name: str
    jurisdiction_level: str


class CategoryPolicySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: str
    category_name: str
    responsible_department_id: UUID | None = None
    sensitive: bool = False
    auto_resolution_allowed: bool = False


class AgentTemplateVersionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_purpose: str = Field(min_length=1, max_length=1000)
    default_instructions: str = Field(default="", max_length=24576)
    default_provider: ModelProviderId = "google_gemini"
    default_model: str = Field(min_length=1, max_length=120)
    default_capabilities: list[CapabilityId] = Field(default_factory=list)
    default_tool_grants: list[ToolGrantInput] = Field(default_factory=list)
    default_operational_limits: OperationalLimits = Field(default_factory=OperationalLimits)
    default_escalation_policy: EscalationPolicy = Field(default_factory=EscalationPolicy)


class AgentTemplateVersionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    template_id: UUID
    version_number: int
    default_purpose: str
    default_instructions: str
    default_provider: ModelProviderId
    default_model: str
    default_capabilities: list[str]
    default_tool_grants: list[ToolGrantRecord]
    default_operational_limits: OperationalLimits
    default_escalation_policy: EscalationPolicy
    content_sha256: str
    created_by: UUID | None = None
    created_at: datetime


class AgentTemplateCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_key: str = Field(min_length=2, max_length=64)
    display_name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    category_scope: list[str] = Field(default_factory=list, max_length=32)
    initial_version: AgentTemplateVersionCreateInput


class AgentTemplateSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    template_key: str
    display_name: str
    description: str
    category_scope: list[str]
    is_active: bool
    latest_version: AgentTemplateVersionRecord | None = None
    created_at: datetime
    updated_at: datetime


class DepartmentEmployeeDraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_id: UUID
    template_id: UUID | None = None
    template_version_id: UUID | None = None
    employee_name: str = Field(min_length=1, max_length=100)
    purpose: str = Field(min_length=1, max_length=1000)
    instructions: str = Field(default="", max_length=24576)
    model_provider: ModelProviderId = "google_gemini"
    model_name: str = Field(min_length=1, max_length=120)
    temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    scope_mode: ScopeMode = "department_all"
    jurisdiction_ids: list[UUID] = Field(default_factory=list)
    enabled_capabilities: list[CapabilityId] = Field(default_factory=list)
    tool_grants: list[ToolGrantInput] = Field(default_factory=list)
    connector_bindings: list[ConnectorBindingInput] = Field(default_factory=list)
    operational_limits: OperationalLimits = Field(default_factory=OperationalLimits)
    escalation_policy: EscalationPolicy = Field(default_factory=EscalationPolicy)
    status: AgentStatus = "draft"
    expected_draft_version: int | None = Field(default=None, ge=1)


class DepartmentAgentRevisionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    department_agent_id: UUID
    department_id: UUID
    revision_number: int
    source_draft_version: int = 1
    config_snapshot: dict[str, Any]
    content_sha256: str
    publish_note: str
    published_by: UUID
    published_by_email: str | None = None
    published_at: datetime


class DepartmentAgentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    department_id: UUID
    department_name: str
    source_department_id: str
    template_id: UUID | None = None
    template_version_id: UUID | None = None
    employee_name: str
    purpose: str
    instructions: str
    model_provider: ModelProviderId
    model_name: str
    temperature: float
    scope_mode: ScopeMode
    jurisdiction_ids: list[UUID]
    resolved_jurisdictions: list[JurisdictionReferenceOption] = Field(default_factory=list)
    enabled_capabilities: list[str]
    tool_grants: list[ToolGrantRecord]
    connector_bindings: list[ConnectorBindingRecord]
    operational_limits: OperationalLimits
    escalation_policy: EscalationPolicy
    status: AgentStatus
    draft_version: int
    active_published_revision_id: UUID | None = None
    active_published_revision: DepartmentAgentRevisionRecord | None = None
    updated_by: UUID | None = None
    created_at: datetime
    updated_at: datetime


class ValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    code: str
    message: str
    severity: Literal["error", "warning"] = "error"


class EffectivePermissionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed_tools: list[str]
    approval_required_tools: list[str]
    denied_tools: list[str]
    configured_connectors: int
    verified_connectors: int
    sensitive_auto_close_blocked: bool = True
    sensitive_human_review_required: bool = True


class DraftValidationPreviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid: bool
    publish_ready: bool
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)
    department_id: UUID
    department_name: str
    resolved_jurisdictions: list[JurisdictionReferenceOption] = Field(default_factory=list)
    effective_prompt_preview: str
    effective_permissions: EffectivePermissionSummary
    content_sha256: str


class PublishEmployeeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    publish_note: str = Field(default="", max_length=500)
    expected_draft_version: int | None = Field(default=None, ge=1)


class PublishEmployeeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee: DepartmentAgentRecord
    published_revision: DepartmentAgentRevisionRecord


class AdminAiCatalogResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    providers: list[dict[str, Any]]
    capabilities: list[dict[str, Any]]
    tools: list[dict[str, Any]]
    departments: list[DepartmentReferenceOption]
    jurisdictions: list[JurisdictionReferenceOption]
    category_policies: list[CategoryPolicySummary] = Field(default_factory=list)


class StaffConnectorCapabilityItem(BaseModel):
    """Read-only connector view for department staff: omits secret_ref & endpoint_ref."""

    model_config = ConfigDict(extra="forbid")

    connector_key: str
    connector_type: ConnectorType
    display_name: str
    scopes: list[str]
    is_enabled: bool
    verification_status: VerificationStatus
    last_health_check_at: datetime | None = None
    last_health_detail: str | None = None


class StaffRuntimeHealthSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["healthy", "degraded", "unverified", "unavailable"]
    detail: str
    source: Literal["persisted_health_check", "unverified_configuration", "no_runtime_telemetry"]
    checked_at: datetime | None = None


class StaffToolCapabilityItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str
    display_name: str
    permission_mode: PermissionMode
    scope_patterns: list[str]
    requires_human_approval: bool


class DepartmentCapabilityView(BaseModel):
    """Read-only view for authorized department staff showing ONLY active published settings."""

    model_config = ConfigDict(extra="forbid")

    department_id: UUID
    department_name: str
    source_department_id: str
    published: bool
    employee_name: str | None = None
    purpose: str | None = None
    model_provider: ModelProviderId | None = None
    model_name: str | None = None
    scope_mode: ScopeMode | None = None
    jurisdictions: list[JurisdictionReferenceOption] = Field(default_factory=list)
    enabled_capabilities: list[str] = Field(default_factory=list)
    tool_grants: list[StaffToolCapabilityItem] = Field(default_factory=list)
    configured_connections: list[StaffConnectorCapabilityItem] = Field(default_factory=list)
    approval_requirements: EscalationPolicy | None = None
    published_revision_id: UUID | None = None
    published_revision_number: int | None = None
    published_at: datetime | None = None
    runtime_health: StaffRuntimeHealthSummary


class OfficerAiCapabilitiesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actor_user_id: UUID
    staff_departments: list[DepartmentCapabilityView]


RunStatus = Literal[
    "queued",
    "running",
    "interrupted",
    "waiting_for_input",
    "completed",
    "failed",
    "cancelled",
]


class CreateOfficerThreadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_id: UUID
    title: str = Field(default="Department AI Session", min_length=1, max_length=200)
    grievance_ref_or_id: str | None = Field(default=None, max_length=128)


class SendOfficerMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=8000)
    grievance_ref_or_id: str | None = Field(default=None, max_length=128)
    idempotency_key: str | None = Field(default=None, max_length=120)


class ToolExecutionSummaryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    call_id: str
    tool_name: str
    arguments_preview: dict[str, Any] = Field(default_factory=dict)
    allowed: bool
    policy_outcome: str
    summary: str
    output_preview: dict[str, Any] = Field(default_factory=dict)


class ExecutionEventItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seq_id: int
    event_type: str
    occurred_at: datetime
    safe_payload: dict[str, Any] = Field(default_factory=dict)


class DepartmentAiRunRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    thread_id: UUID
    department_id: UUID
    published_revision_id: UUID
    published_revision_number: int
    workflow_run_id: UUID
    correlation_id: UUID
    status: RunStatus
    model_provider: str
    model_name: str
    steps_used: int
    tool_calls_used: int
    elapsed_active_ms: int = 0
    resumable: bool = False
    duration_ms: int | None = None
    error_code: str | None = None
    error_detail: str | None = None
    tool_summary: list[ToolExecutionSummaryItem] = Field(default_factory=list)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class DepartmentAiMessageRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    thread_id: UUID
    run_id: UUID | None = None
    role: Literal["officer", "assistant", "system"]
    content: str
    tool_calls_summary: list[ToolExecutionSummaryItem] = Field(default_factory=list)
    created_at: datetime


class DepartmentAiThreadSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    department_id: UUID
    department_name: str
    title: str
    grievance_id: UUID | None = None
    grievance_ref: str | None = None
    latest_run_status: RunStatus | None = None
    created_at: datetime
    updated_at: datetime


class DepartmentAiThreadDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread: DepartmentAiThreadSummary
    messages: list[DepartmentAiMessageRecord] = Field(default_factory=list)
    runs: list[DepartmentAiRunRecord] = Field(default_factory=list)
    execution_events: list[ExecutionEventItem] = Field(default_factory=list)


class OfficerChatTurnResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread_id: UUID
    run: DepartmentAiRunRecord
    officer_message: DepartmentAiMessageRecord
    assistant_message: DepartmentAiMessageRecord | None = None
    execution_events: list[ExecutionEventItem] = Field(default_factory=list)
