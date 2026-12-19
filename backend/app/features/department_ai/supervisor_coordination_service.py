"""Phase 4 Supervisor AI Coordination Service (Task Delegation Trees & Cross-Dept Guards)."""

from __future__ import annotations

import json
import uuid
from uuid import UUID

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.action_policy_and_execution import (
    PHASE4_TOOL_SCHEMAS,
    DelegateTaskArgs,
    Phase4Repository,
)
from app.features.department_ai.classification_repository import (
    ClassificationRepository,
    PostgresClassificationRepository,
)
from app.features.department_ai.classification_service import resolve_classifier_provider_and_model
from app.features.department_ai.model_client import (
    DepartmentModelTransport,
    HttpxDepartmentModelTransport,
    ModelRuntimeError,
    ModelTurnMessage,
    ToolSchemaSpec,
)
from app.features.department_ai.phase4_repository import PostgresPhase4Repository
from app.features.department_ai.phase4_schemas import (
    AiActionApprovalRecord,
    AiTaskAssignmentRecord,
    StaffSupervisorOverviewResponse,
    SupervisorCoordinateRequest,
    SupervisorCoordinateResponse,
)
from app.features.department_ai.work_execution_service import (
    DepartmentWorkExecutionService,
    build_work_execution_service,
)

MAX_SUPERVISOR_STEPS = 6
MAX_SUPERVISOR_TOOLS = 8


def _supervisor_tools() -> list[ToolSchemaSpec]:
    return [
        ToolSchemaSpec(
            name="supervisor.inspect_work",
            description=(
                "Inspect authorized work items, existing task assignments, and pending approvals "
                "for the current grievance."
            ),
            parameters_schema={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        ToolSchemaSpec(
            name="supervisor.request_update",
            description="Check current status and result summary of a child assignment by UUID.",
            parameters_schema={
                "type": "object",
                "properties": {"assignment_id": {"type": "string"}},
                "required": ["assignment_id"],
                "additionalProperties": False,
            },
        ),
        PHASE4_TOOL_SCHEMAS["supervisor.delegate"],
    ]


class SupervisorCoordinationService:
    """Bounded Supervisor AI coordinator managing multi-department delegation trees safely."""

    def __init__(
        self,
        phase4_repo: Phase4Repository,
        catalogue_repo: ClassificationRepository,
        work_executor: DepartmentWorkExecutionService,
        transport: DepartmentModelTransport,
        settings: Settings | None = None,
    ) -> None:
        self._repo = phase4_repo
        self._catalogue_repo = catalogue_repo
        self._work_executor = work_executor
        self._transport = transport
        self._settings = settings or get_settings()

    def get_overview(
        self, actor: AuthenticatedCitizen, *, grievance_ref_or_id: str | None = None
    ) -> StaffSupervisorOverviewResponse:
        return self._repo.get_staff_overview(actor.user_id, grievance_ref_or_id=grievance_ref_or_id)

    def list_assignments(
        self,
        actor: AuthenticatedCitizen,
        *,
        root_id: UUID | None = None,
        grievance_ref_or_id: str | None = None,
    ) -> list[AiTaskAssignmentRecord]:
        return self._repo.list_assignments_for_actor(
            actor.user_id,
            root_id=root_id,
            grievance_ref_or_id=grievance_ref_or_id,
        )

    def coordinate_task(
        self,
        actor: AuthenticatedCitizen,
        payload: SupervisorCoordinateRequest,
    ) -> SupervisorCoordinateResponse:
        idem_key = (
            payload.idempotency_key.strip()
            if payload.idempotency_key
            else f"sup:{actor.user_id}:{payload.grievance_ref_or_id}:{uuid.uuid4().hex[:12]}"
        )
        root = self._repo.create_supervisor_root_assignment(
            actor.user_id,
            grievance_ref_or_id=payload.grievance_ref_or_id,
            brief=payload.objective,
            idempotency_key=idem_key,
            max_depth=payload.max_depth,
            max_children=payload.max_children,
            timeout_seconds=payload.timeout_seconds,
        )
        assert root.grievance_id is not None

        catalogue = self._catalogue_repo.load_catalogue(actor.user_id)
        provider, model = resolve_classifier_provider_and_model(self._settings)

        dept_summary = [
            {
                "source_department_id": d.source_department_id,
                "department_name": d.department_name,
                "service_scope": d.service_scope,
            }
            for d in catalogue.departments
        ]
        sys_prompt = (
            "You are LokSuno's Supervisor AI Coordinator. Coordinate investigation across "
            "authorized departments via inspect_work, request_update, and delegate tools.\n"
            "Rules:\n"
            "1. Only delegate bounded tasks to relevant departments in the catalogue.\n"
            "2. Respect department boundaries, jurisdiction and sensitive-case rules.\n"
            "3. Never fabricate outcomes — report only actual delegated tool results.\n"
            "4. Never attempt to close sensitive grievances or reject grievances."
        )
        user_ctx = {
            "grievance_ref": root.tracking_ref or str(root.grievance_id),
            "origin_department_id": str(root.target_department_id),
            "objective": payload.objective,
            "requested_target_department_code": payload.target_department_code,
            "departments": dept_summary,
            "limits": {
                "max_depth": payload.max_depth,
                "max_children": payload.max_children,
            },
        }
        messages: list[ModelTurnMessage] = [
            ModelTurnMessage(role="system", content=sys_prompt),
            ModelTurnMessage(role="user", content=json.dumps(user_ctx)),
        ]
        tools = _supervisor_tools()

        children: list[AiTaskAssignmentRecord] = []
        created_approvals: list[AiActionApprovalRecord] = []
        tool_calls_used = 0
        final_summary = ""
        root_status = "completed"
        root_outcome = "done"

        for _step in range(1, MAX_SUPERVISOR_STEPS + 1):
            try:
                turn = self._transport.complete_turn(
                    provider=provider,
                    model=model,
                    temperature=0.0,
                    messages=messages,
                    tools=tools,
                    timeout_seconds=float(payload.timeout_seconds),
                    max_tokens=1024,
                )
            except ModelRuntimeError as exc:
                root = self._repo.update_assignment_state(
                    actor.user_id,
                    root.id,
                    status="failed",
                    outcome="provider_error",
                    outcome_detail=exc.detail[:400],
                    result_summary=f"Supervisor model unavailable ({exc.code}): {exc.detail}",
                )
                return SupervisorCoordinateResponse(
                    root_assignment=root,
                    child_assignments=children,
                    created_approvals=created_approvals,
                    execution_events=self._repo.list_execution_events(
                        actor.user_id, grievance_id=root.grievance_id
                    ),
                )

            messages.append(
                ModelTurnMessage(
                    role="assistant",
                    content=turn.text or "",
                    tool_calls=list(turn.tool_calls),
                )
            )
            if not turn.tool_calls:
                final_summary = redact_secrets((turn.text or "").strip())
                break

            for tc in turn.tool_calls:
                if tool_calls_used >= MAX_SUPERVISOR_TOOLS:
                    root_status = "failed"
                    root_outcome = "budget_exhausted"
                    final_summary = "Supervisor tool budget reached before completion."
                    break
                tool_calls_used += 1

                if tc.tool_name == "supervisor.inspect_work":
                    ov = self._repo.get_staff_overview(
                        actor.user_id,
                        grievance_ref_or_id=root.tracking_ref or str(root.grievance_id),
                    )
                    res_obj = {
                        "work_items": [
                            {
                                "id": str(w.work_item.id),
                                "department": w.department_code,
                                "status": w.work_item.status,
                                "result_summary": w.result_summary,
                            }
                            for w in ov.work_items
                        ],
                        "pending_approvals": len(
                            [a for a in ov.approvals if a.status == "PENDING"]
                        ),
                    }
                    messages.append(
                        ModelTurnMessage(
                            role="tool",
                            content=json.dumps(res_obj),
                            tool_call_id=tc.call_id,
                            tool_name=tc.tool_name,
                        )
                    )
                    continue

                if tc.tool_name == "supervisor.request_update":
                    aid_str = str((tc.arguments or {}).get("assignment_id", ""))
                    found = next((c for c in children if str(c.id) == aid_str), None)
                    upd = (
                        {
                            "status": found.status,
                            "outcome": found.outcome,
                            "summary": found.result_summary,
                        }
                        if found
                        else {"error": "Assignment not found in current tree."}
                    )
                    messages.append(
                        ModelTurnMessage(
                            role="tool",
                            content=json.dumps(upd),
                            tool_call_id=tc.call_id,
                            tool_name=tc.tool_name,
                        )
                    )
                    continue

                if tc.tool_name == "supervisor.delegate":
                    try:
                        d_args = DelegateTaskArgs.model_validate(tc.arguments)
                    except Exception as exc:
                        messages.append(
                            ModelTurnMessage(
                                role="tool",
                                content=json.dumps({"allowed": False, "error": str(exc)}),
                                tool_call_id=tc.call_id,
                                tool_name=tc.tool_name,
                            )
                        )
                        continue

                    child = self._execute_delegated_child(
                        actor=actor,
                        parent=root,
                        target_department_code=d_args.target_department_code,
                        brief=d_args.brief,
                        mode=d_args.mode,
                        idem_key=f"del:{root.id}:{d_args.target_department_code}:{tc.call_id}",
                    )
                    children.append(child)
                    if child.status == "waiting_approval":
                        root_status = "waiting_approval"
                        root_outcome = "needs_approval"
                        created_approvals.extend(
                            self._repo.list_approvals(
                                actor.user_id,
                                status_filter="PENDING",
                                grievance_ref_or_id=str(root.grievance_id),
                            )
                        )
                    elif child.status in {"blocked", "failed"} and child.outcome == "denied":
                        root_outcome = "denied"

                    child_payload = {
                        "assignment_id": str(child.id),
                        "target_department_code": child.target_department_code,
                        "status": child.status,
                        "outcome": child.outcome,
                        "outcome_detail": child.outcome_detail,
                        "result_summary": child.result_summary,
                        "pinned_revision_number": child.pinned_revision_number,
                    }
                    messages.append(
                        ModelTurnMessage(
                            role="tool",
                            content=json.dumps(child_payload, default=str),
                            tool_call_id=tc.call_id,
                            tool_name=tc.tool_name,
                        )
                    )
                    continue

                messages.append(
                    ModelTurnMessage(
                        role="tool",
                        content=json.dumps(
                            {"allowed": False, "error": "Unsupported supervisor tool."}
                        ),
                        tool_call_id=tc.call_id,
                        tool_name=tc.tool_name,
                    )
                )

            if root_outcome == "budget_exhausted":
                break

        if not final_summary:
            if children:
                final_summary = "; ".join(
                    f"{c.target_department_code or 'dept'}: {c.status} "
                    f"({c.result_summary or c.outcome_detail or c.outcome})"
                    for c in children
                )
            else:
                final_summary = "Supervisor coordination finished."

        root = self._repo.update_assignment_state(
            actor.user_id,
            root.id,
            status=root_status,
            outcome=root_outcome,
            result_summary=final_summary,
        )
        return SupervisorCoordinateResponse(
            root_assignment=root,
            child_assignments=children,
            created_approvals=created_approvals,
            execution_events=self._repo.list_execution_events(
                actor.user_id, grievance_id=root.grievance_id
            ),
        )

    def _execute_delegated_child(
        self,
        *,
        actor: AuthenticatedCitizen,
        parent: AiTaskAssignmentRecord,
        target_department_code: str,
        brief: str,
        mode: str,
        idem_key: str,
    ) -> AiTaskAssignmentRecord:
        assert parent.grievance_id is not None
        child = self._repo.delegate_child_assignment(
            actor.user_id,
            parent_assignment_id=parent.id,
            grievance_id=parent.grievance_id,
            target_department_code=target_department_code,
            brief=brief,
            mode="consult" if mode == "consult" else "work",
            idempotency_key=idem_key,
        )

        # Create/load target dept work item and execute under its pinned employee
        target_wi = self._repo.ensure_delegated_work_item(actor.user_id, child.id)
        executed = self._work_executor.execute_work_item(
            actor,
            target_wi.work_item.id,
            idempotency_key=f"exec-child:{child.id}",
            objective_override=brief,
            assignment_id=child.id,
        )
        status_map = {
            "COMPLETED": ("completed", "done"),
            "WAITING_FOR_REVIEW": ("waiting_approval", "needs_approval"),
            "BLOCKED_EMPLOYEE_UNAVAILABLE": ("blocked", "employee_unavailable"),
            "FAILED": ("failed", "provider_error"),
        }
        c_status, c_outcome = status_map.get(
            executed.work_item.status, ("failed", "provider_error")
        )
        return self._repo.update_assignment_state(
            actor.user_id,
            child.id,
            status=c_status,
            outcome=c_outcome,
            outcome_detail=executed.work_item.blocked_reason or executed.error_detail,
            result_summary=executed.result_summary or executed.work_item.safe_summary,
            employee_run_id=executed.employee_run_id,
            work_item_id=executed.work_item.id,
        )


def build_supervisor_coordination_service(
    settings: Settings | None = None,
) -> SupervisorCoordinationService:
    cfg = settings or get_settings()
    return SupervisorCoordinationService(
        phase4_repo=PostgresPhase4Repository(cfg),
        catalogue_repo=PostgresClassificationRepository(cfg),
        work_executor=build_work_execution_service(cfg),
        transport=HttpxDepartmentModelTransport(cfg),
        settings=cfg,
    )
