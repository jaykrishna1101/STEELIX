"""Phase 4 Department AI Work Item Execution Engine (LangGraph + Pinned Revisions + Policy Gate)."""

from __future__ import annotations

import json
import time
from typing import Any, Literal, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.action_policy_and_execution import (
    PHASE4_OPERATIONAL_TOOLS,
    PHASE4_TOOL_SCHEMAS,
    ClaimedWorkItemExecution,
    Phase4Repository,
    evaluate_propose_action_policy,
)
from app.features.department_ai.agent_runtime import (
    DurableDepartmentCheckpointSaver,
    _InProcessCheckpointStore,
)
from app.features.department_ai.model_client import (
    DepartmentModelTransport,
    HttpxDepartmentModelTransport,
    ModelRuntimeError,
    ModelToolCall,
    ModelTurnMessage,
    ToolSchemaSpec,
    estimate_turn_tokens,
)
from app.features.department_ai.phase4_repository import PostgresPhase4Repository
from app.features.department_ai.phase4_schemas import (
    DepartmentWorkExecutionRecord,
)
from app.features.department_ai.tools import (
    PHASE2_READ_TOOLS,
    PHASE6_PROPOSE_TOOLS,
    Phase2ToolExecutor,
    PostgresDepartmentCaseDataReader,
    list_permitted_tool_schemas,
)
from app.integrations.observability import langsmith_trace_context


class WorkExecutionGraphState(TypedDict):
    work_item_id: str
    run_id: str
    grievance_id: str
    tracking_ref: str
    grievance_status: str
    grievance_version: int
    is_sensitive: bool
    identity_hiding: bool
    auto_resolution_allowed: bool
    model_provider: str
    model_name: str
    temperature: float
    max_steps: int
    max_tool_calls: int
    max_tokens: int
    tokens_used: int
    timeout_seconds: float
    elapsed_active_ms: int
    steps_used: int
    tool_calls_used: int
    messages: list[dict[str, Any]]
    pending_tool_calls: list[dict[str, Any]]
    tool_receipts: list[dict[str, Any]]
    result_summary: str
    run_status: Literal["running", "waiting_for_approval", "completed", "failed"]
    error_code: str | None
    error_detail: str | None


def _serialize_msg(msg: ModelTurnMessage) -> dict[str, Any]:
    return {
        "role": msg.role,
        "content": msg.content,
        "tool_call_id": msg.tool_call_id,
        "tool_name": msg.tool_name,
        "tool_calls": [
            {
                "call_id": tc.call_id,
                "tool_name": tc.tool_name,
                "arguments": tc.arguments,
                "thought_signature": tc.thought_signature,
                "has_provider_call_id": tc.has_provider_call_id,
            }
            for tc in msg.tool_calls
        ],
    }


def _deserialize_msgs(raw: list[dict[str, Any]]) -> list[ModelTurnMessage]:
    return [
        ModelTurnMessage(
            role=item["role"],
            content=str(item.get("content", "")),
            tool_call_id=item.get("tool_call_id"),
            tool_name=item.get("tool_name"),
            tool_calls=[
                ModelToolCall(
                    call_id=str(tc["call_id"]),
                    tool_name=str(tc["tool_name"]),
                    arguments=dict(tc.get("arguments") or {}),
                    thought_signature=tc.get("thought_signature"),
                    has_provider_call_id=bool(tc.get("has_provider_call_id", False)),
                )
                for tc in (item.get("tool_calls") or [])
            ],
        )
        for item in raw
    ]


class DepartmentWorkExecutionService:
    """Executes eligible department_ai_work_items via the pinned Department AI Employee runtime."""

    def __init__(
        self,
        repo: Phase4Repository,
        transport: DepartmentModelTransport,
        tool_executor: Phase2ToolExecutor,
        settings: Settings | None = None,
    ) -> None:
        self._repo = repo
        self._transport = transport
        self._tool_executor = tool_executor
        self._settings = settings or get_settings()

    def list_work_items(
        self, actor: AuthenticatedCitizen, *, department_id: UUID | None = None
    ) -> list[DepartmentWorkExecutionRecord]:
        return self._repo.list_work_items(actor.user_id, department_id=department_id)

    def get_work_item(
        self, actor: AuthenticatedCitizen, work_item_id: UUID
    ) -> DepartmentWorkExecutionRecord:
        return self._repo.get_work_item_detail(actor.user_id, work_item_id)

    def execute_work_item(
        self,
        actor: AuthenticatedCitizen,
        work_item_id: UUID,
        *,
        idempotency_key: str | None = None,
        force_retry: bool = False,
        objective_override: str | None = None,
        assignment_id: UUID | None = None,
        is_system_worker: bool = False,
        resume_from_checkpoint: bool = False,
    ) -> DepartmentWorkExecutionRecord:
        resolved_key = idempotency_key.strip() if idempotency_key else f"exec:{work_item_id}:v1"
        claim = self._repo.claim_work_item_execution(
            actor.user_id,
            work_item_id,
            idempotency_key=resolved_key,
            force_retry=force_retry,
            is_system_worker=is_system_worker,
        )
        if not claim.claimed or claim.employee_run_id is None or claim.tool_context is None:
            return claim.work_item

        with langsmith_trace_context(
            settings=self._settings,
            tags=["civicresolve", "department_ai"],
            metadata={
                "work_item_id": str(work_item_id),
                "employee_run_id": str(claim.employee_run_id),
                "is_system_worker": is_system_worker,
            },
        ):
            return self._execute_claimed_work_item(
                actor=actor,
                claim=claim,
                objective_override=objective_override,
                assignment_id=assignment_id,
                resume_from_checkpoint=resume_from_checkpoint or claim.resume_from_checkpoint,
                is_system_worker=is_system_worker,
            )

    def _execute_claimed_work_item(
        self,
        *,
        actor: AuthenticatedCitizen,
        claim: ClaimedWorkItemExecution,
        objective_override: str | None,
        assignment_id: UUID | None,
        resume_from_checkpoint: bool,
        is_system_worker: bool = False,
    ) -> DepartmentWorkExecutionRecord:
        assert claim.employee_run_id is not None
        assert claim.tool_context is not None
        run_id = claim.employee_run_id
        cfg = claim.config_snapshot
        tool_ctx = claim.tool_context
        store = claim.checkpoint_store or _InProcessCheckpointStore()

        read_schemas = list_permitted_tool_schemas(tool_ctx)
        propose_schemas: list[ToolSchemaSpec] = [
            PHASE4_TOOL_SCHEMAS[name]
            for name, mode in tool_ctx.granted_tools.items()
            if mode in {"allow", "require_approval"}
            and name in PHASE4_TOOL_SCHEMAS
            and name not in {"supervisor.delegate", "email_send"}
        ]
        all_tools = [*read_schemas, *propose_schemas]
        escalation_policy = dict(cfg.get("escalation_policy") or {})

        limits = dict(cfg.get("operational_limits") or {})
        max_steps = max(1, min(int(limits.get("max_steps_per_run", 8)), 25))
        max_tool_calls = max(1, min(int(limits.get("max_tool_calls_per_run", 12)), 50))
        max_tokens = max(512, min(int(limits.get("max_tokens_per_run", 4096)), 64000))
        timeout_seconds = max(5.0, min(float(limits.get("timeout_seconds", 45)), 300.0))

        started_mono = time.monotonic()

        def _elapsed_ms(base: int = 0) -> int:
            return base + max(0, int((time.monotonic() - started_mono) * 1000))

        def _check_execution_active() -> tuple[bool, str | None]:
            if tool_ctx.employee_status != "active":
                return False, "Department AI employee is not active."
            checker = getattr(self._repo, "is_work_execution_active", None)
            if callable(checker):
                return checker(
                    actor.user_id,
                    work_item_id=claim.work_item.work_item.id,
                    run_id=run_id,
                    is_system_worker=is_system_worker,
                )
            return True, None

        def call_model_node(state: WorkExecutionGraphState) -> dict[str, Any]:
            active_ok, block_detail = _check_execution_active()
            if not active_ok:
                return {
                    "elapsed_active_ms": _elapsed_ms(),
                    "run_status": "failed",
                    "error_code": "RUN_REVOKED_OR_CANCELLED",
                    "error_detail": block_detail or "Work execution cancelled or employee paused.",
                    "pending_tool_calls": [],
                }
            if state["steps_used"] >= state["max_steps"]:
                return {
                    "run_status": "failed",
                    "error_code": "BUDGET_EXHAUSTED",
                    "error_detail": f"Max steps ({state['max_steps']}) reached.",
                    "pending_tool_calls": [],
                }
            tokens_used = int(state.get("tokens_used", 0))
            remaining_tokens = int(state["max_tokens"]) - tokens_used
            if remaining_tokens <= 0:
                return {
                    "elapsed_active_ms": _elapsed_ms(),
                    "run_status": "failed",
                    "error_code": "BUDGET_EXHAUSTED",
                    "error_detail": f"Token budget ({state['max_tokens']}) exhausted.",
                    "pending_tool_calls": [],
                }
            elapsed = _elapsed_ms()
            remaining = state["timeout_seconds"] - (elapsed / 1000.0)
            if remaining <= 0.25:
                return {
                    "elapsed_active_ms": elapsed,
                    "run_status": "failed",
                    "error_code": "BUDGET_EXHAUSTED",
                    "error_detail": "Execution time budget exhausted.",
                    "pending_tool_calls": [],
                }

            next_step = state["steps_used"] + 1
            msgs = _deserialize_msgs(state["messages"])
            try:
                resp = self._transport.complete_turn(
                    provider=state["model_provider"],
                    model=state["model_name"],
                    temperature=state["temperature"],
                    messages=msgs,
                    tools=all_tools,
                    timeout_seconds=remaining,
                    max_tokens=remaining_tokens,
                )
            except ModelRuntimeError as exc:
                return {
                    "steps_used": next_step,
                    "elapsed_active_ms": _elapsed_ms(),
                    "run_status": "failed",
                    "error_code": exc.code,
                    "error_detail": exc.detail,
                    "pending_tool_calls": [],
                }

            new_tokens_used = tokens_used + estimate_turn_tokens(msgs, resp)
            assistant_msg = ModelTurnMessage(
                role="assistant",
                content=resp.text or "",
                tool_calls=list(resp.tool_calls),
            )
            new_msgs = [*state["messages"], _serialize_msg(assistant_msg)]
            if resp.tool_calls:
                return {
                    "steps_used": next_step,
                    "tokens_used": new_tokens_used,
                    "elapsed_active_ms": _elapsed_ms(),
                    "messages": new_msgs,
                    "pending_tool_calls": [
                        {
                            "call_id": tc.call_id,
                            "tool_name": tc.tool_name,
                            "arguments": dict(tc.arguments),
                            "thought_signature": tc.thought_signature,
                            "has_provider_call_id": tc.has_provider_call_id,
                        }
                        for tc in resp.tool_calls
                    ],
                }

            summary = redact_secrets((resp.text or "").strip())
            if not summary:
                return {
                    "steps_used": next_step,
                    "tokens_used": new_tokens_used,
                    "elapsed_active_ms": _elapsed_ms(),
                    "run_status": "failed",
                    "error_code": "MALFORMED_MODEL_RESPONSE",
                    "error_detail": "Model returned empty text without tool calls.",
                    "pending_tool_calls": [],
                }
            return {
                "steps_used": next_step,
                "tokens_used": new_tokens_used,
                "elapsed_active_ms": _elapsed_ms(),
                "messages": new_msgs,
                "pending_tool_calls": [],
                "result_summary": summary[:1000],
                "run_status": "completed",
            }

        def execute_tools_node(state: WorkExecutionGraphState) -> dict[str, Any]:
            used = state["tool_calls_used"]
            new_msgs = list(state["messages"])
            receipts = list(state["tool_receipts"])
            seen_ids = {r["call_id"] for r in receipts}
            pending_calls = list(state["pending_tool_calls"])

            for idx, tc in enumerate(pending_calls):
                active_ok, block_detail = _check_execution_active()
                if not active_ok:
                    return {
                        "elapsed_active_ms": _elapsed_ms(),
                        "tool_calls_used": used,
                        "messages": new_msgs,
                        "tool_receipts": receipts,
                        "run_status": "failed",
                        "error_code": "RUN_REVOKED_OR_CANCELLED",
                        "error_detail": (
                            block_detail or "Work execution cancelled or employee paused."
                        ),
                        "pending_tool_calls": [],
                    }
                c_id = str(tc["call_id"])
                t_name = str(tc["tool_name"])
                args = dict(tc.get("arguments") or {})

                existing_inv = store.get_tool_invocation(run_id, c_id)
                if existing_inv and existing_inv.get("status") in {"succeeded", "denied"}:
                    cached_rec = existing_inv.get("receipt_json")
                    cached_res = existing_inv.get("result_json") or {}
                    if cached_rec and c_id not in seen_ids:
                        receipts.append(cached_rec)
                        seen_ids.add(c_id)
                        used += 1
                    new_msgs.append(
                        _serialize_msg(
                            ModelTurnMessage(
                                role="tool",
                                content=json.dumps(cached_res, default=str),
                                tool_call_id=c_id,
                                tool_name=t_name,
                            )
                        )
                    )
                    continue

                if used >= state["max_tool_calls"]:
                    return {
                        "tool_calls_used": used,
                        "messages": new_msgs,
                        "tool_receipts": receipts,
                        "run_status": "failed",
                        "error_code": "BUDGET_EXHAUSTED",
                        "error_detail": f"Tool budget ({state['max_tool_calls']}) exceeded.",
                        "pending_tool_calls": [],
                    }

                is_read_only = t_name in PHASE2_READ_TOOLS
                if (
                    existing_inv
                    and existing_inv.get("status") == "started"
                    and not existing_inv.get("is_read_only", True)
                ):
                    store.record_tool_invocation(run_id, c_id, t_name, False, "uncertain")
                    return {
                        "tool_calls_used": used,
                        "messages": new_msgs,
                        "tool_receipts": receipts,
                        "run_status": "failed",
                        "error_code": "UNCERTAIN_WRITE_INTERRUPTED",
                        "error_detail": (
                            f"Non-idempotent action '{t_name}' was interrupted mid-execution; "
                            "halted to prevent duplicate side effects."
                        ),
                        "pending_tool_calls": [],
                    }

                if is_read_only:
                    store.record_tool_invocation(run_id, c_id, t_name, True, "started")
                    outcome = self._tool_executor.execute_gated_call(tool_ctx, t_name, args)
                    used += 1
                    rec = {
                        "call_id": c_id,
                        "tool_name": t_name,
                        "allowed": outcome.allowed,
                        "policy_outcome": outcome.policy_outcome,
                        "summary": outcome.safe_summary,
                        "output_preview": outcome.result_payload,
                    }
                    store.record_tool_invocation(
                        run_id,
                        c_id,
                        t_name,
                        True,
                        "succeeded" if outcome.allowed else "denied",
                        receipt_json=rec,
                        result_json=outcome.result_payload,
                    )
                    receipts.append(rec)
                    new_msgs.append(
                        _serialize_msg(
                            ModelTurnMessage(
                                role="tool",
                                content=json.dumps(outcome.result_payload, default=str),
                                tool_call_id=c_id,
                                tool_name=t_name,
                            )
                        )
                    )
                    continue

                if t_name in PHASE6_PROPOSE_TOOLS:
                    store.record_tool_invocation(run_id, c_id, t_name, False, "started")
                    outcome = self._tool_executor.execute_gated_call(tool_ctx, t_name, args)
                    used += 1
                    rec = {
                        "call_id": c_id,
                        "tool_name": t_name,
                        "allowed": outcome.allowed,
                        "policy_outcome": outcome.policy_outcome,
                        "summary": outcome.safe_summary,
                        "output_preview": outcome.result_payload,
                    }
                    store.record_tool_invocation(
                        run_id,
                        c_id,
                        t_name,
                        False,
                        "succeeded" if outcome.allowed else "denied",
                        receipt_json=rec,
                        result_json=outcome.result_payload,
                    )
                    receipts.append(rec)
                    new_msgs.append(
                        _serialize_msg(
                            ModelTurnMessage(
                                role="tool",
                                content=json.dumps(outcome.result_payload, default=str),
                                tool_call_id=c_id,
                                tool_name=t_name,
                            )
                        )
                    )
                    continue

                if t_name in PHASE4_OPERATIONAL_TOOLS:
                    store.record_tool_invocation(run_id, c_id, t_name, False, "started")
                    decision = evaluate_propose_action_policy(
                        tool_name=t_name,
                        tool_grant_mode=tool_ctx.granted_tools.get(t_name),
                        args=args,
                        grievance_status=state["grievance_status"],
                        is_sensitive=state["is_sensitive"],
                        identity_hiding=state["identity_hiding"],
                        auto_resolution_allowed=state["auto_resolution_allowed"],
                        escalation_policy=escalation_policy,
                    )
                    used += 1
                    if not decision.permitted:
                        err_payload = {
                            "allowed": False,
                            "error_code": decision.error_code,
                            "message": decision.reason,
                        }
                        rec = {
                            "call_id": c_id,
                            "tool_name": t_name,
                            "allowed": False,
                            "policy_outcome": "DENIED",
                            "summary": decision.reason,
                            "output_preview": err_payload,
                        }
                        store.record_tool_invocation(
                            run_id,
                            c_id,
                            t_name,
                            False,
                            "denied",
                            receipt_json=rec,
                            result_json=err_payload,
                        )
                        receipts.append(rec)
                        new_msgs.append(
                            _serialize_msg(
                                ModelTurnMessage(
                                    role="tool",
                                    content=json.dumps(err_payload, default=str),
                                    tool_call_id=c_id,
                                    tool_name=t_name,
                                )
                            )
                        )
                        continue

                    # Permitted proposal needing approval -> persist approval & pause
                    assert decision.action_type is not None
                    approval = self._repo.request_action_approval(
                        actor.user_id,
                        assignment_id=assignment_id,
                        work_item_id=claim.work_item.work_item.id,
                        run_id=run_id,
                        grievance_id=claim.grievance_id,
                        department_id=claim.department_id,
                        jurisdiction_id=claim.work_item.work_item.jurisdiction_id,
                        requesting_agent_id=claim.department_agent_id,
                        requesting_revision_id=claim.published_revision_id,
                        tool_name=t_name,
                        action_type=decision.action_type,
                        target_id=str(claim.grievance_id),
                        action_payload=args,
                        expected_case_version=claim.grievance_version,
                        scope_snapshot={
                            "department_id": str(claim.department_id),
                            "scope_mode": tool_ctx.scope_mode,
                            "jurisdiction_ids": [str(j) for j in tool_ctx.allowed_jurisdiction_ids],
                        },
                        rationale=str(
                            args.get("rationale")
                            or args.get("resolution_summary")
                            or decision.reason
                        ),
                        execution_idempotency_key=f"approval:{run_id}:{c_id}",
                        is_system_worker=is_system_worker,
                    )
                    pause_payload = {
                        "allowed": True,
                        "status": "PENDING_HUMAN_APPROVAL",
                        "approval_id": str(approval.id),
                        "action_type": approval.action_type,
                        "message": decision.reason,
                    }
                    rec = {
                        "call_id": c_id,
                        "tool_name": t_name,
                        "allowed": True,
                        "policy_outcome": "PENDING_APPROVAL",
                        "summary": f"Queued approval {approval.id} ({approval.action_type})",
                        "output_preview": pause_payload,
                    }
                    store.record_tool_invocation(
                        run_id,
                        c_id,
                        t_name,
                        False,
                        "succeeded",
                        receipt_json=rec,
                        result_json=pause_payload,
                    )
                    receipts.append(rec)
                    new_msgs.append(
                        _serialize_msg(
                            ModelTurnMessage(
                                role="tool",
                                content=json.dumps(pause_payload, default=str),
                                tool_call_id=c_id,
                                tool_name=t_name,
                            )
                        )
                    )
                    remaining_calls = pending_calls[idx + 1 :]
                    pause_suffix = (
                        f" {len(remaining_calls)} queued tool step(s) retained for resume."
                        if remaining_calls
                        else ""
                    )
                    return {
                        "elapsed_active_ms": _elapsed_ms(),
                        "tool_calls_used": used,
                        "messages": new_msgs,
                        "tool_receipts": receipts,
                        "pending_tool_calls": remaining_calls,
                        "result_summary": (
                            f"Paused awaiting human supervisor approval ({approval.action_type})."
                            f"{pause_suffix}"
                        ),
                        "run_status": "waiting_for_approval",
                    }

                # Unknown tool
                used += 1
                deny_payload = {
                    "allowed": False,
                    "error_code": "UNKNOWN_TOOL",
                    "message": f"Tool '{t_name}' is not available.",
                }
                new_msgs.append(
                    _serialize_msg(
                        ModelTurnMessage(
                            role="tool",
                            content=json.dumps(deny_payload),
                            tool_call_id=c_id,
                            tool_name=t_name,
                        )
                    )
                )

            return {
                "elapsed_active_ms": _elapsed_ms(),
                "tool_calls_used": used,
                "messages": new_msgs,
                "pending_tool_calls": [],
                "tool_receipts": receipts,
            }

        def route_next(state: WorkExecutionGraphState) -> str:
            if state["run_status"] != "running":
                return "end"
            if state["pending_tool_calls"]:
                return "tools"
            return "end"

        builder: StateGraph[WorkExecutionGraphState] = StateGraph(WorkExecutionGraphState)
        builder.add_node("call_model", call_model_node)
        builder.add_node("execute_tools", execute_tools_node)
        builder.add_edge(START, "call_model")
        builder.add_conditional_edges(
            "call_model",
            route_next,
            {"tools": "execute_tools", "end": END},
        )
        builder.add_conditional_edges(
            "execute_tools",
            route_next,
            {"tools": "call_model", "end": END},
        )
        # Note: when execute_tools stops on pause/error, route_next terminates cleanly
        # Rebuild clean graph edges explicitly handling model and end transitions
        graph = self._compile_work_graph(builder, run_id=run_id, store=store)

        system_prompt = (
            f"You are {cfg.get('employee_name', 'Department AI Employee')} for "
            f"{claim.source_department_id}. Complete the assigned department task using ONLY "
            "authorized tools. Never fabricate grievance facts or promise unauthorized closure. "
            "Sensitive grievances cannot be auto-closed and grievances cannot be rejected.\n"
            f"Instructions: {cfg.get('instructions', '')}"
        )
        objective = objective_override or (
            f"Process routed grievance {claim.work_item.tracking_ref or claim.grievance_id}. "
            f"Inspect live case facts via permitted tools, summarize key issues and SLA posture, "
            "and only propose allowed actions when clearly warranted."
        )
        init_msgs = [
            _serialize_msg(ModelTurnMessage(role="system", content=system_prompt)),
            _serialize_msg(ModelTurnMessage(role="user", content=objective)),
        ]
        init_state: WorkExecutionGraphState | None = (
            None
            if resume_from_checkpoint
            else {
                "work_item_id": str(claim.work_item.work_item.id),
                "run_id": str(run_id),
                "grievance_id": str(claim.grievance_id),
                "tracking_ref": str(claim.work_item.tracking_ref or claim.grievance_id),
                "grievance_status": claim.grievance_status,
                "grievance_version": claim.grievance_version,
                "is_sensitive": claim.is_sensitive,
                "identity_hiding": claim.identity_hiding,
                "auto_resolution_allowed": claim.auto_resolution_allowed,
                "model_provider": str(cfg.get("model_provider", "google_gemini")),
                "model_name": str(cfg.get("model_name", "gemini-3.5-flash-lite")),
                "temperature": float(cfg.get("temperature", 0.0)),
                "max_steps": max_steps,
                "max_tool_calls": max_tool_calls,
                "max_tokens": max_tokens,
                "tokens_used": 0,
                "timeout_seconds": timeout_seconds,
                "elapsed_active_ms": 0,
                "steps_used": 0,
                "tool_calls_used": 0,
                "messages": init_msgs,
                "pending_tool_calls": [],
                "tool_receipts": [],
                "result_summary": "",
                "run_status": "running",
                "error_code": None,
                "error_detail": None,
            }
        )
        graph_cfg = {
            "configurable": {"thread_id": f"work:{claim.work_item.work_item.id}:{run_id}"},
            "recursion_limit": max(8, (max_steps + 2) * 2),
        }
        if resume_from_checkpoint:
            snap = graph.get_state(graph_cfg)
            snap_vals = dict(getattr(snap, "values", None) or {})
            has_pending = bool(snap_vals.get("pending_tool_calls"))
            if snap_vals:
                patched_msgs: list[dict[str, Any]] | None = None
                orig_msgs = snap_vals.get("messages")
                if isinstance(orig_msgs, list):
                    patched_msgs = []
                    for msg_item in orig_msgs:
                        copied = dict(msg_item)
                        if (
                            copied.get("role") == "tool"
                            and isinstance(copied.get("content"), str)
                            and "PENDING_HUMAN_APPROVAL" in copied["content"]
                        ):
                            try:
                                parsed_tool = json.loads(copied["content"])
                                if (
                                    isinstance(parsed_tool, dict)
                                    and parsed_tool.get("status") == "PENDING_HUMAN_APPROVAL"
                                ):
                                    parsed_tool["status"] = "EXECUTED_AFTER_SUPERVISOR_APPROVAL"
                                    parsed_tool["message"] = (
                                        "Human supervisor approved and executed this action; "
                                        "continue remaining workflow steps."
                                    )
                                    copied["content"] = json.dumps(parsed_tool, default=str)
                            except json.JSONDecodeError:
                                pass
                        patched_msgs.append(copied)
                update_payload: dict[str, Any] = {
                    "run_status": "running",
                    "error_code": None,
                    "error_detail": None,
                }
                if patched_msgs is not None:
                    update_payload["messages"] = patched_msgs
                graph.update_state(
                    graph_cfg,
                    update_payload,
                    as_node="call_model" if has_pending else "execute_tools",
                )
        final_state = graph.invoke(init_state, config=graph_cfg)
        final_status = final_state["run_status"]
        if final_status == "running":
            final_status = "failed"

        remaining_pending = list(final_state.get("pending_tool_calls") or [])
        has_remaining_steps = final_status == "waiting_for_approval" and (
            bool(remaining_pending) or int(final_state["steps_used"]) < max_steps
        )
        return self._repo.finish_work_item_execution(
            actor.user_id,
            work_item_id=claim.work_item.work_item.id,
            run_id=run_id,
            status=final_status,
            result_summary=final_state.get("result_summary") or None,
            error_code=final_state.get("error_code"),
            error_detail=final_state.get("error_detail"),
            steps_used=int(final_state["steps_used"]),
            tool_calls_used=int(final_state["tool_calls_used"]),
            elapsed_active_ms=max(_elapsed_ms(), int(final_state.get("elapsed_active_ms", 0))),
            duration_ms=max(1, _elapsed_ms()),
            tool_receipts=list(final_state["tool_receipts"]),
            checkpoint_state={
                "work_item_id": str(claim.work_item.work_item.id),
                "run_id": str(run_id),
                "pinned_revision_id": str(claim.published_revision_id),
                "pinned_revision_number": claim.published_revision_number,
                "tokens_used": int(final_state.get("tokens_used", 0)),
                "has_remaining_steps": has_remaining_steps,
                "remaining_tool_call_count": len(remaining_pending),
                "pending_tool_calls": remaining_pending,
                "status": final_status,
            },
            is_system_worker=is_system_worker,
        )

    @staticmethod
    def _compile_work_graph(
        builder: StateGraph[WorkExecutionGraphState],
        *,
        run_id: UUID,
        store: Any,
    ) -> Any:
        # Rebuild clean graph edges so execute_tools stops cleanly on pause/error
        clean: StateGraph[WorkExecutionGraphState] = StateGraph(WorkExecutionGraphState)
        clean.add_node("call_model", builder.nodes["call_model"].runnable)
        clean.add_node("execute_tools", builder.nodes["execute_tools"].runnable)
        clean.add_edge(START, "call_model")

        def _after_model(state: WorkExecutionGraphState) -> str:
            if state["run_status"] != "running":
                return "end"
            return "tools" if state["pending_tool_calls"] else "end"

        def _after_tools(state: WorkExecutionGraphState) -> str:
            return "model" if state["run_status"] == "running" else "end"

        clean.add_conditional_edges(
            "call_model", _after_model, {"tools": "execute_tools", "end": END}
        )
        clean.add_conditional_edges(
            "execute_tools", _after_tools, {"model": "call_model", "end": END}
        )
        saver = DurableDepartmentCheckpointSaver(run_id=run_id, store=store)
        return clean.compile(checkpointer=saver)


def build_work_execution_service(
    settings: Settings | None = None,
) -> DepartmentWorkExecutionService:
    cfg = settings or get_settings()
    return DepartmentWorkExecutionService(
        repo=PostgresPhase4Repository(cfg),
        transport=HttpxDepartmentModelTransport(cfg),
        tool_executor=Phase2ToolExecutor(PostgresDepartmentCaseDataReader(cfg)),
        settings=cfg,
    )
