"""SQL-aggregated O8 officer workload distribution service reusing O7 RLS scoping."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.citizen import CANONICAL_STATUS_LABELS, CategoryMasterItem, JurisdictionItem
from app.schemas.officer_queue import (
    CanonicalStatus,
    OfficerQueueFilterOptions,
    PriorityCountsSummary,
    PriorityLevel,
)
from app.schemas.officer_workload import (
    DepartmentWorkloadSummary,
    OfficerFilterOption,
    OfficerWorkloadAppliedFilters,
    OfficerWorkloadBucket,
    OfficerWorkloadResponse,
    SlaBreakdownSummary,
    SlaStateFilter,
    UnassignedWorkloadSummary,
    WorkloadDataAvailability,
    WorkloadSortOption,
)
from app.services.officer_queue_service import (
    _build_scope_predicates,
    _load_active_staff_scope,
)

TERMINAL_STATUS_SQL = "('RESOLVED', 'CLOSED')"

METRIC_DEFINITIONS: dict[str, str] = {
    "assigned_workload": "Count of authorized grievances currently assigned to an officer.",
    "active_workload": (
        "Assigned grievances not in terminal canonical statuses (RESOLVED or CLOSED)."
    ),
    "unassigned_workload": "Authorized grievances with assigned_officer_id IS NULL.",
    "priority_workload": "Grievance counts grouped by canonical database priority tier.",
    "overdue_workload": (
        "Active grievances with a verified sla_due_at timestamp earlier than current time."
    ),
}


@dataclass(frozen=True)
class OfficerWorkloadQuery:
    """Validated query filters for O8 workload distribution aggregation."""

    department_id: uuid.UUID | None = None
    officer_id: uuid.UUID | None = None
    officer_key: str | None = None
    priority: PriorityLevel | None = None
    status_filter: CanonicalStatus | None = None
    jurisdiction_id: uuid.UUID | None = None
    sla_state: SlaStateFilter = "all"
    date_from: date | None = None
    date_to: date | None = None
    sort: WorkloadSortOption = "highest_workload"


def scoped_officer_key(officer_uuid: uuid.UUID) -> str:
    """Derive stable non-PII officer identifier without exposing raw UUIDs."""
    digest = hashlib.sha256(str(officer_uuid).encode("utf-8")).hexdigest()[:10]
    return f"off-{digest}"


def _privacy_officer_label(officer_key: str, *, is_current_actor: bool) -> str:
    """Return privacy-safe label honoring user_profiles RLS until O2 directory exists."""
    if is_current_actor:
        return "You (Assigned Officer)"
    suffix = officer_key.replace("off-", "").upper()[:6]
    return f"Department Officer {suffix}"


def _sort_officer_buckets(
    buckets: list[OfficerWorkloadBucket], sort: WorkloadSortOption
) -> list[OfficerWorkloadBucket]:
    """Deterministically sort officer workload buckets."""
    if sort == "lowest_workload":
        return sorted(
            buckets,
            key=lambda b: (b.assigned_total, b.active_assigned, b.officer_key),
        )
    if sort == "most_critical":
        return sorted(
            buckets,
            key=lambda b: (-b.critical_count, -b.assigned_total, b.officer_key),
        )
    if sort == "most_overdue":
        return sorted(
            buckets,
            key=lambda b: (-b.overdue_count, -b.assigned_total, b.officer_key),
        )
    if sort == "officer_label":
        return sorted(
            buckets,
            key=lambda b: (b.display_label.lower(), b.officer_key),
        )
    return sorted(
        buckets,
        key=lambda b: (-b.assigned_total, -b.active_assigned, b.officer_key),
    )


def get_officer_workload_distribution(
    actor: AuthenticatedCitizen,
    query: OfficerWorkloadQuery,
    settings: Settings | None = None,
) -> OfficerWorkloadResponse:
    """Compute reconciled SQL-aggregated department and officer workload metrics under RLS."""
    if (
        query.date_from is not None
        and query.date_to is not None
        and query.date_from > query.date_to
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_from must not be later than date_to.",
        )

    clean_officer_key = (
        query.officer_key.strip() if query.officer_key and query.officer_key.strip() else None
    )

    with open_rls_transaction(actor.user_id, settings) as conn:
        permitted_depts = _load_active_staff_scope(conn, actor.user_id)

        if query.department_id is not None:
            allowed_ids = {d.department_id for d in permitted_depts}
            if query.department_id not in allowed_ids:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cross-department workload access is denied.",
                )

        scope_sql, scope_params = _build_scope_predicates(
            actor.user_id, permitted_depts, query.department_id
        )

        # Base scope without officer filter gives selectable officer filter options safely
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

        officer_filter_options: list[OfficerFilterOption] = []
        for (off_uuid,) in officer_opt_rows:
            o_key = scoped_officer_key(off_uuid)
            is_self = off_uuid == actor.user_id
            officer_filter_options.append(
                OfficerFilterOption(
                    officer_key=o_key,
                    display_label=_privacy_officer_label(o_key, is_current_actor=is_self),
                    is_current_actor=is_self,
                )
            )
        officer_filter_options.sort(key=lambda o: (not o.is_current_actor, o.display_label))

        where_clauses: list[str] = [scope_sql]
        where_params: list[object] = list(scope_params)

        if query.officer_id is not None:
            where_clauses.append("g.assigned_officer_id = %s")
            where_params.append(query.officer_id)
        elif clean_officer_key is not None:
            matched_uuids = [
                off_uuid
                for (off_uuid,) in officer_opt_rows
                if scoped_officer_key(off_uuid) == clean_officer_key
            ]
            if matched_uuids:
                where_clauses.append("g.assigned_officer_id = %s")
                where_params.append(matched_uuids[0])
            else:
                where_clauses.append("FALSE")

        if query.priority is not None:
            where_clauses.append("g.priority = %s")
            where_params.append(query.priority)

        if query.status_filter is not None:
            where_clauses.append("g.status = %s")
            where_params.append(query.status_filter)

        if query.jurisdiction_id is not None:
            where_clauses.append("g.jurisdiction_id = %s")
            where_params.append(query.jurisdiction_id)

        if query.sla_state == "overdue":
            where_clauses.append(
                f"(g.status NOT IN {TERMINAL_STATUS_SQL} "
                "AND g.sla_due_at IS NOT NULL AND g.sla_due_at < now())"
            )
        elif query.sla_state == "on_track":
            where_clauses.append(
                f"(g.status NOT IN {TERMINAL_STATUS_SQL} "
                "AND g.sla_due_at IS NOT NULL AND g.sla_due_at >= now())"
            )
        elif query.sla_state == "no_sla":
            where_clauses.append(
                f"(g.status NOT IN {TERMINAL_STATUS_SQL} AND g.sla_due_at IS NULL)"
            )

        if query.date_from is not None:
            where_clauses.append("g.created_at >= %s")
            where_params.append(datetime.combine(query.date_from, time.min, tzinfo=UTC))

        if query.date_to is not None:
            where_clauses.append("g.created_at <= %s")
            where_params.append(datetime.combine(query.date_to, time.max, tzinfo=UTC))

        combined_where = " AND ".join(where_clauses)

        # 1. Department + Unassigned + SLA + Priority SQL Aggregate Summary
        summary_row = conn.execute(
            f"""
            SELECT
                COUNT(*)::int AS total_grievances,
                COUNT(*) FILTER (WHERE g.assigned_officer_id IS NOT NULL)::int AS assigned_cnt,
                COUNT(*) FILTER (WHERE g.assigned_officer_id IS NULL)::int AS unassigned_cnt,
                COUNT(*) FILTER (WHERE g.status NOT IN {TERMINAL_STATUS_SQL})::int AS active_cnt,
                COUNT(*) FILTER (WHERE g.status IN {TERMINAL_STATUS_SQL})::int AS resolved_cnt,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN {TERMINAL_STATUS_SQL}
                      AND g.sla_due_at IS NOT NULL
                      AND g.sla_due_at < now()
                )::int AS overdue_cnt,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN {TERMINAL_STATUS_SQL}
                      AND g.sla_due_at IS NOT NULL
                      AND g.sla_due_at >= now()
                )::int AS on_track_cnt,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN {TERMINAL_STATUS_SQL}
                      AND g.sla_due_at IS NULL
                )::int AS missing_sla_cnt,
                COUNT(*) FILTER (WHERE g.priority = 'CRITICAL')::int AS prio_crit,
                COUNT(*) FILTER (WHERE g.priority = 'HIGH')::int AS prio_high,
                COUNT(*) FILTER (WHERE g.priority = 'MEDIUM')::int AS prio_med,
                COUNT(*) FILTER (WHERE g.priority = 'LOW')::int AS prio_low,
                COUNT(*) FILTER (
                    WHERE g.priority IS NULL
                       OR g.priority NOT IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
                )::int AS prio_unspec,
                COUNT(*) FILTER (
                    WHERE g.assigned_officer_id IS NULL
                      AND g.status NOT IN {TERMINAL_STATUS_SQL}
                )::int AS unass_active,
                COUNT(*) FILTER (
                    WHERE g.assigned_officer_id IS NULL
                      AND g.status IN {TERMINAL_STATUS_SQL}
                )::int AS unass_resolved,
                COUNT(*) FILTER (
                    WHERE g.assigned_officer_id IS NULL AND g.priority = 'CRITICAL'
                )::int AS unass_crit,
                COUNT(*) FILTER (
                    WHERE g.assigned_officer_id IS NULL AND g.priority = 'HIGH'
                )::int AS unass_high,
                COUNT(*) FILTER (
                    WHERE g.assigned_officer_id IS NULL AND g.priority = 'MEDIUM'
                )::int AS unass_med,
                COUNT(*) FILTER (
                    WHERE g.assigned_officer_id IS NULL AND g.priority = 'LOW'
                )::int AS unass_low,
                COUNT(*) FILTER (
                    WHERE g.assigned_officer_id IS NULL
                      AND (
                          g.priority IS NULL
                          OR g.priority NOT IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
                      )
                )::int AS unass_unspec
            FROM app.grievances g
            WHERE {combined_where};
            """,
            tuple(where_params),
        ).fetchone()

        assert summary_row is not None
        (
            total_grievances,
            assigned_cnt,
            unassigned_cnt,
            active_cnt,
            resolved_cnt,
            overdue_cnt,
            on_track_cnt,
            missing_sla_cnt,
            prio_crit,
            prio_high,
            prio_med,
            prio_low,
            prio_unspec,
            unass_active,
            unass_resolved,
            unass_crit,
            unass_high,
            unass_med,
            unass_low,
            unass_unspec,
        ) = [int(v) for v in summary_row]

        # 2. Officer GROUP BY SQL Aggregation
        officer_rows = conn.execute(
            f"""
            SELECT
                g.assigned_officer_id,
                COUNT(*)::int AS assigned_total,
                COUNT(*) FILTER (WHERE g.status NOT IN {TERMINAL_STATUS_SQL})::int AS active_cnt,
                COUNT(*) FILTER (WHERE g.status IN {TERMINAL_STATUS_SQL})::int AS resolved_cnt,
                COUNT(*) FILTER (WHERE g.priority = 'CRITICAL')::int AS crit_cnt,
                COUNT(*) FILTER (WHERE g.priority = 'HIGH')::int AS high_cnt,
                COUNT(*) FILTER (WHERE g.priority = 'MEDIUM')::int AS med_cnt,
                COUNT(*) FILTER (WHERE g.priority = 'LOW')::int AS low_cnt,
                COUNT(*) FILTER (
                    WHERE g.priority IS NULL
                       OR g.priority NOT IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
                )::int AS unspec_cnt,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN {TERMINAL_STATUS_SQL}
                      AND g.sla_due_at IS NOT NULL
                      AND g.sla_due_at < now()
                )::int AS overdue_cnt
            FROM app.grievances g
            WHERE {combined_where}
              AND g.assigned_officer_id IS NOT NULL
            GROUP BY g.assigned_officer_id;
            """,
            tuple(where_params),
        ).fetchall()

        # 3. Overall & Unassigned Status Breakdown SQL Aggregation
        status_rows = conn.execute(
            f"""
            SELECT
                g.status,
                COUNT(*)::int AS total_cnt,
                COUNT(*) FILTER (WHERE g.assigned_officer_id IS NULL)::int AS unassigned_cnt
            FROM app.grievances g
            WHERE {combined_where}
            GROUP BY g.status;
            """,
            tuple(where_params),
        ).fetchall()

        dept_ids = list({d.department_id for d in permitted_depts})
        cat_rows = conn.execute(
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
            ORDER BY cm.category_id ASC;
            """,
            (dept_ids,),
        ).fetchall()

        jur_rows = conn.execute(
            """
            SELECT id, jurisdiction_code, name, jurisdiction_level
            FROM app.jurisdictions
            WHERE jurisdiction_level = 'TALUKA'
            ORDER BY name ASC;
            """
        ).fetchall()

    officer_buckets: list[OfficerWorkloadBucket] = []
    for row in officer_rows:
        off_uuid = row[0]
        o_key = scoped_officer_key(off_uuid)
        is_self = off_uuid == actor.user_id
        assigned_total = int(row[1])
        share = (
            round((assigned_total / total_grievances) * 100.0, 1) if total_grievances > 0 else 0.0
        )
        officer_buckets.append(
            OfficerWorkloadBucket(
                officer_key=o_key,
                display_label=_privacy_officer_label(o_key, is_current_actor=is_self),
                is_current_actor=is_self,
                directory_available=False,
                assigned_total=assigned_total,
                active_assigned=int(row[2]),
                resolved_assigned=int(row[3]),
                critical_count=int(row[4]),
                high_count=int(row[5]),
                medium_count=int(row[6]),
                low_count=int(row[7]),
                unspecified_priority_count=int(row[8]),
                overdue_count=int(row[9]),
                share_of_total_percent=share,
            )
        )

    sorted_buckets = _sort_officer_buckets(officer_buckets, query.sort)

    status_breakdown: dict[str, int] = {}
    unassigned_status_breakdown: dict[str, int] = {}
    for st_name, st_total, st_unassigned in status_rows:
        status_breakdown[str(st_name)] = int(st_total)
        if int(st_unassigned) > 0:
            unassigned_status_breakdown[str(st_name)] = int(st_unassigned)

    categories = [
        CategoryMasterItem(
            category_id=r[0],
            category_name=r[1],
            subcategory=r[2],
            responsible_department_id=r[3],
            responsible_department_code=r[4],
            responsible_department_name=r[5],
            sla_days=r[6],
            default_priority=r[7],
            sensitive=r[8],
            identity_hiding=r[9],
        )
        for r in cat_rows
    ]

    jurisdictions = [
        JurisdictionItem(
            id=r[0],
            jurisdiction_code=r[1],
            name=r[2],
            jurisdiction_level=r[3],
        )
        for r in jur_rows
    ]

    sla_data_present = (overdue_cnt + on_track_cnt) > 0
    availability_note = (
        "Staff directory display names await Developer B O2 integration; "
        "scoped anonymous officer labels are shown in compliance with user_profiles RLS."
    )

    return OfficerWorkloadResponse(
        actor_user_id=actor.user_id,
        staff_roles=sorted({d.role for d in permitted_depts}),
        permitted_departments=permitted_depts,
        department_summary=DepartmentWorkloadSummary(
            total_grievances=total_grievances,
            assigned_grievances=assigned_cnt,
            unassigned_grievances=unassigned_cnt,
            active_grievances=active_cnt,
            resolved_grievances=resolved_cnt,
            overdue_grievances=overdue_cnt,
            on_track_grievances=on_track_cnt,
            missing_sla_grievances=missing_sla_cnt,
        ),
        officer_workloads=sorted_buckets,
        unassigned_workload=UnassignedWorkloadSummary(
            total_unassigned=unassigned_cnt,
            active_unassigned=unass_active,
            resolved_unassigned=unass_resolved,
            priority_breakdown=PriorityCountsSummary(
                critical=unass_crit,
                high=unass_high,
                medium=unass_med,
                low=unass_low,
                unspecified=unass_unspec,
                total=unassigned_cnt,
            ),
            status_breakdown=unassigned_status_breakdown,
        ),
        priority_breakdown=PriorityCountsSummary(
            critical=prio_crit,
            high=prio_high,
            medium=prio_med,
            low=prio_low,
            unspecified=prio_unspec,
            total=total_grievances,
        ),
        status_breakdown=status_breakdown,
        sla_breakdown=SlaBreakdownSummary(
            overdue_active=overdue_cnt,
            on_track_active=on_track_cnt,
            missing_sla_active=missing_sla_cnt,
            resolved_or_closed=resolved_cnt,
        ),
        applied_filters=OfficerWorkloadAppliedFilters(
            department_id=query.department_id,
            officer_id=query.officer_id,
            officer_key=clean_officer_key,
            priority=query.priority,
            status=query.status_filter,
            jurisdiction_id=query.jurisdiction_id,
            sla_state=query.sla_state,
            date_from=query.date_from,
            date_to=query.date_to,
            sort=query.sort,
        ),
        filter_options=OfficerQueueFilterOptions(
            statuses=list(CANONICAL_STATUS_LABELS.keys()),
            priorities=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
            departments=permitted_depts,
            categories=categories,
            jurisdictions=jurisdictions,
        ),
        officer_filter_options=officer_filter_options,
        metric_definitions=METRIC_DEFINITIONS,
        data_availability=WorkloadDataAvailability(
            has_active_staff_assignments=len(permitted_depts) > 0,
            staff_directory_available=False,
            sla_data_present=sla_data_present,
            note=availability_note,
        ),
    )
