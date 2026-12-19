"""Database-backed O16 Officer Workload Calendar service enforcing RLS & privacy."""

from __future__ import annotations

import calendar
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.citizen import (
    CANONICAL_STATUS_LABELS,
    CategoryMasterItem,
    JurisdictionItem,
    status_to_label,
)
from app.schemas.officer_queue import (
    AssignmentFilterScope,
    CanonicalStatus,
    OfficerQueueFilterOptions,
    PriorityLevel,
)
from app.schemas.officer_workload import OfficerFilterOption
from app.schemas.officer_workload_calendar import (
    CalendarAssignmentState,
    CalendarDataAvailability,
    CalendarSlaStatus,
    CalendarViewMode,
    OfficerCalendarAppliedFilters,
    OfficerCalendarDaySummary,
    OfficerCalendarEvent,
    OfficerCalendarSummary,
    OfficerWorkloadCalendarResponse,
)
from app.services.officer_queue_service import (
    _build_scope_predicates,
    _load_active_staff_scope,
)
from app.services.officer_workload_service import _privacy_officer_label, scoped_officer_key

CALENDAR_TZ = ZoneInfo("Asia/Kolkata")
MAX_CALENDAR_RANGE_DAYS = 62
MAX_CALENDAR_GRIEVANCES = 500
TERMINAL_STATUSES: frozenset[str] = frozenset({"RESOLVED", "CLOSED"})
PRIORITY_ORDER: dict[str | None, int] = {
    "CRITICAL": 1,
    "HIGH": 2,
    "MEDIUM": 3,
    "LOW": 4,
    None: 5,
}
SLA_UNAVAILABLE_REASON = (
    "Pending O5 working-day SLA engine. Grievances without verified sla_due_at are marked "
    "unavailable rather than approximated with calendar-day arithmetic."
)


@dataclass(frozen=True)
class OfficerWorkloadCalendarQuery:
    """Validated query parameters for O16 officer workload calendar."""

    start_date: date | None = None
    end_date: date | None = None
    view: CalendarViewMode = "month"
    department_id: uuid.UUID | None = None
    officer_id: uuid.UUID | None = None
    officer_key: str | None = None
    priority: PriorityLevel | None = None
    status_filter: CanonicalStatus | None = None
    jurisdiction_id: uuid.UUID | None = None
    assigned_scope: AssignmentFilterScope = "all"


def _resolve_window(
    view: CalendarViewMode, start_date: date | None, end_date: date | None
) -> tuple[date, date]:
    """Resolve and validate bounded [start_date, end_date] calendar window."""
    today_local = datetime.now(CALENDAR_TZ).date()
    if start_date is None and end_date is None:
        if view == "day":
            return today_local, today_local
        if view == "week":
            week_start = today_local - timedelta(days=today_local.weekday())
            return week_start, week_start + timedelta(days=6)
        _, last_day = calendar.monthrange(today_local.year, today_local.month)
        return date(today_local.year, today_local.month, 1), date(
            today_local.year, today_local.month, last_day
        )

    eff_start = start_date or end_date or today_local
    eff_end = end_date or start_date or today_local
    if eff_start > eff_end:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date must not be later than end_date.",
        )
    if (eff_end - eff_start).days > MAX_CALENDAR_RANGE_DAYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Calendar range must not exceed {MAX_CALENDAR_RANGE_DAYS} days.",
        )
    return eff_start, eff_end


def _to_local_date(ts: datetime) -> date:
    """Normalize aware or naive UTC timestamp into Asia/Kolkata calendar date."""
    aware = ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)
    return aware.astimezone(CALENDAR_TZ).date()


def get_officer_workload_calendar(
    actor: AuthenticatedCitizen,
    query: OfficerWorkloadCalendarQuery,
    settings: Settings | None = None,
) -> OfficerWorkloadCalendarResponse:
    """Return bounded, RLS-scoped calendar events and workload summaries."""
    if query.officer_id is not None and query.assigned_scope == "unassigned":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot combine unassigned scope with a specific officer_id.",
        )

    start_date, end_date = _resolve_window(query.view, query.start_date, query.end_date)
    window_start_utc = datetime.combine(start_date, time.min, tzinfo=CALENDAR_TZ).astimezone(UTC)
    window_end_utc = datetime.combine(end_date, time.max, tzinfo=CALENDAR_TZ).astimezone(UTC)
    clean_officer_key = (
        query.officer_key.strip() if query.officer_key and query.officer_key.strip() else None
    )

    with open_rls_transaction(actor.user_id, settings) as conn:
        permitted_depts = _load_active_staff_scope(conn, actor.user_id)
        allowed_dept_ids = {d.department_id for d in permitted_depts}

        if query.department_id is not None and query.department_id not in allowed_dept_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-department calendar access is denied.",
            )

        scope_sql, scope_params = _build_scope_predicates(
            actor.user_id, permitted_depts, query.department_id
        )

        # Load authorized officer keys in scope for privacy-safe filter dropdown & key resolution
        officer_opt_rows = conn.execute(
            f"""
            SELECT DISTINCT g.assigned_officer_id
            FROM app.grievances g
            WHERE {scope_sql}
              AND g.assigned_officer_id IS NOT NULL
            ORDER BY g.assigned_officer_id ASC;
            """,
            tuple(scope_params),
        ).fetchall()

        key_to_officer_uuid: dict[str, uuid.UUID] = {}
        officer_filter_options: list[OfficerFilterOption] = []
        for row in officer_opt_rows:
            off_uuid = row[0]
            if off_uuid is None:
                continue
            off_key = scoped_officer_key(off_uuid)
            key_to_officer_uuid[off_key] = off_uuid
            officer_filter_options.append(
                OfficerFilterOption(
                    officer_key=off_key,
                    display_label=_privacy_officer_label(
                        off_key, is_current_actor=(off_uuid == actor.user_id)
                    ),
                    is_current_actor=(off_uuid == actor.user_id),
                )
            )
        officer_filter_options.sort(key=lambda o: (not o.is_current_actor, o.display_label))

        where_clauses: list[str] = [
            scope_sql,
            "g.status <> 'DRAFT'",
            "("
            "(g.created_at >= %s AND g.created_at <= %s) "
            "OR (g.sla_due_at IS NOT NULL AND g.sla_due_at >= %s AND g.sla_due_at <= %s)"
            ")",
        ]
        where_params: list[object] = [
            *scope_params,
            window_start_utc,
            window_end_utc,
            window_start_utc,
            window_end_utc,
        ]

        empty_due_to_officer_key = False
        if query.officer_id is not None:
            where_clauses.append("g.assigned_officer_id = %s")
            where_params.append(query.officer_id)
        elif clean_officer_key is not None:
            resolved_uuid = key_to_officer_uuid.get(clean_officer_key)
            if resolved_uuid is None:
                empty_due_to_officer_key = True
            else:
                where_clauses.append("g.assigned_officer_id = %s")
                where_params.append(resolved_uuid)
        elif query.assigned_scope == "assigned_to_me":
            where_clauses.append("g.assigned_officer_id = %s")
            where_params.append(actor.user_id)
        elif query.assigned_scope == "unassigned":
            where_clauses.append("g.assigned_officer_id IS NULL")

        if query.priority is not None:
            where_clauses.append("g.priority = %s")
            where_params.append(query.priority)

        if query.status_filter is not None:
            where_clauses.append("g.status = %s")
            where_params.append(query.status_filter)

        if query.jurisdiction_id is not None:
            where_clauses.append("g.jurisdiction_id = %s")
            where_params.append(query.jurisdiction_id)

        rows = (
            []
            if empty_due_to_officer_key
            else conn.execute(
                f"""
                SELECT
                    g.id,
                    g.tracking_ref,
                    g.title,
                    g.category_id,
                    cm.category_name,
                    g.department_id,
                    d.department_name,
                    g.jurisdiction_id,
                    j.name,
                    g.priority,
                    g.status,
                    g.assigned_officer_id,
                    g.sla_due_at,
                    g.created_at,
                    g.is_sensitive
                FROM app.grievances g
                JOIN app.category_master cm ON cm.category_id = g.category_id
                JOIN app.departments d ON d.id = g.department_id
                LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
                WHERE {" AND ".join(where_clauses)}
                ORDER BY g.created_at ASC, g.id ASC
                LIMIT {MAX_CALENDAR_GRIEVANCES};
                """,
                tuple(where_params),
            ).fetchall()
        )

        cat_option_rows = conn.execute(
            """
            SELECT
                cm.category_id,
                cm.category_name,
                cm.subcategory,
                cm.responsible_department_id,
                d.source_department_id,
                d.department_name,
                cm.sla_days,
                cm.default_priority,
                cm.sensitive,
                cm.identity_hiding
            FROM app.category_master cm
            JOIN app.departments d ON d.id = cm.responsible_department_id
            WHERE cm.responsible_department_id = ANY(%s)
            ORDER BY cm.category_name ASC, cm.subcategory ASC;
            """,
            (list(allowed_dept_ids),),
        ).fetchall()

        juris_option_rows = conn.execute(
            """
            SELECT id, jurisdiction_code, name, jurisdiction_level
            FROM app.jurisdictions
            ORDER BY name ASC;
            """
        ).fetchall()

    now_utc = datetime.now(UTC)
    events: list[OfficerCalendarEvent] = []
    seen_event_ids: set[str] = set()
    grievance_ids_seen: set[uuid.UUID] = set()

    assigned_grievances: set[uuid.UUID] = set()
    unassigned_grievances: set[uuid.UUID] = set()
    critical_high_grievances: set[uuid.UUID] = set()
    missing_sla_grievances: set[uuid.UUID] = set()
    upcoming_deadlines = 0
    overdue_deadlines = 0

    for row in rows:
        g_id: uuid.UUID = row[0]
        tracking_ref = str(row[1])
        title = str(row[2])
        category_id = str(row[3])
        category_name = str(row[4])
        dept_id: uuid.UUID = row[5]
        dept_name = str(row[6])
        jur_id: uuid.UUID | None = row[7]
        jur_name: str | None = str(row[8]) if row[8] is not None else None
        priority: PriorityLevel | None = row[9]
        canonical_status: CanonicalStatus = row[10]
        assigned_officer_id: uuid.UUID | None = row[11]
        sla_due_at: datetime | None = row[12]
        created_at: datetime = row[13]
        is_sensitive = bool(row[14])

        grievance_ids_seen.add(g_id)
        if assigned_officer_id is None:
            assignment_state: CalendarAssignmentState = "unassigned"
            assigned_key = None
            assigned_label = "Unassigned"
            unassigned_grievances.add(g_id)
        elif assigned_officer_id == actor.user_id:
            assignment_state = "assigned_to_me"
            assigned_key = scoped_officer_key(assigned_officer_id)
            assigned_label = _privacy_officer_label(assigned_key, is_current_actor=True)
            assigned_grievances.add(g_id)
        else:
            assignment_state = "assigned_other"
            assigned_key = scoped_officer_key(assigned_officer_id)
            assigned_label = _privacy_officer_label(assigned_key, is_current_actor=False)
            assigned_grievances.add(g_id)

        if priority in ("CRITICAL", "HIGH"):
            critical_high_grievances.add(g_id)

        is_terminal = canonical_status in TERMINAL_STATUSES
        if sla_due_at is None:
            sla_status: CalendarSlaStatus = "unavailable"
            is_overdue = False
            missing_sla_grievances.add(g_id)
        else:
            aware_sla = (
                sla_due_at if sla_due_at.tzinfo is not None else sla_due_at.replace(tzinfo=UTC)
            )
            is_overdue = (not is_terminal) and (aware_sla < now_utc)
            sla_status = "overdue" if is_overdue else "verified"

        sub_date = _to_local_date(created_at)
        if start_date <= sub_date <= end_date:
            sub_event_id = f"{g_id}:SUBMISSION"
            if sub_event_id not in seen_event_ids:
                seen_event_ids.add(sub_event_id)
                events.append(
                    OfficerCalendarEvent(
                        event_id=sub_event_id,
                        event_type="SUBMISSION",
                        event_date=sub_date,
                        event_timestamp=created_at,
                        grievance_id=g_id,
                        tracking_ref=tracking_ref,
                        title=title,
                        category_id=category_id,
                        category_name=category_name,
                        department_id=dept_id,
                        department_name=dept_name,
                        jurisdiction_id=jur_id,
                        jurisdiction_name=jur_name,
                        priority=priority,
                        canonical_status=canonical_status,
                        status_label=status_to_label(canonical_status),
                        assignment_state=assignment_state,
                        assigned_officer_key=assigned_key,
                        assigned_officer_label=assigned_label,
                        sla_due_at=sla_due_at,
                        sla_status=sla_status,
                        is_overdue=is_overdue,
                        is_sensitive=is_sensitive,
                    )
                )

        if sla_due_at is not None:
            sla_date = _to_local_date(sla_due_at)
            if start_date <= sla_date <= end_date:
                sla_event_id = f"{g_id}:SLA_DUE"
                if sla_event_id not in seen_event_ids:
                    seen_event_ids.add(sla_event_id)
                    if is_overdue:
                        overdue_deadlines += 1
                    elif not is_terminal:
                        upcoming_deadlines += 1
                    events.append(
                        OfficerCalendarEvent(
                            event_id=sla_event_id,
                            event_type="SLA_DUE",
                            event_date=sla_date,
                            event_timestamp=sla_due_at,
                            grievance_id=g_id,
                            tracking_ref=tracking_ref,
                            title=title,
                            category_id=category_id,
                            category_name=category_name,
                            department_id=dept_id,
                            department_name=dept_name,
                            jurisdiction_id=jur_id,
                            jurisdiction_name=jur_name,
                            priority=priority,
                            canonical_status=canonical_status,
                            status_label=status_to_label(canonical_status),
                            assignment_state=assignment_state,
                            assigned_officer_key=assigned_key,
                            assigned_officer_label=assigned_label,
                            sla_due_at=sla_due_at,
                            sla_status=sla_status,
                            is_overdue=is_overdue,
                            is_sensitive=is_sensitive,
                        )
                    )

    events.sort(
        key=lambda e: (
            e.event_date,
            0 if e.event_type == "SLA_DUE" else 1,
            PRIORITY_ORDER.get(e.priority, 5),
            e.tracking_ref,
        )
    )

    daily_map: dict[date, OfficerCalendarDaySummary] = {}
    cur = start_date
    while cur <= end_date:
        daily_map[cur] = OfficerCalendarDaySummary(date=cur)
        cur += timedelta(days=1)

    for ev in events:
        day_sum = daily_map[ev.event_date]
        day_sum.total_events += 1
        if ev.event_type == "SUBMISSION":
            day_sum.submission_count += 1
        else:
            day_sum.sla_due_count += 1
        if ev.is_overdue:
            day_sum.overdue_count += 1
        if ev.priority in ("CRITICAL", "HIGH"):
            day_sum.critical_high_count += 1
        if ev.assignment_state == "unassigned":
            day_sum.unassigned_count += 1

    filter_options = OfficerQueueFilterOptions(
        statuses=list(CANONICAL_STATUS_LABELS.keys()),
        priorities=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
        departments=permitted_depts,
        categories=[
            CategoryMasterItem(
                category_id=row[0],
                category_name=row[1],
                subcategory=row[2],
                responsible_department_id=row[3],
                responsible_department_code=row[4],
                responsible_department_name=row[5],
                sla_days=row[6],
                default_priority=row[7],
                sensitive=row[8],
                identity_hiding=row[9],
            )
            for row in cat_option_rows
        ],
        jurisdictions=[
            JurisdictionItem(
                id=row[0],
                jurisdiction_code=row[1],
                name=row[2],
                jurisdiction_level=row[3],
            )
            for row in juris_option_rows
        ],
    )

    return OfficerWorkloadCalendarResponse(
        actor_user_id=actor.user_id,
        view=query.view,
        start_date=start_date,
        end_date=end_date,
        summary=OfficerCalendarSummary(
            total_grievances_in_period=len(grievance_ids_seen),
            total_events=len(events),
            assigned_count=len(assigned_grievances),
            unassigned_count=len(unassigned_grievances),
            critical_high_count=len(critical_high_grievances),
            upcoming_verified_deadlines=upcoming_deadlines,
            overdue_verified_deadlines=overdue_deadlines,
            missing_sla_count=len(missing_sla_grievances),
        ),
        daily_summaries=list(daily_map.values()),
        events=events,
        officer_filter_options=officer_filter_options,
        filter_options=filter_options,
        applied_filters=OfficerCalendarAppliedFilters(
            start_date=start_date,
            end_date=end_date,
            view=query.view,
            department_id=query.department_id,
            officer_id=query.officer_id,
            officer_key=clean_officer_key,
            priority=query.priority,
            status=query.status_filter,
            jurisdiction_id=query.jurisdiction_id,
            assigned_scope=query.assigned_scope,
        ),
        data_availability=CalendarDataAvailability(
            timezone="Asia/Kolkata",
            sla_engine_integrated=False,
            assignment_timestamps_available=False,
            sla_unavailable_reason=SLA_UNAVAILABLE_REASON,
        ),
        is_empty=len(events) == 0,
    )
