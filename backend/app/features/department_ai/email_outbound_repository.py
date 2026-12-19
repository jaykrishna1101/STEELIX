"""Outbound reply drafting & send/reconcile status mixin for Phase 5."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status

from app.features.ai_case.guardrails import redact_secrets
from app.features.department_ai.action_policy_and_execution import compute_action_digest
from app.features.department_ai.email_schemas import (
    OutboundEmailView,
    OutboundSendStatus,
)


class _EmailOutboundRepoMixin:
    _OUTBOUND_SELECT = """
        SELECT o.id, o.mailbox_connection_id, o.department_id, o.grievance_id, g.tracking_ref,
               o.intake_item_id, o.approval_id, o.recipient_email, o.subject, o.body_text,
               o.in_reply_to, o.provider_thread_id, o.rfc822_message_id, o.provider_message_id,
               o.idempotency_key, o.send_status, o.error_code, o.error_detail, o.sent_at,
               o.created_at,
               o.reconcile_attempt_count, o.last_reconcile_at
        FROM app.department_email_outbound o
        LEFT JOIN app.grievances g ON g.id = o.grievance_id
    """

    def _row_to_outbound(self, row: tuple[Any, ...]) -> OutboundEmailView:
        return OutboundEmailView(
            id=row[0],
            mailbox_connection_id=row[1],
            department_id=row[2],
            grievance_id=row[3],
            tracking_ref=row[4],
            intake_item_id=row[5],
            approval_id=row[6],
            recipient_email=row[7],
            subject=row[8],
            body_text=row[9],
            in_reply_to=row[10],
            provider_thread_id=row[11],
            rfc822_message_id=row[12],
            provider_message_id=row[13],
            idempotency_key=row[14],
            send_status=row[15],
            error_code=row[16],
            error_detail=row[17],
            sent_at=row[18],
            created_at=row[19],
            reconcile_attempt_count=int(row[20] or 0) if len(row) > 20 else 0,
            last_reconcile_at=row[21] if len(row) > 21 else None,
        )

    def create_outbound_email_draft(
        self,
        actor_user_id: UUID,
        *,
        mailbox_connection_id: UUID,
        department_id: UUID,
        grievance_id: UUID | None,
        intake_item_id: UUID | None,
        recipient_email: str,
        subject: str,
        body_text: str,
        in_reply_to: str | None,
        references_header: str | None,
        provider_thread_id: str | None,
        rfc822_message_id: str,
        idempotency_key: str,
        propose_for_approval: bool,
        rationale: str,
    ) -> OutboundEmailView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_department_staff(conn, actor_user_id, department_id)
            approval_id: UUID | None = None
            send_status: OutboundSendStatus = "DRAFT"

            if propose_for_approval and grievance_id is not None:
                g_row = conn.execute(
                    "SELECT department_id, jurisdiction_id, version FROM app.grievances WHERE id = "
                    "%s",
                    (str(grievance_id),),
                ).fetchone()
                if not g_row:
                    raise HTTPException(status_code=404, detail="Linked grievance not found.")
                payload_obj = {
                    "recipient_email": recipient_email,
                    "subject": subject,
                    "body_text": body_text[:4000],
                    "rfc822_message_id": rfc822_message_id,
                    "mailbox_connection_id": str(mailbox_connection_id),
                }
                digest = compute_action_digest(
                    action_type="SEND_DEPARTMENT_EMAIL",
                    target_id=str(grievance_id),
                    action_payload=payload_obj,
                    department_id=g_row[0],
                )
                expires_at = datetime.now(UTC) + timedelta(minutes=180)
                ap_row = conn.execute(
                    """
                    INSERT INTO app.ai_action_approvals (
                        grievance_id, department_id, jurisdiction_id, requested_by_user_id,
                        tool_name, action_type, target_table, target_id,
                        action_payload, action_digest, expected_case_version, scope_snapshot,
                        rationale, status, expires_at, execution_idempotency_key
                    )
                    VALUES (
                        %s, %s, %s, %s, 'email_send', 'SEND_DEPARTMENT_EMAIL', 'app.grievances', %s,
                        %s::jsonb, %s, %s, %s::jsonb, %s, 'PENDING', %s, %s
                    )
                    RETURNING id
                    """,
                    (
                        str(grievance_id),
                        str(g_row[0]),
                        str(g_row[1]) if g_row[1] else None,
                        str(actor_user_id),
                        str(grievance_id),
                        json.dumps(payload_obj),
                        digest,
                        int(g_row[2]),
                        json.dumps({"channel": "gmail_oauth", "department_id": str(g_row[0])}),
                        redact_secrets(rationale)[:1000],
                        expires_at,
                        f"email-approval-{uuid4()}",
                    ),
                ).fetchone()
                approval_id = ap_row[0] if ap_row else None
                send_status = "PENDING_APPROVAL"
            elif propose_for_approval:
                send_status = "PENDING_APPROVAL"

        with self._open_svc(self._settings, actor_user_id=actor_user_id) as conn:
            ins = conn.execute(
                """
                INSERT INTO app.department_email_outbound (
                    mailbox_connection_id, department_id, grievance_id, intake_item_id,
                    approval_id, recipient_email, subject, body_text, in_reply_to,
                    references_header, provider_thread_id, rfc822_message_id,
                    idempotency_key, send_status, created_by_user_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    str(mailbox_connection_id),
                    str(department_id),
                    str(grievance_id) if grievance_id else None,
                    str(intake_item_id) if intake_item_id else None,
                    str(approval_id) if approval_id else None,
                    recipient_email,
                    subject,
                    body_text,
                    in_reply_to,
                    references_header,
                    provider_thread_id,
                    rfc822_message_id,
                    idempotency_key,
                    send_status,
                    str(actor_user_id),
                ),
            ).fetchone()
            assert ins is not None
            row = conn.execute(
                self._OUTBOUND_SELECT + " WHERE o.id = %s", (str(ins[0]),)
            ).fetchone()
            assert row is not None
            return self._row_to_outbound(row)

    def list_outbound_emails(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID | None = None,
        grievance_id: UUID | None = None,
        limit: int = 50,
    ) -> list[OutboundEmailView]:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_department_staff(conn, actor_user_id, department_id)
            clauses: list[str] = []
            params: list[Any] = []
            if department_id is not None:
                clauses.append("o.department_id = %s")
                params.append(str(department_id))
            if grievance_id is not None:
                clauses.append("o.grievance_id = %s")
                params.append(str(grievance_id))
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(limit)
            rows = conn.execute(
                self._OUTBOUND_SELECT + f" {where} ORDER BY o.created_at DESC LIMIT %s",
                tuple(params),
            ).fetchall()
            return [self._row_to_outbound(r) for r in rows]

    def get_outbound_email(self, actor_user_id: UUID, outbound_id: UUID) -> OutboundEmailView:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_department_staff(conn, actor_user_id)
            row = conn.execute(
                self._OUTBOUND_SELECT + " WHERE o.id = %s LIMIT 1",
                (str(outbound_id),),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Outbound email record not found.")
            return self._row_to_outbound(row)

    def get_outbound_by_approval(
        self, actor_user_id: UUID, approval_id: UUID
    ) -> OutboundEmailView | None:
        with self._open_rls(actor_user_id, self._settings) as conn:
            self._require_department_staff(conn, actor_user_id)
            row = conn.execute(
                self._OUTBOUND_SELECT + " WHERE o.approval_id = %s LIMIT 1",
                (str(approval_id),),
            ).fetchone()
            return self._row_to_outbound(row) if row else None

    def transition_outbound_status(
        self,
        outbound_id: UUID,
        *,
        expected_statuses: tuple[str, ...],
        new_status: OutboundSendStatus,
        provider_message_id: str | None = None,
        provider_thread_id: str | None = None,
        error_code: str | None = None,
        error_detail: str | None = None,
        mark_sent: bool = False,
        mark_approval_status: str | None = None,
    ) -> OutboundEmailView:
        with self._open_svc(self._settings) as conn:
            cur = conn.execute(
                "SELECT send_status, approval_id, grievance_id, created_by_user_id, body_text FROM "
                "app.department_email_outbound WHERE id = %s FOR UPDATE",
                (str(outbound_id),),
            ).fetchone()
            if not cur:
                raise HTTPException(status_code=404, detail="Outbound email record not found.")
            if cur[0] not in expected_statuses:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Outbound email is in state '{cur[0]}' and cannot transition to '"
                        f"{new_status}'."
                    ),
                )
            is_reconcile_attempt = cur[0] in {"UNCERTAIN", "SENDING"} and new_status in {
                "UNCERTAIN",
                "FAILED",
                "RECONCILED_ALREADY_SENT",
            }
            conn.execute(
                """
                UPDATE app.department_email_outbound
                SET send_status = %s,
                    provider_message_id = COALESCE(%s, provider_message_id),
                    provider_thread_id = COALESCE(%s, provider_thread_id),
                    error_code = %s,
                    error_detail = %s,
                    sent_at = CASE WHEN %s THEN COALESCE(sent_at, now()) ELSE sent_at END,
                    reconcile_attempt_count = CASE
                        WHEN %s THEN reconcile_attempt_count + 1
                        ELSE reconcile_attempt_count
                    END,
                    last_reconcile_at = CASE WHEN %s THEN now() ELSE last_reconcile_at END,
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    new_status,
                    provider_message_id,
                    provider_thread_id,
                    error_code,
                    redact_secrets(error_detail or "")[:400] if error_detail else None,
                    mark_sent,
                    is_reconcile_attempt,
                    is_reconcile_attempt,
                    str(outbound_id),
                ),
            )
            if cur[1] is not None and mark_approval_status is not None:
                ap_row = conn.execute(
                    """
                    UPDATE app.ai_action_approvals
                    SET status = %s,
                        executed_at = CASE WHEN %s = 'EXECUTED' THEN now() ELSE executed_at END,
                        execution_result = %s::jsonb
                    WHERE id = %s
                    RETURNING work_item_id, assignment_id
                    """,
                    (
                        mark_approval_status,
                        mark_approval_status,
                        json.dumps(
                            {
                                "action_type": "SEND_DEPARTMENT_EMAIL",
                                "send_status": new_status,
                                "provider_message_id": provider_message_id,
                            }
                        ),
                        str(cur[1]),
                    ),
                ).fetchone()
                if ap_row is not None and mark_approval_status in {"EXECUTED", "FAILED"}:
                    wi_id, assign_id = ap_row
                    if wi_id is not None and mark_approval_status == "EXECUTED":
                        conn.execute(
                            """
                            UPDATE app.department_ai_work_items
                            SET status = 'COMPLETED',
                                result_summary = %s,
                                completed_at = now()
                            WHERE id = %s
                              AND status NOT IN ('COMPLETED', 'HANDLED', 'FAILED')
                              AND NOT EXISTS (
                                  SELECT 1 FROM app.ai_action_approvals other
                                  WHERE other.work_item_id = %s
                                    AND other.id <> %s
                                    AND other.status IN ('PENDING', 'APPROVED')
                              )
                            """,
                            (
                                f"Approved email sent ({new_status})",
                                str(wi_id),
                                str(wi_id),
                                str(cur[1]),
                            ),
                        )
                    elif wi_id is not None and mark_approval_status == "FAILED":
                        conn.execute(
                            """
                            UPDATE app.department_ai_work_items
                            SET status = 'FAILED',
                                error_code = %s,
                                error_detail = %s,
                                completed_at = now()
                            WHERE id = %s
                              AND status IN ('WAITING_FOR_REVIEW', 'RUNNING')
                            """,
                            (
                                error_code or "EMAIL_SEND_FAILED",
                                redact_secrets(error_detail or "Approved outbound email failed.")[
                                    :600
                                ],
                                str(wi_id),
                            ),
                        )
                    if assign_id is not None and mark_approval_status == "EXECUTED":
                        conn.execute(
                            """
                            UPDATE app.ai_task_assignments
                            SET status = 'completed',
                                outcome = 'done',
                                result_summary = %s,
                                finished_at = now()
                            WHERE id = %s
                              AND status NOT IN ('completed', 'failed', 'cancelled')
                            """,
                            (f"Approved email sent ({new_status})", str(assign_id)),
                        )
                    elif assign_id is not None and mark_approval_status == "FAILED":
                        conn.execute(
                            """
                            UPDATE app.ai_task_assignments
                            SET status = 'failed',
                                outcome = 'error',
                                outcome_detail = %s,
                                finished_at = now()
                            WHERE id = %s
                              AND status NOT IN ('completed', 'failed', 'cancelled')
                            """,
                            (
                                redact_secrets(error_detail or "Approved outbound email failed.")[
                                    :400
                                ],
                                str(assign_id),
                            ),
                        )
            row = conn.execute(
                self._OUTBOUND_SELECT + " WHERE o.id = %s", (str(outbound_id),)
            ).fetchone()
            assert row is not None
            return self._row_to_outbound(row)
