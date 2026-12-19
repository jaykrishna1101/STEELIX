"""Shared V6 Interactive Pivot & V9 Analytics Drill-down service enforcing RLS & SDC."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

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
from app.schemas.officer_performance import SMALL_COUNT_SUPPRESSION_THRESHOLD
from app.schemas.officer_pivot import (
    VALID_MEASURE_AGGREGATIONS,
    PivotAggregation,
    PivotAppliedFilters,
    PivotAxisHeader,
    PivotCell,
    PivotDataSource,
    PivotDimension,
    PivotDrilldownCaseItem,
    PivotDrilldownResponse,
    PivotMeasure,
    PivotReportResponse,
    PivotRow,
)
from app.schemas.officer_queue import CanonicalStatus, OfficerQueueFilterOptions, PriorityLevel
from app.services.officer_performance_service import O5_UNAVAILABLE_REASON
from app.services.officer_queue_service import (
    _build_scope_predicates,
    _load_active_staff_scope,
)

MAX_PIVOT_ROWS = 50
MAX_PIVOT_COLS = 25

LIVE_DIMENSION_SQL: dict[PivotDimension, tuple[str, str]] = {
    "department": ("g.department_id::text", "d.department_name"),
    "category": ("cm.category_id", "cm.category_name"),
    "jurisdiction": (
        "COALESCE(g.jurisdiction_id::text, 'UNSPECIFIED')",
        "COALESCE(j.name, 'Unspecified Jurisdiction')",
    ),
    "priority": ("COALESCE(g.priority, 'UNSPECIFIED')", "COALESCE(g.priority, 'UNSPECIFIED')"),
    "status": ("g.status", "g.status"),
}

HISTORICAL_DIMENSION_SQL: dict[PivotDimension, tuple[str, str]] = {
    "department": ("hg.department_id::text", "d.department_name"),
    "category": ("cm.category_id", "cm.category_name"),
    "jurisdiction": (
        "COALESCE(hg.jurisdiction_id::text, 'UNSPECIFIED')",
        "COALESCE(j.name, 'Unspecified Jurisdiction')",
    ),
    "priority": ("COALESCE(hg.priority, 'UNSPECIFIED')", "COALESCE(hg.priority, 'UNSPECIFIED')"),
    "status": ("hg.status", "hg.status"),
}


@dataclass(frozen=True)
class PivotQuery:
    """Validated V6 pivot report query."""

    row_dimension: PivotDimension = "department"
    col_dimension: PivotDimension | None = "priority"
    measure: PivotMeasure = "total_intake"
    aggregation: PivotAggregation = "count"
    data_source: PivotDataSource = "LIVE_OPERATIONAL"
    department_id: uuid.UUID | None = None
    jurisdiction_id: uuid.UUID | None = None
    category: str | None = None
    priority: PriorityLevel | None = None
    status_filter: CanonicalStatus | None = None
    date_from: date | None = None
    date_to: date | None = None


@dataclass(frozen=True)
class PivotDrilldownQuery:
    """Validated V9 drill-down query reusing parent pivot filters."""

    row_dimension: PivotDimension
    row_key: str
    col_dimension: PivotDimension | None = None
    col_key: str | None = None
    measure: PivotMeasure = "total_intake"
    data_source: PivotDataSource = "LIVE_OPERATIONAL"
    department_id: uuid.UUID | None = None
    jurisdiction_id: uuid.UUID | None = None
    category: str | None = None
    priority: PriorityLevel | None = None
    status_filter: CanonicalStatus | None = None
    date_from: date | None = None
    date_to: date | None = None
    limit: int = 20
    offset: int = 0


def _validate_common_params(
    *,
    row_dimension: PivotDimension,
    col_dimension: PivotDimension | None,
    measure: PivotMeasure,
    aggregation: PivotAggregation | None,
    date_from: date | None,
    date_to: date | None,
) -> None:
    if col_dimension is not None and row_dimension == col_dimension:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="row_dimension and col_dimension must be different.",
        )
    if aggregation is not None and aggregation not in VALID_MEASURE_AGGREGATIONS[measure]:
        allowed = ", ".join(VALID_MEASURE_AGGREGATIONS[measure])
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Aggregation '{aggregation}' is invalid for measure "
                f"'{measure}' (allowed: {allowed})."
            ),
        )
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_from must not be later than date_to.",
        )


def _build_live_where(
    *,
    scope_sql: str,
    scope_params: list[object],
    department_id: uuid.UUID | None,
    jurisdiction_id: uuid.UUID | None,
    category: str | None,
    priority: PriorityLevel | None,
    status_filter: CanonicalStatus | None,
    date_from: date | None,
    date_to: date | None,
) -> tuple[str, list[object]]:
    clauses: list[str] = [scope_sql, "g.status <> 'DRAFT'"]
    params: list[object] = list(scope_params)

    if department_id is not None:
        clauses.append("g.department_id = %s")
        params.append(department_id)
    if jurisdiction_id is not None:
        clauses.append("g.jurisdiction_id = %s")
        params.append(jurisdiction_id)
    if category:
        clean_cat = category.strip()
        clauses.append("(cm.category_id = %s OR LOWER(cm.category_name) = LOWER(%s))")
        params.extend([clean_cat, clean_cat])
    if priority is not None:
        clauses.append("g.priority = %s")
        params.append(priority)
    if status_filter is not None:
        clauses.append("g.status = %s")
        params.append(status_filter)
    if date_from is not None:
        clauses.append("g.created_at >= %s")
        params.append(datetime.combine(date_from, time.min, tzinfo=UTC))
    if date_to is not None:
        clauses.append("g.created_at <= %s")
        params.append(datetime.combine(date_to, time.max, tzinfo=UTC))

    return " AND ".join(clauses), params


def _measure_sql(measure: PivotMeasure, aggregation: PivotAggregation) -> tuple[str, str]:
    """Return (value_expr_sql, cell_count_expr_sql) for live PostgreSQL aggregation."""
    if measure == "total_intake":
        cnt = "COUNT(*)"
        return cnt, cnt
    if measure == "active_backlog":
        cnt = "COUNT(*) FILTER (WHERE g.status NOT IN ('RESOLVED', 'CLOSED'))"
        return cnt, cnt
    if measure == "unassigned_backlog":
        cnt = (
            "COUNT(*) FILTER ("
            "WHERE g.status NOT IN ('RESOLVED', 'CLOSED') AND g.assigned_officer_id IS NULL)"
        )
        return cnt, cnt
    if measure == "resolved_only_count":
        cnt = "COUNT(*) FILTER (WHERE g.status = 'RESOLVED')"
        return cnt, cnt
    if measure == "closed_count":
        cnt = "COUNT(*) FILTER (WHERE g.status = 'CLOSED')"
        return cnt, cnt
    if measure == "resolved_or_closed_count":
        cnt = "COUNT(*) FILTER (WHERE g.status IN ('RESOLVED', 'CLOSED'))"
        return cnt, cnt
    if measure == "resolution_rate_pct":
        expr = (
            "ROUND((COUNT(*) FILTER (WHERE g.status IN ('RESOLVED', 'CLOSED'))::numeric "
            "/ NULLIF(COUNT(*), 0)) * 100.0, 1)"
        )
        return expr, "COUNT(*)"
    # resolution_hours
    dur_filter = (
        "WHERE g.status IN ('RESOLVED', 'CLOSED') "
        "AND g.resolved_at IS NOT NULL AND g.resolved_at >= g.created_at"
    )
    cnt = f"COUNT(*) FILTER ({dur_filter})"
    if aggregation == "median":
        expr = (
            "PERCENTILE_CONT(0.5) WITHIN GROUP ("
            "ORDER BY EXTRACT(EPOCH FROM (g.resolved_at - g.created_at)) / 3600.0"
            f") FILTER ({dur_filter})"
        )
        return expr, cnt
    expr = f"AVG(EXTRACT(EPOCH FROM (g.resolved_at - g.created_at)) / 3600.0) FILTER ({dur_filter})"
    return expr, cnt


def _measure_population_clause(measure: PivotMeasure) -> str | None:
    if measure == "active_backlog":
        return "g.status NOT IN ('RESOLVED', 'CLOSED')"
    if measure == "unassigned_backlog":
        return "g.status NOT IN ('RESOLVED', 'CLOSED') AND g.assigned_officer_id IS NULL"
    if measure == "resolved_only_count":
        return "g.status = 'RESOLVED'"
    if measure == "closed_count":
        return "g.status = 'CLOSED'"
    if measure == "resolved_or_closed_count":
        return "g.status IN ('RESOLVED', 'CLOSED')"
    if measure == "resolution_hours":
        return (
            "g.status IN ('RESOLVED', 'CLOSED') "
            "AND g.resolved_at IS NOT NULL AND g.resolved_at >= g.created_at"
        )
    return None


def _dimension_filter_clause(dim: PivotDimension, key: str) -> tuple[str, list[object]]:
    if dim == "department":
        try:
            dept_uuid = uuid.UUID(key)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid department drill-down key.",
            ) from exc
        return "g.department_id = %s", [dept_uuid]
    if dim == "category":
        return "cm.category_id = %s", [key]
    if dim == "jurisdiction":
        if key == "UNSPECIFIED":
            return "g.jurisdiction_id IS NULL", []
        try:
            jur_uuid = uuid.UUID(key)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid jurisdiction drill-down key.",
            ) from exc
        return "g.jurisdiction_id = %s", [jur_uuid]
    if dim == "priority":
        if key == "UNSPECIFIED":
            return "g.priority IS NULL", []
        return "g.priority = %s", [key]
    return "g.status = %s", [key]


def get_pivot_report(
    actor: AuthenticatedCitizen,
    query: PivotQuery,
    settings: Settings | None = None,
) -> PivotReportResponse:
    """Execute allowlisted server-side pivot aggregation with RLS & k=5 suppression."""
    _validate_common_params(
        row_dimension=query.row_dimension,
        col_dimension=query.col_dimension,
        measure=query.measure,
        aggregation=query.aggregation,
        date_from=query.date_from,
        date_to=query.date_to,
    )

    clean_category = query.category.strip() if query.category and query.category.strip() else None

    with open_rls_transaction(actor.user_id, settings) as conn:
        permitted_depts = _load_active_staff_scope(conn, actor.user_id)
        allowed_dept_ids = {d.department_id for d in permitted_depts}

        if query.department_id is not None and query.department_id not in allowed_dept_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-department pivot access is denied.",
            )

        cat_option_rows = conn.execute(
            """
            SELECT
                cm.category_id, cm.category_name, cm.subcategory,
                cm.responsible_department_id, d.source_department_id, d.department_name,
                cm.sla_days, cm.default_priority, cm.sensitive, cm.identity_hiding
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

        filter_options = OfficerQueueFilterOptions(
            statuses=list(CANONICAL_STATUS_LABELS.keys()),
            priorities=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
            departments=permitted_depts,
            categories=[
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
                for r in cat_option_rows
            ],
            jurisdictions=[
                JurisdictionItem(
                    id=r[0], jurisdiction_code=r[1], name=r[2], jurisdiction_level=r[3]
                )
                for r in juris_option_rows
            ],
        )

        applied = PivotAppliedFilters(
            data_source=query.data_source,
            department_id=query.department_id,
            jurisdiction_id=query.jurisdiction_id,
            category=clean_category,
            priority=query.priority,
            status=query.status_filter,
            date_from=query.date_from,
            date_to=query.date_to,
        )
        valid_agg_map = {k: list(v) for k, v in VALID_MEASURE_AGGREGATIONS.items()}
        now_utc = datetime.now(UTC)

        if query.measure == "sla_compliance_rate_pct":
            return PivotReportResponse(
                generated_at=now_utc,
                data_source=query.data_source,
                row_dimension=query.row_dimension,
                col_dimension=query.col_dimension,
                measure=query.measure,
                aggregation=query.aggregation,
                measure_available=False,
                unavailable_reason=O5_UNAVAILABLE_REASON,
                columns=[],
                rows=[],
                grand_total=None,
                filter_options=filter_options,
                applied_filters=applied,
                valid_measure_aggregations=valid_agg_map,
                is_empty=True,
            )

        if query.data_source == "SYNTHETIC_DEMO":
            r_key_sql, r_lbl_sql = HISTORICAL_DIMENSION_SQL[query.row_dimension]
            c_key_sql, c_lbl_sql = (
                HISTORICAL_DIMENSION_SQL[query.col_dimension]
                if query.col_dimension
                else ("'ALL'", "'All'")
            )
            hist_clauses = ["hg.department_id = ANY(%s)"]
            hist_params: list[object] = [
                [query.department_id] if query.department_id else list(allowed_dept_ids)
            ]
            if query.jurisdiction_id is not None:
                hist_clauses.append("hg.jurisdiction_id = %s")
                hist_params.append(query.jurisdiction_id)
            if clean_category:
                hist_clauses.append("(cm.category_id = %s OR LOWER(cm.category_name) = LOWER(%s))")
                hist_params.extend([clean_category, clean_category])
            if query.priority is not None:
                hist_clauses.append("hg.priority = %s")
                hist_params.append(query.priority)
            if query.date_from is not None:
                hist_clauses.append("hg.submission_date >= %s")
                hist_params.append(query.date_from)
            if query.date_to is not None:
                hist_clauses.append("hg.submission_date <= %s")
                hist_params.append(query.date_to)

            raw_rows = conn.execute(
                f"""
                SELECT
                    {r_key_sql} AS r_key,
                    {r_lbl_sql} AS r_lbl,
                    {c_key_sql} AS c_key,
                    {c_lbl_sql} AS c_lbl,
                    COUNT(*) AS val,
                    COUNT(*) AS cnt
                FROM app.historical_grievances hg
                JOIN app.departments d ON d.id = hg.department_id
                JOIN app.category_master cm ON cm.category_id = hg.category_id
                LEFT JOIN app.jurisdictions j ON j.id = hg.jurisdiction_id
                WHERE {" AND ".join(hist_clauses)}
                GROUP BY r_key, r_lbl, c_key, c_lbl
                ORDER BY r_lbl ASC, c_lbl ASC;
                """,
                tuple(hist_params),
            ).fetchall()
        else:
            scope_sql, scope_params = _build_scope_predicates(
                actor.user_id, permitted_depts, query.department_id
            )
            where_sql, where_params = _build_live_where(
                scope_sql=scope_sql,
                scope_params=scope_params,
                department_id=query.department_id,
                jurisdiction_id=query.jurisdiction_id,
                category=clean_category,
                priority=query.priority,
                status_filter=query.status_filter,
                date_from=query.date_from,
                date_to=query.date_to,
            )
            r_key_sql, r_lbl_sql = LIVE_DIMENSION_SQL[query.row_dimension]
            c_key_sql, c_lbl_sql = (
                LIVE_DIMENSION_SQL[query.col_dimension]
                if query.col_dimension
                else ("'ALL'", "'All'")
            )
            val_sql, cnt_sql = _measure_sql(query.measure, query.aggregation)

            raw_rows = conn.execute(
                f"""
                SELECT
                    {r_key_sql} AS r_key,
                    {r_lbl_sql} AS r_lbl,
                    {c_key_sql} AS c_key,
                    {c_lbl_sql} AS c_lbl,
                    {val_sql} AS val,
                    {cnt_sql} AS cnt
                FROM app.grievances g
                JOIN app.departments d ON d.id = g.department_id
                JOIN app.category_master cm ON cm.category_id = g.category_id
                LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
                WHERE {where_sql}
                GROUP BY r_key, r_lbl, c_key, c_lbl
                ORDER BY r_lbl ASC, c_lbl ASC;
                """,
                tuple(where_params),
            ).fetchall()

    # Assemble bounded pivot matrix
    col_headers_map: dict[str, str] = {}
    row_labels_map: dict[str, str] = {}
    cell_map: dict[tuple[str, str], tuple[float | int | None, int]] = {}

    for r in raw_rows:
        r_key, r_lbl, c_key, c_lbl = str(r[0]), str(r[1]), str(r[2]), str(r[3])
        cnt = int(r[5] or 0)
        raw_val = r[4]
        val: float | int | None
        if raw_val is None:
            val = None
        elif query.aggregation == "count":
            val = int(raw_val)
        else:
            val = round(float(raw_val), 2)

        row_labels_map.setdefault(r_key, r_lbl)
        col_headers_map.setdefault(c_key, c_lbl)
        cell_map[(r_key, c_key)] = (val, cnt)

    columns = [
        PivotAxisHeader(key=k, label=lbl)
        for k, lbl in list(col_headers_map.items())[:MAX_PIVOT_COLS]
    ]
    rows_out: list[PivotRow] = []
    grand_count = 0

    for r_key, r_lbl in list(row_labels_map.items())[:MAX_PIVOT_ROWS]:
        row_cells: list[PivotCell] = []
        row_sum = 0
        row_cnt_total = 0

        for col in columns:
            val_opt, cnt = cell_map.get(
                (r_key, col.key), (0 if query.aggregation == "count" else None, 0)
            )
            suppressed = 0 < cnt < SMALL_COUNT_SUPPRESSION_THRESHOLD
            row_cnt_total += cnt
            if query.aggregation == "count" and isinstance(val_opt, int):
                row_sum += val_opt
            row_cells.append(
                PivotCell(
                    row_key=r_key,
                    col_key=col.key,
                    value=None if suppressed else val_opt,
                    raw_count=None if suppressed else cnt,
                    suppressed=suppressed,
                    drillable=(
                        query.data_source == "LIVE_OPERATIONAL" and not suppressed and cnt > 0
                    ),
                )
            )

        grand_count += row_cnt_total
        row_suppressed = 0 < row_cnt_total < SMALL_COUNT_SUPPRESSION_THRESHOLD
        rows_out.append(
            PivotRow(
                row_key=r_key,
                row_label=r_lbl,
                cells=row_cells,
                row_total=(None if row_suppressed or query.aggregation != "count" else row_sum),
                row_total_suppressed=row_suppressed,
            )
        )

    return PivotReportResponse(
        generated_at=now_utc,
        data_source=query.data_source,
        row_dimension=query.row_dimension,
        col_dimension=query.col_dimension,
        measure=query.measure,
        aggregation=query.aggregation,
        measure_available=True,
        unavailable_reason=None,
        columns=columns,
        rows=rows_out,
        grand_total=(
            grand_count
            if query.aggregation == "count" and grand_count >= SMALL_COUNT_SUPPRESSION_THRESHOLD
            else (0 if grand_count == 0 and query.aggregation == "count" else None)
        ),
        filter_options=filter_options,
        applied_filters=applied,
        valid_measure_aggregations=valid_agg_map,
        is_empty=len(rows_out) == 0,
    )


def get_pivot_drilldown(
    actor: AuthenticatedCitizen,
    query: PivotDrilldownQuery,
    settings: Settings | None = None,
) -> PivotDrilldownResponse:
    """Return bounded non-PII records contributing to an authorized, non-suppressed pivot cell."""
    if query.data_source != "LIVE_OPERATIONAL":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Drill-down is available only for live operational grievances.",
        )
    if query.measure == "sla_compliance_rate_pct":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Drill-down is unavailable for pending O5 SLA metrics.",
        )

    _validate_common_params(
        row_dimension=query.row_dimension,
        col_dimension=query.col_dimension,
        measure=query.measure,
        aggregation=None,
        date_from=query.date_from,
        date_to=query.date_to,
    )

    clean_category = query.category.strip() if query.category and query.category.strip() else None

    with open_rls_transaction(actor.user_id, settings) as conn:
        permitted_depts = _load_active_staff_scope(conn, actor.user_id)
        allowed_dept_ids = {d.department_id for d in permitted_depts}

        if query.department_id is not None and query.department_id not in allowed_dept_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-department drill-down access is denied.",
            )

        scope_sql, scope_params = _build_scope_predicates(
            actor.user_id, permitted_depts, query.department_id
        )
        where_sql, where_params = _build_live_where(
            scope_sql=scope_sql,
            scope_params=scope_params,
            department_id=query.department_id,
            jurisdiction_id=query.jurisdiction_id,
            category=clean_category,
            priority=query.priority,
            status_filter=query.status_filter,
            date_from=query.date_from,
            date_to=query.date_to,
        )

        extra_clauses: list[str] = [where_sql]
        extra_params: list[object] = list(where_params)

        r_sql, r_params = _dimension_filter_clause(query.row_dimension, query.row_key)
        extra_clauses.append(r_sql)
        extra_params.extend(r_params)

        if query.col_dimension is not None and query.col_key is not None and query.col_key != "ALL":
            c_sql, c_params = _dimension_filter_clause(query.col_dimension, query.col_key)
            extra_clauses.append(c_sql)
            extra_params.extend(c_params)

        pop_clause = _measure_population_clause(query.measure)
        if pop_clause is not None:
            extra_clauses.append(pop_clause)

        full_where = " AND ".join(extra_clauses)

        total_row = conn.execute(
            f"""
            SELECT COUNT(*)
            FROM app.grievances g
            JOIN app.departments d ON d.id = g.department_id
            JOIN app.category_master cm ON cm.category_id = g.category_id
            LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
            WHERE {full_where};
            """,
            tuple(extra_params),
        ).fetchone()
        total = int(total_row[0]) if total_row else 0

        if 0 < total < SMALL_COUNT_SUPPRESSION_THRESHOLD:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cell suppressed under k=5 privacy policy; drill-down is not permitted.",
            )

        rows = conn.execute(
            f"""
            SELECT
                g.id,
                g.tracking_ref,
                g.title,
                cm.category_name,
                d.department_name,
                j.name,
                g.priority,
                g.status,
                (g.assigned_officer_id IS NOT NULL) AS is_assigned,
                g.sla_due_at,
                g.created_at
            FROM app.grievances g
            JOIN app.departments d ON d.id = g.department_id
            JOIN app.category_master cm ON cm.category_id = g.category_id
            LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
            WHERE {full_where}
            ORDER BY g.created_at DESC, g.id DESC
            LIMIT %s OFFSET %s;
            """,
            (*extra_params, query.limit, query.offset),
        ).fetchall()

    items = [
        PivotDrilldownCaseItem(
            id=r[0],
            tracking_ref=str(r[1]),
            title=str(r[2]),
            category_name=str(r[3]),
            department_name=str(r[4]),
            jurisdiction_name=str(r[5]) if r[5] is not None else None,
            priority=r[6],
            canonical_status=r[7],
            status_label=status_to_label(str(r[7])),
            is_assigned=bool(r[8]),
            sla_due_at=r[9],
            created_at=r[10],
        )
        for r in rows
    ]

    return PivotDrilldownResponse(
        row_dimension=query.row_dimension,
        row_key=query.row_key,
        col_dimension=query.col_dimension,
        col_key=query.col_key,
        measure=query.measure,
        total=total,
        limit=query.limit,
        offset=query.offset,
        has_more=(query.offset + len(items)) < total,
        items=items,
    )
