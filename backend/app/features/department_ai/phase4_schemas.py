"""Pydantic contracts for Phase 4 work execution, supervisor delegation & human approvals."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.features.department_ai.classification_schemas import (
    DepartmentWorkItemRecord,
    TriageExecutionEventSummary,
)

AssignmentKind = Literal["supervisor_root", "department_work", "consult"]
AssignmentStatus = Literal[
    "queued",
    "running",
    "waiting_children",
    "waiting_approval",
    "resume_due",
    "completed",
    "failed",
    "cancelled",
    "blocked",
]
AssignmentOutcome = Literal[
    "done",
    "needs_approval",
    "interrupted",
    "uncertain_outward",
    "budget_exhausted",
    "denied",
    "expired",
    "provider_error",
    "employee_unavailable",
    "cancelled",
]
ApprovalActionType = Literal[
    "PROPOSE_STATUS_TRANSITION",
    "PROPOSE_ASSIGNMENT",
    "DRAFT_CITIZEN_REPLY",
    "VERIFY_RESOLUTION",
    "CROSS_DEPT_DELEGATION",
    "SEND_DEPARTMENT_EMAIL",
]
ApprovalStatus = Literal["PENDING", "APPROVED", "REJECTED", "EXPIRED", "EXECUTED", "FAILED"]


class DepartmentWorkExecutionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work_item: DepartmentWorkItemRecord
    tracking_ref: str | None = None
    grievance_title: str | None = None
    grievance_status: str | None = None
    department_code: str | None = None
    department_name: str | None = None
    employee_name: str | None = None
    pinned_revision_number: int | None = None
    employee_run_id: UUID | None = None
    attempt_count: int = 0
    result_summary: str | None = None
    error_code: str | None = None
    error_detail: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    tool_receipts: list[dict[str, Any]] = Field(default_factory=list)


class AiTaskAssignmentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    root_id: UUID
    parent_id: UUID | None = None
    depth: int = 0
    assignment_kind: AssignmentKind
    grievance_id: UUID | None = None
    tracking_ref: str | None = None
    work_item_id: UUID | None = None
    requester_user_id: UUID | None = None
    requester_role: str
    requester_department_id: UUID | None = None
    target_department_id: UUID
    target_department_code: str | None = None
    target_department_name: str | None = None
    target_jurisdiction_id: UUID | None = None
    target_department_agent_id: UUID | None = None
    pinned_revision_id: UUID | None = None
    pinned_revision_number: int | None = None
    workflow_run_id: UUID
    workflow_job_id: UUID | None = None
    employee_run_id: UUID | None = None
    correlation_id: UUID
    idempotency_key: str
    brief: str
    allowed_scope: dict[str, Any] = Field(default_factory=dict)
    status: AssignmentStatus
    outcome: AssignmentOutcome | None = None
    outcome_detail: str | None = None
    result_summary: str | None = None
    executions: int = 0
    restarts: int = 0
    max_depth: int = 2
    max_children: int = 5
    max_steps: int = 8
    max_tool_calls: int = 12
    timeout_seconds: int = 45
    children_spawned: int = 0
    started_at: datetime | None = None
    last_activity_at: datetime
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AiActionApprovalRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    assignment_id: UUID | None = None
    work_item_id: UUID | None = None
    run_id: UUID | None = None
    grievance_id: UUID
    tracking_ref: str | None = None
    department_id: UUID
    department_name: str | None = None
    jurisdiction_id: UUID | None = None
    requesting_agent_id: UUID | None = None
    requesting_employee_name: str | None = None
    requesting_revision_id: UUID | None = None
    requested_by_user_id: UUID | None = None
    tool_name: str
    action_type: ApprovalActionType
    target_table: str = "app.grievances"
    target_id: str
    action_payload: dict[str, Any] = Field(default_factory=dict)
    action_digest: str
    expected_case_version: int
    scope_snapshot: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""
    status: ApprovalStatus
    expires_at: datetime
    decided_by_user_id: UUID | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    executed_at: datetime | None = None
    execution_idempotency_key: str
    execution_result: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class ExecuteWorkItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str | None = Field(default=None, max_length=120)
    force_retry: bool = False
    resume_from_checkpoint: bool = False


class SupervisorCoordinateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grievance_ref_or_id: str = Field(..., min_length=2, max_length=128)
    objective: str = Field(..., min_length=5, max_length=2000)
    target_department_code: str | None = Field(default=None, max_length=64)
    idempotency_key: str | None = Field(default=None, max_length=120)
    max_depth: int = Field(default=2, ge=1, le=3)
    max_children: int = Field(default=4, ge=1, le=10)
    timeout_seconds: int = Field(default=45, ge=5, le=180)

    @field_validator("objective")
    @classmethod
    def _clean_objective(cls, value: str) -> str:
        cleaned = " ".join(value.split()).strip()
        if len(cleaned) < 5:
            raise ValueError("objective must contain at least 5 non-whitespace characters.")
        return cleaned


class SupervisorCoordinateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    root_assignment: AiTaskAssignmentRecord
    child_assignments: list[AiTaskAssignmentRecord] = Field(default_factory=list)
    created_approvals: list[AiActionApprovalRecord] = Field(default_factory=list)
    execution_events: list[TriageExecutionEventSummary] = Field(default_factory=list)


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    decision_note: str = Field(..., min_length=3, max_length=500)
    expected_case_version: int | None = Field(default=None, ge=1)

    @field_validator("decision_note")
    @classmethod
    def _clean_decision_note(cls, value: str) -> str:
        cleaned = " ".join(value.split()).strip()
        if len(cleaned) < 3:
            raise ValueError("decision_note must contain at least 3 non-whitespace characters.")
        return cleaned


class ApprovalDecisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval: AiActionApprovalRecord
    execution_performed: bool = False
    resumed_work_item: DepartmentWorkExecutionRecord | None = None
    execution_events: list[TriageExecutionEventSummary] = Field(default_factory=list)


class StaffSupervisorOverviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work_items: list[DepartmentWorkExecutionRecord] = Field(default_factory=list)
    assignments: list[AiTaskAssignmentRecord] = Field(default_factory=list)
    approvals: list[AiActionApprovalRecord] = Field(default_factory=list)
    execution_events: list[TriageExecutionEventSummary] = Field(default_factory=list)
