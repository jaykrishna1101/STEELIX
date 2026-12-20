"""Database-backed O7 officer department work queue service enforcing RLS & scope."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from fastapi import HTTPException, status
from psycopg import Connection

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
    OfficerQueueAppliedFilters,
    OfficerQueueCaseCard,
    OfficerQueueFilterOptions,
    OfficerWorkQueueResponse,
    PriorityCountsSummary,
    PriorityLevel,
    QueueSortOption,
    StaffScopeDepartment,
)

PRIORITY_RANK_CASE_SQL = (
    "CASE g.priority "
    "WHEN 'CRITICAL' THEN 1 "
    "WHEN 'HIGH' THEN 2 "
    "WHEN 'MEDIUM' THEN 3 "
    "WHEN 'LOW' THEN 4 "
    "ELSE 5 END ASC"
)

VALID_PRIORITIES: frozenset[str] = frozenset({"CRITICAL", "HIGH", "MEDIUM", "LOW"})

SORT_ORDER_SQL: dict[QueueSortOption, str] = {
    "newest": "g.created_at DESC, g.id DESC",
    "oldest": "g.created_at ASC, g.id ASC",
    "recently_updated": "g.updated_at DESC, g.id DESC",
    "priority_oldest": f"{PRIORITY_RANK_CASE_SQL}, g.created_at ASC, g.id ASC",
    "priority_newest": f"{PRIORITY_RANK_CASE_SQL}, g.created_at DESC, g.id DESC",
    "priority_recently_updated": f"{PRIORITY_RANK_CASE_SQL}, g.updated_at DESC, g.id DESC",
    "priority_sla_due": (
        f"{PRIORITY_RANK_CASE_SQL}, g.sla_due_at ASC NULLS LAST, g.created_at ASC, g.id ASC"
    ),
}

ALLOWED_QUEUE_ROLES = ("officer", "supervisor")


@dataclass(frozen=True)
class OfficerQueueQuery:
    """Validated query parameters passed from API layer to work queue service."""

    department_id: uuid.UUID | None = None
    status_filter: CanonicalStatus | None = None
    category: str | None = None
    subcategory: str | None = None
    jurisdiction_id: uuid.UUID | None = None
    assigned_officer_id: uuid.UUID | None = None
    unassigned: bool = False
    assigned_scope: AssignmentFilterScope = "all"
    priority: PriorityLevel | None = None
    date_from: date | None = None
    date_to: date | None = None
    search: str | None = None
    sort: QueueSortOption = "newest"
    limit: int = 20
    offset: int = 0


def _load_active_staff_scope(
    conn: Connection, actor_user_id: uuid.UUID
) -> list[StaffScopeDepartment]:
    """Load verified active officer/supervisor department scope from app.staff_assignments."""
    rows = conn.execute(
        """
        SELECT
            sa.department_id,
            d.source_department_id,
            d.department_name,
            sa.role,
            sa.jurisdiction_id,
            j.name
        FROM app.staff_assignments sa
        JOIN app.departments d ON d.id = sa.department_id
        LEFT JOIN app.jurisdictions j ON j.id = sa.jurisdiction_id
        WHERE sa.user_id = %s
          AND sa.is_active = true
          AND sa.role IN ('officer', 'supervisor')
          AND sa.department_id IS NOT NULL
        ORDER BY d.department_name ASC, sa.role ASC;
        """,
        (actor_user_id,),
    ).fetchall()

    if not rows:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active officer or supervisor department assignment is required.",
        )

    return [
        StaffScopeDepartment(
            department_id=row[0],
            department_code=row[1],
            department_name=row[2],
            role=row[3],
            jurisdiction_id=row[4],
            jurisdiction_name=row[5],
        )
        for row in rows
    ]


def _validate_query(
    query: OfficerQueueQuery, permitted_depts: list[StaffScopeDepartment]
) -> tuple[str | None, str | None, str | None]:
    """Validate filter coherence and authorize department filter against DB assignments."""
    if query.department_id is not None:
        allowed_ids = {dept.department_id for dept in permitted_depts}
        if query.department_id not in allowed_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-department queue access is denied.",
            )

    if query.assigned_officer_id is not None and (
        query.unassigned or query.assigned_scope == "unassigned"
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot combine unassigned filter with a specific assigned_officer_id.",
        )

    if (
        query.date_from is not None
        and query.date_to is not None
        and query.date_from > query.date_to
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_from must not be later than date_to.",
        )

    clean_category = query.category.strip() if query.category and query.category.strip() else None
    clean_subcategory = (
        query.subcategory.strip() if query.subcategory and query.subcategory.strip() else None
    )
    clean_search = query.search.strip() if query.search and query.search.strip() else None
    return clean_category, clean_subcategory, clean_search


def _build_scope_predicates(
    actor_user_id: uuid.UUID,
    permitted_depts: list[StaffScopeDepartment],
    selected_department_id: uuid.UUID | None,
) -> tuple[str, list[object]]:
    """Build parameterized defense-in-depth visibility clauses matching RLS policies."""
    active_scopes = [
        d
        for d in permitted_depts
        if selected_department_id is None or d.department_id == selected_department_id
    ]
    branches: list[str] = []
    params: list[object] = []

    for scope in active_scopes:
        if scope.role == "officer":
            if selected_department_id is None:
                branches.append(
                    "("
                    "g.assigned_officer_id = %s OR ("
                    "g.department_id = %s AND g.is_sensitive = false "
                    "AND %s::uuid IS NOT NULL AND g.jurisdiction_id = %s::uuid"
                    ")"
                    ")"
                )
                params.extend(
                    [
                        actor_user_id,
                        scope.department_id,
                        scope.jurisdiction_id,
                        scope.jurisdiction_id,
                    ]
                )
            else:
                branches.append(
                    "("
                    "g.department_id = %s AND ("
                    "g.assigned_officer_id = %s OR ("
                    "g.is_sensitive = false AND %s::uuid IS NOT NULL "
                    "AND g.jurisdiction_id = %s::uuid"
                    ")"
                    ")"
                    ")"
                )
                params.extend(
                    [
                        scope.department_id,
                        actor_user_id,
                        scope.jurisdiction_id,
                        scope.jurisdiction_id,
                    ]
                )
        elif scope.role == "supervisor":
            branches.append(
                "("
                "g.department_id = %s AND g.is_sensitive = false AND ("
                "%s::uuid IS NULL OR g.jurisdiction_id = %s::uuid"
                ")"
                ")"
            )
            params.extend(
                [
                    scope.department_id,
                    scope.jurisdiction_id,
                    scope.jurisdiction_id,
                ]
            )

    if not branches:
        return "FALSE", []
    return "(" + " OR ".join(branches) + ")", params


def list_department_work_queue(
    actor: AuthenticatedCitizen,
    query: OfficerQueueQuery,
    settings: Settings | None = None,
) -> OfficerWorkQueueResponse:
    """List paginated, filterable non-PII grievances scoped to officer department & RLS."""
    with open_rls_transaction(actor.user_id, settings) as conn:
        permitted_depts = _load_active_staff_scope(conn, actor.user_id)
        clean_cat, clean_subcat, clean_search = _validate_query(query, permitted_depts)

        scope_sql, scope_params = _build_scope_predicates(
            actor.user_id, permitted_depts, query.department_id
        )
        where_clauses: list[str] = [scope_sql]
        where_params: list[object] = list(scope_params)

        if query.status_filter is not None:
            where_clauses.append("g.status = %s")
            where_params.append(query.status_filter)

        if clean_cat is not None:
            where_clauses.append("(cm.category_id = %s OR LOWER(cm.category_name) = LOWER(%s))")
            where_params.extend([clean_cat, clean_cat])

        if clean_subcat is not None:
            where_clauses.append("LOWER(cm.subcategory) = LOWER(%s)")
            where_params.append(clean_subcat)

        if query.jurisdiction_id is not None:
            where_clauses.append("g.jurisdiction_id = %s")
            where_params.append(query.jurisdiction_id)

        effective_scope: AssignmentFilterScope = (
            "unassigned" if query.unassigned else query.assigned_scope
        )
        if query.assigned_officer_id is not None:
            where_clauses.append("g.assigned_officer_id = %s")
            where_params.append(query.assigned_officer_id)
        elif effective_scope == "assigned_to_me":
            where_clauses.append("g.assigned_officer_id = %s")
            where_params.append(actor.user_id)
        elif effective_scope == "unassigned":
            where_clauses.append("g.assigned_officer_id IS NULL")

        if query.priority is not None:
            where_clauses.append("g.priority = %s")
            where_params.append(query.priority)

        if query.date_from is not None:
            where_clauses.append("g.created_at >= %s")
            where_params.append(datetime.combine(query.date_from, time.min, tzinfo=UTC))

        if query.date_to is not None:
            where_clauses.append("g.created_at <= %s")
            where_params.append(datetime.combine(query.date_to, time.max, tzinfo=UTC))

        if clean_search is not None:
            escaped = clean_search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            where_clauses.append(
                "("
                "g.tracking_ref ILIKE %s ESCAPE '\\\\' "
                "OR g.title ILIKE %s ESCAPE '\\\\' "
                "OR g.public_summary ILIKE %s ESCAPE '\\\\' "
                "OR cm.category_name ILIKE %s ESCAPE '\\\\' "
                "OR cm.subcategory ILIKE %s ESCAPE '\\\\' "
                "OR COALESCE(g.broad_locality, '') ILIKE %s ESCAPE '\\\\'"
                ")"
            )
            where_params.extend([pattern] * 6)

        combined_where = " AND ".join(where_clauses)
        order_sql = SORT_ORDER_SQL[query.sort]

        count_row = conn.execute(
            f"""
            SELECT
                COUNT(*)::int,
                COUNT(*) FILTER (WHERE g.priority = 'CRITICAL')::int,
                COUNT(*) FILTER (WHERE g.priority = 'HIGH')::int,
                COUNT(*) FILTER (WHERE g.priority = 'MEDIUM')::int,
                COUNT(*) FILTER (WHERE g.priority = 'LOW')::int,
                COUNT(*) FILTER (
                    WHERE g.priority IS NULL
                       OR g.priority NOT IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
                )::int
            FROM app.grievances g
            JOIN app.category_master cm ON cm.category_id = g.category_id
            WHERE {combined_where};
            """,
            tuple(where_params),
        ).fetchone()
        total_count = int(count_row[0]) if count_row else 0
        priority_counts = PriorityCountsSummary(
            critical=int(count_row[1]) if count_row and len(count_row) > 1 else 0,
            high=int(count_row[2]) if count_row and len(count_row) > 2 else 0,
            medium=int(count_row[3]) if count_row and len(count_row) > 3 else 0,
            low=int(count_row[4]) if count_row and len(count_row) > 4 else 0,
            unspecified=int(count_row[5]) if count_row and len(count_row) > 5 else 0,
            total=total_count,
        )

        list_rows = conn.execute(
            f"""
            SELECT
                g.id,
                g.tracking_ref,
                g.title,
                g.public_summary,
                g.category_id,
                cm.category_name,
                cm.subcategory,
                g.department_id,
                d.department_name,
                g.jurisdiction_id,
                COALESCE(g.broad_taluka, j.name, '') AS taluka_name,
                COALESCE(g.broad_locality, '') AS locality,
                g.status,
                g.priority,
                g.sla_due_at,
                g.assigned_officer_id,
                g.is_sensitive,
                g.created_at,
                g.updated_at
            FROM app.grievances g
            JOIN app.category_master cm ON cm.category_id = g.category_id
            JOIN app.departments d ON d.id = g.department_id
            LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
            WHERE {combined_where}
            ORDER BY {order_sql}
            LIMIT %s OFFSET %s;
            """,
            (*where_params, query.limit, query.offset),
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
              AND parent_jurisdiction_id = (
                  SELECT id FROM app.jurisdictions
                  WHERE jurisdiction_code = 'DISTRICT-NAGPUR' LIMIT 1
              )
            ORDER BY name ASC;
            """
        ).fetchall()

    items = [
        OfficerQueueCaseCard(
            id=row[0],
            tracking_ref=row[1],
            title=row[2],
            public_summary=row[3],
            category_id=row[4],
            category_name=row[5],
            subcategory=row[6],
            department_id=row[7],
            department_name=row[8],
            jurisdiction_id=row[9],
            taluka_name=row[10],
            locality=row[11],
            canonical_status=row[12],
            status_label=status_to_label(row[12]),
            priority=row[13] if row[13] in VALID_PRIORITIES else None,
            sla_due_at=row[14],
            assigned_officer_id=row[15],
            is_assigned_to_me=(row[15] == actor.user_id),
            is_sensitive=bool(row[16]),
            created_at=row[17],
            updated_at=row[18],
        )
        for row in list_rows
    ]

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

    staff_roles = sorted({d.role for d in permitted_depts})

    return OfficerWorkQueueResponse(
        actor_user_id=actor.user_id,
        staff_roles=staff_roles,
        permitted_departments=permitted_depts,
        total_count=total_count,
        priority_counts=priority_counts,
        limit=query.limit,
        offset=query.offset,
        has_more=(query.offset + len(items) < total_count),
        applied_filters=OfficerQueueAppliedFilters(
            department_id=query.department_id,
            status=query.status_filter,
            category=clean_cat,
            subcategory=clean_subcat,
            jurisdiction_id=query.jurisdiction_id,
            assigned_officer_id=query.assigned_officer_id,
            unassigned=(effective_scope == "unassigned"),
            assigned_scope=effective_scope,
            priority=query.priority,
            date_from=query.date_from,
            date_to=query.date_to,
            search=clean_search,
            sort=query.sort,
        ),
        filter_options=OfficerQueueFilterOptions(
            statuses=list(CANONICAL_STATUS_LABELS.keys()),
            priorities=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
            departments=permitted_depts,
            categories=categories,
            jurisdictions=jurisdictions,
        ),
        items=items,
    )
