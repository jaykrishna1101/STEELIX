"""Database-backed SLA resolution service for O5."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import HTTPException, status
from psycopg import Connection

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_backend_service_transaction, open_rls_transaction
from app.features.sla.calculator import (
    DEFAULT_TIMEZONE,
    DEFAULT_WORKING_DAYS,
    SlaComputationResult,
    compute_sla_deadlines,
    evaluate_sla_health,
)
from app.features.sla.schemas import SlaBreakdownResponse, SlaPreviewRequest


def _ensure_staff(conn: Connection[Any], user_id: uuid.UUID) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT 1
            FROM app.staff_assignments
            WHERE user_id = %s
              AND is_active = true
              AND role IN ('officer', 'supervisor', 'admin')
            LIMIT 1
            """,
            (user_id,),
        )
        if cur.fetchone() is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Active officer or supervisor role required.",
            )


def _load_department_calendar(
    conn: Connection[Any],
    department_id: uuid.UUID,
) -> tuple[str, str, tuple[int, ...], bool]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                c.calendar_version,
                c.timezone,
                c.working_days,
                (c.is_24x7_exempt OR COALESCE(d.is_exempt_24x7, false)) AS exempt_24x7
            FROM app.departments d
            LEFT JOIN app.department_sla_calendars c
              ON c.department_id = d.id AND c.is_active = true
            WHERE d.id = %s
            ORDER BY c.effective_from DESC NULLS LAST
            LIMIT 1
            """,
            (department_id,),
        )
        row = cur.fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Department SLA configuration not found.",
        )

    calendar_version = str(row[0] or "DEFAULT-IST-V1")
    timezone_name = str(row[1] or DEFAULT_TIMEZONE)
    raw_days = row[2] or list(DEFAULT_WORKING_DAYS)
    working_days = tuple(int(day) for day in raw_days)
    is_24x7 = bool(row[3])
    return calendar_version, timezone_name, working_days, is_24x7


def _load_state_holidays(conn: Connection[Any], start_date: date) -> frozenset[date]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT holiday_date
            FROM app.holiday_calendars
            WHERE calendar_scope = 'MAHARASHTRA_STATE'
              AND holiday_date >= %s
            """,
            (start_date,),
        )
        rows = cur.fetchall()
    return frozenset(row[0] for row in rows if row[0] is not None)


def get_grievance_sla_breakdown(
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
    *,
    is_system_worker: bool = False,
) -> SlaBreakdownResponse:
    """Compute live SLA breakdown and countdown for an authorized grievance."""
    cleaned = ref_or_id.strip()
    try:
        where_sql, lookup_val = "g.id = %s", uuid.UUID(cleaned)
    except ValueError:
        where_sql, lookup_val = "UPPER(g.tracking_ref) = UPPER(%s)", cleaned

    now = datetime.now(UTC)
    tx_ctx = (
        open_backend_service_transaction(settings=settings, actor_user_id=actor.user_id)
        if is_system_worker
        else open_rls_transaction(actor.user_id, settings=settings)
    )
    with tx_ctx as conn:
        if not is_system_worker:
            _ensure_staff(conn, actor.user_id)
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    g.id,
                    g.tracking_ref,
                    g.department_id,
                    g.status,
                    g.priority,
                    cm.sla_days,
                    g.sla_due_at,
                    g.critical_ack_due_at,
                    g.sla_calendar_version,
                    g.created_at,
                    g.resolved_at
                FROM app.grievances g
                JOIN app.category_master cm ON cm.category_id = g.category_id
                WHERE {where_sql}
                """,
                (lookup_val,),
            )
            row = cur.fetchone()

        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found or outside your scope.",
            )

        department_id = row[2]
        canonical_status = str(row[3])
        priority = str(row[4])
        sla_days = int(row[5])
        stored_due_at = row[6]
        stored_ack_due_at = row[7]
        stored_cal_version = row[8]
        created_at = row[9]
        resolved_at = row[10]

        cal_version, tz_name, working_days, is_24x7 = _load_department_calendar(conn, department_id)
        holidays = _load_state_holidays(conn, created_at.date())

    computed = compute_sla_deadlines(
        created_at,
        sla_days,
        priority,
        working_days=working_days,
        is_24x7_exempt=is_24x7,
        holidays=holidays,
        timezone_name=tz_name,
        calendar_version=stored_cal_version or cal_version,
    )
    effective_due = stored_due_at or computed.sla_due_at
    effective_ack = stored_ack_due_at or computed.critical_ack_due_at
    health = evaluate_sla_health(
        effective_due,
        now,
        canonical_status=canonical_status,
        resolved_at=resolved_at,
    )
    remaining_hours = round((effective_due - now).total_seconds() / 3600.0, 2)

    return SlaBreakdownResponse(
        grievance_id=row[0],
        tracking_ref=row[1],
        canonical_status=canonical_status,
        priority=priority,
        sla_days=sla_days,
        timezone=tz_name,
        calendar_version=computed.calendar_version,
        is_24x7_exempt=is_24x7,
        working_days=list(working_days),
        holidays_skipped=list(computed.holidays_skipped),
        non_working_days_skipped=computed.non_working_days_skipped,
        sla_due_at=effective_due,
        critical_ack_due_at=effective_ack,
        sla_health=health,
        remaining_hours=remaining_hours,
    )


def compute_intake_sla(
    conn: Connection[Any],
    *,
    department_id: uuid.UUID,
    sla_days: int,
    priority: str,
    fallback_is_exempt_24x7: bool = False,
    submitted_at: datetime | None = None,
) -> SlaComputationResult:
    """Compute calendar- and holiday-aware SLA deadlines inside an active DB transaction.

    Shared single source of truth across citizen intake, AI draft submission, offline field
    capture, Open311, and email-to-grievance conversion.
    """
    ref_time = submitted_at or datetime.now(UTC)
    cal_row = conn.execute(
        """
        SELECT
            c.calendar_version,
            c.timezone,
            c.working_days,
            (c.is_24x7_exempt OR COALESCE(d.is_exempt_24x7, false)) AS exempt_24x7
        FROM app.departments d
        LEFT JOIN app.department_sla_calendars c
          ON c.department_id = d.id AND c.is_active = true
        WHERE d.id = %s
        ORDER BY c.effective_from DESC NULLS LAST
        LIMIT 1
        """,
        (department_id,),
    ).fetchone()

    if cal_row is not None and len(cal_row) >= 4:
        calendar_version = str(cal_row[0] or "MAHARASHTRA-DEFAULT-V1")
        timezone_name = str(cal_row[1] or DEFAULT_TIMEZONE)
        raw_days = cal_row[2] or list(DEFAULT_WORKING_DAYS)
        working_days = tuple(int(day) for day in raw_days)
        is_24x7 = bool(cal_row[3])
    else:
        calendar_version = "MAHARASHTRA-DEFAULT-V1"
        timezone_name = DEFAULT_TIMEZONE
        working_days = DEFAULT_WORKING_DAYS
        is_24x7 = bool(fallback_is_exempt_24x7)

    hol_cur = conn.execute(
        """
        SELECT holiday_date
        FROM app.holiday_calendars
        WHERE calendar_scope = 'MAHARASHTRA_STATE'
          AND holiday_date >= %s
        """,
        (ref_time.date(),),
    )
    hol_rows = hol_cur.fetchall() if hol_cur is not None and hasattr(hol_cur, "fetchall") else []
    holidays = frozenset(row[0] for row in hol_rows if row and row[0] is not None)

    return compute_sla_deadlines(
        ref_time,
        max(1, int(sla_days or 1)),
        priority,
        working_days=working_days,
        is_24x7_exempt=is_24x7,
        holidays=holidays,
        timezone_name=timezone_name,
        calendar_version=calendar_version,
    )


def preview_sla_calculation(
    actor: AuthenticatedCitizen,
    payload: SlaPreviewRequest,
    settings: Settings,
) -> SlaBreakdownResponse:
    """Preview SLA calculation for a department calendar without persisting anything."""
    now = datetime.now(UTC)
    submitted_at = payload.submitted_at or now
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _ensure_staff(conn, actor.user_id)
        cal_version, tz_name, working_days, is_24x7 = _load_department_calendar(
            conn, payload.department_id
        )
        holidays = _load_state_holidays(conn, submitted_at.date())

    computed = compute_sla_deadlines(
        submitted_at,
        payload.sla_days,
        payload.priority,
        working_days=working_days,
        is_24x7_exempt=is_24x7,
        holidays=holidays,
        timezone_name=tz_name,
        calendar_version=cal_version,
    )
    remaining_hours = round((computed.sla_due_at - now).total_seconds() / 3600.0, 2)
    return SlaBreakdownResponse(
        canonical_status="SUBMITTED",
        priority=payload.priority.upper(),
        sla_days=payload.sla_days,
        timezone=tz_name,
        calendar_version=cal_version,
        is_24x7_exempt=is_24x7,
        working_days=list(working_days),
        holidays_skipped=list(computed.holidays_skipped),
        non_working_days_skipped=computed.non_working_days_skipped,
        sla_due_at=computed.sla_due_at,
        critical_ack_due_at=computed.critical_ack_due_at,
        sla_health=evaluate_sla_health(computed.sla_due_at, now, canonical_status="SUBMITTED"),
        remaining_hours=remaining_hours,
    )
