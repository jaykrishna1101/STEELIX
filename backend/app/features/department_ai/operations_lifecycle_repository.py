"""Employee lifecycle, run cancellation, job recovery & dashboard queries mixin."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.core.config import Settings
from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.operations_schemas import (
    ActiveRunOperationsView,
    ConnectorHealthSummary,
    EmployeeOperationsItem,
    KnowledgeHealthSummary,
    OperationsDashboardResponse,
    ProviderHealthView,
    QueueHealthSummary,
    RecentAuditItem,
    WorkflowJobView,
)
from app.features.department_ai.schemas import (
    DepartmentAgentRecord,
)


def _compute_provider_health(settings: Settings) -> list[ProviderHealthView]:
    providers: list[ProviderHealthView] = []
    gemini_key = bool(
        (settings.gemini_api_key or "").strip() or (settings.llm_api_key or "").strip()
    )
    providers.append(
        ProviderHealthView(
            provider_id="google_gemini",
            configured=gemini_key,
            model_name=settings.llm_model or "gemini-2.5-flash",
            status="configured" if gemini_key else "unconfigured",
            detail=(
                "Gemini API credentials present."
                if gemini_key
                else "Gemini / LLM provider credentials not configured."
            ),
        )
    )
    openai_key = bool((settings.openai_api_key or "").strip())
    providers.append(
        ProviderHealthView(
            provider_id="openai_compatible",
            configured=openai_key,
            model_name=settings.llm_model if openai_key else None,
            status="configured" if openai_key else "unconfigured",
            detail="OpenAI credentials configured."
            if openai_key
            else "No OPENAI_API_KEY configured.",
        )
    )
    emb_key = bool(
        (settings.embedding_api_key or "").strip()
        or (settings.gemini_api_key or "").strip()
        or openai_key
    )
    providers.append(
        ProviderHealthView(
            provider_id="embedding_provider",
            configured=emb_key,
            model_name=settings.embedding_model or "gemini-embedding-001",
            status="configured" if emb_key else "unconfigured",
            detail=(
                f"Embedding model {settings.embedding_model} ({settings.embedding_version})."
                if emb_key
                else "No live embedding API key configured; RAG ingestion stays unindexed."
            ),
        )
    )
    return providers


class _OperationsLifecycleMixin:
    def _require_admin(self, conn: Any, actor_user_id: UUID) -> None:
        row = conn.execute("SELECT app.is_platform_admin(%s)", (str(actor_user_id),)).fetchone()
        if not row or not bool(row[0]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Platform admin privilege required.",
            )

    def _resolve_staff_scope(
        self, conn: Any, actor_user_id: UUID, requested_dept_id: UUID | None
    ) -> tuple[bool, list[UUID]]:
        row = conn.execute("SELECT app.is_platform_admin(%s)", (str(actor_user_id),)).fetchone()
        if row and bool(row[0]):
            return True, ([requested_dept_id] if requested_dept_id else [])
        rows = conn.execute(
            """
            SELECT department_id
            FROM app.staff_assignments
            WHERE user_id = %s AND is_active = true
              AND role IN ('officer', 'supervisor', 'admin')
              AND department_id IS NOT NULL
            """,
            (str(actor_user_id),),
        ).fetchall()
        assigned = [r[0] for r in rows]
        if not assigned:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Active department staff assignment required.",
            )
        if requested_dept_id is not None:
            if requested_dept_id not in assigned:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Unauthorized department operations scope.",
                )
            return False, [requested_dept_id]
        return False, assigned

    def set_employee_status(
        self,
        actor_user_id: UUID,
        department_id: UUID,
        *,
        target_status: str,
        reason: str,
        expected_draft_version: int | None,
    ) -> DepartmentAgentRecord:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)
            row = conn.execute(
                """
                SELECT id, draft_version, status
                FROM app.department_agents
                WHERE department_id = %s
                FOR UPDATE
                """,
                (str(department_id),),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Department AI employee not found.")
            if expected_draft_version is not None and int(row[1]) != expected_draft_version:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Employee configuration changed concurrently (expected v"
                        f"{expected_draft_version}, found v{row[1]})."
                    ),
                )
            conn.execute(
                """
                UPDATE app.department_agents
                SET status = %s,
                    draft_version = draft_version + 1,
                    updated_by = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (target_status, str(actor_user_id), str(row[0])),
            )
            conn.execute(
                """
                SELECT app.append_audit_event(
                    NULL::uuid, 'system', %s, 'app.department_agents',
                    %s, 'department-ai-ops-v1', 'SUCCEEDED', %s::jsonb
                )
                """,
                (
                    f"department_ai.employee_{target_status}",
                    str(row[0]),
                    json.dumps(
                        {"department_id": str(department_id), "reason": redact_secrets(reason)}
                    ),
                ),
            )
        emp = self._ai_repo.get_employee_by_department(actor_user_id, department_id)
        assert emp is not None
        return emp

    def rollback_employee_revision(
        self,
        actor_user_id: UUID,
        department_id: UUID,
        *,
        target_revision_id: UUID,
        note: str,
        expected_draft_version: int | None,
    ) -> DepartmentAgentRecord:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_admin(conn, actor_user_id)
            ag_row = conn.execute(
                """
                SELECT id, draft_version, active_published_revision_id
                FROM app.department_agents
                WHERE department_id = %s
                FOR UPDATE
                """,
                (str(department_id),),
            ).fetchone()
            if not ag_row:
                raise HTTPException(status_code=404, detail="Department AI employee not found.")
            if expected_draft_version is not None and int(ag_row[1]) != expected_draft_version:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Draft changed concurrently (expected v{expected_draft_version}, found v"
                        f"{ag_row[1]})."
                    ),
                )
            rev_row = conn.execute(
                """
                SELECT id, revision_number
                FROM app.department_agent_revisions
                WHERE id = %s AND department_id = %s
                """,
                (str(target_revision_id), str(department_id)),
            ).fetchone()
            if not rev_row:
                raise HTTPException(
                    status_code=404,
                    detail="Target immutable revision not found for this department.",
                )

            conn.execute(
                """
                UPDATE app.department_agents
                SET active_published_revision_id = %s,
                    draft_version = draft_version + 1,
                    updated_by = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (str(target_revision_id), str(actor_user_id), str(ag_row[0])),
            )
            conn.execute(
                """
                SELECT app.append_audit_event(
                    NULL::uuid, 'system', 'department_ai.revision_rolled_back',
                    'app.department_agent_revisions', %s, 'department-ai-ops-v1',
                    'SUCCEEDED', %s::jsonb
                )
                """,
                (
                    str(target_revision_id),
                    json.dumps(
                        {
                            "department_id": str(department_id),
                            "previous_revision_id": str(ag_row[2]) if ag_row[2] else None,
                            "target_revision_number": int(rev_row[1]),
                            "note": redact_secrets(note),
                        }
                    ),
                ),
            )
        emp = self._ai_repo.get_employee_by_department(actor_user_id, department_id)
        assert emp is not None
        return emp

    def cancel_run(
        self, actor_user_id: UUID, run_id: UUID, *, reason: str
    ) -> ActiveRunOperationsView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            is_admin, scoped_depts = self._resolve_staff_scope(conn, actor_user_id, None)
            run_row = conn.execute(
                """
                SELECT r.id, r.run_kind, r.department_id, d.department_name,
                       COALESCE(wi.grievance_id, th.grievance_id) AS grievance_id,
                       g.tracking_ref, r.status, r.published_revision_id,
                       r.published_revision_number,
                       r.steps_used, r.tool_calls_used, r.workflow_run_id, r.work_item_id,
                       r.started_at, r.created_at
                FROM app.department_ai_runs r
                JOIN app.departments d ON d.id = r.department_id
                LEFT JOIN app.department_ai_work_items wi ON wi.id = r.work_item_id
                LEFT JOIN app.department_ai_threads th ON th.id = r.thread_id
                LEFT JOIN app.grievances g ON g.id = COALESCE(wi.grievance_id, th.grievance_id)
                WHERE r.id = %s
                FOR UPDATE OF r
                """,
                (str(run_id),),
            ).fetchone()
            if not run_row:
                raise HTTPException(status_code=404, detail="Department AI run not found.")
            if not is_admin and run_row[2] not in scoped_depts:
                raise HTTPException(status_code=403, detail="Unauthorized department run scope.")
            if run_row[6] in {"completed", "failed", "cancelled"}:
                raise HTTPException(
                    status_code=409,
                    detail=f"Run is already terminal ({run_row[6]}) and cannot be cancelled.",
                )

        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            upd_run = conn.execute(
                """
                UPDATE app.department_ai_runs
                SET status = 'cancelled',
                    error_code = 'CANCELLED_BY_OPERATOR',
                    error_detail = %s,
                    completed_at = now()
                WHERE id = %s
                  AND status NOT IN ('completed', 'failed', 'cancelled')
                RETURNING id
                """,
                (redact_secrets(reason)[:400], str(run_id)),
            ).fetchone()
            if upd_run is None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Run transitioned to terminal state concurrently and cannot be cancelled."
                    ),
                )
            conn.execute(
                """
                UPDATE app.workflow_runs
                SET status = 'CANCELLED', completed_at = now(), updated_at = now()
                WHERE id = %s
                """,
                (str(run_row[11]),),
            )
            if run_row[12] is not None:
                conn.execute(
                    """
                    UPDATE app.department_ai_work_items
                    SET status = 'HANDLED', result_summary = %s, completed_at = now()
                    WHERE id = %s
                    """,
                    (f"Cancelled: {redact_secrets(reason)[:200]}", str(run_row[12])),
                )
            conn.execute(
                """
                SELECT app.append_audit_event(
                    %s::uuid, 'system', 'department_ai.run_cancelled',
                    'app.department_ai_runs', %s, 'department-ai-ops-v1', 'SUCCEEDED', %s::jsonb
                )
                """,
                (
                    str(run_row[4]) if run_row[4] else None,
                    str(run_id),
                    json.dumps({"reason": redact_secrets(reason)[:300]}),
                ),
            )
        return ActiveRunOperationsView(
            run_id=run_row[0],
            run_kind=run_row[1],
            department_id=run_row[2],
            department_name=run_row[3],
            grievance_id=run_row[4],
            tracking_ref=run_row[5],
            status="cancelled",
            pinned_revision_id=run_row[7],
            pinned_revision_number=int(run_row[8]),
            steps_used=int(run_row[9]),
            tool_calls_used=int(run_row[10]),
            error_code="CANCELLED_BY_OPERATOR",
            error_detail=redact_secrets(reason)[:400],
            started_at=run_row[13],
            created_at=run_row[14],
        )

    def retry_workflow_job(
        self, actor_user_id: UUID, job_id: UUID, *, force: bool, reason: str
    ) -> WorkflowJobView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            is_admin, scoped_depts = self._resolve_staff_scope(conn, actor_user_id, None)

        allowed_retry_statuses = (
            ("PENDING", "FAILED", "LEASED", "CANCELLED", "DEAD_LETTER")
            if force
            else ("PENDING", "FAILED", "LEASED", "CANCELLED")
        )
        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            j_row = conn.execute(
                """
                SELECT j.id, j.job_type, j.grievance_id, g.tracking_ref, g.department_id,
                       d.department_name, j.status, j.attempt_count, j.last_error_code,
                       j.lease_until, j.updated_at
                FROM app.workflow_jobs j
                LEFT JOIN app.grievances g ON g.id = j.grievance_id
                LEFT JOIN app.departments d ON d.id = g.department_id
                WHERE j.id = %s
                """,
                (str(job_id),),
            ).fetchone()
            if not j_row:
                raise HTTPException(status_code=404, detail="Workflow job not found.")
            if not is_admin and j_row[4] not in scoped_depts:
                raise HTTPException(status_code=403, detail="Unauthorized workflow job scope.")
            if j_row[6] == "COMPLETED":
                raise HTTPException(
                    status_code=409, detail="Completed workflow job cannot be retried."
                )
            if j_row[6] == "DEAD_LETTER" and not force:
                raise HTTPException(
                    status_code=409,
                    detail="Dead-letter job requires explicit force=true retry override.",
                )
            lease_until = j_row[9]
            if (
                j_row[6] == "LEASED"
                and isinstance(lease_until, datetime)
                and (
                    (lease_until if lease_until.tzinfo else lease_until.replace(tzinfo=UTC))
                    > datetime.now(UTC)
                )
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Workflow job currently holds an active lease; wait for lease expiry "
                        "or cancel instead of forcing retry."
                    ),
                )

            reset_attempts = j_row[6] == "DEAD_LETTER" and force
            upd = conn.execute(
                """
                UPDATE app.workflow_jobs
                SET status = 'PENDING',
                    attempt_count = CASE WHEN %s THEN 0 ELSE attempt_count END,
                    lease_owner = NULL,
                    lease_until = NULL,
                    next_retry_at = now(),
                    last_error_code = NULL,
                    updated_at = now()
                WHERE id = %s
                  AND status = ANY(%s)
                  AND (status <> 'LEASED' OR lease_until IS NULL OR lease_until <= now())
                RETURNING updated_at
                """,
                (reset_attempts, str(job_id), list(allowed_retry_statuses)),
            ).fetchone()
            if upd is None:
                raise HTTPException(
                    status_code=409,
                    detail="Workflow job state changed concurrently and cannot be retried.",
                )
            conn.execute(
                """
                SELECT app.append_audit_event(
                    %s::uuid, 'system', 'workflow_job.retried',
                    'app.workflow_jobs', %s, 'department-ai-ops-v1', 'SUCCEEDED', %s::jsonb
                )
                """,
                (
                    str(j_row[2]) if j_row[2] else None,
                    str(job_id),
                    json.dumps({"force": force, "reason": redact_secrets(reason)[:200]}),
                ),
            )
            return WorkflowJobView(
                id=j_row[0],
                job_type=j_row[1],
                grievance_id=j_row[2],
                tracking_ref=j_row[3],
                department_id=j_row[4],
                department_name=j_row[5],
                status="PENDING",
                attempt_count=0 if reset_attempts else int(j_row[7]),
                last_error_code=None,
                lease_until=None,
                is_stale_lease=False,
                updated_at=upd[0] if upd else j_row[10],
            )

    def move_job_to_dead_letter(
        self, actor_user_id: UUID, job_id: UUID, *, reason: str
    ) -> WorkflowJobView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            is_admin, scoped_depts = self._resolve_staff_scope(conn, actor_user_id, None)

        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            j_row = conn.execute(
                """
                SELECT j.id, j.job_type, j.grievance_id, g.tracking_ref, g.department_id,
                       d.department_name, j.status, j.attempt_count, j.updated_at
                FROM app.workflow_jobs j
                LEFT JOIN app.grievances g ON g.id = j.grievance_id
                LEFT JOIN app.departments d ON d.id = g.department_id
                WHERE j.id = %s
                """,
                (str(job_id),),
            ).fetchone()
            if not j_row:
                raise HTTPException(status_code=404, detail="Workflow job not found.")
            if not is_admin and j_row[4] not in scoped_depts:
                raise HTTPException(status_code=403, detail="Unauthorized workflow job scope.")
            if j_row[6] in ("COMPLETED", "DEAD_LETTER"):
                raise HTTPException(
                    status_code=409,
                    detail="Workflow job is already completed or dead-lettered.",
                )

            upd = conn.execute(
                """
                UPDATE app.workflow_jobs
                SET status = 'DEAD_LETTER',
                    lease_owner = NULL,
                    lease_until = NULL,
                    last_error_code = %s,
                    updated_at = now()
                WHERE id = %s
                  AND status IN ('PENDING', 'FAILED', 'LEASED', 'CANCELLED')
                RETURNING updated_at
                """,
                (redact_secrets(reason)[:80], str(job_id)),
            ).fetchone()
            if upd is None:
                raise HTTPException(
                    status_code=409,
                    detail="Workflow job is already completed or dead-lettered.",
                )
            conn.execute(
                """
                SELECT app.append_audit_event(
                    %s::uuid, 'system', 'workflow_job.dead_lettered',
                    'app.workflow_jobs', %s, 'department-ai-ops-v1', 'SUCCEEDED', %s::jsonb
                )
                """,
                (
                    str(j_row[2]) if j_row[2] else None,
                    str(job_id),
                    json.dumps({"reason": redact_secrets(reason)[:200]}),
                ),
            )
            return WorkflowJobView(
                id=j_row[0],
                job_type=j_row[1],
                grievance_id=j_row[2],
                tracking_ref=j_row[3],
                department_id=j_row[4],
                department_name=j_row[5],
                status="DEAD_LETTER",
                attempt_count=int(j_row[7]),
                last_error_code=redact_secrets(reason)[:80],
                lease_until=None,
                is_stale_lease=False,
                updated_at=upd[0] if upd else j_row[8],
            )

    def get_operations_dashboard(
        self, actor_user_id: UUID, *, department_id: UUID | None = None
    ) -> OperationsDashboardResponse:
        self._activate_due_splits_best_effort()
        with self._open_rls(actor_user_id, self._settings) as conn:
            is_admin, scoped_depts = self._resolve_staff_scope(conn, actor_user_id, department_id)
            dept_filter_sql = "" if is_admin and not scoped_depts else "AND d.id = ANY(%s::uuid[])"
            dept_param: tuple[Any, ...] = (
                () if (is_admin and not scoped_depts) else ([str(d) for d in scoped_depts],)
            )

            emp_rows = conn.execute(
                f"""
                SELECT d.id, d.source_department_id, d.department_name, d.lifecycle_status,
                       da.id, da.employee_name, COALESCE(da.status, 'unconfigured'),
                       da.draft_version, da.active_published_revision_id,
                       r.revision_number, da.operational_limits,
                       (
                           SELECT count(*) FROM app.department_ai_runs dr
                           WHERE dr.department_id = d.id
                             AND dr.created_at >= date_trunc('day', now())
                       ) AS daily_runs_used
                FROM app.departments d
                LEFT JOIN app.department_agents da ON da.department_id = d.id
                LEFT JOIN app.department_agent_revisions r ON r.id = da.active_published_revision_id
                WHERE TRUE {dept_filter_sql}
                ORDER BY d.source_department_id ASC
                """,
                dept_param,
            ).fetchall()

            employees: list[EmployeeOperationsItem] = []
            for r in emp_rows:
                limits = r[10] if isinstance(r[10], dict) else json.loads(r[10] or "{}")
                employees.append(
                    EmployeeOperationsItem(
                        department_id=r[0],
                        source_department_id=r[1],
                        department_name=r[2],
                        lifecycle_status=r[3],
                        employee_id=r[4],
                        employee_name=r[5],
                        status=r[6],
                        draft_version=int(r[7]) if r[7] is not None else None,
                        active_published_revision_id=r[8],
                        active_published_revision_number=int(r[9]) if r[9] is not None else None,
                        daily_runs_used=int(r[11] or 0),
                        max_daily_runs=limits.get("max_daily_runs"),
                        max_steps_per_run=limits.get("max_steps_per_run"),
                        max_tool_calls_per_run=limits.get("max_tool_calls_per_run"),
                        timeout_seconds=limits.get("timeout_seconds"),
                    )
                )

            run_where = (
                "" if (is_admin and not scoped_depts) else "AND r.department_id = ANY(%s::uuid[])"
            )
            active_run_rows = conn.execute(
                f"""
                SELECT r.id, r.run_kind, r.department_id, d.department_name,
                       COALESCE(wi.grievance_id, th.grievance_id) AS grievance_id,
                       g.tracking_ref, r.status, r.published_revision_id,
                       r.published_revision_number,
                       r.steps_used, r.tool_calls_used, r.error_code, r.error_detail,
                       r.started_at, r.created_at
                FROM app.department_ai_runs r
                JOIN app.departments d ON d.id = r.department_id
                LEFT JOIN app.department_ai_work_items wi ON wi.id = r.work_item_id
                LEFT JOIN app.department_ai_threads th ON th.id = r.thread_id
                LEFT JOIN app.grievances g ON g.id = COALESCE(wi.grievance_id, th.grievance_id)
                WHERE r.status IN ('queued', 'running', 'waiting_for_input', 'interrupted',
                    'failed')
                  {run_where}
                ORDER BY r.created_at DESC
                LIMIT 25
                """,
                dept_param,
            ).fetchall()
            active_runs = [
                ActiveRunOperationsView(
                    run_id=r[0],
                    run_kind=r[1],
                    department_id=r[2],
                    department_name=r[3],
                    grievance_id=r[4],
                    tracking_ref=r[5],
                    status=r[6],
                    pinned_revision_id=r[7],
                    pinned_revision_number=int(r[8]),
                    steps_used=int(r[9]),
                    tool_calls_used=int(r[10]),
                    error_code=r[11],
                    error_detail=r[12],
                    started_at=r[13],
                    created_at=r[14],
                )
                for r in active_run_rows
            ]

            k_where = (
                "" if (is_admin and not scoped_depts) else "AND department_id = ANY(%s::uuid[])"
            )
            k_row = conn.execute(
                f"""
                SELECT
                    count(*) FILTER (WHERE deleted_at IS NULL),
                    count(*) FILTER (WHERE deleted_at IS NULL AND ingestion_status = 'indexed'),
                    count(*) FILTER (WHERE deleted_at IS NULL AND ingestion_status = 'stale'),
                    count(*) FILTER (
                        WHERE deleted_at IS NULL AND ingestion_status = 'failed_provider'
                    ),
                    count(*) FILTER (WHERE deleted_at IS NULL AND ingestion_status = 'revoked')
                FROM app.department_knowledge_sources
                WHERE TRUE {k_where}
                """,
                dept_param,
            ).fetchone()
            assert k_row is not None
            k_total, k_idx, k_stale, k_fail, k_rev = [int(x or 0) for x in k_row]
            k_health = KnowledgeHealthSummary(
                total_sources=k_total,
                indexed_sources=k_idx,
                stale_sources=k_stale,
                failed_sources=k_fail,
                revoked_sources=k_rev,
                status="empty"
                if k_total == 0
                else ("degraded" if (k_stale > 0 or k_fail > 0) else "healthy"),
            )

            c_where = (
                "" if (is_admin and not scoped_depts) else "AND da.department_id = ANY(%s::uuid[])"
            )
            c_row = conn.execute(
                f"""
                SELECT count(*),
                       count(*) FILTER (WHERE cb.verification_status = 'verified'),
                       count(*) FILTER (WHERE cb.verification_status IN ('failed', 'unavailable')),
                       count(*) FILTER (WHERE cb.verification_status = 'unverified'),
                       count(*) FILTER (
                           WHERE cb.is_enabled = true
                             AND cb.connector_type IN ('mcp', 'webhook', 'database')
                       )
                FROM app.agent_connector_bindings cb
                JOIN app.department_agents da ON da.id = cb.department_agent_id
                WHERE TRUE {c_where}
                """,
                dept_param,
            ).fetchone()
            mb_where = (
                "" if (is_admin and not scoped_depts) else "AND department_id = ANY(%s::uuid[])"
            )
            mb_row = conn.execute(
                f"""
                SELECT count(*) FILTER (WHERE status = 'connected'),
                       count(*) FILTER (WHERE status IN ('revoked', 'error'))
                FROM app.department_mailbox_connections
                WHERE TRUE {mb_where}
                """,
                dept_param,
            ).fetchone()
            conn_health = ConnectorHealthSummary(
                total_connectors=int(c_row[0] or 0) if c_row else 0,
                verified_connectors=int(c_row[1] or 0) if c_row else 0,
                failed_connectors=int(c_row[2] or 0) if c_row else 0,
                unverified_connectors=int(c_row[3] or 0) if c_row else 0,
                non_operational_connectors=int(c_row[4] or 0) if c_row else 0,
                mailboxes_connected=int(mb_row[0] or 0) if mb_row else 0,
                mailboxes_error=int(mb_row[1] or 0) if mb_row else 0,
            )

            ap_where = (
                "" if (is_admin and not scoped_depts) else "AND department_id = ANY(%s::uuid[])"
            )
            ap_cnt = conn.execute(
                f"SELECT count(*) FROM app.ai_action_approvals WHERE status = 'PENDING' {ap_where}",
                dept_param,
            ).fetchone()

        job_where = (
            "" if (is_admin and not scoped_depts) else "AND g.department_id = ANY(%s::uuid[])"
        )
        with self._open_svc(self._settings, actor_user_id=actor_user_id) as svc_conn:
            q_row = svc_conn.execute(
                f"""
                SELECT
                    count(*) FILTER (WHERE j.status = 'PENDING'),
                    count(*) FILTER (WHERE j.status = 'LEASED'),
                    count(*) FILTER (WHERE j.status = 'LEASED' AND j.lease_until < now()),
                    count(*) FILTER (WHERE j.status = 'FAILED'),
                    count(*) FILTER (WHERE j.status = 'DEAD_LETTER'),
                    count(*) FILTER (WHERE j.status = 'COMPLETED')
                FROM app.workflow_jobs j
                LEFT JOIN app.grievances g ON g.id = j.grievance_id
                WHERE TRUE {job_where}
                """,
                dept_param,
            ).fetchone()
            assert q_row is not None
            stale_leased, failed_j, dlq_j = int(q_row[2]), int(q_row[3]), int(q_row[4])
            queue_health = QueueHealthSummary(
                pending_jobs=int(q_row[0]),
                leased_jobs=int(q_row[1]),
                stale_leased_jobs=stale_leased,
                failed_jobs=failed_j,
                dead_letter_jobs=dlq_j,
                completed_jobs=int(q_row[5]),
                status="degraded" if (dlq_j > 0 or failed_j > 0 or stale_leased > 0) else "healthy",
            )

            bad_jobs_rows = svc_conn.execute(
                f"""
                SELECT j.id, j.job_type, j.grievance_id, g.tracking_ref, g.department_id,
                       d.department_name, j.status, j.attempt_count, j.last_error_code,
                       j.lease_until, (j.status = 'LEASED' AND j.lease_until < now()) AS is_stale,
                       j.updated_at
                FROM app.workflow_jobs j
                LEFT JOIN app.grievances g ON g.id = j.grievance_id
                LEFT JOIN app.departments d ON d.id = g.department_id
                WHERE (
                    j.status IN ('FAILED', 'DEAD_LETTER')
                    OR (j.status = 'LEASED' AND j.lease_until < now())
                )
                  {job_where}
                ORDER BY j.updated_at DESC
                LIMIT 25
                """,
                dept_param,
            ).fetchall()
            bad_jobs = [
                WorkflowJobView(
                    id=r[0],
                    job_type=r[1],
                    grievance_id=r[2],
                    tracking_ref=r[3],
                    department_id=r[4],
                    department_name=r[5],
                    status=r[6],
                    attempt_count=int(r[7]),
                    last_error_code=r[8],
                    lease_until=r[9],
                    is_stale_lease=bool(r[10]),
                    updated_at=r[11],
                )
                for r in bad_jobs_rows
            ]

            audit_rows = (
                svc_conn.execute(
                    """
                    SELECT ae.id, ae.actor_kind, ae.action, ae.target_table, ae.target_id,
                           ae.outcome, ae.safe_metadata, ae.occurred_at
                    FROM app.audit_events ae
                    ORDER BY ae.occurred_at DESC
                    LIMIT 20
                    """
                ).fetchall()
                if (is_admin and not scoped_depts)
                else svc_conn.execute(
                    """
                    SELECT ae.id, ae.actor_kind, ae.action, ae.target_table, ae.target_id,
                           ae.outcome, ae.safe_metadata, ae.occurred_at
                    FROM app.audit_events ae
                    LEFT JOIN app.grievances g ON g.id = ae.grievance_id
                    WHERE (g.department_id = ANY(%s::uuid[]) OR ae.actor_user_id = %s::uuid)
                    ORDER BY ae.occurred_at DESC
                    LIMIT 20
                    """,
                    ([str(d) for d in scoped_depts], str(actor_user_id)),
                ).fetchall()
            )
            audits = [
                RecentAuditItem(
                    id=a[0],
                    actor_kind=a[1],
                    action=a[2],
                    target_table=a[3],
                    target_id=a[4],
                    outcome=a[5],
                    metadata=dict(a[6] or {}),
                    created_at=a[7],
                )
                for a in audit_rows
            ]

        return OperationsDashboardResponse(
            scope="platform_admin" if is_admin else "department_staff",
            providers=_compute_provider_health(self._settings),
            queue_health=queue_health,
            knowledge_health=k_health,
            connector_health=conn_health,
            employees=employees,
            failed_or_dead_letter_jobs=bad_jobs,
            active_or_blocked_runs=active_runs,
            pending_approvals_count=int(ap_cnt[0] or 0) if ap_cnt else 0,
            recent_audit_events=audits,
        )
