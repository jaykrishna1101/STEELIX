"""Service layer for I3 Email Notification Outbox, Retry, and Suppression."""

from __future__ import annotations

import smtplib
import uuid
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Protocol

import psycopg
from fastapi import HTTPException, status
from psycopg import errors

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.ai_case.guardrails import redact_secrets
from app.features.governance_auth import (
    require_governance_admin_or_supervisor,
    require_staff_or_platform_admin,
)
from app.features.notifications.schemas import (
    EnqueueNotificationRequest,
    OutboxDispatchResponse,
    OutboxListResponse,
    OutboxNotificationItem,
    SuppressionListResponse,
    SuppressionRecord,
    SuppressionRequest,
    SuppressionResponse,
)

_STAFF_OUTBOX_AUTH_DETAIL = (
    "Active departmental staff or platform administrator authorization "
    "is required for outbox access."
)
_SUPPRESSION_WRITE_AUTH_DETAIL = (
    "Active platform administrator or supervisor authorization is required to suppress recipients."
)


class NotificationTransportError(RuntimeError):
    """Raised when an outbound email transport fails to deliver a notification."""


class NotificationTransport(Protocol):
    """Pluggable outbound email delivery transport for notification outbox workers."""

    def send_email(
        self,
        *,
        recipient_email: str,
        subject: str,
        body_text: str,
        body_html: str,
        idempotency_key: str,
    ) -> None: ...


class SmtpNotificationTransport:
    """Real SMTP delivery transport configured via server settings (fail-closed if unconfigured)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send_email(
        self,
        *,
        recipient_email: str,
        subject: str,
        body_text: str,
        body_html: str,
        idempotency_key: str,
    ) -> None:
        host = (self._settings.smtp_host or "").strip()
        if not host:
            raise NotificationTransportError(
                "SMTP_UNCONFIGURED: Server SMTP transport is not configured."
            )
        from_addr = (
            (self._settings.smtp_from_email or "").strip()
            or (self._settings.smtp_username or "").strip()
            or "no-reply@loksuno.local"
        )
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = from_addr
        msg["To"] = recipient_email
        msg["X-Idempotency-Key"] = idempotency_key
        msg.set_content(body_text)
        msg.add_alternative(body_html, subtype="html")

        try:
            with smtplib.SMTP(
                host,
                int(self._settings.smtp_port),
                timeout=float(self._settings.smtp_timeout_seconds),
            ) as smtp:
                if self._settings.smtp_use_tls:
                    smtp.starttls()
                if self._settings.smtp_username and self._settings.smtp_password:
                    smtp.login(self._settings.smtp_username, self._settings.smtp_password)
                smtp.send_message(msg)
        except Exception as exc:
            raise NotificationTransportError(
                f"SMTP delivery error ({type(exc).__name__}): {redact_secrets(str(exc))[:200]}"
            ) from exc


def _row_to_outbox_item(row: tuple[object, ...]) -> OutboxNotificationItem:
    return OutboxNotificationItem(
        id=row[0],  # type: ignore[arg-type]
        recipient_email=str(row[1]),
        subject=str(row[2]),
        body_text=str(row[3]),
        status=str(row[4]),  # type: ignore[arg-type]
        retry_count=int(row[5]),  # type: ignore[call-overload]
        max_retries=int(row[6]),  # type: ignore[call-overload]
        last_error=str(row[7]) if row[7] is not None else None,
        idempotency_key=str(row[8]),
        next_retry_at=row[9] or datetime.now(UTC),  # type: ignore[arg-type]
        sent_at=row[10],  # type: ignore[arg-type]
        created_at=row[11] or datetime.now(UTC),  # type: ignore[arg-type]
    )


def enqueue_notification(
    actor_id: uuid.UUID,
    payload: EnqueueNotificationRequest,
    settings: Settings,
) -> OutboxNotificationItem:
    """Persist an email notification into the outbox atomically without masking auth/DB errors."""
    outbox_id = uuid.uuid4()
    now = datetime.now(UTC)
    recipient = payload.recipient_email.strip().lower()
    html_content = payload.body_html or f"<p>{payload.body_text}</p>"
    initial_status = "PENDING"

    with open_rls_transaction(actor_id, settings=settings) as conn:
        is_admin, active_dept_ids = require_staff_or_platform_admin(
            conn, actor_id, detail=_STAFF_OUTBOX_AUTH_DETAIL
        )
        if not is_admin and payload.department_id is not None:
            if payload.department_id not in active_dept_ids:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cannot enqueue notifications for an unassigned department.",
                )

        with conn.cursor() as cur:
            try:
                cur.execute(
                    "SELECT 1 FROM app.notification_suppressions WHERE email = %s",
                    (recipient,),
                )
                if cur.fetchone():
                    initial_status = "SUPPRESSED"

                cur.execute(
                    """
                    INSERT INTO app.notification_outbox (
                        id, recipient_email, subject, body_html, body_text,
                        status, retry_count, max_retries, idempotency_key,
                        next_retry_at, created_at, department_id, grievance_id
                    ) VALUES (%s, %s, %s, %s, %s, %s, 0, 5, %s, %s, %s, %s, %s)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    RETURNING id, recipient_email, subject, body_text, status,
                              retry_count, max_retries, last_error, idempotency_key,
                              next_retry_at, sent_at, created_at
                    """,
                    (
                        outbox_id,
                        recipient,
                        payload.subject,
                        html_content,
                        payload.body_text,
                        initial_status,
                        payload.idempotency_key,
                        now,
                        now,
                        payload.department_id,
                        payload.grievance_id,
                    ),
                )
                inserted_row = cur.fetchone()
                if inserted_row is not None:
                    return _row_to_outbox_item(inserted_row)

                cur.execute(
                    """
                    SELECT id, recipient_email, subject, body_text, status,
                           retry_count, max_retries, last_error, idempotency_key,
                           next_retry_at, sent_at, created_at
                    FROM app.notification_outbox
                    WHERE idempotency_key = %s
                    LIMIT 1
                    """,
                    (payload.idempotency_key,),
                )
                existing_row = cur.fetchone()
                if existing_row is not None:
                    return _row_to_outbox_item(existing_row)
            except errors.InsufficientPrivilege as exc:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_STAFF_OUTBOX_AUTH_DETAIL,
                ) from exc
            except (errors.ForeignKeyViolation, errors.CheckViolation) as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc).split("\n")[0],
                ) from exc

    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Notification outbox persistence failed without returning a stored row.",
    )


def dispatch_outbox_batch(
    actor_id: uuid.UUID,
    settings: Settings,
    batch_size: int = 25,
    *,
    transport: NotificationTransport | None = None,
) -> OutboxDispatchResponse:
    """Claim pending outbox notifications with SKIP LOCKED and send via configured transport."""
    active_transport = transport or SmtpNotificationTransport(settings)
    dispatched = 0
    failed = 0
    suppressed = 0
    storage_mode = "persisted"

    with open_rls_transaction(actor_id, settings=settings) as conn:
        is_admin, active_dept_ids = require_staff_or_platform_admin(
            conn, actor_id, detail=_STAFF_OUTBOX_AUTH_DETAIL
        )
        with conn.cursor() as cur:
            try:
                cur.execute("SAVEPOINT i3_dispatch_sp;")
                if is_admin or not active_dept_ids:
                    cur.execute(
                        """
                        SELECT id, recipient_email, subject, body_html, body_text,
                               retry_count, max_retries, idempotency_key
                        FROM app.notification_outbox
                        WHERE status = 'PENDING' AND next_retry_at <= now()
                        ORDER BY next_retry_at ASC, created_at ASC
                        LIMIT %s
                        FOR UPDATE SKIP LOCKED
                        """,
                        (batch_size,),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id, recipient_email, subject, body_html, body_text,
                               retry_count, max_retries, idempotency_key
                        FROM app.notification_outbox
                        WHERE status = 'PENDING' AND next_retry_at <= now()
                          AND department_id = ANY(%s)
                        ORDER BY next_retry_at ASC, created_at ASC
                        LIMIT %s
                        FOR UPDATE SKIP LOCKED
                        """,
                        (list(active_dept_ids), batch_size),
                    )
                cur.execute("RELEASE SAVEPOINT i3_dispatch_sp;")
            except psycopg.errors.UndefinedTable:
                cur.execute("ROLLBACK TO SAVEPOINT i3_dispatch_sp;")
                return OutboxDispatchResponse(
                    dispatched_count=0,
                    failed_count=0,
                    suppressed_count=0,
                    storage_mode="migration_pending",
                )
            except errors.InsufficientPrivilege as exc:
                cur.execute("ROLLBACK TO SAVEPOINT i3_dispatch_sp;")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_STAFF_OUTBOX_AUTH_DETAIL,
                ) from exc

            pending_rows = cur.fetchall()
            for row in pending_rows:
                m_id, email, subject, body_html, body_text, retries, max_retries, idem_key = row
                cur.execute(
                    "SELECT 1 FROM app.notification_suppressions WHERE email = %s",
                    (email,),
                )
                if cur.fetchone():
                    cur.execute(
                        "UPDATE app.notification_outbox SET status = 'SUPPRESSED' WHERE id = %s",
                        (m_id,),
                    )
                    suppressed += 1
                    continue

                try:
                    active_transport.send_email(
                        recipient_email=str(email),
                        subject=str(subject),
                        body_text=str(body_text),
                        body_html=str(body_html or f"<p>{body_text}</p>"),
                        idempotency_key=str(idem_key),
                    )
                    cur.execute(
                        """
                        UPDATE app.notification_outbox
                        SET status = 'SENT', sent_at = now(), last_error = NULL
                        WHERE id = %s
                        """,
                        (m_id,),
                    )
                    dispatched += 1
                except Exception as exc:
                    new_retries = int(retries) + 1
                    new_status = "FAILED" if new_retries >= int(max_retries) else "PENDING"
                    backoff_seconds = min(3600, (2**new_retries) * 60)
                    next_retry = datetime.now(UTC) + timedelta(seconds=backoff_seconds)
                    err_text = redact_secrets(str(exc))[:300]
                    cur.execute(
                        """
                        UPDATE app.notification_outbox
                        SET retry_count = %s, status = %s, next_retry_at = %s,
                            last_error = %s
                        WHERE id = %s
                        """,
                        (new_retries, new_status, next_retry, err_text, m_id),
                    )
                    failed += 1

    return OutboxDispatchResponse(
        dispatched_count=dispatched,
        failed_count=failed,
        suppressed_count=suppressed,
        storage_mode=storage_mode,  # type: ignore[arg-type]
    )


def list_outbox_items(
    actor_id: uuid.UUID,
    settings: Settings,
    limit: int = 50,
) -> OutboxListResponse:
    """Retrieve recent notifications from the outbox within caller's authorized scope."""
    items: list[OutboxNotificationItem] = []
    storage_mode = "persisted"

    with open_rls_transaction(actor_id, settings=settings) as conn:
        is_admin, active_dept_ids = require_staff_or_platform_admin(
            conn, actor_id, detail=_STAFF_OUTBOX_AUTH_DETAIL
        )
        with conn.cursor() as cur:
            try:
                cur.execute("SAVEPOINT i3_list_outbox_sp;")
                if is_admin or not active_dept_ids:
                    cur.execute(
                        """
                        SELECT id, recipient_email, subject, body_text, status,
                               retry_count, max_retries, last_error, idempotency_key,
                               next_retry_at, sent_at, created_at
                        FROM app.notification_outbox
                        ORDER BY created_at DESC
                        LIMIT %s
                        """,
                        (limit,),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id, recipient_email, subject, body_text, status,
                               retry_count, max_retries, last_error, idempotency_key,
                               next_retry_at, sent_at, created_at
                        FROM app.notification_outbox
                        WHERE department_id = ANY(%s)
                        ORDER BY created_at DESC
                        LIMIT %s
                        """,
                        (list(active_dept_ids), limit),
                    )
                for r in cur.fetchall():
                    items.append(_row_to_outbox_item(r))
                cur.execute("RELEASE SAVEPOINT i3_list_outbox_sp;")
            except psycopg.errors.UndefinedTable:
                cur.execute("ROLLBACK TO SAVEPOINT i3_list_outbox_sp;")
                storage_mode = "migration_pending"
            except errors.InsufficientPrivilege as exc:
                cur.execute("ROLLBACK TO SAVEPOINT i3_list_outbox_sp;")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_STAFF_OUTBOX_AUTH_DETAIL,
                ) from exc

    return OutboxListResponse(items=items, total=len(items), storage_mode=storage_mode)  # type: ignore[arg-type]


def add_suppression_entry(
    actor_id: uuid.UUID,
    payload: SuppressionRequest,
    settings: Settings,
) -> SuppressionResponse:
    """Register an address on the suppression list (platform admin or supervisor only)."""
    clean_email = payload.email.strip().lower()
    storage_mode = "persisted"

    with open_rls_transaction(actor_id, settings=settings) as conn:
        require_governance_admin_or_supervisor(
            conn, actor_id, detail=_SUPPRESSION_WRITE_AUTH_DETAIL
        )
        with conn.cursor() as cur:
            try:
                cur.execute("SAVEPOINT i3_suppress_sp;")
                cur.execute(
                    """
                    INSERT INTO app.notification_suppressions (email, reason)
                    VALUES (%s, %s)
                    ON CONFLICT (email) DO UPDATE SET reason = EXCLUDED.reason
                    """,
                    (clean_email, payload.reason),
                )
                cur.execute("RELEASE SAVEPOINT i3_suppress_sp;")
            except psycopg.errors.UndefinedTable:
                cur.execute("ROLLBACK TO SAVEPOINT i3_suppress_sp;")
                storage_mode = "migration_pending"
            except errors.InsufficientPrivilege as exc:
                cur.execute("ROLLBACK TO SAVEPOINT i3_suppress_sp;")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_SUPPRESSION_WRITE_AUTH_DETAIL,
                ) from exc
            except errors.CheckViolation as exc:
                cur.execute("ROLLBACK TO SAVEPOINT i3_suppress_sp;")
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc).split("\n")[0],
                ) from exc

    return SuppressionResponse(
        email=clean_email,
        reason=payload.reason,
        is_suppressed=True,
        storage_mode=storage_mode,  # type: ignore[arg-type]
    )


def list_suppression_entries(
    actor_id: uuid.UUID,
    settings: Settings,
    limit: int = 100,
) -> SuppressionListResponse:
    """List persisted email suppression entries for authorized staff/administrators."""
    items: list[SuppressionRecord] = []
    storage_mode = "persisted"

    with open_rls_transaction(actor_id, settings=settings) as conn:
        require_staff_or_platform_admin(conn, actor_id, detail=_STAFF_OUTBOX_AUTH_DETAIL)
        with conn.cursor() as cur:
            try:
                cur.execute("SAVEPOINT i3_list_supp_sp;")
                cur.execute(
                    """
                    SELECT email, reason, created_at
                    FROM app.notification_suppressions
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
                for r in cur.fetchall():
                    items.append(
                        SuppressionRecord(
                            email=str(r[0]),
                            reason=str(r[1]),
                            created_at=r[2] or datetime.now(UTC),
                        )
                    )
                cur.execute("RELEASE SAVEPOINT i3_list_supp_sp;")
            except psycopg.errors.UndefinedTable:
                cur.execute("ROLLBACK TO SAVEPOINT i3_list_supp_sp;")
                storage_mode = "migration_pending"
            except errors.InsufficientPrivilege as exc:
                cur.execute("ROLLBACK TO SAVEPOINT i3_list_supp_sp;")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_STAFF_OUTBOX_AUTH_DETAIL,
                ) from exc

    return SuppressionListResponse(
        items=items,
        total=len(items),
        storage_mode=storage_mode,  # type: ignore[arg-type]
    )
