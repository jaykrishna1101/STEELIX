"""LangGraph-backed Phase 2 Department AI Employee execution runtime.

Verified against `langgraph==1.2.25` and `langgraph-checkpoint==4.3.2`.
Implements a durable LangGraph `BaseCheckpointSaver`, tool-invocation idempotency,
pinned revisions, bounded budgets, and restart recovery ported from OpenMausBot / Ylar
(`server/runtime/runtime.ts`, `server/drivers/agents-mcp.ts`) under Apache License 2.0
(Copyright 2026 Milind Soni and OpenMausBot contributors).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.checkpoint_store import (
    CheckpointSink,
    DepartmentAgentGraphState,
    DurableCheckpointStore,
    DurableDepartmentCheckpointSaver,
    RunExecutionResult,
    ToolExecutionReceipt,
    _deserialize_messages,
    _InProcessCheckpointStore,
    _serialize_message,
)
from app.features.department_ai.model_client import (
    DepartmentModelTransport,
    ModelRuntimeError,
    ModelTurnMessage,
    ToolSchemaSpec,
    estimate_turn_tokens,
)
from app.features.department_ai.tools import (
    PHASE2_READ_TOOLS,
    Phase2ToolExecutor,
    PinnedToolExecutionContext,
    list_permitted_tool_schemas,
)


def build_pinned_system_prompt(
    config_snapshot: dict[str, Any],
    *,
    permitted_tools: list[ToolSchemaSpec],
    attached_grievance_ref: str | None = None,
) -> str:
    emp_name = config_snapshot.get("employee_name", "Department AI Employee")
    dept_name = config_snapshot.get("department_name", "Department")
    dept_code = config_snapshot.get("source_department_id", "")
    purpose = config_snapshot.get("purpose", "")
    instructions = str(config_snapshot.get("instructions", "")).strip()
    scope_mode = config_snapshot.get("scope_mode", "department_all")
    jurs = config_snapshot.get("resolved_jurisdictions") or []
    jur_names = ", ".join(f"{j.get('name')} ({j.get('jurisdiction_code')})" for j in jurs)

    tool_lines = (
        "\n".join(f"- {t.name}: {t.description}" for t in permitted_tools)
        if permitted_tools
        else (
            "- None (answer only from general procedural guidance without claiming live case facts)"
        )
    )

    sections = [
        (
            f"You are {emp_name}, the authorized AI coordinator for {dept_name} ({dept_code}).\n"
            f"Purpose: {purpose}"
        ),
        (
            f"Scope Policy:\n"
            f"- Scope mode: {scope_mode}"
            + (f"\n- Authorized jurisdictions: {jur_names}" if jur_names else "")
            + "\n- Read-only inspection policy: use authorized tools for case review and "
            "read-only email lookup. Never send, reply to, or modify external emails, "
            "official case status, or assignments.\n"
            "- Only cite grievance facts actually returned by an authorized tool call in this "
            "conversation. Never fabricate case status, deadlines, or unseen records.\n"
            "- If a grievance lookup fails or is denied for scope/permission reasons, state "
            "that limitation clearly."
        ),
        f"Permitted Tools:\n{tool_lines}",
    ]
    if attached_grievance_ref:
        sections.append(
            "Context Attachment:\nThe officer attached grievance reference "
            f"'{attached_grievance_ref}'. "
            "Use an authorized case tool if you need its live details."
        )
    if instructions:
        sections.append(f"Published Department Instructions:\n{instructions}")
    return "\n\n".join(sections)


class DepartmentEmployeeGraphRunner:
    """Executes or resumes one officer turn using LangGraph StateGraph + durable checkpoints."""

    def __init__(
        self,
        transport: DepartmentModelTransport,
        tool_executor: Phase2ToolExecutor,
    ) -> None:
        self._transport = transport
        self._tool_executor = tool_executor

    def _compile_and_execute(
        self,
        *,
        thread_id: UUID,
        run_id: UUID,
        published_revision_id: UUID,
        published_revision_number: int,
        config_snapshot: dict[str, Any],
        tool_context: PinnedToolExecutionContext,
        checkpoint_store: DurableCheckpointStore | None,
        initial_state: DepartmentAgentGraphState | None,
        base_elapsed_ms: int = 0,
        authorize_scope: Callable[[], PinnedToolExecutionContext] | None = None,
        on_event: CheckpointSink | None = None,
    ) -> RunExecutionResult:
        segment_started_mono = time.monotonic()
        active_store = checkpoint_store or _InProcessCheckpointStore()
        permitted_tools = list_permitted_tool_schemas(tool_context)

        def _current_elapsed_ms() -> int:
            return base_elapsed_ms + max(0, int((time.monotonic() - segment_started_mono) * 1000))

        def _emit(
            event_type: str,
            payload: dict[str, Any],
            checkpoint_payload: dict[str, Any] | None = None,
            steps: int | None = None,
            tools: int | None = None,
        ) -> None:
            if on_event is not None:
                on_event(
                    event_type,
                    payload,
                    checkpoint_payload or {},
                    steps or 0,
                    tools or 0,
                )

        def call_model_node(state: DepartmentAgentGraphState) -> dict[str, Any]:
            if authorize_scope is not None:
                refreshed_ctx = authorize_scope()
                if refreshed_ctx.employee_status != "active":
                    return {
                        "elapsed_active_ms": _current_elapsed_ms(),
                        "run_status": "failed",
                        "error_code": "RUN_REVOKED_OR_PAUSED",
                        "error_detail": "Department AI employee is paused or no longer active.",
                        "pending_tool_calls": [],
                    }
            elapsed_ms = _current_elapsed_ms()
            remaining_budget = state["timeout_seconds"] - (elapsed_ms / 1000.0)
            if remaining_budget <= 0.2:
                return {
                    "elapsed_active_ms": elapsed_ms,
                    "run_status": "failed",
                    "error_code": "BUDGET_EXHAUSTED",
                    "error_detail": (
                        f"Run duration budget ({state['timeout_seconds']:.0f}s) exhausted."
                    ),
                    "pending_tool_calls": [],
                }
            if state["steps_used"] >= state["max_steps"]:
                return {
                    "elapsed_active_ms": elapsed_ms,
                    "run_status": "failed",
                    "error_code": "BUDGET_EXHAUSTED",
                    "error_detail": (
                        f"Maximum steps per run ({state['max_steps']}) reached before completion."
                    ),
                    "pending_tool_calls": [],
                }
            tokens_used = int(state.get("tokens_used", 0))
            remaining_tokens = int(state["max_tokens"]) - tokens_used
            if remaining_tokens <= 0:
                return {
                    "elapsed_active_ms": elapsed_ms,
                    "run_status": "failed",
                    "error_code": "BUDGET_EXHAUSTED",
                    "error_detail": (
                        f"Token budget ({state['max_tokens']}) exhausted before completion."
                    ),
                    "pending_tool_calls": [],
                }

            next_step = state["steps_used"] + 1
            msgs = _deserialize_messages(state["messages"])
            try:
                resp = self._transport.complete_turn(
                    provider=state["model_provider"],
                    model=state["model_name"],
                    temperature=state["temperature"],
                    messages=msgs,
                    tools=permitted_tools,
                    timeout_seconds=remaining_budget,
                    max_tokens=remaining_tokens,
                )
            except ModelRuntimeError as exc:
                elapsed_after = _current_elapsed_ms()
                _emit(
                    "department_ai.model_failed",
                    {"step": next_step, "error_code": exc.code},
                    steps=next_step,
                    tools=state["tool_calls_used"],
                )
                return {
                    "steps_used": next_step,
                    "elapsed_active_ms": elapsed_after,
                    "run_status": "failed",
                    "error_code": exc.code,
                    "error_detail": exc.detail,
                    "pending_tool_calls": [],
                }

            elapsed_after = _current_elapsed_ms()
            new_tokens_used = tokens_used + estimate_turn_tokens(msgs, resp)
            assistant_msg = ModelTurnMessage(
                role="assistant",
                content=resp.text or "",
                tool_calls=list(resp.tool_calls),
            )
            updated_messages = [*state["messages"], _serialize_message(assistant_msg)]

            if resp.tool_calls:
                _emit(
                    "department_ai.model_requested_tools",
                    {
                        "step": next_step,
                        "tool_names": [tc.tool_name for tc in resp.tool_calls],
                    },
                    steps=next_step,
                    tools=state["tool_calls_used"],
                )
                return {
                    "steps_used": next_step,
                    "tokens_used": new_tokens_used,
                    "elapsed_active_ms": elapsed_after,
                    "messages": updated_messages,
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

            final_text = redact_secrets((resp.text or "").strip())
            if not final_text:
                return {
                    "steps_used": next_step,
                    "tokens_used": new_tokens_used,
                    "elapsed_active_ms": elapsed_after,
                    "run_status": "failed",
                    "error_code": "MALFORMED_MODEL_RESPONSE",
                    "error_detail": "Model finished without generating text or tool calls.",
                    "pending_tool_calls": [],
                }
            return {
                "steps_used": next_step,
                "tokens_used": new_tokens_used,
                "elapsed_active_ms": elapsed_after,
                "messages": updated_messages,
                "pending_tool_calls": [],
                "final_answer": final_text,
                "run_status": "waiting_for_input" if resp.needs_user_input else "completed",
            }

        def execute_tools_node(state: DepartmentAgentGraphState) -> dict[str, Any]:
            pending = state["pending_tool_calls"]
            used = state["tool_calls_used"]
            new_messages = list(state["messages"])
            receipts = list(state["tool_receipts"])
            seen_call_ids = {r["call_id"] for r in receipts}

            for tc in pending:
                t_name = str(tc["tool_name"])
                c_id = str(tc["call_id"])
                args = dict(tc.get("arguments") or {})

                existing_inv = active_store.get_tool_invocation(run_id, c_id)
                if existing_inv and existing_inv.get("status") in {"succeeded", "denied"}:
                    cached_receipt = existing_inv.get("receipt_json")
                    cached_result = existing_inv.get("result_json") or {}
                    if cached_receipt and c_id not in seen_call_ids:
                        receipts.append(cached_receipt)
                        seen_call_ids.add(c_id)
                        used += 1
                    new_messages.append(
                        _serialize_message(
                            ModelTurnMessage(
                                role="tool",
                                content=json.dumps(cached_result, ensure_ascii=False, default=str),
                                tool_call_id=c_id,
                                tool_name=t_name,
                            )
                        )
                    )
                    continue

                if used >= state["max_tool_calls"]:
                    return {
                        "elapsed_active_ms": _current_elapsed_ms(),
                        "tool_calls_used": used,
                        "messages": new_messages,
                        "tool_receipts": receipts,
                        "run_status": "failed",
                        "error_code": "BUDGET_EXHAUSTED",
                        "error_detail": (f"Tool call budget ({state['max_tool_calls']}) exceeded."),
                        "pending_tool_calls": [],
                    }

                is_read_only = t_name in PHASE2_READ_TOOLS
                if (
                    existing_inv
                    and existing_inv.get("status") == "started"
                    and not existing_inv.get("is_read_only", True)
                ):
                    active_store.record_tool_invocation(
                        run_id,
                        c_id,
                        t_name,
                        False,
                        "uncertain",
                    )
                    return {
                        "elapsed_active_ms": _current_elapsed_ms(),
                        "tool_calls_used": used,
                        "messages": new_messages,
                        "tool_receipts": receipts,
                        "run_status": "failed",
                        "error_code": "UNCERTAIN_WRITE_INTERRUPTED",
                        "error_detail": (
                            f"Non-idempotent tool '{t_name}' was interrupted mid-execution."
                        ),
                        "pending_tool_calls": [],
                    }

                current_ctx = authorize_scope() if authorize_scope is not None else tool_context
                if current_ctx.employee_status != "active":
                    return {
                        "elapsed_active_ms": _current_elapsed_ms(),
                        "tool_calls_used": used,
                        "messages": new_messages,
                        "tool_receipts": receipts,
                        "run_status": "failed",
                        "error_code": "RUN_REVOKED_OR_PAUSED",
                        "error_detail": "Department AI employee paused or revoked mid-execution.",
                        "pending_tool_calls": [],
                    }
                active_store.record_tool_invocation(run_id, c_id, t_name, is_read_only, "started")
                outcome = self._tool_executor.execute_gated_call(current_ctx, t_name, args)
                used += 1

                sanitized_args = {k: redact_secrets(str(v))[:160] for k, v in args.items()}
                receipt: ToolExecutionReceipt = {
                    "call_id": c_id,
                    "tool_name": t_name,
                    "arguments_preview": sanitized_args,
                    "allowed": outcome.allowed,
                    "policy_outcome": outcome.policy_outcome,
                    "summary": outcome.safe_summary,
                    "output_preview": outcome.result_payload,
                }
                active_store.record_tool_invocation(
                    run_id,
                    c_id,
                    t_name,
                    is_read_only,
                    "succeeded" if outcome.allowed else "denied",
                    receipt_json=dict(receipt),
                    result_json=dict(outcome.result_payload),
                )
                receipts.append(receipt)
                seen_call_ids.add(c_id)
                _emit(
                    "department_ai.tool_executed"
                    if outcome.allowed
                    else "department_ai.tool_denied",
                    {
                        "tool_name": t_name,
                        "policy_outcome": outcome.policy_outcome,
                        "summary": outcome.safe_summary,
                        "grievance_id": str(outcome.grievance_id) if outcome.grievance_id else None,
                    },
                    steps=state["steps_used"],
                    tools=used,
                )
                tool_msg = ModelTurnMessage(
                    role="tool",
                    content=json.dumps(outcome.result_payload, ensure_ascii=False, default=str),
                    tool_call_id=c_id,
                    tool_name=t_name,
                )
                new_messages.append(_serialize_message(tool_msg))

            return {
                "elapsed_active_ms": _current_elapsed_ms(),
                "tool_calls_used": used,
                "messages": new_messages,
                "pending_tool_calls": [],
                "tool_receipts": receipts,
            }

        def route_after_model(state: DepartmentAgentGraphState) -> str:
            if state["run_status"] != "running":
                return "end"
            if state["pending_tool_calls"]:
                return "tools"
            return "end"

        builder: StateGraph[DepartmentAgentGraphState] = StateGraph(DepartmentAgentGraphState)
        builder.add_node("call_model", call_model_node)
        builder.add_node("execute_tools", execute_tools_node)
        builder.add_edge(START, "call_model")
        builder.add_conditional_edges(
            "call_model",
            route_after_model,
            {"tools": "execute_tools", "end": END},
        )
        builder.add_edge("execute_tools", "call_model")

        saver = DurableDepartmentCheckpointSaver(
            run_id=run_id,
            store=active_store,
            on_checkpoint=on_event,
        )
        graph = builder.compile(checkpointer=saver)
        max_steps = max(
            1,
            min(
                int((config_snapshot.get("operational_limits") or {}).get("max_steps_per_run", 8)),
                25,
            ),
        )
        cfg = {
            "configurable": {"thread_id": f"{thread_id}:{run_id}"},
            "recursion_limit": max(8, (max_steps + 2) * 2),
        }

        if initial_state is None:
            saved_tuple = saver.get_tuple(cfg)
            if saved_tuple is None:
                raise RuntimeError("No durable LangGraph checkpoint found to resume run.")
            saved_elapsed = int(
                (saved_tuple.checkpoint["channel_values"] or {}).get("elapsed_active_ms", 0)
            )
            base_elapsed_ms = max(base_elapsed_ms, saved_elapsed)

        final_state = graph.invoke(initial_state, config=cfg)
        elapsed_total_ms = max(_current_elapsed_ms(), int(final_state.get("elapsed_active_ms", 0)))
        segment_duration_ms = max(1, int((time.monotonic() - segment_started_mono) * 1000))
        final_status = final_state["run_status"]
        if final_status == "running":
            final_status = "failed"
            error_code = final_state.get("error_code") or "EXECUTION_INCOMPLETE"
            error_detail = (
                final_state.get("error_detail") or "Agent graph ended without a final answer."
            )
        else:
            error_code = final_state.get("error_code")
            error_detail = final_state.get("error_detail")

        checkpoint_snapshot = {
            "thread_id": str(thread_id),
            "run_id": str(run_id),
            "pinned_revision_id": str(published_revision_id),
            "pinned_revision_number": published_revision_number,
            "steps_used": int(final_state["steps_used"]),
            "tool_calls_used": int(final_state["tool_calls_used"]),
            "tokens_used": int(final_state.get("tokens_used", 0)),
            "elapsed_active_ms": elapsed_total_ms,
            "status": final_status,
            "error_code": error_code,
        }
        return RunExecutionResult(
            status=final_status,  # type: ignore[arg-type]
            assistant_text=final_state["final_answer"] or None,
            steps_used=int(final_state["steps_used"]),
            tool_calls_used=int(final_state["tool_calls_used"]),
            duration_ms=max(segment_duration_ms, elapsed_total_ms),
            elapsed_active_ms=elapsed_total_ms,
            error_code=error_code,
            error_detail=error_detail,
            tool_receipts=list(final_state["tool_receipts"]),
            checkpoint_state=checkpoint_snapshot,
        )

    def run_turn(
        self,
        *,
        thread_id: UUID,
        run_id: UUID,
        published_revision_id: UUID,
        published_revision_number: int,
        config_snapshot: dict[str, Any],
        tool_context: PinnedToolExecutionContext,
        prior_messages: list[ModelTurnMessage],
        user_message: str,
        attached_grievance_ref: str | None = None,
        checkpoint_store: DurableCheckpointStore | None = None,
        authorize_scope: Callable[[], PinnedToolExecutionContext] | None = None,
        on_event: CheckpointSink | None = None,
    ) -> RunExecutionResult:
        limits = config_snapshot.get("operational_limits") or {}
        max_steps = max(1, min(int(limits.get("max_steps_per_run", 8)), 25))
        max_tool_calls = max(1, min(int(limits.get("max_tool_calls_per_run", 12)), 50))
        max_tokens = max(256, min(int(limits.get("max_tokens_per_run", 4096)), 64000))
        timeout_seconds = max(2.0, min(float(limits.get("timeout_seconds", 45)), 300.0))

        permitted_tools = list_permitted_tool_schemas(tool_context)
        system_prompt = build_pinned_system_prompt(
            config_snapshot,
            permitted_tools=permitted_tools,
            attached_grievance_ref=attached_grievance_ref,
        )
        initial_messages: list[dict[str, Any]] = [
            _serialize_message(ModelTurnMessage(role="system", content=system_prompt)),
            *[_serialize_message(m) for m in prior_messages[-12:]],
            _serialize_message(ModelTurnMessage(role="user", content=user_message)),
        ]
        init_state: DepartmentAgentGraphState = {
            "thread_id": str(thread_id),
            "run_id": str(run_id),
            "pinned_revision_id": str(published_revision_id),
            "pinned_revision_number": published_revision_number,
            "model_provider": str(config_snapshot.get("model_provider", "google_gemini")),
            "model_name": str(config_snapshot.get("model_name", "gemini-2.5-flash")),
            "temperature": float(config_snapshot.get("temperature", 0.2)),
            "max_steps": max_steps,
            "max_tool_calls": max_tool_calls,
            "max_tokens": max_tokens,
            "tokens_used": 0,
            "timeout_seconds": timeout_seconds,
            "elapsed_active_ms": 0,
            "steps_used": 0,
            "tool_calls_used": 0,
            "messages": initial_messages,
            "pending_tool_calls": [],
            "tool_receipts": [],
            "final_answer": "",
            "run_status": "running",
            "error_code": None,
            "error_detail": None,
        }
        return self._compile_and_execute(
            thread_id=thread_id,
            run_id=run_id,
            published_revision_id=published_revision_id,
            published_revision_number=published_revision_number,
            config_snapshot=config_snapshot,
            tool_context=tool_context,
            checkpoint_store=checkpoint_store,
            initial_state=init_state,
            base_elapsed_ms=0,
            authorize_scope=authorize_scope,
            on_event=on_event,
        )

    def resume_run(
        self,
        *,
        thread_id: UUID,
        run_id: UUID,
        published_revision_id: UUID,
        published_revision_number: int,
        config_snapshot: dict[str, Any],
        tool_context: PinnedToolExecutionContext,
        checkpoint_store: DurableCheckpointStore,
        elapsed_active_ms: int = 0,
        authorize_scope: Callable[[], PinnedToolExecutionContext] | None = None,
        on_event: CheckpointSink | None = None,
    ) -> RunExecutionResult:
        """Resume an interrupted run strictly from its persisted LangGraph checkpoint."""
        return self._compile_and_execute(
            thread_id=thread_id,
            run_id=run_id,
            published_revision_id=published_revision_id,
            published_revision_number=published_revision_number,
            config_snapshot=config_snapshot,
            tool_context=tool_context,
            checkpoint_store=checkpoint_store,
            initial_state=None,
            base_elapsed_ms=elapsed_active_ms,
            authorize_scope=authorize_scope,
            on_event=on_event,
        )


__all__ = [
    "CheckpointSink",
    "DepartmentAgentGraphState",
    "DepartmentEmployeeGraphRunner",
    "DurableCheckpointStore",
    "DurableDepartmentCheckpointSaver",
    "RunExecutionResult",
    "ToolExecutionReceipt",
    "_InProcessCheckpointStore",
    "_deserialize_messages",
    "_serialize_message",
    "build_pinned_system_prompt",
]
