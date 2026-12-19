"""Repository protocol and PostgreSQL persistence for Phase 2 officer AI conversations & runs."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

import psycopg
from fastapi import HTTPException, status

from app.core.config import Settings, get_settings
from app.core.database import open_backend_service_transaction, open_rls_transaction
from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.agent_runtime import DurableCheckpointStore, RunExecutionResult
from app.features.department_ai.model_client import ModelTurnMessage
from app.features.department_ai.schemas import (
    DepartmentAiMessageRecord,
    DepartmentAiRunRecord,
    DepartmentAiThreadDetailResponse,
    DepartmentAiThreadSummary,
    ExecutionEventItem,
    OfficerChatTurnResponse,
    ToolExecutionSummaryItem,
)
from app.features.department_ai.tools import PinnedToolExecutionContext


@dataclass(frozen=True)
class StartedTurnContext:
    deduplicated: bool
    existing_response: OfficerChatTurnResponse | None
    thread_id: UUID
    run_id: UUID | None = None
    published_revision_id: UUID | None = None
    published_revision_number: int = 1
    config_snapshot: dict[str, Any] | None = None
    tool_context: PinnedToolExecutionContext | None = None
    prior_messages: list[ModelTurnMessage] | None = None
    officer_message: DepartmentAiMessageRecord | None = None
    attached_grievance_ref: str | None = None
    checkpoint_store: DurableCheckpointStore | None = None
    authorize_scope: Callable[[], PinnedToolExecutionContext] | None = None


@dataclass(frozen=True)
class ResumedTurnContext:
    thread_id: UUID
    run_id: UUID
    published_revision_id: UUID
    published_revision_number: int
    config_snapshot: dict[str, Any]
    tool_context: PinnedToolExecutionContext
    checkpoint_store: DurableCheckpointStore
    elapsed_active_ms: int
    authorize_scope: Callable[[], PinnedToolExecutionContext]


class DepartmentAiConversationRepository(Protocol):
    def list_threads(
        self, actor_user_id: UUID, department_id: UUID | None = None
    ) -> list[DepartmentAiThreadSummary]: ...

    def create_thread(
        self,
        actor_user_id: UUID,
        department_id: UUID,
        title: str,
        grievance_ref_or_id: str | None = None,
    ) -> DepartmentAiThreadSummary: ...

    def get_thread_detail(
        self, actor_user_id: UUID, thread_id: UUID
    ) -> DepartmentAiThreadDetailResponse: ...

    def start_turn_run(
        self,
        actor_user_id: UUID,
        thread_id: UUID,
        content: str,
        *,
        grievance_ref_or_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> StartedTurnContext: ...

    def append_run_event(
        self,
        actor_user_id: UUID,
        run_id: UUID,
        event_type: str,
        safe_payload: dict[str, Any],
        checkpoint_state: dict[str, Any] | None = None,
        steps_used: int | None = None,
        tool_calls_used: int | None = None,
    ) -> None: ...

    def complete_turn_run(
        self,
        actor_user_id: UUID,
        run_id: UUID,
        result: RunExecutionResult,
    ) -> OfficerChatTurnResponse: ...

    def resume_turn_run(
        self,
        actor_user_id: UUID,
        run_id: UUID,
    ) -> ResumedTurnContext: ...


class PostgresCheckpointStore:
    """Actor-authorized PostgreSQL store for LangGraph checkpoints and tool idempotency."""

    def __init__(
        self,
        actor_user_id: UUID,
        settings: Settings,
        *,
        is_system_worker: bool = False,
    ) -> None:
        self._actor_user_id = actor_user_id
        self._settings = settings
        self._is_system_worker = is_system_worker

    def _open_tx(self) -> Any:
        if self._is_system_worker:
            return open_backend_service_transaction(
                self._settings, actor_user_id=self._actor_user_id
            )
        return open_rls_transaction(self._actor_user_id, self._settings)

    def save_checkpoint(
        self,
        run_id: UUID,
        checkpoint_ns: str,
        checkpoint_id: str,
        parent_checkpoint_id: str | None,
        checkpoint_type: str,
        checkpoint_b64: str,
        metadata_type: str,
        metadata_b64: str,
        blobs: list[dict[str, Any]],
    ) -> None:
        with self._open_tx() as conn:
            conn.execute(
                """
                SELECT app.put_department_ai_checkpoint(
                    %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb
                )
                """,
                (
                    str(run_id),
                    checkpoint_ns,
                    checkpoint_id,
                    parent_checkpoint_id,
                    checkpoint_type,
                    checkpoint_b64,
                    metadata_type,
                    metadata_b64,
                    json.dumps(blobs),
                ),
            )

    def save_checkpoint_writes(
        self,
        run_id: UUID,
        checkpoint_ns: str,
        checkpoint_id: str,
        task_id: str,
        task_path: str,
        writes: list[dict[str, Any]],
    ) -> None:
        with self._open_tx() as conn:
            conn.execute(
                """
                SELECT app.put_department_ai_checkpoint_writes(
                    %s, %s, %s, %s, %s, %s::jsonb
                )
                """,
                (
                    str(run_id),
                    checkpoint_ns,
                    checkpoint_id,
                    task_id,
                    task_path,
                    json.dumps(writes),
                ),
            )

    def load_checkpoint_bundle(self, run_id: UUID, checkpoint_ns: str = "") -> dict[str, Any]:
        with self._open_tx() as conn:
            row = conn.execute(
                "SELECT app.load_department_ai_checkpoint_bundle(%s, %s)",
                (str(run_id), checkpoint_ns),
            ).fetchone()
            if row is None or row[0] is None:
                return {"checkpoints": [], "blobs": [], "writes": []}
            return row[0] if isinstance(row[0], dict) else json.loads(row[0])

    def get_tool_invocation(self, run_id: UUID, call_id: str) -> dict[str, Any] | None:
        with self._open_tx() as conn:
            row = conn.execute(
                "SELECT app.get_department_ai_tool_invocation(%s, %s)",
                (str(run_id), call_id),
            ).fetchone()
            if row is None or row[0] is None:
                return None
            return row[0] if isinstance(row[0], dict) else json.loads(row[0])

    def record_tool_invocation(
        self,
        run_id: UUID,
        call_id: str,
        tool_name: str,
        is_read_only: bool,
        status: str,
        receipt_json: dict[str, Any] | None = None,
        result_json: dict[str, Any] | None = None,
    ) -> None:
        with self._open_tx() as conn:
            conn.execute(
                """
                SELECT app.record_department_ai_tool_invocation(
                    %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb
                )
                """,
                (
                    str(run_id),
                    call_id,
                    tool_name,
                    is_read_only,
                    status,
                    json.dumps(receipt_json, default=str) if receipt_json is not None else None,
                    json.dumps(result_json, default=str) if result_json is not None else None,
                ),
            )


def _parse_tool_summary(raw: Any) -> list[ToolExecutionSummaryItem]:
    items = raw if isinstance(raw, list) else json.loads(raw or "[]")
    return [ToolExecutionSummaryItem(**item) for item in items]


def _row_to_run(row: tuple[Any, ...]) -> DepartmentAiRunRecord:
    return DepartmentAiRunRecord(
        id=row[0],
        thread_id=row[1],
        department_id=row[2],
        published_revision_id=row[3],
        published_revision_number=int(row[4]),
        workflow_run_id=row[5],
        correlation_id=row[6],
        status=row[7],
        model_provider=row[8],
        model_name=row[9],
        steps_used=int(row[10]),
        tool_calls_used=int(row[11]),
        elapsed_active_ms=int(row[12]),
        resumable=bool(row[13]),
        duration_ms=row[14],
        error_code=row[15],
        error_detail=row[16],
        tool_summary=_parse_tool_summary(row[17]),
        started_at=row[18],
        completed_at=row[19],
        created_at=row[20],
    )


def _row_to_message(row: tuple[Any, ...]) -> DepartmentAiMessageRecord:
    return DepartmentAiMessageRecord(
        id=row[0],
        thread_id=row[1],
        run_id=row[2],
        role=row[3],
        content=row[4],
        tool_calls_summary=_parse_tool_summary(row[5]),
        created_at=row[6],
    )


class PostgresDepartmentAiConversationRepository:
    """PostgreSQL persistence for Phase 2 threads, pinned runs, checkpoints & execution events."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @staticmethod
    def _map_pg_error(exc: Exception) -> HTTPException:
        if isinstance(exc, psycopg.errors.InsufficientPrivilege):
            msg = getattr(getattr(exc, "diag", None), "message_primary", None)
            return HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=msg or "Access denied."
            )
        if isinstance(exc, psycopg.errors.NoDataFound):
            msg = getattr(getattr(exc, "diag", None), "message_primary", None)
            if msg and "cannot be resumed" in msg.lower():
                return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=msg)
            return HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=msg or "Published department AI employee not found.",
            )
        return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))

    @staticmethod
    def _audit(
        conn: Any,
        *,
        grievance_id: UUID | None,
        action: str,
        target_table: str,
        target_id: str,
        outcome: str,
        metadata: dict[str, Any],
    ) -> None:
        conn.execute(
            """
            SELECT app.append_audit_event(
                %s::uuid,
                'agent',
                %s,
                %s,
                %s,
                'department-ai-v2',
                %s,
                %s::jsonb
            )
            """,
            (
                str(grievance_id) if grievance_id else None,
                action,
                target_table,
                target_id,
                outcome,
                json.dumps(metadata, default=str),
            ),
        )

    def list_threads(
        self, actor_user_id: UUID, department_id: UUID | None = None
    ) -> list[DepartmentAiThreadSummary]:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            params: list[Any] = [str(actor_user_id)]
            dept_filter = ""
            if department_id is not None:
                dept_filter = "AND t.department_id = %s"
                params.append(str(department_id))
            rows = conn.execute(
                f"""
                SELECT
                    t.id,
                    t.department_id,
                    d.department_name,
                    t.title,
                    t.grievance_id,
                    g.tracking_ref,
                    (
                        SELECT r.status
                        FROM app.department_ai_runs r
                        WHERE r.thread_id = t.id
                        ORDER BY r.created_at DESC
                        LIMIT 1
                    ) AS latest_run_status,
                    t.created_at,
                    t.updated_at
                FROM app.department_ai_threads t
                JOIN app.departments d ON d.id = t.department_id
                LEFT JOIN app.grievances g ON g.id = t.grievance_id
                WHERE t.owner_user_id = %s
                  {dept_filter}
                ORDER BY t.updated_at DESC
                LIMIT 50
                """,
                params,
            ).fetchall()

        return [
            DepartmentAiThreadSummary(
                id=r[0],
                department_id=r[1],
                department_name=r[2],
                title=r[3],
                grievance_id=r[4],
                grievance_ref=r[5],
                latest_run_status=r[6],
                created_at=r[7],
                updated_at=r[8],
            )
            for r in rows
        ]

    def create_thread(
        self,
        actor_user_id: UUID,
        department_id: UUID,
        title: str,
        grievance_ref_or_id: str | None = None,
    ) -> DepartmentAiThreadSummary:
        clean_title = " ".join(title.splitlines()).strip() or "Department AI Session"
        try:
            with open_rls_transaction(actor_user_id, self._settings) as conn:
                # Reuse sanitized capability RPC to authorize department access cleanly
                cap_row = conn.execute(
                    """
                    SELECT department_id, department_name, published, published_revision_id
                    FROM app.get_department_published_capabilities(%s)
                    LIMIT 1
                    """,
                    (str(department_id),),
                ).fetchone()
                if cap_row is None or not cap_row[2] or cap_row[3] is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="This department does not have a published AI employee yet.",
                    )

                agent_id_row = conn.execute(
                    """
                    SELECT r.department_agent_id
                    FROM app.department_ai_threads t
                    JOIN app.department_ai_runs r ON r.thread_id = t.id
                    WHERE t.department_id = %s
                    LIMIT 1
                    """,
                    (str(department_id),),
                ).fetchone()
                # if no thread exists yet, look up active agent via SECURITY DEFINER RPC.
                resolved_agent_id = (
                    agent_id_row[0]
                    if agent_id_row
                    else conn.execute(
                        "SELECT app.get_active_department_agent_id(%s)",
                        (str(department_id),),
                    ).fetchone()[0]
                )
                if resolved_agent_id is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Department AI employee not active or unpublished.",
                    )

                grievance_uuid: UUID | None = None
                grievance_ref: str | None = None
                if grievance_ref_or_id and grievance_ref_or_id.strip():
                    cleaned_ref = grievance_ref_or_id.strip()
                    try:
                        parsed_g = UUID(cleaned_ref)
                        g_row = conn.execute(
                            """
                            SELECT id, tracking_ref
                            FROM app.grievances
                            WHERE id = %s AND department_id = %s
                            LIMIT 1
                            """,
                            (str(parsed_g), str(department_id)),
                        ).fetchone()
                    except ValueError:
                        g_row = conn.execute(
                            """
                            SELECT id, tracking_ref
                            FROM app.grievances
                            WHERE UPPER(tracking_ref) = UPPER(%s) AND department_id = %s
                            LIMIT 1
                            """,
                            (cleaned_ref, str(department_id)),
                        ).fetchone()
                    if g_row is None:
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail="Grievance not found within your department scope.",
                        )
                    grievance_uuid = g_row[0]
                    grievance_ref = g_row[1]

                t_row = conn.execute(
                    """
                    INSERT INTO app.department_ai_threads (
                        department_id, department_agent_id, owner_user_id, grievance_id, title
                    ) VALUES (%s, %s, %s, %s, %s)
                    RETURNING id, department_id, title, grievance_id, created_at, updated_at
                    """,
                    (
                        str(department_id),
                        str(resolved_agent_id),
                        str(actor_user_id),
                        str(grievance_uuid) if grievance_uuid else None,
                        clean_title,
                    ),
                ).fetchone()

                return DepartmentAiThreadSummary(
                    id=t_row[0],
                    department_id=t_row[1],
                    department_name=cap_row[1],
                    title=t_row[2],
                    grievance_id=t_row[3],
                    grievance_ref=grievance_ref,
                    latest_run_status=None,
                    created_at=t_row[4],
                    updated_at=t_row[5],
                )
        except (psycopg.errors.InsufficientPrivilege, psycopg.errors.NoDataFound) as exc:
            raise self._map_pg_error(exc) from exc

    def _hydrate_thread_detail_in_conn(
        self, conn: Any, thread_id: UUID
    ) -> DepartmentAiThreadDetailResponse:
        t_row = conn.execute(
            """
            SELECT t.id, t.department_id, d.department_name, t.title,
                   t.grievance_id, g.tracking_ref, t.created_at, t.updated_at
            FROM app.department_ai_threads t
            JOIN app.departments d ON d.id = t.department_id
            LEFT JOIN app.grievances g ON g.id = t.grievance_id
            WHERE t.id = %s
            """,
            (str(thread_id),),
        ).fetchone()
        if t_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation thread not found or access denied.",
            )

        msg_rows = conn.execute(
            """
            SELECT id, thread_id, run_id, role, content, tool_calls_summary, created_at
            FROM app.department_ai_messages
            WHERE thread_id = %s
            ORDER BY created_at ASC
            """,
            (str(thread_id),),
        ).fetchall()

        run_rows = conn.execute(
            """
            SELECT id, thread_id, department_id, published_revision_id,
                   published_revision_number, workflow_run_id, correlation_id,
                   status, model_provider, model_name, steps_used, tool_calls_used,
                   elapsed_active_ms, resumable,
                   duration_ms, error_code, error_detail, tool_summary,
                   started_at, completed_at, created_at
            FROM app.department_ai_runs
            WHERE thread_id = %s
            ORDER BY created_at ASC
            """,
            (str(thread_id),),
        ).fetchall()

        # Reconcile stale in-flight runs abandoned across a restart using durable checkpoints
        now = datetime.now(UTC)
        reconciled_any = False
        for rr in run_rows:
            if rr[7] in {"running", "queued"} and rr[18] is not None:
                age_sec = (now - rr[18]).total_seconds()
                if age_sec > 360:
                    conn.execute(
                        "SELECT app.reconcile_interrupted_department_ai_run(%s)",
                        (str(rr[0]),),
                    )
                    reconciled_any = True
        if reconciled_any:
            run_rows = conn.execute(
                """
                SELECT id, thread_id, department_id, published_revision_id,
                       published_revision_number, workflow_run_id, correlation_id,
                       status, model_provider, model_name, steps_used, tool_calls_used,
                       elapsed_active_ms, resumable,
                       duration_ms, error_code, error_detail, tool_summary,
                       started_at, completed_at, created_at
                FROM app.department_ai_runs
                WHERE thread_id = %s
                ORDER BY created_at ASC
                """,
                (str(thread_id),),
            ).fetchall()

        wf_run_ids = [str(r[5]) for r in run_rows]
        events: list[ExecutionEventItem] = []
        if wf_run_ids:
            ev_rows = conn.execute(
                """
                SELECT seq_id, event_type, occurred_at, safe_payload
                FROM app.execution_events
                WHERE workflow_run_id = ANY(%s::uuid[])
                ORDER BY seq_id ASC
                """,
                (wf_run_ids,),
            ).fetchall()
            events = [
                ExecutionEventItem(
                    seq_id=int(e[0]),
                    event_type=e[1],
                    occurred_at=e[2],
                    safe_payload=dict(e[3] or {}),
                )
                for e in ev_rows
            ]

        runs = [_row_to_run(r) for r in run_rows]
        messages = [_row_to_message(m) for m in msg_rows]
        summary = DepartmentAiThreadSummary(
            id=t_row[0],
            department_id=t_row[1],
            department_name=t_row[2],
            title=t_row[3],
            grievance_id=t_row[4],
            grievance_ref=t_row[5],
            latest_run_status=runs[-1].status if runs else None,
            created_at=t_row[6],
            updated_at=t_row[7],
        )
        return DepartmentAiThreadDetailResponse(
            thread=summary,
            messages=messages,
            runs=runs,
            execution_events=events,
        )

    def get_thread_detail(
        self, actor_user_id: UUID, thread_id: UUID
    ) -> DepartmentAiThreadDetailResponse:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            return self._hydrate_thread_detail_in_conn(conn, thread_id)

    def start_turn_run(
        self,
        actor_user_id: UUID,
        thread_id: UUID,
        content: str,
        *,
        grievance_ref_or_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> StartedTurnContext:
        try:
            with open_rls_transaction(actor_user_id, self._settings) as conn:
                start_row = conn.execute(
                    """
                    SELECT run_id, workflow_run_id, workflow_job_id, correlation_id,
                           department_id, department_agent_id, published_revision_id,
                           published_revision_number, config_snapshot, employee_status,
                           deduplicated, existing_status
                    FROM app.start_department_ai_run(%s, %s)
                    """,
                    (str(thread_id), idempotency_key),
                ).fetchone()
                if start_row is None:
                    raise HTTPException(status_code=500, detail="Failed to initialize run.")

                run_id: UUID = start_row[0]
                dept_id: UUID = start_row[4]
                rev_id: UUID = start_row[6]
                rev_num = int(start_row[7])
                snapshot = (
                    start_row[8] if isinstance(start_row[8], dict) else json.loads(start_row[8])
                )
                emp_status = str(start_row[9])
                deduplicated = bool(start_row[10])

                if deduplicated:
                    detail = self._hydrate_thread_detail_in_conn(conn, thread_id)
                    matched_run = next((r for r in detail.runs if r.id == run_id), detail.runs[-1])
                    off_msg = next(
                        (m for m in detail.messages if m.run_id == run_id and m.role == "officer"),
                        detail.messages[-1],
                    )
                    asst_msg = next(
                        (
                            m
                            for m in detail.messages
                            if m.run_id == run_id and m.role == "assistant"
                        ),
                        None,
                    )
                    return StartedTurnContext(
                        deduplicated=True,
                        existing_response=OfficerChatTurnResponse(
                            thread_id=thread_id,
                            run=matched_run,
                            officer_message=off_msg,
                            assistant_message=asst_msg,
                            execution_events=[
                                ev
                                for ev in detail.execution_events
                                if ev.safe_payload.get("run_id") == str(run_id)
                                or matched_run.status != "running"
                            ],
                        ),
                        thread_id=thread_id,
                    )

                msg_row = conn.execute(
                    """
                    INSERT INTO app.department_ai_messages (thread_id, run_id, role, content)
                    VALUES (%s, %s, 'officer', %s)
                    RETURNING id, thread_id, run_id, role, content, tool_calls_summary, created_at
                    """,
                    (str(thread_id), str(run_id), redact_secrets(content.strip())),
                ).fetchone()
                officer_msg = _row_to_message(msg_row)

                prior_rows = conn.execute(
                    """
                    SELECT role, content
                    FROM app.department_ai_messages
                    WHERE thread_id = %s AND id <> %s
                    ORDER BY created_at DESC
                    LIMIT 12
                    """,
                    (str(thread_id), str(officer_msg.id)),
                ).fetchall()
                prior_messages = [
                    ModelTurnMessage(
                        role="user" if r[0] == "officer" else "assistant",
                        content=r[1],
                    )
                    for r in reversed(prior_rows)
                    if r[0] in {"officer", "assistant"}
                ]

                thread_ref_row = conn.execute(
                    """
                    SELECT g.tracking_ref
                    FROM app.department_ai_threads t
                    LEFT JOIN app.grievances g ON g.id = t.grievance_id
                    WHERE t.id = %s
                    """,
                    (str(thread_id),),
                ).fetchone()
                attached_ref = grievance_ref_or_id or (
                    thread_ref_row[0] if thread_ref_row and thread_ref_row[0] else None
                )

                tool_ctx = self._build_tool_context_in_conn(
                    conn, actor_user_id, dept_id, emp_status, snapshot
                )
                ckpt_store = PostgresCheckpointStore(actor_user_id, self._settings)
                return StartedTurnContext(
                    deduplicated=False,
                    existing_response=None,
                    thread_id=thread_id,
                    run_id=run_id,
                    published_revision_id=rev_id,
                    published_revision_number=rev_num,
                    config_snapshot=snapshot,
                    tool_context=tool_ctx,
                    prior_messages=prior_messages,
                    officer_message=officer_msg,
                    attached_grievance_ref=attached_ref,
                    checkpoint_store=ckpt_store,
                    authorize_scope=lambda: self._reauthorize_live_scope(
                        actor_user_id, dept_id, snapshot
                    ),
                )
        except (psycopg.errors.InsufficientPrivilege, psycopg.errors.NoDataFound) as exc:
            raise self._map_pg_error(exc) from exc

    def _build_tool_context_in_conn(
        self,
        conn: Any,
        actor_user_id: UUID,
        dept_id: UUID,
        emp_status: str,
        snapshot: dict[str, Any],
    ) -> PinnedToolExecutionContext:
        staff_jur_rows = conn.execute(
            """
            SELECT jurisdiction_id
            FROM app.staff_assignments
            WHERE user_id = %s
              AND is_active = true
              AND role IN ('officer', 'supervisor', 'admin')
              AND department_id = %s
            """,
            (str(actor_user_id), str(dept_id)),
        ).fetchall()
        if not staff_jur_rows:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Officer access to this department is no longer active.",
            )
        staff_jurs = [r[0] for r in staff_jur_rows]
        unrestricted_staff = any(j is None for j in staff_jurs)
        agent_scope_mode = str(snapshot.get("scope_mode", "department_all"))
        agent_jurs = [UUID(j) for j in snapshot.get("jurisdiction_ids", [])]
        if unrestricted_staff:
            effective_scope_mode = agent_scope_mode
            effective_jurs = tuple(agent_jurs)
        elif agent_scope_mode == "department_all":
            effective_scope_mode = "selected_jurisdictions"
            effective_jurs = tuple(j for j in staff_jurs if j is not None)
        else:
            staff_set = {j for j in staff_jurs if j is not None}
            effective_scope_mode = "selected_jurisdictions"
            effective_jurs = tuple(j for j in agent_jurs if j in staff_set)

        granted_tools = {
            str(g["tool_name"]): str(g["permission_mode"]) for g in snapshot.get("tool_grants", [])
        }
        scope_patterns = {
            str(g["tool_name"]): list(g.get("scope_patterns") or [])
            for g in snapshot.get("tool_grants", [])
        }
        constraints_map = {
            str(g["tool_name"]): dict(g.get("constraints") or {})
            for g in snapshot.get("tool_grants", [])
        }
        return PinnedToolExecutionContext(
            actor_user_id=actor_user_id,
            department_id=dept_id,
            source_department_id=str(snapshot.get("source_department_id", "")),
            scope_mode=effective_scope_mode,
            allowed_jurisdiction_ids=effective_jurs,
            employee_status=emp_status,
            granted_tools=granted_tools,
            tool_scope_patterns=scope_patterns,
            tool_constraints=constraints_map,
        )

    def _reauthorize_live_scope(
        self,
        actor_user_id: UUID,
        dept_id: UUID,
        pinned_snapshot: dict[str, Any],
    ) -> PinnedToolExecutionContext:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            agent_id = conn.execute(
                "SELECT app.get_active_department_agent_id(%s)",
                (str(dept_id),),
            ).fetchone()[0]
            if agent_id is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Department AI employee is disabled or unpublished.",
                )
            return self._build_tool_context_in_conn(
                conn, actor_user_id, dept_id, "active", pinned_snapshot
            )

    def resume_turn_run(
        self,
        actor_user_id: UUID,
        run_id: UUID,
    ) -> ResumedTurnContext:
        try:
            with open_rls_transaction(actor_user_id, self._settings) as conn:
                row = conn.execute(
                    """
                    SELECT run_id, thread_id, workflow_run_id, workflow_job_id, correlation_id,
                           department_id, department_agent_id, published_revision_id,
                           published_revision_number, config_snapshot, employee_status,
                           elapsed_active_ms
                    FROM app.resume_department_ai_run(%s)
                    """,
                    (str(run_id),),
                ).fetchone()
                if row is None:
                    raise HTTPException(status_code=404, detail="Interrupted run not found.")
                thread_id: UUID = row[1]
                dept_id: UUID = row[5]
                rev_id: UUID = row[7]
                rev_num = int(row[8])
                snapshot = row[9] if isinstance(row[9], dict) else json.loads(row[9])
                emp_status = str(row[10])
                elapsed_active_ms = int(row[11])
                tool_ctx = self._build_tool_context_in_conn(
                    conn, actor_user_id, dept_id, emp_status, snapshot
                )
                return ResumedTurnContext(
                    thread_id=thread_id,
                    run_id=run_id,
                    published_revision_id=rev_id,
                    published_revision_number=rev_num,
                    config_snapshot=snapshot,
                    tool_context=tool_ctx,
                    checkpoint_store=PostgresCheckpointStore(actor_user_id, self._settings),
                    elapsed_active_ms=elapsed_active_ms,
                    authorize_scope=lambda: self._reauthorize_live_scope(
                        actor_user_id, dept_id, snapshot
                    ),
                )
        except (psycopg.errors.InsufficientPrivilege, psycopg.errors.NoDataFound) as exc:
            raise self._map_pg_error(exc) from exc

    def append_run_event(
        self,
        actor_user_id: UUID,
        run_id: UUID,
        event_type: str,
        safe_payload: dict[str, Any],
        checkpoint_state: dict[str, Any] | None = None,
        steps_used: int | None = None,
        tool_calls_used: int | None = None,
    ) -> None:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            conn.execute(
                """
                SELECT app.record_department_ai_execution_event(
                    %s, %s, %s::jsonb, %s::jsonb, %s, %s
                )
                """,
                (
                    str(run_id),
                    event_type,
                    json.dumps(safe_payload, default=str),
                    json.dumps(checkpoint_state, default=str)
                    if checkpoint_state is not None
                    else None,
                    steps_used,
                    tool_calls_used,
                ),
            )
            if event_type in {"department_ai.tool_executed", "department_ai.tool_denied"}:
                g_id_raw = safe_payload.get("grievance_id")
                g_id = UUID(g_id_raw) if g_id_raw else None
                self._audit(
                    conn,
                    grievance_id=g_id,
                    action=event_type,
                    target_table="app.department_ai_runs",
                    target_id=str(run_id),
                    outcome=str(safe_payload.get("policy_outcome", "SUCCEEDED")),
                    metadata={
                        "tool_name": safe_payload.get("tool_name"),
                        "summary": safe_payload.get("summary"),
                    },
                )

    def complete_turn_run(
        self,
        actor_user_id: UUID,
        run_id: UUID,
        result: RunExecutionResult,
    ) -> OfficerChatTurnResponse:
        with open_rls_transaction(actor_user_id, self._settings) as conn:
            assistant_msg: DepartmentAiMessageRecord | None = None
            thread_row = conn.execute(
                "SELECT thread_id FROM app.department_ai_runs WHERE id = %s",
                (str(run_id),),
            ).fetchone()
            assert thread_row is not None
            thread_id: UUID = thread_row[0]

            if result.assistant_text:
                existing_asst = conn.execute(
                    """
                    SELECT id, thread_id, run_id, role, content, tool_calls_summary, created_at
                    FROM app.department_ai_messages
                    WHERE run_id = %s AND role = 'assistant'
                    LIMIT 1
                    """,
                    (str(run_id),),
                ).fetchone()
                if existing_asst is not None:
                    assistant_msg = _row_to_message(existing_asst)
                else:
                    m_row = conn.execute(
                        """
                        INSERT INTO app.department_ai_messages (
                            thread_id, run_id, role, content, tool_calls_summary
                        ) VALUES (%s, %s, 'assistant', %s, %s::jsonb)
                        ON CONFLICT DO NOTHING
                        RETURNING id, thread_id, run_id, role, content,
                                  tool_calls_summary, created_at
                        """,
                        (
                            str(thread_id),
                            str(run_id),
                            result.assistant_text,
                            json.dumps(result.tool_receipts, default=str),
                        ),
                    ).fetchone()
                    if m_row is not None:
                        assistant_msg = _row_to_message(m_row)
                    else:
                        fallback_row = conn.execute(
                            """
                            SELECT id, thread_id, run_id, role, content,
                                   tool_calls_summary, created_at
                            FROM app.department_ai_messages
                            WHERE run_id = %s AND role = 'assistant'
                            LIMIT 1
                            """,
                            (str(run_id),),
                        ).fetchone()
                        assistant_msg = _row_to_message(fallback_row) if fallback_row else None

            conn.execute(
                """
                SELECT app.finish_department_ai_run(
                    %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s
                )
                """,
                (
                    str(run_id),
                    result.status,
                    result.steps_used,
                    result.tool_calls_used,
                    result.duration_ms,
                    result.error_code,
                    result.error_detail,
                    json.dumps(result.checkpoint_state, default=str),
                    json.dumps(result.tool_receipts, default=str),
                    result.elapsed_active_ms,
                ),
            )
            self._audit(
                conn,
                grievance_id=None,
                action="department_ai.run_finished",
                target_table="app.department_ai_runs",
                target_id=str(run_id),
                outcome="SUCCEEDED"
                if result.status in {"completed", "waiting_for_input"}
                else "FAILED",
                metadata={
                    "status": result.status,
                    "steps_used": result.steps_used,
                    "tool_calls_used": result.tool_calls_used,
                    "duration_ms": result.duration_ms,
                    "error_code": result.error_code,
                },
            )
            detail = self._hydrate_thread_detail_in_conn(conn, thread_id)
            run_rec = next(r for r in detail.runs if r.id == run_id)
            off_msg = next(m for m in detail.messages if m.run_id == run_id and m.role == "officer")
            return OfficerChatTurnResponse(
                thread_id=thread_id,
                run=run_rec,
                officer_message=off_msg,
                assistant_message=assistant_msg,
                execution_events=[
                    ev
                    for ev in detail.execution_events
                    if ev.safe_payload.get("run_id") == str(run_id)
                ][-30:],
            )
