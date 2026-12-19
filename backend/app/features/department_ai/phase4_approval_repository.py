"""Human approval queue & deterministic effect execution mixin for Phase 4."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import psycopg
from fastapi import HTTPException, status

from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.action_policy_and_execution import (
    compute_action_digest,
    sanitize_action_payload,
)
from app.features.department_ai.phase4_schemas import (
    AiActionApprovalRecord,
    ApprovalActionType,
    ApprovalDecisionRequest,
    DepartmentWorkExecutionRecord,
)
from app.features.status_transitions.schemas import ALLOWED_TRANSITIONS, TransitionRequest
from app.features.status_transitions.service import (
    _fetch_actor_assignments,
    apply_status_transition_in_tx,
)


class _Phase4ApprovalRepoMixin:
    @staticmethod
    def _row_to_approval(row: tuple[Any, ...]) -> AiActionApprovalRecord:
        return AiActionApprovalRecord(
            id=row[0],
            assignment_id=row[1],
            work_item_id=row[2],
            run_id=row[3],
            grievance_id=row[4],
            tracking_ref=row[5],
            department_id=row[6],
            department_name=row[7],
            jurisdiction_id=row[8],
            requesting_agent_id=row[9],
            requesting_employee_name=row[10],
            requesting_revision_id=row[11],
            requested_by_user_id=row[12],
            tool_name=str(row[13]),
            action_type=row[14],
            target_table=str(row[15]),
            target_id=str(row[16]),
            action_payload=dict(row[17] or {}),
            action_digest=str(row[18]),
            expected_case_version=int(row[19]),
            scope_snapshot=dict(row[20] or {}),
            rationale=str(row[21] or ""),
            status=row[22],
            expires_at=row[23],
            decided_by_user_id=row[24],
            decided_at=row[25],
            decision_note=row[26],
            executed_at=row[27],
            execution_idempotency_key=str(row[28]),
            execution_result=row[29],
            created_at=row[30],
            updated_at=row[31],
        )

    _APPROVAL_SELECT_SQL = """
        SELECT
            ap.id, ap.assignment_id, ap.work_item_id, ap.run_id, ap.grievance_id,
            g.tracking_ref, ap.department_id, d.department_name, ap.jurisdiction_id,
            ap.requesting_agent_id, da.employee_name, ap.requesting_revision_id,
            ap.requested_by_user_id, ap.tool_name, ap.action_type, ap.target_table,
            ap.target_id, ap.action_payload, ap.action_digest, ap.expected_case_version,
            ap.scope_snapshot, ap.rationale, ap.status, ap.expires_at,
            ap.decided_by_user_id, ap.decided_at, ap.decision_note, ap.executed_at,
            ap.execution_idempotency_key, ap.execution_result, ap.created_at, ap.updated_at
        FROM app.ai_action_approvals ap
        JOIN app.grievances g ON g.id = ap.grievance_id
        JOIN app.departments d ON d.id = ap.department_id
        LEFT JOIN app.department_agents da ON da.id = ap.requesting_agent_id
    """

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
        sanitized = sanitize_action_payload(action_payload)
        digest = compute_action_digest(
            action_type=action_type,
            target_id=target_id,
            action_payload=sanitized,
            department_id=department_id,
        )
        expires_at = datetime.now(UTC) + timedelta(minutes=max(5, ttl_minutes))
        with self._open_tx(actor_user_id, is_system_worker) as conn:
            existing = conn.execute(
                self._APPROVAL_SELECT_SQL + " WHERE ap.execution_idempotency_key = %s LIMIT 1",
                (execution_idempotency_key,),
            ).fetchone()
            if existing is not None:
                return self._row_to_approval(existing)

            inserted = conn.execute(
                """
                INSERT INTO app.ai_action_approvals (
                    assignment_id, work_item_id, run_id, grievance_id,
                    department_id, jurisdiction_id, requesting_agent_id,
                    requesting_revision_id, requested_by_user_id, tool_name,
                    action_type, target_table, target_id, action_payload,
                    action_digest, expected_case_version, scope_snapshot,
                    rationale, status, expires_at, execution_idempotency_key
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, 'app.grievances', %s, %s::jsonb, %s, %s, %s::jsonb,
                    %s, 'PENDING', %s, %s
                )
                RETURNING id
                """,
                (
                    str(assignment_id) if assignment_id else None,
                    str(work_item_id) if work_item_id else None,
                    str(run_id) if run_id else None,
                    str(grievance_id),
                    str(department_id),
                    str(jurisdiction_id) if jurisdiction_id else None,
                    str(requesting_agent_id) if requesting_agent_id else None,
                    str(requesting_revision_id) if requesting_revision_id else None,
                    str(actor_user_id),
                    tool_name,
                    action_type,
                    target_id,
                    json.dumps(sanitized, default=str),
                    digest,
                    expected_case_version,
                    json.dumps(scope_snapshot, default=str),
                    redact_secrets(rationale)[:1000],
                    expires_at,
                    execution_idempotency_key,
                ),
            ).fetchone()
            assert inserted is not None
            row = conn.execute(
                self._APPROVAL_SELECT_SQL + " WHERE ap.id = %s LIMIT 1",
                (str(inserted[0]),),
            ).fetchone()
            assert row is not None
            return self._row_to_approval(row)

    def list_approvals(
        self,
        actor_user_id: UUID,
        *,
        status_filter: str = "all",
        grievance_ref_or_id: str | None = None,
    ) -> list[AiActionApprovalRecord]:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_staff(conn, actor_user_id)
            clauses: list[str] = []
            params: list[Any] = []
            if status_filter != "all":
                clauses.append("ap.status = %s")
                params.append(status_filter.upper())
            if grievance_ref_or_id:
                cleaned = grievance_ref_or_id.strip()
                try:
                    clauses.append("ap.grievance_id = %s")
                    params.append(str(UUID(cleaned)))
                except ValueError:
                    clauses.append("UPPER(g.tracking_ref) = UPPER(%s)")
                    params.append(cleaned)
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                self._APPROVAL_SELECT_SQL + f" {where_sql} ORDER BY ap.created_at DESC LIMIT 60",
                tuple(params),
            ).fetchall()
            return [self._row_to_approval(r) for r in rows]

    def get_approval(self, actor_user_id: UUID, approval_id: UUID) -> AiActionApprovalRecord:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_staff(conn, actor_user_id)
            row = conn.execute(
                self._APPROVAL_SELECT_SQL + " WHERE ap.id = %s LIMIT 1",
                (str(approval_id),),
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Approval request not found.")
            return self._row_to_approval(row)

    def decide_and_execute_approval(
        self,
        actor_user_id: UUID,
        approval_id: UUID,
        payload: ApprovalDecisionRequest,
    ) -> tuple[AiActionApprovalRecord, bool, DepartmentWorkExecutionRecord | None]:
        # Persist EXPIRED / stale-version FAILED states in a committed tx so 409 does not roll them
        # back.
        pre_error_detail: str | None = None
        staff_role = "supervisor"
        with self._open_rls(actor_user_id, self._settings) as pre_conn:
            staff_role = self._require_staff(pre_conn, actor_user_id)
            if staff_role not in {"supervisor", "admin"}:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Supervisor or admin authority required to decide AI approvals.",
                )
            pre_row = pre_conn.execute(
                """
                SELECT ap.status, ap.expires_at, ap.expected_case_version, g.version
                FROM app.ai_action_approvals ap
                JOIN app.grievances g ON g.id = ap.grievance_id
                WHERE ap.id = %s
                FOR UPDATE OF ap
                """,
                (str(approval_id),),
            ).fetchone()
            if pre_row is not None and str(pre_row[0]) == "PENDING":
                if pre_row[1] is not None and pre_row[1] < datetime.now(UTC):
                    pre_conn.execute(
                        """
                        UPDATE app.ai_action_approvals
                        SET status = 'EXPIRED',
                            decision_note = 'Expired before supervisor decision.',
                            updated_at = now()
                        WHERE id = %s AND status = 'PENDING'
                        """,
                        (str(approval_id),),
                    )
                    pre_error_detail = "Approval request has expired."
                elif int(pre_row[3]) != int(pre_row[2]) or (
                    payload.expected_case_version is not None
                    and int(pre_row[3]) != payload.expected_case_version
                ):
                    pre_conn.execute(
                        """
                        UPDATE app.ai_action_approvals
                        SET status = 'FAILED',
                            decision_note = 'Case version changed since proposal.',
                            updated_at = now()
                        WHERE id = %s AND status = 'PENDING'
                        """,
                        (str(approval_id),),
                    )
                    pre_error_detail = (
                        f"Stale case version: expected {pre_row[2]}, current is {pre_row[3]}."
                    )
        if pre_error_detail is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=pre_error_detail)

        try:
            with self._open_rls(actor_user_id, self._settings) as conn:
                row = conn.execute(
                    """
                    SELECT approval_id, status, grievance_id, department_id, action_type,
                           tool_name, expected_case_version, current_case_version,
                           action_digest, action_payload, assignment_id, work_item_id, run_id
                    FROM app.decide_ai_action_approval(%s, %s, %s, %s)
                    """,
                    (
                        str(approval_id),
                        payload.decision,
                        payload.decision_note,
                        payload.expected_case_version,
                    ),
                ).fetchone()
                assert row is not None
                grievance_id = row[2]
                dept_id = row[3]
                action_type = str(row[4])
                action_payload = dict(row[9] or {})
                expected_digest = compute_action_digest(
                    action_type=action_type,  # type: ignore[arg-type]
                    target_id=str(grievance_id),
                    action_payload=sanitize_action_payload(action_payload),
                    department_id=dept_id,
                )
                if expected_digest != str(row[8]):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Approval action digest mismatch; execution aborted.",
                    )

                executed = False
                if payload.decision == "approve":
                    exec_res: dict[str, Any]
                    if action_type == "PROPOSE_STATUS_TRANSITION":
                        to_status = str(action_payload.get("to_status") or "")
                        actor_assignments = _fetch_actor_assignments(conn, actor_user_id)
                        tr = apply_status_transition_in_tx(
                            conn,
                            grievance_lookup_sql="g.id = %s",
                            grievance_lookup_val=grievance_id,
                            actor_user_id=actor_user_id,
                            actor_role=staff_role,
                            actor_kind="supervisor",
                            actor_assignments=actor_assignments,
                            payload=TransitionRequest(
                                to_status=to_status,  # type: ignore[arg-type]
                                reason_code="AI_APPROVAL_EXECUTED",
                                safe_note=redact_secrets(payload.decision_note)[:500],
                                expected_version=int(row[7]),
                            ),
                        )
                        exec_res = {
                            "action_type": action_type,
                            "applied": True,
                            "from_status": tr.from_status,
                            "to_status": tr.to_status,
                            "new_version": tr.version,
                        }
                        executed = True

                    elif action_type == "PROPOSE_ASSIGNMENT":
                        raw_officer = action_payload.get("target_officer_id")
                        if not raw_officer:
                            raise HTTPException(
                                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                                detail="PROPOSE_ASSIGNMENT requires a target_officer_id.",
                            )
                        target_officer_uuid = UUID(str(raw_officer))
                        off_row = conn.execute(
                            """
                            SELECT sa.user_id, up.is_active
                            FROM app.staff_assignments sa
                            JOIN app.user_profiles up ON up.id = sa.user_id
                            WHERE sa.user_id = %s
                              AND sa.department_id = %s
                              AND sa.is_active = true
                              AND sa.role IN ('officer', 'supervisor', 'admin')
                            LIMIT 1
                            """,
                            (str(target_officer_uuid), str(dept_id)),
                        ).fetchone()
                        if off_row is None or not bool(off_row[1]):
                            raise HTTPException(
                                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                                detail="Target officer is inactive or outside this department.",
                            )
                        g_cur = conn.execute(
                            "SELECT status, version, jurisdiction_id FROM app.grievances WHERE id "
                            "= %s FOR UPDATE",
                            (str(grievance_id),),
                        ).fetchone()
                        assert g_cur is not None
                        cur_status, cur_ver, g_jur_id = str(g_cur[0]), int(g_cur[1]), g_cur[2]
                        conn.execute(
                            """
                            UPDATE app.grievance_assignments
                            SET effective_to = now()
                            WHERE grievance_id = %s AND effective_to IS NULL
                            """,
                            (str(grievance_id),),
                        )
                        conn.execute(
                            """
                            INSERT INTO app.grievance_assignments (
                                grievance_id, department_id, jurisdiction_id,
                                assigned_officer_id, assigned_by_user_id, assignment_reason
                            )
                            VALUES (%s, %s, %s, %s, %s, %s)
                            """,
                            (
                                str(grievance_id),
                                str(dept_id),
                                str(g_jur_id) if g_jur_id else None,
                                str(target_officer_uuid),
                                str(actor_user_id),
                                redact_secrets(
                                    str(action_payload.get("rationale") or payload.decision_note)
                                )[:500],
                            ),
                        )
                        if cur_status in {"SUBMITTED", "TRIAGE_PENDING", "NEEDS_CLARIFICATION"}:
                            conn.execute(
                                "UPDATE app.grievances SET assigned_officer_id = %s WHERE id = %s",
                                (str(target_officer_uuid), str(grievance_id)),
                            )
                            actor_assignments = _fetch_actor_assignments(conn, actor_user_id)
                            apply_status_transition_in_tx(
                                conn,
                                grievance_lookup_sql="g.id = %s",
                                grievance_lookup_val=grievance_id,
                                actor_user_id=actor_user_id,
                                actor_role=staff_role,
                                actor_kind="supervisor",
                                actor_assignments=actor_assignments,
                                payload=TransitionRequest(
                                    to_status="ASSIGNED",
                                    reason_code="AI_ASSIGNMENT_APPROVED",
                                    safe_note=redact_secrets(payload.decision_note)[:500],
                                    expected_version=cur_ver,
                                ),
                            )
                        else:
                            upd_g = conn.execute(
                                """
                                UPDATE app.grievances
                                SET assigned_officer_id = %s,
                                    version = version + 1,
                                    updated_at = now()
                                WHERE id = %s AND version = %s
                                RETURNING version
                                """,
                                (str(target_officer_uuid), str(grievance_id), cur_ver),
                            ).fetchone()
                            if upd_g is None:
                                raise HTTPException(
                                    status_code=status.HTTP_409_CONFLICT,
                                    detail="Case modified concurrently during assignment.",
                                )
                        exec_res = {
                            "action_type": action_type,
                            "applied": True,
                            "assigned_officer_id": str(target_officer_uuid),
                        }
                        executed = True

                    elif action_type == "DRAFT_CITIZEN_REPLY":
                        msg_body = redact_secrets(
                            str(action_payload.get("message_text") or "")
                        ).strip()[:2000]
                        if not msg_body:
                            raise HTTPException(
                                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                                detail="DRAFT_CITIZEN_REPLY requires non-empty message_text.",
                            )
                        conn.execute(
                            """
                            INSERT INTO app.grievance_messages (
                                grievance_id, sender_user_id, sender_role, body_text, visibility
                            )
                            VALUES (%s, %s, %s, %s, 'CITIZEN_VISIBLE')
                            """,
                            (str(grievance_id), str(actor_user_id), staff_role, msg_body),
                        )
                        exec_res = {"action_type": action_type, "applied": True}
                        executed = True

                    elif action_type == "VERIFY_RESOLUTION":
                        res_summary = redact_secrets(
                            str(action_payload.get("resolution_summary") or "")
                        ).strip()[:1000]
                        ready_to_close = bool(action_payload.get("ready_to_close", True))
                        g_cur = conn.execute(
                            "SELECT status, version FROM app.grievances WHERE id = %s FOR UPDATE",
                            (str(grievance_id),),
                        ).fetchone()
                        assert g_cur is not None
                        cur_st, cur_ver = str(g_cur[0]), int(g_cur[1])
                        permitted = ALLOWED_TRANSITIONS.get(cur_st, ())
                        target_st: str | None = None
                        if ready_to_close:
                            if "RESOLVED" in permitted:
                                target_st = "RESOLVED"
                            elif "CLOSED" in permitted:
                                target_st = "CLOSED"
                        elif "RESOLUTION_PENDING_REVIEW" in permitted:
                            target_st = "RESOLUTION_PENDING_REVIEW"

                        if target_st is not None:
                            actor_assignments = _fetch_actor_assignments(conn, actor_user_id)
                            tr = apply_status_transition_in_tx(
                                conn,
                                grievance_lookup_sql="g.id = %s",
                                grievance_lookup_val=grievance_id,
                                actor_user_id=actor_user_id,
                                actor_role=staff_role,
                                actor_kind="supervisor",
                                actor_assignments=actor_assignments,
                                payload=TransitionRequest(
                                    to_status=target_st,  # type: ignore[arg-type]
                                    reason_code="AI_RESOLUTION_VERIFIED",
                                    safe_note=redact_secrets(
                                        f"{res_summary or payload.decision_note}"
                                    )[:500],
                                    expected_version=cur_ver,
                                ),
                            )
                            final_st = tr.to_status
                        elif cur_st in {"RESOLVED", "CLOSED"}:
                            final_st = cur_st
                        else:
                            raise HTTPException(
                                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                                detail=(
                                    f"Cannot verify resolution while grievance is in '{cur_st}'."
                                ),
                            )
                        conn.execute(
                            """
                            INSERT INTO app.grievance_messages (
                                grievance_id, sender_user_id, sender_role, body_text, visibility
                            )
                            VALUES (%s, %s, %s, %s, 'INTERNAL_ONLY')
                            """,
                            (
                                str(grievance_id),
                                str(actor_user_id),
                                staff_role,
                                f"[Resolution Verified] {res_summary or payload.decision_note}"[
                                    :2000
                                ],
                            ),
                        )
                        exec_res = {
                            "action_type": action_type,
                            "applied": True,
                            "transitioned_to": final_st,
                        }
                        executed = True

                    elif action_type == "CROSS_DEPT_DELEGATION":
                        target_dept_code = str(
                            action_payload.get("target_department_code") or ""
                        ).strip()
                        brief = redact_secrets(str(action_payload.get("brief") or "")).strip()[
                            :2000
                        ]
                        mode = str(action_payload.get("mode") or "work")
                        if not target_dept_code or not brief:
                            raise HTTPException(
                                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                                detail=(
                                    "CROSS_DEPT_DELEGATION requires target_department_code and "
                                    "brief."
                                ),
                            )
                        td_row = conn.execute(
                            "SELECT id FROM app.departments WHERE source_department_id = %s LIMIT "
                            "1",
                            (target_dept_code,),
                        ).fetchone()
                        if td_row is None:
                            raise HTTPException(
                                status_code=status.HTTP_404_NOT_FOUND,
                                detail=f"Target department '{target_dept_code}' not found.",
                            )
                        target_dept_id = td_row[0]
                        g_cur = conn.execute(
                            """
                            SELECT jurisdiction_id, is_sensitive, identity_hiding,
                                   department_id, priority
                            FROM app.grievances WHERE id = %s
                            """,
                            (str(grievance_id),),
                        ).fetchone()
                        assert g_cur is not None
                        g_jur_id, is_sens, id_hiding, g_dept_id, g_priority = g_cur
                        if (
                            (is_sens or id_hiding)
                            and staff_role != "admin"
                            and target_dept_id != g_dept_id
                        ):
                            raise HTTPException(
                                status_code=status.HTTP_403_FORBIDDEN,
                                detail=(
                                    "Cannot delegate sensitive/identity-hiding grievance across "
                                    "departments."
                                ),
                            )
                        if g_jur_id is not None:
                            has_dj = conn.execute(
                                "SELECT EXISTS (SELECT 1 FROM app.department_jurisdictions WHERE "
                                "department_id = %s)",
                                (str(target_dept_id),),
                            ).fetchone()[0]
                            if (
                                has_dj
                                and not conn.execute(
                                    "SELECT EXISTS (SELECT 1 FROM app.department_jurisdictions "
                                    "WHERE department_id = %s AND jurisdiction_id = %s)",
                                    (str(target_dept_id), str(g_jur_id)),
                                ).fetchone()[0]
                            ):
                                raise HTTPException(
                                    status_code=status.HTTP_403_FORBIDDEN,
                                    detail=(
                                        f"Target department '{target_dept_code}' is not authorized "
                                        "for this grievance jurisdiction."
                                    ),
                                )
                        wf_row = conn.execute(
                            """
                            INSERT INTO app.workflow_runs (
                                grievance_id, workflow_name, status, correlation_id, started_at
                            )
                            VALUES (%s, 'cross_department_delegation', 'RUNNING', %s, now())
                            RETURNING id
                            """,
                            (str(grievance_id), str(uuid.uuid4())),
                        ).fetchone()
                        assert wf_row is not None
                        delegated_wf_run_id = wf_row[0]
                        delegated_wi_row = conn.execute(
                            """
                            INSERT INTO app.department_ai_work_items (
                                grievance_id, triage_run_id, department_id, workflow_run_id,
                                jurisdiction_id, priority, status, safe_summary, idempotency_key
                            )
                            VALUES (%s, NULL, %s, %s, %s, %s, 'QUEUED_FOR_EMPLOYEE', %s, %s)
                            ON CONFLICT (idempotency_key) DO UPDATE SET updated_at = now()
                            RETURNING id
                            """,
                            (
                                str(grievance_id),
                                str(target_dept_id),
                                str(delegated_wf_run_id),
                                str(g_jur_id) if g_jur_id else None,
                                str(g_priority or "MEDIUM"),
                                brief[:500],
                                f"wi-approval:{approval_id}",
                            ),
                        ).fetchone()
                        assert delegated_wi_row is not None
                        delegated_wi_id = delegated_wi_row[0]
                        conn.execute(
                            """
                            INSERT INTO app.workflow_jobs (
                                job_type, grievance_id, workflow_run_id, idempotency_key, status
                            )
                            VALUES (
                                'execute_department_ai_work_item', %s, %s, %s, 'PENDING'
                            )
                            ON CONFLICT (idempotency_key) DO NOTHING
                            """,
                            (
                                str(grievance_id),
                                str(delegated_wf_run_id),
                                f"job:work-item:{delegated_wi_id}",
                            ),
                        )
                        exec_res = {
                            "action_type": action_type,
                            "applied": True,
                            "target_department_code": target_dept_code,
                            "delegated_work_item_id": str(delegated_wi_id),
                            "mode": mode,
                        }
                        executed = True

                    elif action_type == "SEND_DEPARTMENT_EMAIL":
                        upd_out = conn.execute(
                            """
                            UPDATE app.department_email_outbound
                            SET send_status = 'APPROVED', updated_at = now()
                            WHERE approval_id = %s
                              AND send_status IN ('PENDING_APPROVAL', 'APPROVED')
                            RETURNING id
                            """,
                            (str(approval_id),),
                        ).fetchone()
                        if upd_out is None:
                            raise HTTPException(
                                status_code=status.HTTP_409_CONFLICT,
                                detail="No pending outbound email found for approval.",
                            )
                        # Actual Gmail HTTP delivery executes outside DB lock; approval remains
                        # APPROVED until sent.
                        executed = False
                        exec_res = {
                            "action_type": action_type,
                            "applied": False,
                            "send_status": "APPROVED",
                        }

                    else:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"Unsupported approval action_type '{action_type}'.",
                        )

                    if executed:
                        conn.execute(
                            """
                            UPDATE app.ai_action_approvals
                            SET status = 'EXECUTED', executed_at = now(),
                                execution_result = %s::jsonb
                            WHERE id = %s
                            """,
                            (json.dumps(exec_res), str(approval_id)),
                        )
                        has_remaining_steps = False
                        if row[12] is not None:
                            rem_row = conn.execute(
                                """
                                SELECT COALESCE(
                                    (checkpoint_state->>'has_remaining_steps')::boolean,
                                    false
                                )
                                FROM app.department_ai_runs
                                WHERE id = %s
                                """,
                                (str(row[12]),),
                            ).fetchone()
                            has_remaining_steps = bool(rem_row and rem_row[0])
                        if row[11] is not None:
                            if has_remaining_steps:
                                conn.execute(
                                    """
                                    SELECT app.requeue_work_item_after_approval(%s, %s, %s, %s)
                                    """,
                                    (
                                        str(row[11]),
                                        str(approval_id),
                                        str(grievance_id),
                                        f"Approved & executed: {action_type}; "
                                        "remaining steps queued.",
                                    ),
                                )
                            else:
                                conn.execute(
                                    """
                                    UPDATE app.department_ai_work_items
                                    SET status = 'COMPLETED',
                                        result_summary = %s,
                                        completed_at = now()
                                    WHERE id = %s
                                      AND NOT EXISTS (
                                          SELECT 1 FROM app.ai_action_approvals other
                                          WHERE other.work_item_id = %s
                                            AND other.id <> %s
                                            AND other.status IN ('PENDING', 'APPROVED')
                                      )
                                    """,
                                    (
                                        f"Approved & executed: {action_type}",
                                        str(row[11]),
                                        str(row[11]),
                                        str(approval_id),
                                    ),
                                )
                        if row[10] is not None and not has_remaining_steps:
                            conn.execute(
                                """
                                UPDATE app.ai_task_assignments
                                SET status = 'completed',
                                    outcome = 'done',
                                    result_summary = %s,
                                    finished_at = now()
                                WHERE id = %s
                                  AND NOT EXISTS (
                                      SELECT 1 FROM app.ai_action_approvals other
                                      WHERE other.assignment_id = %s
                                        AND other.id <> %s
                                        AND other.status IN ('PENDING', 'APPROVED')
                                  )
                                """,
                                (
                                    f"Approved & executed: {action_type}",
                                    str(row[10]),
                                    str(row[10]),
                                    str(approval_id),
                                ),
                            )
                else:
                    if action_type == "SEND_DEPARTMENT_EMAIL":
                        conn.execute(
                            """
                            UPDATE app.department_email_outbound
                            SET send_status = 'REJECTED', updated_at = now()
                            WHERE approval_id = %s
                            """,
                            (str(approval_id),),
                        )
                    if row[11] is not None:
                        conn.execute(
                            """
                            UPDATE app.department_ai_work_items
                            SET status = 'HANDLED',
                                result_summary = %s,
                                completed_at = now()
                            WHERE id = %s
                            """,
                            (
                                f"Supervisor rejected AI proposal: {payload.decision_note}",
                                str(row[11]),
                            ),
                        )
                    if row[10] is not None:
                        conn.execute(
                            """
                            UPDATE app.ai_task_assignments
                            SET status = 'cancelled',
                                outcome = 'cancelled',
                                outcome_detail = %s,
                                finished_at = now()
                            WHERE id = %s
                            """,
                            (payload.decision_note, str(row[10])),
                        )

                conn.execute(
                    """
                    SELECT app.append_audit_event(
                        %s::uuid, 'supervisor', %s, 'app.ai_action_approvals',
                        %s, 'CATEGORY_MASTER_V1', 'SUCCEEDED', %s::jsonb
                    )
                    """,
                    (
                        str(grievance_id),
                        f"ai_approval.{payload.decision}d",
                        str(approval_id),
                        json.dumps({"action_type": action_type, "executed": executed}),
                    ),
                )
                app_row = conn.execute(
                    self._APPROVAL_SELECT_SQL + " WHERE ap.id = %s LIMIT 1",
                    (str(approval_id),),
                ).fetchone()
                assert app_row is not None
                wi_obj: DepartmentWorkExecutionRecord | None = None
                if row[11] is not None:
                    wi_row = conn.execute(
                        self._WORK_ITEM_SELECT_SQL + " WHERE wi.id = %s LIMIT 1",
                        (str(row[11]),),
                    ).fetchone()
                    if wi_row is not None:
                        wi_obj = self._row_to_work_execution(wi_row)
                return self._row_to_approval(app_row), executed, wi_obj
        except (
            psycopg.errors.InsufficientPrivilege,
            psycopg.errors.NoDataFound,
            psycopg.errors.SerializationFailure,
            psycopg.errors.InvalidParameterValue,
        ) as exc:
            raise self._map_pg_error(exc) from exc
