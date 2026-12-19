"""Tests for Phase 4 work execution, supervisor delegation trees, human approvals & recovery."""

from __future__ import annotations

import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.department_ai.action_policy_and_execution import (
    ClaimedWorkItemExecution,
    compute_action_digest,
    sanitize_action_payload,
)
from app.features.department_ai.agent_runtime import _InProcessCheckpointStore
from app.features.department_ai.approval_service import AiApprovalService
from app.features.department_ai.classification_schemas import (
    DepartmentWorkItemRecord,
    TriageExecutionEventSummary,
)
from app.features.department_ai.classification_service import GrievanceClassificationService
from app.features.department_ai.model_client import (
    ModelToolCall,
    ModelTurnMessage,
    ModelTurnResponse,
    ToolSchemaSpec,
)
from app.features.department_ai.phase4_schemas import (
    AiActionApprovalRecord,
    AiTaskAssignmentRecord,
    ApprovalActionType,
    ApprovalDecisionRequest,
    DepartmentWorkExecutionRecord,
    StaffSupervisorOverviewResponse,
)
from app.features.department_ai.router import (
    get_ai_approval_service,
    get_supervisor_coordination_service,
    get_work_execution_service,
)
from app.features.department_ai.supervisor_coordination_service import (
    SupervisorCoordinationService,
)
from app.features.department_ai.tools import (
    Phase2ToolExecutor,
    PinnedToolExecutionContext,
)
from app.features.department_ai.work_execution_service import DepartmentWorkExecutionService
from app.main import create_app
from tests.test_department_ai_phase3_classification import (
    _CITIZEN_ID,
    _DEPT_PARKS,
    _DEPT_ROADS,
    _DEPT_WATER,
    _JUR_CENTRAL,
    _JUR_WARDHA,
    _ROADS_OFFICER_ID,
    _StatefulPhase3Repo,
)

_SUPERVISOR_ROADS_ID = UUID("30000000-0000-0000-0000-000000000010")
_SUPERVISOR_ADMIN_ID = UUID("30000000-0000-0000-0000-000000000011")


@dataclass
class _EmployeeConfig:
    agent_id: UUID
    department_id: UUID
    employee_name: str
    status: str  # draft | active | paused
    revision_id: UUID | None
    revision_number: int
    scope_mode: str = "department_all"
    jurisdiction_ids: list[UUID] = field(default_factory=list)
    tool_grants: list[dict[str, Any]] = field(default_factory=list)
    escalation_policy: dict[str, Any] = field(
        default_factory=lambda: {
            "approval_mode": "strict_human_approval",
            "require_human_approval_for": [
                "status.propose",
                "assignment.propose",
                "copilot_draft_reply",
            ],
            "allow_auto_close_sensitive": False,
            "allow_auto_reject": False,
        }
    )


class _FakeCaseReader:
    """Thread-safe in-memory scoped case reader enforcing department + sensitivity checks."""

    def __init__(self, base: _StatefulPhase3Repo) -> None:
        self._base = base

    def get_scoped_grievance(
        self, ctx: PinnedToolExecutionContext, ref_or_id: str
    ) -> dict[str, Any] | None:
        for g in self._base.grievances.values():
            if str(g.id) == ref_or_id or g.tracking_ref.upper() == ref_or_id.upper():
                if g.department_id != ctx.department_id and not (
                    # Delegated read of non-sensitive case is allowed on target context
                    not g.is_sensitive and not g.identity_hiding
                ):
                    return None
                if (
                    ctx.scope_mode == "selected_jurisdictions"
                    and g.jurisdiction_id
                    and g.jurisdiction_id not in ctx.allowed_jurisdiction_ids
                ):
                    return None
                return {
                    "grievance_id": str(g.id),
                    "tracking_ref": g.tracking_ref,
                    "title": g.title,
                    "canonical_status": g.status,
                    "status_label": g.status,
                    "priority": g.priority,
                    "category_name": g.category_id,
                    "department_name": ctx.source_department_id,
                    "jurisdiction_name": "Nanded Central",
                    "public_summary": g.title,
                    "recent_status_events": [],
                    "is_sensitive": g.is_sensitive,
                }
        return None

    def search_scoped_grievances(
        self, ctx: PinnedToolExecutionContext, **_kw: Any
    ) -> list[dict[str, Any]]:
        return []

    def get_department_sops(
        self, ctx: PinnedToolExecutionContext, topic: str | None
    ) -> list[dict[str, Any]]:
        return [{"department": ctx.source_department_id, "rule": "Follow standard SLA review."}]

    def evaluate_scoped_sla(
        self, ctx: PinnedToolExecutionContext, ref_or_id: str
    ) -> dict[str, Any] | None:
        rec = self.get_scoped_grievance(ctx, ref_or_id)
        if rec is None:
            return None
        return {
            "grievance_id": rec["grievance_id"],
            "sla_health": "ON_TRACK",
            "remaining_hours": 48,
        }


class _StatefulPhase4Repo:
    """Thread-safe stateful repository simulating PostgreSQL Phase 4 RPCs, locks & invariants."""

    def __init__(self, phase3_repo: _StatefulPhase3Repo) -> None:
        self._lock = threading.RLock()
        self.p3 = phase3_repo
        self.p3.staff_roles[_SUPERVISOR_ROADS_ID] = {
            "role": "supervisor",
            "department_id": _DEPT_ROADS,
            "jurisdiction_id": None,
        }
        self.p3.staff_roles[_SUPERVISOR_ADMIN_ID] = {
            "role": "admin",
            "department_id": None,
            "jurisdiction_id": None,
        }
        self.employees: dict[UUID, _EmployeeConfig] = {
            _DEPT_ROADS: _EmployeeConfig(
                agent_id=UUID("40000000-0000-0000-0000-000000000001"),
                department_id=_DEPT_ROADS,
                employee_name="Roads Inspector AI",
                status="active",
                revision_id=UUID("50000000-0000-0000-0000-000000000001"),
                revision_number=2,
                tool_grants=[
                    {"tool_name": "case.get", "permission_mode": "allow"},
                    {"tool_name": "status.propose", "permission_mode": "require_approval"},
                    {"tool_name": "copilot_draft_reply", "permission_mode": "require_approval"},
                    {"tool_name": "verify_resolution", "permission_mode": "require_approval"},
                ],
            ),
            _DEPT_PARKS: _EmployeeConfig(
                agent_id=UUID("40000000-0000-0000-0000-000000000003"),
                department_id=_DEPT_PARKS,
                employee_name="Parks Caretaker AI",
                status="active",
                revision_id=UUID("50000000-0000-0000-0000-000000000003"),
                revision_number=1,
                scope_mode="selected_jurisdictions",
                jurisdiction_ids=[_JUR_CENTRAL],
                tool_grants=[
                    {"tool_name": "case.get", "permission_mode": "allow"},
                    {"tool_name": "status.propose", "permission_mode": "require_approval"},
                ],
            ),
        }
        self.work_executions: dict[UUID, DepartmentWorkExecutionRecord] = {}
        self.checkpoint_stores: dict[UUID, _InProcessCheckpointStore] = {}
        self.assignments: list[AiTaskAssignmentRecord] = []
        self.approvals: list[AiActionApprovalRecord] = []
        self.audit_log: list[dict[str, Any]] = []
        self.status_side_effect_count = 0

    def _sync_p3_work_items(self) -> None:
        dept_map = {d.department_id: d for d in self.p3.departments}
        for wi in self.p3.work_items:
            if wi.id not in self.work_executions:
                g = self.p3.grievances[wi.grievance_id]
                d = dept_map[wi.department_id]
                emp = self.employees.get(wi.department_id)
                self.work_executions[wi.id] = DepartmentWorkExecutionRecord(
                    work_item=wi,
                    tracking_ref=g.tracking_ref,
                    grievance_title=g.title,
                    grievance_status=g.status,
                    department_code=d.source_department_id,
                    department_name=d.department_name,
                    employee_name=emp.employee_name if emp else None,
                    pinned_revision_number=emp.revision_number
                    if wi.pinned_revision_id and emp
                    else None,
                )

    def list_work_items(
        self, actor_user_id: UUID, *, department_id: UUID | None = None
    ) -> list[DepartmentWorkExecutionRecord]:
        with self._lock:
            self.p3._require_staff(actor_user_id)
            self._sync_p3_work_items()
            out = []
            for rec in self.work_executions.values():
                g = self.p3.grievances[rec.work_item.grievance_id]
                if not self.p3._can_access_grievance(actor_user_id, g):
                    continue
                if department_id and rec.work_item.department_id != department_id:
                    continue
                out.append(rec)
            return out

    def get_work_item_detail(
        self, actor_user_id: UUID, work_item_id: UUID
    ) -> DepartmentWorkExecutionRecord:
        with self._lock:
            self._sync_p3_work_items()
            rec = self.work_executions.get(work_item_id)
            if rec is None:
                raise HTTPException(status_code=404, detail="Work item not found.")
            return rec

    def claim_work_item_execution(
        self,
        actor_user_id: UUID,
        work_item_id: UUID,
        *,
        idempotency_key: str,
        force_retry: bool = False,
        is_system_worker: bool = False,
    ) -> ClaimedWorkItemExecution:
        with self._lock:
            self._sync_p3_work_items()
            rec = self.work_executions[work_item_id]
            wi = rec.work_item
            g = self.p3.grievances[wi.grievance_id]
            if (
                not force_retry
                and rec.employee_run_id is not None
                and wi.status
                in {
                    "COMPLETED",
                    "RUNNING",
                    "WAITING_FOR_REVIEW",
                }
            ):
                return ClaimedWorkItemExecution(
                    claimed=False,
                    block_reason=f"Already {wi.status}",
                    work_item=rec,
                    grievance_id=g.id,
                    grievance_version=g.version,
                    grievance_status=g.status,
                    is_sensitive=g.is_sensitive,
                    identity_hiding=g.identity_hiding,
                    auto_resolution_allowed=g.auto_resolution_allowed,
                    department_id=wi.department_id,
                    source_department_id=rec.department_code or "",
                    employee_run_id=rec.employee_run_id,
                    department_agent_id=wi.department_agent_id,
                    published_revision_id=wi.pinned_revision_id,
                    published_revision_number=rec.pinned_revision_number,
                    workflow_run_id=wi.workflow_run_id,
                    workflow_job_id=wi.workflow_job_id,
                    correlation_id=uuid.uuid4(),
                    config_snapshot={},
                )

            emp = self.employees.get(wi.department_id)
            block_code: str | None = None
            if emp is None:
                block_code = "EMPLOYEE_MISSING"
            elif emp.status == "paused":
                block_code = "EMPLOYEE_PAUSED"
            elif emp.revision_id is None or emp.status != "active":
                block_code = "EMPLOYEE_UNPUBLISHED"
            elif (
                emp.scope_mode == "selected_jurisdictions"
                and g.jurisdiction_id is not None
                and g.jurisdiction_id not in emp.jurisdiction_ids
            ):
                block_code = "EMPLOYEE_SCOPE_MISMATCH"

            if block_code:
                wi.status = "BLOCKED_EMPLOYEE_UNAVAILABLE"
                wi.blocked_reason = block_code
                rec.work_item = wi
                return ClaimedWorkItemExecution(
                    claimed=False,
                    block_reason=block_code,
                    work_item=rec,
                    grievance_id=g.id,
                    grievance_version=g.version,
                    grievance_status=g.status,
                    is_sensitive=g.is_sensitive,
                    identity_hiding=g.identity_hiding,
                    auto_resolution_allowed=g.auto_resolution_allowed,
                    department_id=wi.department_id,
                    source_department_id=rec.department_code or "",
                    employee_run_id=None,
                    department_agent_id=emp.agent_id if emp else None,
                    published_revision_id=None,
                    published_revision_number=None,
                    workflow_run_id=wi.workflow_run_id,
                    workflow_job_id=wi.workflow_job_id,
                    correlation_id=uuid.uuid4(),
                    config_snapshot={},
                )

            assert emp is not None and emp.revision_id is not None
            run_id = rec.employee_run_id or uuid.uuid4()
            wi.status = "RUNNING"  # type: ignore[assignment]
            wi.blocked_reason = None
            wi.department_agent_id = emp.agent_id
            wi.pinned_revision_id = emp.revision_id
            rec.employee_run_id = run_id
            rec.attempt_count += 1
            rec.pinned_revision_number = emp.revision_number
            rec.employee_name = emp.employee_name
            rec.started_at = datetime.now(UTC)
            store = self.checkpoint_stores.setdefault(run_id, _InProcessCheckpointStore())
            grants = {g_item["tool_name"]: g_item["permission_mode"] for g_item in emp.tool_grants}
            ctx = PinnedToolExecutionContext(
                actor_user_id=actor_user_id,
                department_id=wi.department_id,
                source_department_id=rec.department_code or "",
                scope_mode=emp.scope_mode,
                allowed_jurisdiction_ids=tuple(emp.jurisdiction_ids),
                employee_status=emp.status,
                granted_tools=grants,
                tool_scope_patterns={},
            )
            cfg = {
                "employee_name": emp.employee_name,
                "model_provider": "google_gemini",
                "model_name": "gemini-3.5-flash-lite",
                "temperature": 0.0,
                "instructions": f"Process work for {rec.department_code}",
                "operational_limits": {"max_steps_per_run": 6, "max_tool_calls_per_run": 8},
                "escalation_policy": emp.escalation_policy,
            }
            self.p3._emit(
                g.id,
                "department_employee.work_started",
                "agent",
                {
                    "work_item_id": str(wi.id),
                    "run_id": str(run_id),
                    "revision": emp.revision_number,
                },
            )
            return ClaimedWorkItemExecution(
                claimed=True,
                block_reason=None,
                work_item=rec,
                grievance_id=g.id,
                grievance_version=g.version,
                grievance_status=g.status,
                is_sensitive=g.is_sensitive,
                identity_hiding=g.identity_hiding,
                auto_resolution_allowed=g.auto_resolution_allowed,
                department_id=wi.department_id,
                source_department_id=rec.department_code or "",
                employee_run_id=run_id,
                department_agent_id=emp.agent_id,
                published_revision_id=emp.revision_id,
                published_revision_number=emp.revision_number,
                workflow_run_id=wi.workflow_run_id,
                workflow_job_id=wi.workflow_job_id,
                correlation_id=uuid.uuid4(),
                config_snapshot=cfg,
                tool_context=ctx,
                checkpoint_store=store,
            )

    def finish_work_item_execution(
        self,
        actor_user_id: UUID,
        *,
        work_item_id: UUID,
        run_id: UUID,
        status: Literal["completed", "waiting_for_approval", "failed"],
        result_summary: str | None,
        error_code: str | None,
        error_detail: str | None,
        steps_used: int,
        tool_calls_used: int,
        elapsed_active_ms: int,
        duration_ms: int,
        tool_receipts: list[dict[str, Any]],
        checkpoint_state: dict[str, Any],
        is_system_worker: bool = False,
    ) -> DepartmentWorkExecutionRecord:
        with self._lock:
            rec = self.work_executions[work_item_id]
            wi_status = {
                "completed": "COMPLETED",
                "waiting_for_approval": "WAITING_FOR_REVIEW",
                "failed": "FAILED",
            }[status]
            rec.work_item.status = wi_status  # type: ignore[assignment]
            rec.result_summary = result_summary
            rec.error_code = error_code
            rec.error_detail = error_detail
            rec.tool_receipts = tool_receipts
            rec.completed_at = datetime.now(UTC) if status in {"completed", "failed"} else None
            self.p3._emit(
                rec.work_item.grievance_id,
                f"department_employee.work_{status}",
                "agent",
                {"work_item_id": str(work_item_id), "status": wi_status, "error_code": error_code},
            )
            self.audit_log.append(
                {
                    "action": f"department_employee.work_{status}",
                    "grievance_id": str(rec.work_item.grievance_id),
                    "run_id": str(run_id),
                }
            )
            return rec

    def request_action_approval(
        self,
        actor_user_id: UUID,
        *,
        assignment_id: UUID | None,
        work_item_id: UUID | None,
        run_id: UUID | None,
        grievance_id: UUID,
        department_id: UUID,
        jurisdiction_id: UUID | None,
        requesting_agent_id: UUID | None,
        requesting_revision_id: UUID | None,
        tool_name: str,
        action_type: ApprovalActionType,
        target_id: str,
        action_payload: dict[str, Any],
        expected_case_version: int,
        scope_snapshot: dict[str, Any],
        rationale: str,
        execution_idempotency_key: str,
        ttl_minutes: int = 120,
        is_system_worker: bool = False,
    ) -> AiActionApprovalRecord:
        with self._lock:
            for a in self.approvals:
                if a.execution_idempotency_key == execution_idempotency_key:
                    return a
            sanitized = sanitize_action_payload(action_payload)
            digest = compute_action_digest(
                action_type=action_type,
                target_id=target_id,
                action_payload=sanitized,
                department_id=department_id,
            )
            now = datetime.now(UTC)
            g = self.p3.grievances[grievance_id]
            emp = self.employees.get(department_id)
            rec = AiActionApprovalRecord(
                id=uuid.uuid4(),
                assignment_id=assignment_id,
                work_item_id=work_item_id,
                run_id=run_id,
                grievance_id=grievance_id,
                tracking_ref=g.tracking_ref,
                department_id=department_id,
                department_name=next(
                    (
                        d.department_name
                        for d in self.p3.departments
                        if d.department_id == department_id
                    ),
                    None,
                ),
                jurisdiction_id=jurisdiction_id,
                requesting_agent_id=requesting_agent_id,
                requesting_employee_name=emp.employee_name if emp else None,
                requesting_revision_id=requesting_revision_id,
                requested_by_user_id=actor_user_id,
                tool_name=tool_name,
                action_type=action_type,
                target_id=target_id,
                action_payload=sanitized,
                action_digest=digest,
                expected_case_version=expected_case_version,
                scope_snapshot=scope_snapshot,
                rationale=rationale,
                status="PENDING",
                expires_at=now + timedelta(minutes=ttl_minutes),
                execution_idempotency_key=execution_idempotency_key,
                created_at=now,
                updated_at=now,
            )
            self.approvals.append(rec)
            self.p3._emit(
                grievance_id,
                "department_employee.approval_requested",
                "agent",
                {"approval_id": str(rec.id), "action_type": action_type},
            )
            return rec

    def list_approvals(
        self,
        actor_user_id: UUID,
        *,
        status_filter: str = "all",
        grievance_ref_or_id: str | None = None,
    ) -> list[AiActionApprovalRecord]:
        with self._lock:
            self.p3._require_staff(actor_user_id)
            out = []
            for a in self.approvals:
                g = self.p3.grievances[a.grievance_id]
                if not self.p3._can_access_grievance(actor_user_id, g):
                    continue
                if status_filter != "all" and a.status != status_filter.upper():
                    continue
                if grievance_ref_or_id and (
                    str(g.id) != grievance_ref_or_id
                    and g.tracking_ref.upper() != grievance_ref_or_id.upper()
                ):
                    continue
                out.append(a)
            return out

    def get_approval(self, actor_user_id: UUID, approval_id: UUID) -> AiActionApprovalRecord:
        with self._lock:
            self.p3._require_staff(actor_user_id)
            for a in self.approvals:
                if a.id == approval_id:
                    return a
            raise HTTPException(status_code=404, detail="Approval not found.")

    def decide_and_execute_approval(
        self,
        actor_user_id: UUID,
        approval_id: UUID,
        payload: ApprovalDecisionRequest,
    ) -> tuple[AiActionApprovalRecord, bool, DepartmentWorkExecutionRecord | None]:
        with self._lock:
            staff = self.p3.staff_roles.get(actor_user_id)
            if not staff or staff["role"] not in {"supervisor", "admin"}:
                raise HTTPException(
                    status_code=403,
                    detail="Supervisor or admin authority required to decide AI approvals.",
                )
            app = self.get_approval(actor_user_id, approval_id)
            g = self.p3.grievances[app.grievance_id]
            if staff["role"] != "admin":
                if staff["department_id"] != app.department_id:
                    raise HTTPException(status_code=403, detail="Cross-department approval denied.")
                if g.is_sensitive and g.assigned_officer_id != actor_user_id:
                    raise HTTPException(
                        status_code=403,
                        detail="Sensitive case requires admin or assigned supervisor.",
                    )

            if app.status != "PENDING":
                raise HTTPException(
                    status_code=409,
                    detail=f"Approval already settled ({app.status}); duplicate prevented.",
                )
            if app.expires_at < datetime.now(UTC):
                app.status = "EXPIRED"
                app.decision_note = "Expired before supervisor decision."
                raise HTTPException(status_code=409, detail="Approval request has expired.")

            if g.version != app.expected_case_version or (
                payload.expected_case_version is not None
                and g.version != payload.expected_case_version
            ):
                app.status = "FAILED"
                app.decision_note = "Case version changed since proposal."
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Stale case version: expected {app.expected_case_version}, "
                        f"current is {g.version}."
                    ),
                )

            if payload.decision == "approve" and app.requesting_agent_id is not None:
                emp = self.employees.get(app.department_id)
                if (
                    not emp
                    or emp.status != "active"
                    or emp.revision_id != app.requesting_revision_id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Requesting AI employee is paused or revision changed.",
                    )

            expected_digest = compute_action_digest(
                action_type=app.action_type,
                target_id=app.target_id,
                action_payload=sanitize_action_payload(app.action_payload),
                department_id=app.department_id,
            )
            if expected_digest != app.action_digest:
                raise HTTPException(status_code=409, detail="Action digest mismatch.")

            app.decided_by_user_id = actor_user_id
            app.decided_at = datetime.now(UTC)
            app.decision_note = payload.decision_note
            executed = False
            wi_rec: DepartmentWorkExecutionRecord | None = None

            if payload.decision == "approve":
                if app.action_type == "PROPOSE_STATUS_TRANSITION":
                    to_st = str(app.action_payload["to_status"])
                    if g.is_sensitive and to_st in {"RESOLVED", "CLOSED"}:
                        raise HTTPException(
                            status_code=403, detail="Cannot auto-close sensitive grievance."
                        )
                    if to_st == "REJECTED":
                        raise HTTPException(status_code=403, detail="Cannot auto-reject grievance.")
                    g.status = to_st
                    g.version += 1
                    self.status_side_effect_count += 1
                app.status = "EXECUTED"
                app.executed_at = datetime.now(UTC)
                app.execution_result = {"applied": True}
                executed = True
                if app.work_item_id and app.work_item_id in self.work_executions:
                    wi_rec = self.work_executions[app.work_item_id]
                    wi_rec.work_item.status = "COMPLETED"
                    wi_rec.result_summary = f"Approved & executed {app.action_type}"
            else:
                app.status = "REJECTED"
                if app.work_item_id and app.work_item_id in self.work_executions:
                    wi_rec = self.work_executions[app.work_item_id]
                    wi_rec.work_item.status = "HANDLED"
                    wi_rec.result_summary = f"Supervisor rejected: {payload.decision_note}"

            self.p3._emit(
                g.id,
                f"ai_approval.{payload.decision}d",
                "supervisor",
                {"approval_id": str(app.id), "executed": executed},
            )
            self.audit_log.append(
                {"action": f"ai_approval.{payload.decision}d", "approval_id": str(app.id)}
            )
            return app, executed, wi_rec

    def create_supervisor_root_assignment(
        self,
        actor_user_id: UUID,
        *,
        grievance_ref_or_id: str,
        brief: str,
        idempotency_key: str,
        max_depth: int,
        max_children: int,
        timeout_seconds: int,
    ) -> AiTaskAssignmentRecord:
        with self._lock:
            staff = self.p3.staff_roles.get(actor_user_id)
            if not staff or staff["role"] not in {"supervisor", "admin"}:
                raise HTTPException(
                    status_code=403, detail="Supervisor or admin authority required."
                )
            g = self.p3._locate_grievance(actor_user_id, grievance_ref_or_id)
            for existing in self.assignments:
                if existing.idempotency_key == idempotency_key:
                    return existing
            now = datetime.now(UTC)
            rid = uuid.uuid4()
            rec = AiTaskAssignmentRecord(
                id=rid,
                root_id=rid,
                parent_id=None,
                depth=0,
                assignment_kind="supervisor_root",
                grievance_id=g.id,
                tracking_ref=g.tracking_ref,
                requester_user_id=actor_user_id,
                requester_role=staff["role"],
                requester_department_id=g.department_id,
                target_department_id=g.department_id,
                target_department_code=next(
                    (
                        d.source_department_id
                        for d in self.p3.departments
                        if d.department_id == g.department_id
                    ),
                    None,
                ),
                target_jurisdiction_id=g.jurisdiction_id,
                workflow_run_id=uuid.uuid4(),
                correlation_id=uuid.uuid4(),
                idempotency_key=idempotency_key,
                brief=brief,
                status="running",
                max_depth=max_depth,
                max_children=max_children,
                timeout_seconds=timeout_seconds,
                started_at=now,
                last_activity_at=now,
                created_at=now,
                updated_at=now,
            )
            self.assignments.append(rec)
            return rec

    def delegate_child_assignment(
        self,
        actor_user_id: UUID,
        *,
        parent_assignment_id: UUID,
        grievance_id: UUID,
        target_department_code: str,
        brief: str,
        mode: Literal["work", "consult"],
        idempotency_key: str,
    ) -> AiTaskAssignmentRecord:
        with self._lock:
            parent = next(a for a in self.assignments if a.id == parent_assignment_id)
            if parent.depth + 1 > parent.max_depth:
                raise HTTPException(status_code=400, detail="Delegation depth limit exceeded.")
            if parent.children_spawned + 1 > parent.max_children:
                raise HTTPException(status_code=400, detail="Delegation children budget exceeded.")
            dept = next(
                (
                    d
                    for d in self.p3.departments
                    if d.source_department_id == target_department_code
                ),
                None,
            )
            if dept is None:
                raise HTTPException(status_code=404, detail="Target department not found.")
            g = self.p3.grievances[grievance_id]
            staff = self.p3.staff_roles.get(actor_user_id, {})
            if (g.is_sensitive or g.identity_hiding) and staff.get("role") != "admin":
                raise HTTPException(
                    status_code=403,
                    detail="Cannot delegate sensitive grievance across departments.",
                )
            if dept.jurisdiction_ids and g.jurisdiction_id not in dept.jurisdiction_ids:
                raise HTTPException(
                    status_code=403,
                    detail=(
                        f"Target department '{target_department_code}' does not serve jurisdiction."
                    ),
                )
            for ex in self.assignments:
                if ex.idempotency_key == idempotency_key:
                    return ex
            now = datetime.now(UTC)
            child = AiTaskAssignmentRecord(
                id=uuid.uuid4(),
                root_id=parent.root_id,
                parent_id=parent.id,
                depth=parent.depth + 1,
                assignment_kind="consult" if mode == "consult" else "department_work",
                grievance_id=g.id,
                tracking_ref=g.tracking_ref,
                requester_user_id=actor_user_id,
                requester_role=parent.requester_role,
                requester_department_id=parent.target_department_id,
                target_department_id=dept.department_id,
                target_department_code=dept.source_department_id,
                target_department_name=dept.department_name,
                target_jurisdiction_id=g.jurisdiction_id,
                workflow_run_id=parent.workflow_run_id,
                correlation_id=parent.correlation_id,
                idempotency_key=idempotency_key,
                brief=brief,
                status="queued",
                max_depth=parent.max_depth,
                max_children=parent.max_children,
                last_activity_at=now,
                created_at=now,
                updated_at=now,
            )
            parent.children_spawned += 1
            self.assignments.append(child)
            return child

    def ensure_delegated_work_item(
        self, actor_user_id: UUID, assignment_id: UUID
    ) -> DepartmentWorkExecutionRecord:
        with self._lock:
            a = next(x for x in self.assignments if x.id == assignment_id)
            if a.work_item_id and a.work_item_id in self.work_executions:
                return self.work_executions[a.work_item_id]
            wi = DepartmentWorkItemRecord(
                id=uuid.uuid4(),
                grievance_id=a.grievance_id or uuid.uuid4(),
                department_id=a.target_department_id,
                workflow_run_id=a.workflow_run_id,
                jurisdiction_id=a.target_jurisdiction_id,
                priority="MEDIUM",
                status="QUEUED_FOR_EMPLOYEE",
                safe_summary=a.brief[:200],
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
            self.p3.work_items.append(wi)
            self._sync_p3_work_items()
            a.work_item_id = wi.id
            return self.work_executions[wi.id]

    def update_assignment_state(
        self,
        actor_user_id: UUID,
        assignment_id: UUID,
        *,
        status: str,
        outcome: str | None = None,
        outcome_detail: str | None = None,
        result_summary: str | None = None,
        employee_run_id: UUID | None = None,
        work_item_id: UUID | None = None,
    ) -> AiTaskAssignmentRecord:
        with self._lock:
            a = next(x for x in self.assignments if x.id == assignment_id)
            a.status = status  # type: ignore[assignment]
            if outcome is not None:
                a.outcome = outcome  # type: ignore[assignment]
            if outcome_detail is not None:
                a.outcome_detail = outcome_detail
            if result_summary is not None:
                a.result_summary = result_summary
            if employee_run_id is not None:
                a.employee_run_id = employee_run_id
            if work_item_id is not None:
                a.work_item_id = work_item_id
            if employee_run_id and a.target_department_id in self.employees:
                a.pinned_revision_number = self.employees[a.target_department_id].revision_number
            return a

    def list_assignments_for_actor(
        self,
        actor_user_id: UUID,
        *,
        root_id: UUID | None = None,
        grievance_ref_or_id: str | None = None,
    ) -> list[AiTaskAssignmentRecord]:
        with self._lock:
            self.p3._require_staff(actor_user_id)
            return list(self.assignments)

    def list_execution_events(
        self, actor_user_id: UUID, *, grievance_id: UUID | None = None, limit: int = 40
    ) -> list[TriageExecutionEventSummary]:
        with self._lock:
            if grievance_id:
                return list(self.p3.events.get(grievance_id, []))
            out: list[TriageExecutionEventSummary] = []
            for evs in self.p3.events.values():
                out.extend(evs)
            return out[-limit:]

    def get_staff_overview(
        self, actor_user_id: UUID, *, grievance_ref_or_id: str | None = None
    ) -> StaffSupervisorOverviewResponse:
        return StaffSupervisorOverviewResponse(
            work_items=self.list_work_items(actor_user_id),
            assignments=self.list_assignments_for_actor(actor_user_id),
            approvals=self.list_approvals(actor_user_id, grievance_ref_or_id=grievance_ref_or_id),
            execution_events=self.list_execution_events(actor_user_id),
        )


class _ScriptedTransport:
    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.call_count = 0

    def complete_turn(
        self,
        *,
        provider: str,
        model: str,
        temperature: float,
        messages: list[ModelTurnMessage],
        tools: list[ToolSchemaSpec],
        timeout_seconds: float,
        max_tokens: int,
    ) -> ModelTurnResponse:
        self.call_count += 1
        return self._handler(self.call_count, messages, tools)


def test_submitted_grievance_triggers_work_item_and_pinned_employee_execution() -> None:
    p3 = _StatefulPhase3Repo()
    p3.add_dynamic_parks_catalogue()
    p4 = _StatefulPhase4Repo(p3)
    g = p3.seed_grievance(
        tracking_ref="LS-2026-P4E2E1",
        title="Broken drainage curb on main road",
        description="Deep road-side pothole holding water near junction.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )

    def _model_handler(
        call_n: int, msgs: list[ModelTurnMessage], tools: list[ToolSchemaSpec]
    ) -> ModelTurnResponse:
        if any(m.role == "tool" for m in msgs):
            return ModelTurnResponse(text="Verified road curb hazard and confirmed SLA on track.")
        return ModelTurnResponse(
            text=None,
            tool_calls=[
                ModelToolCall(
                    call_id="call-read-1",
                    tool_name="case.get",
                    arguments={"ref_or_id": "LS-2026-P4E2E1"},
                )
            ],
        )

    transport = _ScriptedTransport(_model_handler)
    work_svc = DepartmentWorkExecutionService(
        repo=p4,
        transport=transport,
        tool_executor=Phase2ToolExecutor(_FakeCaseReader(p3)),  # type: ignore[arg-type]
    )
    classifier = GrievanceClassificationService(
        repo=p3,
        transport=_ScriptedTransport(
            lambda _n, _m, _t: ModelTurnResponse(
                text=json.dumps(
                    {
                        "recommended_category_id": "CAT-ROADS-01",
                        "recommended_department_code": "DEPT-ROADS",
                        "recommended_jurisdiction_code": "NANDED-CENTRAL",
                        "recommended_priority": "HIGH",
                        "rationale": "Road damage falls under DEPT-ROADS.",
                        "confidence": 0.92,
                    }
                )
            )
        ),
        settings=Settings(llm_provider="gemini", llm_api_key="k", _env_file=None),
        on_work_item_dispatched=lambda actor, wi_id: work_svc.execute_work_item(actor, wi_id),
    )

    triage = classifier.classify_grievance_after_intake(
        actor=AuthenticatedCitizen(user_id=_CITIZEN_ID, email="cit@e.com"),
        grievance_id=g.id,
        tracking_ref=g.tracking_ref,
        title=g.title,
        description=g.description,
        broad_taluka="Nanded",
        broad_locality="Central",
        submitted_category_id="CAT-ROADS-01",
        submitted_jurisdiction_id=_JUR_CENTRAL,
    )
    assert triage is not None
    assert triage.dispatch_status == "DISPATCHED_TO_EMPLOYEE"
    assert len(p3.work_items) == 1
    wi_rec = p4.work_executions[p3.work_items[0].id]
    assert wi_rec.work_item.status == "COMPLETED"
    assert wi_rec.pinned_revision_number == 2
    assert wi_rec.employee_run_id is not None
    assert "confirmed SLA" in (wi_rec.result_summary or "")

    # Duplicate delivery on same work item is idempotent & does not call model again
    calls_before = transport.call_count
    dup = work_svc.execute_work_item(
        AuthenticatedCitizen(user_id=_SUPERVISOR_ROADS_ID, email="s@g.in"), wi_rec.work_item.id
    )
    assert dup.work_item.status == "COMPLETED"
    assert transport.call_count == calls_before


def test_supervisor_cross_department_delegation_and_unauthorized_refusal() -> None:
    p3 = _StatefulPhase3Repo()
    p3.add_dynamic_parks_catalogue()
    p4 = _StatefulPhase4Repo(p3)

    # Case in DEPT-ROADS within NANDED-CENTRAL (where DEPT-PARKS is valid!)
    g_ok = p3.seed_grievance(
        tracking_ref="LS-2026-JOINT1",
        title="Roadside culvert next to Nehru Park",
        description="Broken culvert near park border.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    # Case in WARDHA-GENERAL (where DEPT-PARKS is NOT authorized by department_jurisdictions!)
    g_out_of_jur = p3.seed_grievance(
        tracking_ref="LS-2026-WARDHA",
        title="Tree branch near Wardha bridge",
        description="Tree limb overhanging Wardha road.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_WARDHA,
    )
    # Sensitive case in DEPT-WATER
    g_sens = p3.seed_grievance(
        tracking_ref="LS-2026-SENS4",
        title="Sensitive water line report",
        description="Protected report.",
        category_id="CAT-WATER-01",
        jurisdiction_id=_JUR_CENTRAL,
        is_sensitive=True,
    )

    def _sup_and_emp_transport(
        call_n: int, msgs: list[ModelTurnMessage], tools: list[ToolSchemaSpec]
    ) -> ModelTurnResponse:
        tool_names = {t.name for t in tools}
        if "supervisor.delegate" in tool_names:
            if any(m.role == "tool" for m in msgs):
                return ModelTurnResponse(
                    text="Delegated inspection to Parks AI completed and summarized."
                )
            user_obj = json.loads(msgs[1].content)
            return ModelTurnResponse(
                text=None,
                tool_calls=[
                    ModelToolCall(
                        call_id=f"del-{user_obj['grievance_ref']}",
                        tool_name="supervisor.delegate",
                        arguments={
                            "grievance_ref_or_id": user_obj["grievance_ref"],
                            "target_department_code": user_obj.get(
                                "requested_target_department_code"
                            )
                            or "DEPT-PARKS",
                            "brief": "Inspect boundary park trees beside road culvert.",
                            "mode": "work",
                        },
                    )
                ],
            )
        return ModelTurnResponse(
            text="Parks employee inspected boundary and found two loose branches."
        )

    transport = _ScriptedTransport(_sup_and_emp_transport)
    work_svc = DepartmentWorkExecutionService(
        repo=p4,
        transport=transport,
        tool_executor=Phase2ToolExecutor(_FakeCaseReader(p3)),  # type: ignore[arg-type]
    )
    sup_svc = SupervisorCoordinationService(
        phase4_repo=p4,
        catalogue_repo=p3,
        work_executor=work_svc,
        transport=transport,
        settings=Settings(llm_provider="gemini", llm_api_key="k", _env_file=None),
    )

    from app.features.department_ai.phase4_schemas import SupervisorCoordinateRequest

    roads_sup = AuthenticatedCitizen(user_id=_SUPERVISOR_ROADS_ID, email="sup@roads.gov.in")
    res = sup_svc.coordinate_task(
        roads_sup,
        SupervisorCoordinateRequest(
            grievance_ref_or_id=g_ok.tracking_ref,
            objective="Coordinate park boundary tree check with DEPT-PARKS.",
            target_department_code="DEPT-PARKS",
        ),
    )
    assert res.root_assignment.status == "completed"
    assert len(res.child_assignments) == 1
    assert res.child_assignments[0].target_department_code == "DEPT-PARKS"
    assert res.child_assignments[0].status == "completed"
    assert res.child_assignments[0].pinned_revision_number == 1
    assert "Parks employee inspected" in (res.child_assignments[0].result_summary or "")

    # 1. Plain officer is refused (403)
    with pytest.raises(HTTPException) as exc_off:
        sup_svc.coordinate_task(
            AuthenticatedCitizen(user_id=_ROADS_OFFICER_ID, email="off@roads.gov.in"),
            SupervisorCoordinateRequest(
                grievance_ref_or_id=g_ok.tracking_ref,
                objective="Attempt unauthorized coordination",
            ),
        )
    assert exc_off.value.status_code == 403

    # 2. Cross-department delegation outside target department's jurisdiction fails cleanly (403)
    with pytest.raises(HTTPException) as exc_jur:
        sup_svc.coordinate_task(
            roads_sup,
            SupervisorCoordinateRequest(
                grievance_ref_or_id=g_out_of_jur.tracking_ref,
                objective="Delegate Wardha case to Nanded-only Parks dept",
                target_department_code="DEPT-PARKS",
            ),
        )
    assert exc_jur.value.status_code == 403

    # 3. Roads supervisor cannot coordinate/delegate another department's sensitive grievance
    with pytest.raises(HTTPException):
        sup_svc.coordinate_task(
            roads_sup,
            SupervisorCoordinateRequest(
                grievance_ref_or_id=g_sens.tracking_ref,
                objective="Attempt access to sensitive water grievance",
                target_department_code="DEPT-PARKS",
            ),
        )


def test_human_approval_pause_single_exec_duplicate_stale_expired_and_policy_blocks() -> None:
    p3 = _StatefulPhase3Repo()
    p4 = _StatefulPhase4Repo(p3)
    g = p3.seed_grievance(
        tracking_ref="LS-2026-APPROVE",
        title="Repair bridge guardrail",
        description="Loose metal guardrail reported.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    g.status = "IN_PROGRESS"

    wi = DepartmentWorkItemRecord(
        id=uuid.uuid4(),
        grievance_id=g.id,
        department_id=_DEPT_ROADS,
        workflow_run_id=uuid.uuid4(),
        jurisdiction_id=_JUR_CENTRAL,
        priority="HIGH",
        status="QUEUED_FOR_EMPLOYEE",
        safe_summary="Guardrail proposal",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    p3.work_items.append(wi)

    # Employee proposes status transition IN_PROGRESS -> RESOLUTION_PENDING_REVIEW
    def _propose_handler(
        _n: int, _m: list[ModelTurnMessage], _t: list[ToolSchemaSpec]
    ) -> ModelTurnResponse:
        return ModelTurnResponse(
            text=None,
            tool_calls=[
                ModelToolCall(
                    call_id="call-status-1",
                    tool_name="status.propose",
                    arguments={
                        "ref_or_id": "LS-2026-APPROVE",
                        "to_status": "RESOLUTION_PENDING_REVIEW",
                        "rationale": "Inspection photos confirm guardrail welded cleanly.",
                    },
                )
            ],
        )

    work_svc = DepartmentWorkExecutionService(
        repo=p4,
        transport=_ScriptedTransport(_propose_handler),
        tool_executor=Phase2ToolExecutor(_FakeCaseReader(p3)),  # type: ignore[arg-type]
    )
    sup = AuthenticatedCitizen(user_id=_SUPERVISOR_ROADS_ID, email="sup@roads.gov.in")
    wi_exec = work_svc.execute_work_item(sup, wi.id)
    assert wi_exec.work_item.status == "WAITING_FOR_REVIEW"
    assert len(p4.approvals) == 1
    approval = p4.approvals[0]
    assert approval.status == "PENDING"
    assert approval.expected_case_version == 1

    # Concurrent approvals -> strictly one executes, second gets 409 Conflict!
    app_svc = AiApprovalService(repo=p4)

    def _race_approve(_idx: int) -> tuple[bool, int]:
        try:
            res = app_svc.decide_approval(
                sup,
                approval.id,
                ApprovalDecisionRequest(
                    decision="approve",
                    decision_note="Verified guardrail fix on site.",
                    expected_case_version=1,
                ),
            )
            return res.execution_performed, 200
        except HTTPException as exc:
            return False, exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_race_approve, [1, 2]))
    codes = sorted(o[1] for o in outcomes)
    assert codes == [200, 409]
    assert p4.status_side_effect_count == 1
    assert g.status == "RESOLUTION_PENDING_REVIEW"

    # Check stale version, expired approval, paused employee, & policy blocks
    stale_app = p4.request_action_approval(
        sup.user_id,
        assignment_id=None,
        work_item_id=None,
        run_id=None,
        grievance_id=g.id,
        department_id=_DEPT_ROADS,
        jurisdiction_id=_JUR_CENTRAL,
        requesting_agent_id=p4.employees[_DEPT_ROADS].agent_id,
        requesting_revision_id=p4.employees[_DEPT_ROADS].revision_id,
        tool_name="status.propose",
        action_type="PROPOSE_STATUS_TRANSITION",
        target_id=str(g.id),
        action_payload={"ref_or_id": g.tracking_ref, "to_status": "RESOLVED", "rationale": "Close"},
        expected_case_version=g.version,
        scope_snapshot={},
        rationale="Ready to resolve",
        execution_idempotency_key="stale-test-key",
    )
    g.version += 1  # Bump version behind approval's back!
    with pytest.raises(HTTPException) as exc_stale:
        app_svc.decide_approval(
            sup,
            stale_app.id,
            ApprovalDecisionRequest(decision="approve", decision_note="Stale check"),
        )
    assert exc_stale.value.status_code == 409
    assert stale_app.status == "FAILED"

    # Expired approval fails cleanly
    exp_app = p4.request_action_approval(
        sup.user_id,
        assignment_id=None,
        work_item_id=None,
        run_id=None,
        grievance_id=g.id,
        department_id=_DEPT_ROADS,
        jurisdiction_id=_JUR_CENTRAL,
        requesting_agent_id=p4.employees[_DEPT_ROADS].agent_id,
        requesting_revision_id=p4.employees[_DEPT_ROADS].revision_id,
        tool_name="status.propose",
        action_type="PROPOSE_STATUS_TRANSITION",
        target_id=str(g.id),
        action_payload={"ref_or_id": g.tracking_ref, "to_status": "RESOLVED", "rationale": "Old"},
        expected_case_version=g.version,
        scope_snapshot={},
        rationale="Expired test",
        execution_idempotency_key="exp-test-key",
    )
    exp_app.expires_at = datetime.now(UTC) - timedelta(minutes=5)
    with pytest.raises(HTTPException) as exc_exp:
        app_svc.decide_approval(
            sup,
            exp_app.id,
            ApprovalDecisionRequest(decision="approve", decision_note="Late click"),
        )
    assert exc_exp.value.status_code == 409
    assert exp_app.status == "EXPIRED"

    # Revoked employee / paused status prevents resume/execution
    paused_app = p4.request_action_approval(
        sup.user_id,
        assignment_id=None,
        work_item_id=None,
        run_id=None,
        grievance_id=g.id,
        department_id=_DEPT_ROADS,
        jurisdiction_id=_JUR_CENTRAL,
        requesting_agent_id=p4.employees[_DEPT_ROADS].agent_id,
        requesting_revision_id=p4.employees[_DEPT_ROADS].revision_id,
        tool_name="status.propose",
        action_type="PROPOSE_STATUS_TRANSITION",
        target_id=str(g.id),
        action_payload={
            "ref_or_id": g.tracking_ref,
            "to_status": "RESOLVED",
            "rationale": "Paused test",
        },
        expected_case_version=g.version,
        scope_snapshot={},
        rationale="Paused employee check",
        execution_idempotency_key="paused-emp-key",
    )
    p4.employees[_DEPT_ROADS].status = "paused"
    with pytest.raises(HTTPException) as exc_paused:
        app_svc.decide_approval(
            sup,
            paused_app.id,
            ApprovalDecisionRequest(decision="approve", decision_note="Approve after pause"),
        )
    assert exc_paused.value.status_code == 409
    p4.employees[_DEPT_ROADS].status = "active"

    # Mandatory invariants: NO AI auto-close of sensitive cases & NO auto-rejection
    g_sens = p3.seed_grievance(
        tracking_ref="LS-2026-SENSCLOSE",
        title="Sensitive water leak",
        description="Protected identity.",
        category_id="CAT-WATER-01",
        jurisdiction_id=_JUR_CENTRAL,
        is_sensitive=True,
    )
    g_sens.status = "IN_PROGRESS"
    p4.employees[_DEPT_WATER] = _EmployeeConfig(
        agent_id=UUID("40000000-0000-0000-0000-000000000002"),
        department_id=_DEPT_WATER,
        employee_name="Water Inspector AI",
        status="active",
        revision_id=UUID("50000000-0000-0000-0000-000000000002"),
        revision_number=1,
        tool_grants=[{"tool_name": "status.propose", "permission_mode": "allow"}],
    )
    wi_sens = DepartmentWorkItemRecord(
        id=uuid.uuid4(),
        grievance_id=g_sens.id,
        department_id=_DEPT_WATER,
        workflow_run_id=uuid.uuid4(),
        jurisdiction_id=_JUR_CENTRAL,
        priority="HIGH",
        status="QUEUED_FOR_EMPLOYEE",
        safe_summary="Attempt sensitive close and reject",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    p3.work_items.append(wi_sens)

    def _forbidden_actions_model(
        _n: int, msgs: list[ModelTurnMessage], _t: list[ToolSchemaSpec]
    ) -> ModelTurnResponse:
        if any(m.role == "tool" for m in msgs):
            tool_contents = [m.content for m in msgs if m.role == "tool"]
            assert any("SENSITIVE_AUTO_CLOSE_FORBIDDEN" in c for c in tool_contents)
            assert any("AUTO_REJECT_FORBIDDEN" in c for c in tool_contents)
            return ModelTurnResponse(
                text="Blocked forbidden actions cleanly by policy; awaiting human supervisor."
            )
        return ModelTurnResponse(
            text=None,
            tool_calls=[
                ModelToolCall(
                    call_id="c-sens-close",
                    tool_name="status.propose",
                    arguments={
                        "ref_or_id": "LS-2026-SENSCLOSE",
                        "to_status": "CLOSED",
                        "rationale": "Close",
                    },
                ),
                ModelToolCall(
                    call_id="c-auto-rej",
                    tool_name="status.propose",
                    arguments={
                        "ref_or_id": "LS-2026-SENSCLOSE",
                        "to_status": "REJECTED",
                        "rationale": "Reject",
                    },
                ),
            ],
        )

    sens_exec = DepartmentWorkExecutionService(
        repo=p4,
        transport=_ScriptedTransport(_forbidden_actions_model),
        tool_executor=Phase2ToolExecutor(_FakeCaseReader(p3)),  # type: ignore[arg-type]
    ).execute_work_item(
        AuthenticatedCitizen(user_id=_SUPERVISOR_ADMIN_ID, email="adm@gov.in"), wi_sens.id
    )
    assert sens_exec.work_item.status == "COMPLETED"
    assert g_sens.status == "IN_PROGRESS"


def test_worker_crash_during_write_halts_safely_on_recovery() -> None:
    p3 = _StatefulPhase3Repo()
    p4 = _StatefulPhase4Repo(p3)
    g = p3.seed_grievance(
        tracking_ref="LS-2026-CRASH",
        title="Pothole repair interrupted",
        description="Damaged stretch.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    wi = DepartmentWorkItemRecord(
        id=uuid.uuid4(),
        grievance_id=g.id,
        department_id=_DEPT_ROADS,
        workflow_run_id=uuid.uuid4(),
        jurisdiction_id=_JUR_CENTRAL,
        priority="MEDIUM",
        status="QUEUED_FOR_EMPLOYEE",
        safe_summary="Crash test",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    p3.work_items.append(wi)
    p4._sync_p3_work_items()
    wi_rec = p4.work_executions[wi.id]
    run_id = uuid.uuid4()
    wi_rec.employee_run_id = run_id
    store = _InProcessCheckpointStore()
    # Simulate worker crash mid-execution of a non-read-only tool call
    store.record_tool_invocation(run_id, "call-write-crash", "status.propose", False, "started")
    p4.checkpoint_stores[run_id] = store

    work_svc = DepartmentWorkExecutionService(
        repo=p4,
        transport=_ScriptedTransport(
            lambda _n, _m, _t: ModelTurnResponse(
                text=None,
                tool_calls=[
                    ModelToolCall(
                        call_id="call-write-crash",
                        tool_name="status.propose",
                        arguments={
                            "ref_or_id": "LS-2026-CRASH",
                            "to_status": "IN_PROGRESS",
                            "rationale": "Start",
                        },
                    )
                ],
            )
        ),
        tool_executor=Phase2ToolExecutor(_FakeCaseReader(p3)),  # type: ignore[arg-type]
    )
    out = work_svc.execute_work_item(
        AuthenticatedCitizen(user_id=_SUPERVISOR_ROADS_ID, email="sup@g.in"),
        wi.id,
        force_retry=True,
    )
    assert out.work_item.status == "FAILED"
    assert out.error_code == "UNCERTAIN_WRITE_INTERRUPTED"
    assert store.get_tool_invocation(run_id, "call-write-crash")["status"] == "uncertain"
    assert p4.approvals == []


def test_phase4_api_routes_rbac_and_end_to_end_overview() -> None:
    p3 = _StatefulPhase3Repo()
    p3.add_dynamic_parks_catalogue()
    p4 = _StatefulPhase4Repo(p3)
    g = p3.seed_grievance(
        tracking_ref="LS-2026-API4",
        title="Road culvert beside park gate",
        description="Needs joint Roads + Parks assessment.",
        category_id="CAT-ROADS-01",
        jurisdiction_id=_JUR_CENTRAL,
    )
    transport = _ScriptedTransport(
        lambda _n, msgs, tools: (
            ModelTurnResponse(text="Coordinated joint boundary check cleanly.")
            if any(m.role == "tool" for m in msgs)
            or "supervisor.delegate" not in {t.name for t in tools}
            else ModelTurnResponse(
                text=None,
                tool_calls=[
                    ModelToolCall(
                        call_id="api-del-1",
                        tool_name="supervisor.delegate",
                        arguments={
                            "grievance_ref_or_id": "LS-2026-API4",
                            "target_department_code": "DEPT-PARKS",
                            "brief": "Inspect park border culvert safety.",
                            "mode": "work",
                        },
                    )
                ],
            )
        )
    )
    work_svc = DepartmentWorkExecutionService(
        repo=p4,
        transport=transport,
        tool_executor=Phase2ToolExecutor(_FakeCaseReader(p3)),  # type: ignore[arg-type]
    )
    sup_svc = SupervisorCoordinationService(
        phase4_repo=p4,
        catalogue_repo=p3,
        work_executor=work_svc,
        transport=transport,
        settings=Settings(llm_provider="gemini", llm_api_key="k", _env_file=None),
    )
    app_svc = AiApprovalService(repo=p4)

    app = create_app(Settings(_env_file=None))
    actor_holder = {"user": AuthenticatedCitizen(user_id=_CITIZEN_ID, email="cit@e.com")}
    app.dependency_overrides[get_current_citizen] = lambda: actor_holder["user"]
    app.dependency_overrides[get_work_execution_service] = lambda: work_svc
    app.dependency_overrides[get_supervisor_coordination_service] = lambda: sup_svc
    app.dependency_overrides[get_ai_approval_service] = lambda: app_svc
    client = TestClient(app)

    # Citizen blocked (403)
    assert client.get("/api/v1/officer/ai/overview").status_code == 403
    assert (
        client.post(
            "/api/v1/officer/ai/supervisor/coordinate",
            json={"grievance_ref_or_id": g.tracking_ref, "objective": "Coordinate"},
        ).status_code
        == 403
    )

    # Plain officer cannot start supervisor coordination (403)
    actor_holder["user"] = AuthenticatedCitizen(user_id=_ROADS_OFFICER_ID, email="off@roads.gov.in")
    assert (
        client.post(
            "/api/v1/officer/ai/supervisor/coordinate",
            json={"grievance_ref_or_id": g.tracking_ref, "objective": "Officer attempt"},
        ).status_code
        == 403
    )

    # Supervisor coordinates across departments -> succeeds & shows up in overview
    actor_holder["user"] = AuthenticatedCitizen(
        user_id=_SUPERVISOR_ROADS_ID, email="sup@roads.gov.in"
    )
    resp = client.post(
        "/api/v1/officer/ai/supervisor/coordinate",
        json={
            "grievance_ref_or_id": g.tracking_ref,
            "objective": "Delegate boundary culvert inspection to Parks dept.",
            "target_department_code": "DEPT-PARKS",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["child_assignments"]) == 1
    assert body["child_assignments"][0]["target_department_code"] == "DEPT-PARKS"

    ov = client.get("/api/v1/officer/ai/overview")
    assert ov.status_code == 200
    assert len(ov.json()["assignments"]) >= 2
    assert len(ov.json()["work_items"]) >= 1
