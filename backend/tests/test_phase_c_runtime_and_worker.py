"""Phase C end-to-end verification tests for budgets, worker, approvals, and fencing."""

from __future__ import annotations

import contextlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.features.department_ai.action_policy_and_execution import (
    ClaimedWorkItemExecution,
    compute_action_digest,
    sanitize_action_payload,
)
from app.features.department_ai.agent_runtime import (
    DepartmentEmployeeGraphRunner,
    _InProcessCheckpointStore,
)
from app.features.department_ai.approval_service import AiApprovalService
from app.features.department_ai.classification_schemas import DepartmentWorkItemRecord
from app.features.department_ai.model_client import (
    HttpxDepartmentModelTransport,
    ModelToolCall,
    ModelTurnMessage,
    ModelTurnResponse,
    ToolSchemaSpec,
)
from app.features.department_ai.operations_repository import PostgresOperationsRepository
from app.features.department_ai.phase4_repository import PostgresPhase4Repository
from app.features.department_ai.phase4_schemas import (
    ApprovalDecisionRequest,
    DepartmentWorkExecutionRecord,
)
from app.features.department_ai.tools import Phase2ToolExecutor, PinnedToolExecutionContext
from app.features.department_ai.work_execution_service import DepartmentWorkExecutionService
from app.jobs.workflow_worker import (
    ClaimedWorkflowJob,
    PostgresWorkflowWorker,
    WorkflowJobExecutionError,
)


class _FakeResult:
    def __init__(self, one: Any = None, many: list[Any] | None = None) -> None:
        self._one = one
        self._many = many if many is not None else []

    def fetchone(self) -> Any:
        return self._one

    def fetchall(self) -> list[Any]:
        return list(self._many)


class _ScriptedConn:
    def __init__(self, results: list[_FakeResult] | None = None) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self._results = list(results or [])

    def cursor(self) -> Any:
        outer = self

        class _Cur:
            def __enter__(self) -> _Cur:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
                self._res = outer.execute(sql, params)

            def fetchone(self) -> Any:
                return self._res.fetchone()

        return _Cur()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakeResult:
        self.calls.append((sql, params))
        if self._results:
            return self._results.pop(0)
        return _FakeResult()


def test_model_client_extracts_provider_token_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = HttpxDepartmentModelTransport(
        Settings(
            gemini_api_key="test-key",
            openai_api_key="test-key",
            anthropic_api_key="test-key",
        )
    )
    msgs = [ModelTurnMessage(role="user", content="Check status")]

    monkeypatch.setattr(
        transport,
        "_post_json",
        lambda *_a, **_kw: {
            "candidates": [{"content": {"parts": [{"text": "Done"}]}, "finishReason": "STOP"}],
            "usageMetadata": {
                "promptTokenCount": 42,
                "candidatesTokenCount": 18,
                "totalTokenCount": 60,
            },
        },
    )
    gem = transport.complete_turn(
        provider="google_gemini",
        model="gemini-2.5-flash",
        temperature=0.0,
        messages=msgs,
        tools=[],
        timeout_seconds=10.0,
        max_tokens=500,
    )
    assert (gem.prompt_tokens, gem.completion_tokens, gem.total_tokens) == (42, 18, 60)

    monkeypatch.setattr(
        transport,
        "_post_json",
        lambda *_a, **_kw: {
            "choices": [{"message": {"content": "Done"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
        },
    )
    oai = transport.complete_turn(
        provider="openai_compatible",
        model="gpt-4o-mini",
        temperature=0.0,
        messages=msgs,
        tools=[],
        timeout_seconds=10.0,
        max_tokens=500,
    )
    assert (oai.prompt_tokens, oai.completion_tokens, oai.total_tokens) == (30, 12, 42)

    monkeypatch.setattr(
        transport,
        "_post_json",
        lambda *_a, **_kw: {
            "content": [{"type": "text", "text": "Done"}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 25, "output_tokens": 15},
        },
    )
    ant = transport.complete_turn(
        provider="anthropic",
        model="claude-3-5-sonnet",
        temperature=0.0,
        messages=msgs,
        tools=[],
        timeout_seconds=10.0,
        max_tokens=500,
    )
    assert (ant.prompt_tokens, ant.completion_tokens, ant.total_tokens) == (25, 15, 40)


def test_agent_runtime_enforces_cumulative_token_budget_and_pause_check() -> None:
    recorded_max_tokens: list[int] = []

    class _TokenCountingTransport:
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
            recorded_max_tokens.append(max_tokens)
            return ModelTurnResponse(
                text=None,
                tool_calls=[
                    ModelToolCall(
                        call_id=f"c-{len(recorded_max_tokens)}",
                        tool_name="sop.retrieve",
                        arguments={"topic": "roads"},
                    )
                ],
                total_tokens=160,
            )

    class _Reader:
        def get_department_sops(self, _ctx: Any, _topic: str | None) -> list[dict[str, Any]]:
            return [{"title": "Road SOP"}]

    runtime = DepartmentEmployeeGraphRunner(
        transport=_TokenCountingTransport(),  # type: ignore[arg-type]
        tool_executor=Phase2ToolExecutor(_Reader()),  # type: ignore[arg-type]
    )
    ctx = PinnedToolExecutionContext(
        actor_user_id=uuid.uuid4(),
        department_id=uuid.uuid4(),
        source_department_id="PWD-ROADS",
        scope_mode="department_all",
        allowed_jurisdiction_ids=(),
        employee_status="active",
        granted_tools={"sop.retrieve": "allow"},
        tool_scope_patterns={},
    )
    result = runtime.run_turn(
        thread_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        published_revision_id=uuid.uuid4(),
        published_revision_number=1,
        config_snapshot={
            "model_provider": "google_gemini",
            "model_name": "gemini-2.5-flash",
            "operational_limits": {
                "max_steps_per_run": 8,
                "max_tool_calls_per_run": 8,
                "max_tokens_per_run": 300,
                "timeout_seconds": 30,
            },
        },
        tool_context=ctx,
        prior_messages=[],
        user_message="Check roads SOP repeatedly",
        checkpoint_store=_InProcessCheckpointStore(),
    )
    # Step 1 gets full 300 remaining -> consumes 160; step 2 gets 140 remaining -> consumes 160;
    # Step 3 sees remaining <= 0 (-20) BEFORE calling model -> halts BUDGET_EXHAUSTED!
    assert recorded_max_tokens == [300, 140]
    assert result.status == "failed"
    assert result.error_code == "BUDGET_EXHAUSTED"
    assert result.checkpoint_state["tokens_used"] == 320

    # Also verify mid-run revoke/pause stops cleanly
    paused_ctx = PinnedToolExecutionContext(**{**ctx.__dict__, "employee_status": "paused"})
    revoked = runtime.run_turn(
        thread_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        published_revision_id=uuid.uuid4(),
        published_revision_number=1,
        config_snapshot={
            "model_provider": "google_gemini",
            "model_name": "gemini-2.5-flash",
            "operational_limits": {"max_tokens_per_run": 500},
        },
        tool_context=ctx,
        prior_messages=[],
        user_message="Should halt when paused",
        checkpoint_store=_InProcessCheckpointStore(),
        authorize_scope=lambda: paused_ctx,
    )
    assert revoked.status == "failed"
    assert revoked.error_code == "RUN_REVOKED_OR_PAUSED"


def test_work_execution_enforces_token_budget_and_mid_run_cancel_gate() -> None:
    wi_id = uuid.uuid4()
    run_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    now = datetime.now(UTC)
    wi_rec = DepartmentWorkExecutionRecord(
        work_item=DepartmentWorkItemRecord(
            id=wi_id,
            grievance_id=g_id,
            department_id=dept_id,
            workflow_run_id=uuid.uuid4(),
            priority="HIGH",
            status="QUEUED_FOR_EMPLOYEE",
            safe_summary="Test work item",
            created_at=now,
            updated_at=now,
        ),
        tracking_ref="LS-2026-TOKEN",
    )
    active_flag = [True]
    recorded_max_tokens: list[int] = []
    finished_status: list[str] = []

    class _MockRepo:
        def claim_work_item_execution(
            self,
            actor_user_id: uuid.UUID,
            _wi: uuid.UUID,
            *,
            idempotency_key: str,
            force_retry: bool = False,
            is_system_worker: bool = False,
        ) -> ClaimedWorkItemExecution:
            assert is_system_worker is True
            return ClaimedWorkItemExecution(
                claimed=True,
                block_reason=None,
                work_item=wi_rec,
                grievance_id=g_id,
                grievance_version=1,
                grievance_status="ASSIGNED",
                is_sensitive=False,
                identity_hiding=False,
                auto_resolution_allowed=True,
                department_id=dept_id,
                source_department_id="PWD-ROADS",
                employee_run_id=run_id,
                department_agent_id=uuid.uuid4(),
                published_revision_id=uuid.uuid4(),
                published_revision_number=1,
                workflow_run_id=wi_rec.work_item.workflow_run_id,
                workflow_job_id=uuid.uuid4(),
                correlation_id=uuid.uuid4(),
                config_snapshot={
                    "model_provider": "google_gemini",
                    "model_name": "gemini-2.5-flash",
                    "operational_limits": {
                        "max_steps_per_run": 6,
                        "max_tool_calls_per_run": 6,
                        "max_tokens_per_run": 550,
                        "timeout_seconds": 30,
                    },
                },
                tool_context=PinnedToolExecutionContext(
                    actor_user_id=actor_user_id,
                    department_id=dept_id,
                    source_department_id="PWD-ROADS",
                    scope_mode="department_all",
                    allowed_jurisdiction_ids=(),
                    employee_status="active",
                    granted_tools={"sop.retrieve": "allow"},
                    tool_scope_patterns={},
                    is_system_worker=True,
                ),
                checkpoint_store=_InProcessCheckpointStore(),
            )

        def is_work_execution_active(
            self,
            _actor: uuid.UUID,
            *,
            work_item_id: uuid.UUID,
            run_id: uuid.UUID,
            is_system_worker: bool = False,
        ) -> tuple[bool, str | None]:
            if not active_flag[0]:
                return False, "Cancelled by operator."
            return True, None

        def finish_work_item_execution(
            self,
            _actor: uuid.UUID,
            *,
            status: str,
            error_code: str | None,
            checkpoint_state: dict[str, Any],
            **_kwargs: Any,
        ) -> DepartmentWorkExecutionRecord:
            finished_status.append(f"{status}:{error_code}:{checkpoint_state.get('tokens_used')}")
            wi_rec.work_item.status = "FAILED" if status == "failed" else "COMPLETED"  # type: ignore[assignment]
            wi_rec.error_code = error_code
            return wi_rec

    class _CancelMidRunTransport:
        def complete_turn(self, *, max_tokens: int, **_kwargs: Any) -> ModelTurnResponse:
            recorded_max_tokens.append(max_tokens)
            # Trigger cancellation right before the requested tool executes
            active_flag[0] = False
            return ModelTurnResponse(
                text=None,
                tool_calls=[
                    ModelToolCall(
                        call_id="tool-before-cancel",
                        tool_name="sop.retrieve",
                        arguments={"topic": "roads"},
                    )
                ],
                total_tokens=200,
            )

    tool_exec = MagicMock()
    svc = DepartmentWorkExecutionService(
        repo=_MockRepo(),  # type: ignore[arg-type]
        transport=_CancelMidRunTransport(),  # type: ignore[arg-type]
        tool_executor=tool_exec,
    )
    out = svc.execute_work_item(
        AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@loksuno.in"),
        wi_id,
        is_system_worker=True,
    )
    assert out.error_code == "RUN_REVOKED_OR_CANCELLED"
    assert recorded_max_tokens == [550]
    tool_exec.execute_gated_call.assert_not_called()

    # Now re-run with active=True and consume token budget across steps
    active_flag[0] = True
    recorded_max_tokens.clear()

    class _BudgetDrainTransport:
        def complete_turn(self, *, max_tokens: int, **_kwargs: Any) -> ModelTurnResponse:
            recorded_max_tokens.append(max_tokens)
            return ModelTurnResponse(
                text=None,
                tool_calls=[
                    ModelToolCall(
                        call_id=f"c-{len(recorded_max_tokens)}",
                        tool_name="sop.retrieve",
                        arguments={"topic": "roads"},
                    )
                ],
                total_tokens=300,
            )

    class _Reader:
        def get_department_sops(self, _ctx: Any, _topic: str | None) -> list[dict[str, Any]]:
            return [{"title": "SOP"}]

    svc2 = DepartmentWorkExecutionService(
        repo=_MockRepo(),  # type: ignore[arg-type]
        transport=_BudgetDrainTransport(),  # type: ignore[arg-type]
        tool_executor=Phase2ToolExecutor(_Reader()),  # type: ignore[arg-type]
    )
    out2 = svc2.execute_work_item(
        AuthenticatedCitizen(user_id=uuid.uuid4(), email="citizen@loksuno.in"),
        wi_id,
        is_system_worker=True,
    )
    assert out2.error_code == "BUDGET_EXHAUSTED"
    assert recorded_max_tokens == [550, 250]


def test_workflow_worker_claims_executes_retries_and_dead_letters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = PostgresWorkflowWorker(
        Settings(database_url="postgresql://user:pass@localhost:5432/loksuno"),
        worker_id="worker-unit-1",
        lease_seconds=90,
        max_attempts=3,
        base_backoff_seconds=10.0,
    )
    job_id = uuid.uuid4()
    g_id = uuid.uuid4()
    wf_id = uuid.uuid4()

    claim_conn = _ScriptedConn(
        [
            _FakeResult(
                one=(
                    job_id,
                    "classify_and_route_grievance",
                    g_id,
                    wf_id,
                    f"classify:{g_id}:v1",
                    1,
                    "worker-unit-1",
                    datetime.now(UTC) + timedelta(seconds=90),
                )
            )
        ]
    )
    monkeypatch.setattr(
        "app.jobs.workflow_worker.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(claim_conn),
    )
    claimed = worker.claim_next_job()
    assert claimed is not None
    assert "FOR UPDATE SKIP LOCKED" in claim_conn.calls[0][0]
    assert claimed.attempt_count == 1

    # Complete path respects active lease & completes atomically
    ran_classify = []
    worker._classification_runner = lambda j: ran_classify.append(j.id)
    exec_conn = _ScriptedConn(
        [
            _FakeResult(one=("LEASED", "worker-unit-1", 1, "RUNNING")),  # pre-check
            _FakeResult(one=("LEASED", "worker-unit-1", 1, "RUNNING")),  # complete pre-check
            _FakeResult(one=(job_id,)),  # UPDATE ... COMPLETED
        ]
    )
    monkeypatch.setattr(
        "app.jobs.workflow_worker.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(exec_conn),
    )
    assert worker.process_job(claimed) == "completed"
    assert ran_classify == [job_id]

    # Cancelled run skips overwriting state even if runner ran
    cancel_conn = _ScriptedConn(
        [
            _FakeResult(one=("CANCELLED", "worker-unit-1", 1, "CANCELLED")),
        ]
    )
    monkeypatch.setattr(
        "app.jobs.workflow_worker.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(cancel_conn),
    )
    assert worker.process_job(claimed) == "skipped"

    # Transient failure schedules backoff FAILED; final attempt transitions DEAD_LETTER
    def _boom(_j: ClaimedWorkflowJob) -> None:
        raise WorkflowJobExecutionError(
            "PROVIDER_TIMEOUT", "Model request timed out", retryable=True
        )

    worker._classification_runner = _boom
    retry_conn = _ScriptedConn(
        [
            _FakeResult(one=("LEASED", "worker-unit-1", 1, "RUNNING")),
            _FakeResult(one=("LEASED", "worker-unit-1", 1, "RUNNING")),
            _FakeResult(one=(job_id,)),  # UPDATE -> FAILED
            _FakeResult(),  # audit_event
        ]
    )
    monkeypatch.setattr(
        "app.jobs.workflow_worker.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(retry_conn),
    )
    assert worker.process_job(claimed) == "failed_retry_scheduled"
    upd_failed = [p for sql, p in retry_conn.calls if "UPDATE app.workflow_jobs" in sql][0]
    assert upd_failed[0] == "FAILED"
    assert upd_failed[2] == pytest.approx(10.0)

    final_attempt = ClaimedWorkflowJob(
        id=job_id,
        job_type="classify_and_route_grievance",
        grievance_id=g_id,
        workflow_run_id=wf_id,
        idempotency_key=f"classify:{g_id}:v1",
        attempt_count=3,
        lease_owner="worker-unit-1",
        lease_until=datetime.now(UTC) + timedelta(seconds=90),
    )
    dlq_conn = _ScriptedConn(
        [
            _FakeResult(one=("LEASED", "worker-unit-1", 3, "RUNNING")),
            _FakeResult(one=("LEASED", "worker-unit-1", 3, "RUNNING")),
            _FakeResult(one=(job_id,)),  # UPDATE -> DEAD_LETTER
            _FakeResult(),
        ]
    )
    monkeypatch.setattr(
        "app.jobs.workflow_worker.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(dlq_conn),
    )
    assert worker.process_job(final_attempt) == "dead_lettered"
    upd_dlq = [p for sql, p in dlq_conn.calls if "UPDATE app.workflow_jobs" in sql][0]
    assert upd_dlq[0] == "DEAD_LETTER"


def test_phase4_repository_approval_executors_expiry_and_email_separation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(database_url="postgresql://user:pass@localhost:5432/loksuno")
    repo = PostgresPhase4Repository(settings)
    sup_id = uuid.uuid4()
    approval_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    wi_id = uuid.uuid4()
    now = datetime.now(UTC)

    # 1. Expired approval commits EXPIRED before raising 409 Conflict
    pre_expired_conn = _ScriptedConn(
        [
            _FakeResult(one=("supervisor",)),  # _require_staff
            _FakeResult(one=("PENDING", now - timedelta(minutes=1), 1, 1)),  # expired!
            _FakeResult(),  # UPDATE SET status = 'EXPIRED'
        ]
    )
    monkeypatch.setattr(
        "app.features.department_ai.phase4_repository.open_rls_transaction",
        lambda _actor, _s=None: contextlib.nullcontext(pre_expired_conn),
    )
    with pytest.raises(HTTPException) as exc_exp:
        repo.decide_and_execute_approval(
            sup_id,
            approval_id,
            ApprovalDecisionRequest(decision="approve", decision_note="Too late"),
        )
    assert exc_exp.value.status_code == 409
    assert any("SET status = 'EXPIRED'" in sql for sql, _ in pre_expired_conn.calls)

    # 2. SEND_DEPARTMENT_EMAIL keeps approval APPROVED until Gmail delivery completes
    email_payload = sanitize_action_payload(
        {
            "ref_or_id": "LS-2026-EMAIL",
            "recipient_email": "dept@loksuno.in",
            "subject": "Status Inquiry",
            "body_text": "Please confirm inspection report.",
            "rationale": "Notify field team",
        }
    )
    email_digest = compute_action_digest(
        action_type="SEND_DEPARTMENT_EMAIL",
        target_id=str(g_id),
        action_payload=email_payload,
        department_id=dept_id,
    )
    approval_row = (
        approval_id,
        None,
        wi_id,
        None,
        g_id,
        "LS-2026-EMAIL",
        dept_id,
        "Roads",
        None,
        None,
        None,
        None,
        sup_id,
        "email_send",
        "SEND_DEPARTMENT_EMAIL",
        "app.grievances",
        str(g_id),
        email_payload,
        email_digest,
        1,
        {},
        "Notify",
        "APPROVED",
        now + timedelta(hours=1),
        sup_id,
        now,
        "Approved send",
        None,
        "k-1",
        None,
        now,
        now,
    )
    wi_row = (
        wi_id,
        g_id,
        None,
        dept_id,
        None,
        None,
        uuid.uuid4(),
        None,
        None,
        "HIGH",
        "WAITING_FOR_REVIEW",
        None,
        "Waiting email send",
        now,
        now,
        "LS-2026-EMAIL",
        "Bridge repair",
        "ASSIGNED",
        "PWD-ROADS",
        "Roads",
        None,
        None,
        None,
        0,
        None,
        None,
        None,
        None,
        None,
        [],
    )
    email_conns = iter(
        [
            _ScriptedConn(
                [
                    _FakeResult(one=("supervisor",)),
                    _FakeResult(one=("PENDING", now + timedelta(hours=1), 1, 1)),
                ]
            ),
            _ScriptedConn(
                [
                    _FakeResult(
                        one=(
                            approval_id,
                            "APPROVED",
                            g_id,
                            dept_id,
                            "SEND_DEPARTMENT_EMAIL",
                            "email_send",
                            1,
                            1,
                            email_digest,
                            email_payload,
                            None,
                            wi_id,
                            None,
                        )
                    ),
                    _FakeResult(
                        one=(uuid.uuid4(),)
                    ),  # UPDATE department_email_outbound -> APPROVED
                    _FakeResult(),  # append_audit_event
                    _FakeResult(one=approval_row),
                    _FakeResult(one=wi_row),
                ]
            ),
        ]
    )
    monkeypatch.setattr(
        "app.features.department_ai.phase4_repository.open_rls_transaction",
        lambda _actor, _s=None: contextlib.nullcontext(next(email_conns)),
    )
    app_rec, was_executed, wi_out = repo.decide_and_execute_approval(
        sup_id,
        approval_id,
        ApprovalDecisionRequest(decision="approve", decision_note="Approved send"),
    )
    assert app_rec.status == "APPROVED"
    assert was_executed is False
    assert wi_out is not None
    assert wi_out.work_item.status == "WAITING_FOR_REVIEW"

    # When AiApprovalService finishes email delivery, work item & executed status refresh
    mock_p4 = MagicMock()
    mock_p4.decide_and_execute_approval.return_value = (app_rec, False, wi_out)
    executed_rec = app_rec.model_copy(update={"status": "EXECUTED", "executed_at": now})
    completed_wi = wi_out.model_copy(
        update={"work_item": wi_out.work_item.model_copy(update={"status": "COMPLETED"})}
    )
    mock_p4.get_approval.return_value = executed_rec
    mock_p4.get_work_item_detail.return_value = completed_wi
    mock_p4.list_execution_events.return_value = []

    dispatched: list[uuid.UUID] = []
    app_svc = AiApprovalService(
        repo=mock_p4,
        on_email_approval_executed=lambda _actor, aid: dispatched.append(aid),
    )
    decision_res = app_svc.decide_approval(
        AuthenticatedCitizen(user_id=sup_id, email="sup@roads.in"),
        approval_id,
        ApprovalDecisionRequest(decision="approve", decision_note="Approved send"),
    )
    assert dispatched == [approval_id]
    assert decision_res.execution_performed is True
    assert decision_res.approval.status == "EXECUTED"
    assert decision_res.resumed_work_item is not None
    assert decision_res.resumed_work_item.work_item.status == "COMPLETED"

    # 3. Unknown action_type raises 422 and NEVER persists EXECUTED
    unknown_payload = sanitize_action_payload({"note": "bad"})
    unknown_digest = compute_action_digest(
        action_type="UNKNOWN_ACTION",  # type: ignore[arg-type]
        target_id=str(g_id),
        action_payload=unknown_payload,
        department_id=dept_id,
    )
    unk_conns = iter(
        [
            _ScriptedConn(
                [
                    _FakeResult(one=("supervisor",)),
                    _FakeResult(one=("PENDING", now + timedelta(hours=1), 1, 1)),
                ]
            ),
            _ScriptedConn(
                [
                    _FakeResult(
                        one=(
                            approval_id,
                            "APPROVED",
                            g_id,
                            dept_id,
                            "UNKNOWN_ACTION",
                            "bad_tool",
                            1,
                            1,
                            unknown_digest,
                            unknown_payload,
                            None,
                            wi_id,
                            None,
                        )
                    )
                ]
            ),
        ]
    )
    monkeypatch.setattr(
        "app.features.department_ai.phase4_repository.open_rls_transaction",
        lambda _actor, _s=None: contextlib.nullcontext(next(unk_conns)),
    )
    with pytest.raises(HTTPException) as exc_unk:
        repo.decide_and_execute_approval(
            sup_id,
            approval_id,
            ApprovalDecisionRequest(decision="approve", decision_note="Try unknown"),
        )
    assert exc_unk.value.status_code == 422


def test_phase4_finish_uses_10_arg_signature_and_worker_role(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = PostgresPhase4Repository(
        Settings(database_url="postgresql://user:pass@localhost:5432/loksuno")
    )
    actor_id = uuid.uuid4()
    wi_id = uuid.uuid4()
    run_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    wf_run_id = uuid.uuid4()
    wf_job_id = uuid.uuid4()
    now = datetime.now(UTC)
    used_worker_tx: list[bool] = []

    wi_row = (
        wi_id,
        g_id,
        None,
        dept_id,
        None,
        None,
        wf_run_id,
        wf_job_id,
        None,
        "HIGH",
        "COMPLETED",
        None,
        "Finished",
        now,
        now,
        "LS-2026-FIN",
        "Finished case",
        "IN_PROGRESS",
        "PWD-ROADS",
        "Roads",
        "Roads Inspector",
        1,
        run_id,
        1,
        "Completed",
        None,
        None,
        now,
        now,
        [],
    )
    conn = _ScriptedConn(
        [
            _FakeResult(one=("running",)),
            _FakeResult(one=(wf_run_id, wf_job_id, g_id, uuid.uuid4())),
            _FakeResult(),  # finish_department_ai_run
            _FakeResult(),  # workflow_runs
            _FakeResult(),  # workflow_jobs
            _FakeResult(),  # append_audit_event
            _FakeResult(one=wi_row),
        ]
    )
    monkeypatch.setattr(
        "app.features.department_ai.phase4_repository.open_backend_service_transaction",
        lambda _s, actor_user_id=None: used_worker_tx.append(True) or contextlib.nullcontext(conn),
    )
    out = repo.finish_work_item_execution(
        actor_id,
        work_item_id=wi_id,
        run_id=run_id,
        status="completed",
        result_summary="Completed review",
        error_code=None,
        error_detail=None,
        steps_used=2,
        tool_calls_used=1,
        elapsed_active_ms=120,
        duration_ms=130,
        tool_receipts=[],
        checkpoint_state={"tokens_used": 90},
        is_system_worker=True,
    )
    assert used_worker_tx == [True]
    assert out.work_item.status == "COMPLETED"
    finish_calls = [(sql, p) for sql, p in conn.calls if "finish_department_ai_run" in sql]
    assert len(finish_calls) == 1
    assert len(finish_calls[0][1]) == 10


def test_operations_repository_retry_and_dead_letter_state_fencing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = PostgresOperationsRepository(
        Settings(database_url="postgresql://user:pass@localhost:5432/loksuno")
    )
    admin_id = uuid.uuid4()
    job_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    other_dept = uuid.uuid4()
    now = datetime.now(UTC)

    monkeypatch.setattr(
        repo,
        "_resolve_staff_scope",
        lambda _conn, _uid, _dept: (True, []),
    )
    job_row = (
        job_id,
        "classify_and_route_grievance",
        g_id,
        "LS-2026-OPS",
        dept_id,
        "Roads",
        "FAILED",
        2,
        "TIMEOUT",
        None,
        now,
    )
    dlq_select_row = (
        job_id,
        "classify_and_route_grievance",
        g_id,
        "LS-2026-OPS",
        dept_id,
        "Roads",
        "FAILED",
        2,
        now,
    )

    monkeypatch.setattr(
        "app.features.department_ai.operations_repository.open_rls_transaction",
        lambda _uid, _s=None: contextlib.nullcontext(_ScriptedConn([])),
    )

    # 1. Concurrent UPDATE sees status transition and returns None -> 409
    worker_conn_race = _ScriptedConn([_FakeResult(one=job_row), _FakeResult(one=None)])
    monkeypatch.setattr(
        "app.features.department_ai.operations_repository.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(worker_conn_race),
    )
    with pytest.raises(HTTPException) as exc_retry:
        repo.retry_workflow_job(admin_id, job_id, force=False, reason="Manual retry")
    assert exc_retry.value.status_code == 409
    assert "status = ANY(%s)" in worker_conn_race.calls[1][0]

    # 2. Retry DEAD_LETTER requires force=True -> 409 without force, 200 with force
    dlq_row = (*job_row[:6], "DEAD_LETTER", 3, *job_row[8:])
    dlq_check_conn = _ScriptedConn([_FakeResult(one=dlq_row)])
    monkeypatch.setattr(
        "app.features.department_ai.operations_repository.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(dlq_check_conn),
    )
    with pytest.raises(HTTPException) as exc_dlq_retry:
        repo.retry_workflow_job(admin_id, job_id, force=False, reason="No force")
    assert exc_dlq_retry.value.status_code == 409

    force_conn = _ScriptedConn([_FakeResult(one=dlq_row), _FakeResult(one=(now,)), _FakeResult()])
    monkeypatch.setattr(
        "app.features.department_ai.operations_repository.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(force_conn),
    )
    retried = repo.retry_workflow_job(admin_id, job_id, force=True, reason="Upstream recovered")
    assert retried.status == "PENDING"
    assert retried.attempt_count == 0

    # 3. Active future lease cannot be retried even with force=True -> 409
    active_lease_row = (*job_row[:6], "LEASED", 1, None, now + timedelta(minutes=2), now)
    for force_flag in (False, True):
        monkeypatch.setattr(
            "app.features.department_ai.operations_repository.open_backend_service_transaction",
            lambda _s, actor_user_id=None: contextlib.nullcontext(
                _ScriptedConn([_FakeResult(one=active_lease_row)])
            ),
        )
        with pytest.raises(HTTPException) as exc_leased:
            repo.retry_workflow_job(admin_id, job_id, force=force_flag, reason="Premature retry")
        assert exc_leased.value.status_code == 409

    # 4. move_job_to_dead_letter: success, completed -> 409, race -> 409, cross-dept -> 403
    dlq_ok_conn = _ScriptedConn(
        [_FakeResult(one=dlq_select_row), _FakeResult(one=(now,)), _FakeResult()]
    )
    monkeypatch.setattr(
        "app.features.department_ai.operations_repository.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(dlq_ok_conn),
    )
    moved = repo.move_job_to_dead_letter(admin_id, job_id, reason="Poison payload")
    assert moved.status == "DEAD_LETTER"

    completed_dlq_row = (*dlq_select_row[:6], "COMPLETED", 1, now)
    monkeypatch.setattr(
        "app.features.department_ai.operations_repository.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(
            _ScriptedConn([_FakeResult(one=completed_dlq_row)])
        ),
    )
    with pytest.raises(HTTPException) as exc_dlq_completed:
        repo.move_job_to_dead_letter(admin_id, job_id, reason="Late DLQ")
    assert exc_dlq_completed.value.status_code == 409

    dlq_race_conn = _ScriptedConn([_FakeResult(one=dlq_select_row), _FakeResult(one=None)])
    monkeypatch.setattr(
        "app.features.department_ai.operations_repository.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(dlq_race_conn),
    )
    with pytest.raises(HTTPException) as exc_dlq_race:
        repo.move_job_to_dead_letter(admin_id, job_id, reason="Concurrent transition")
    assert exc_dlq_race.value.status_code == 409

    monkeypatch.setattr(
        repo,
        "_resolve_staff_scope",
        lambda _conn, _uid, _dept: (False, [other_dept]),
    )
    monkeypatch.setattr(
        "app.features.department_ai.operations_repository.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(
            _ScriptedConn([_FakeResult(one=dlq_select_row)])
        ),
    )
    with pytest.raises(HTTPException) as exc_scope:
        repo.move_job_to_dead_letter(admin_id, job_id, reason="Cross dept")
    assert exc_scope.value.status_code == 403


def test_worker_priority_order_and_burst_pacing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = PostgresWorkflowWorker(
        Settings(
            database_url="postgresql://user:pass@localhost:5432/loksuno",
            workflow_worker_min_job_interval_seconds=0.25,
        ),
        worker_id="worker-prio-1",
    )
    claim_conn = _ScriptedConn([_FakeResult(one=None)])
    monkeypatch.setattr(
        "app.jobs.workflow_worker.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(claim_conn),
    )
    assert worker.claim_next_job() is None
    claim_sql = claim_conn.calls[0][0]
    assert "FOR UPDATE SKIP LOCKED" in claim_sql
    assert "g.is_sensitive" in claim_sql
    assert "WHEN 'CRITICAL' THEN 0" in claim_sql

    # Verify burst pacing waits between consecutive jobs in a batch
    waited: list[float] = []
    jobs_left = [
        ClaimedWorkflowJob(
            id=uuid.uuid4(),
            job_type="classify_and_route_grievance",
            grievance_id=uuid.uuid4(),
            workflow_run_id=uuid.uuid4(),
            idempotency_key=f"k-{i}",
            attempt_count=1,
            lease_owner="worker-prio-1",
            lease_until=datetime.now(UTC) + timedelta(seconds=60),
        )
        for i in range(2)
    ]
    monkeypatch.setattr(
        "app.features.department_ai.operations_repository.PostgresOperationsRepository.activate_due_department_splits",
        lambda _self: [],
    )
    monkeypatch.setattr(worker, "claim_next_job", lambda: jobs_left.pop(0) if jobs_left else None)
    monkeypatch.setattr(worker, "process_job", lambda _j: "completed")
    monkeypatch.setattr(worker._stop_event, "wait", lambda t: waited.append(t) or False)
    processed = worker.run_once(max_jobs=5)
    assert processed == 2
    assert waited == [0.25]


def test_claim_work_item_enforces_daily_run_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = PostgresPhase4Repository(
        Settings(database_url="postgresql://user:pass@localhost:5432/loksuno")
    )
    actor_id = uuid.uuid4()
    wi_id = uuid.uuid4()
    g_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    run_id = uuid.uuid4()
    agent_id = uuid.uuid4()
    rev_id = uuid.uuid4()
    wf_run_id = uuid.uuid4()
    wf_job_id = uuid.uuid4()
    corr_id = uuid.uuid4()
    now = datetime.now(UTC)

    def _make_wi_row(status_val: str, blocked_val: str | None) -> tuple[Any, ...]:
        return (
            wi_id,
            g_id,
            None,
            dept_id,
            agent_id,
            rev_id,
            wf_run_id,
            wf_job_id,
            None,
            "HIGH",
            status_val,
            blocked_val,
            "Water leak summary",
            now,
            now,
            "LS-2026-BUDGET",
            "Water leak",
            "SUBMITTED",
            "DEPT-WATER",
            "Water Supply",
            "Mr. Patrick Jr.",
            1,
            run_id,
            1,
            None,
            "DAILY_RUN_BUDGET_EXCEEDED" if blocked_val else None,
            blocked_val,
            now,
            None,
            [],
        )

    conn = _ScriptedConn(
        [
            _FakeResult(
                one=(
                    True,
                    None,
                    wi_id,
                    g_id,
                    dept_id,
                    run_id,
                    agent_id,
                    rev_id,
                    1,
                    wf_run_id,
                    wf_job_id,
                    corr_id,
                    {
                        "status": "active",
                        "scope_mode": "department_all",
                        "tool_grants": [],
                        "operational_limits": {"max_daily_runs": 25},
                    },
                )
            ),
            _FakeResult(one=_make_wi_row("QUEUED_FOR_EMPLOYEE", None)),
            _FakeResult(one=(1, "SUBMITTED", False, False, True, "DEPT-WATER")),
            _FakeResult(one=(False,)),
            _FakeResult(one=(25,)),  # prior runs today == max_daily_runs
            _FakeResult(),  # UPDATE department_ai_work_items BLOCKED
            _FakeResult(),  # finish_department_ai_run failed
            _FakeResult(),  # UPDATE workflow_runs FAILED
            _FakeResult(
                one=_make_wi_row(
                    "BLOCKED_EMPLOYEE_UNAVAILABLE",
                    "Daily AI employee run budget exceeded (25/25 runs today UTC).",
                )
            ),
        ]
    )
    monkeypatch.setattr(
        "app.features.department_ai.phase4_repository.open_backend_service_transaction",
        lambda _s, actor_user_id=None: contextlib.nullcontext(conn),
    )

    claim = repo.claim_work_item_execution(
        actor_id,
        wi_id,
        idempotency_key="worker:budget-test",
        is_system_worker=True,
    )
    assert claim.claimed is False
    assert claim.block_reason == "DAILY_RUN_BUDGET_EXCEEDED"
    assert claim.tool_context is None
    assert claim.work_item.work_item.status == "BLOCKED_EMPLOYEE_UNAVAILABLE"
    assert any("finish_department_ai_run" in sql for sql, _ in conn.calls)
