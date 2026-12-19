"""SQL-aggregated O15 Department Performance Comparison service enforcing RLS & SDC."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.citizen import CANONICAL_STATUS_LABELS, CategoryMasterItem, JurisdictionItem
from app.schemas.officer_performance import (
    SMALL_COUNT_SUPPRESSION_THRESHOLD,
    DataQualitySummary,
    DepartmentPerformanceAppliedFilters,
    DepartmentPerformanceMetrics,
    DepartmentPerformanceResponse,
    DepartmentPerformanceSummary,
    MetricDefinitionInfo,
    PerformanceMetricId,
    SlaMetricSlot,
    SuppressedCountBucket,
    SyntheticHistoricalDepartmentSummary,
)
from app.schemas.officer_queue import (
    OfficerQueueFilterOptions,
    PriorityCountsSummary,
    StaffScopeDepartment,
)
from app.services.officer_queue_service import (
    _build_scope_predicates,
    _load_active_staff_scope,
)

DEFAULT_SELECTED_METRICS: tuple[PerformanceMetricId, ...] = (
    "total_intake",
    "active_backlog",
    "unassigned_backlog",
    "resolved_or_closed_count",
    "resolution_rate_pct",
    "median_resolution_hours",
    "sla_compliance_rate_pct",
)

O5_UNAVAILABLE_REASON = (
    "Pending O5 working-day SLA engine and department holiday calendar integration. "
    "Calendar-day subtraction is intentionally not used."
)

METRIC_DEFINITIONS: tuple[MetricDefinitionInfo, ...] = (
    MetricDefinitionInfo(
        metric_id="total_intake",
        label="Total Grievances Received",
        definition="Submitted non-draft live grievances created in the selected period.",
        numerator="COUNT(DISTINCT g.id) WHERE g.status <> 'DRAFT'",
        denominator="N/A",
        availability="live",
    ),
    MetricDefinitionInfo(
        metric_id="active_backlog",
        label="Active Backlog",
        definition="Non-draft grievances currently not in RESOLVED or CLOSED status.",
        numerator="COUNT(*) WHERE g.status NOT IN ('DRAFT', 'RESOLVED', 'CLOSED')",
        denominator="N/A",
        availability="live",
    ),
    MetricDefinitionInfo(
        metric_id="unassigned_backlog",
        label="Unassigned Backlog",
        definition="Active backlog grievances with assigned_officer_id IS NULL.",
        numerator="COUNT(*) WHERE active AND g.assigned_officer_id IS NULL",
        denominator="N/A",
        availability="live",
    ),
    MetricDefinitionInfo(
        metric_id="resolved_or_closed_count",
        label="Resolved & Closed Cases",
        definition=(
            "Grievances currently in RESOLVED or CLOSED canonical status (excluding REOPENED)."
        ),
        numerator="COUNT(*) WHERE g.status IN ('RESOLVED', 'CLOSED')",
        denominator="N/A",
        availability="live",
    ),
    MetricDefinitionInfo(
        metric_id="resolution_rate_pct",
        label="Cohort Resolution Rate (%)",
        definition="Share of the intake cohort currently in RESOLVED or CLOSED status.",
        numerator="Cohort cases in ('RESOLVED', 'CLOSED')",
        denominator="Total eligible intake cohort (status <> 'DRAFT')",
        availability="live",
    ),
    MetricDefinitionInfo(
        metric_id="median_resolution_hours",
        label="Median Resolution Duration (h)",
        definition="50th-percentile hours from created_at to resolved_at for valid resolved cases.",
        numerator="PERCENTILE_CONT(0.5) of (resolved_at - created_at) in hours",
        denominator="Resolved/closed cases with resolved_at >= created_at",
        availability="live",
    ),
    MetricDefinitionInfo(
        metric_id="avg_resolution_hours",
        label="Average Resolution Duration (h)",
        definition="Mean hours from created_at to resolved_at for valid resolved cases.",
        numerator="SUM(resolved_at - created_at) in hours",
        denominator="Resolved/closed cases with resolved_at >= created_at",
        availability="live",
    ),
    MetricDefinitionInfo(
        metric_id="p90_resolution_hours",
        label="90th-Percentile Resolution Duration (h)",
        definition="90th-percentile resolution hours (reported only when sample size >= 5).",
        numerator="PERCENTILE_CONT(0.9) of (resolved_at - created_at) in hours",
        denominator="Resolved/closed cases with resolved_at >= created_at (min 5)",
        availability="live",
    ),
    MetricDefinitionInfo(
        metric_id="sla_compliance_rate_pct",
        label="Working-Day SLA Compliance (%)",
        definition="Percentage resolved within department working-day SLA calendar targets.",
        numerator="O5 working-day compliant resolutions",
        denominator="O5 SLA-eligible grievances",
        availability="unavailable",
    ),
)


@dataclass(frozen=True)
class DepartmentPerformanceQuery:
    """Validated query filters for O15 department performance analytics."""

    date_from: date | None = None
    date_to: date | None = None
    department_ids: tuple[uuid.UUID, ...] = field(default_factory=tuple)
    metrics: tuple[PerformanceMetricId, ...] = field(default_factory=tuple)
    category: str | None = None
    jurisdiction_id: uuid.UUID | None = None


def _suppress_small_count(raw_count: int) -> tuple[int | None, bool]:
    """Apply statistical disclosure control: mask 1 <= count < threshold."""
    if 0 < raw_count < SMALL_COUNT_SUPPRESSION_THRESHOLD:
        return None, True
    return raw_count, False


def _sla_unavailable_slots() -> tuple[SlaMetricSlot, SlaMetricSlot]:
    """Build deterministic unavailable SLA metric slots pending O5."""
    compliance = SlaMetricSlot(
        metric_id="sla_compliance_rate_pct",
        label="Working-Day SLA Compliance",
        status="unavailable",
        value=None,
        reason=O5_UNAVAILABLE_REASON,
    )
    breaches = SlaMetricSlot(
        metric_id="sla_breach_count",
        label="Working-Day SLA Breaches",
        status="unavailable",
        value=None,
        reason=O5_UNAVAILABLE_REASON,
    )
    return compliance, breaches


def _build_filter_clauses(
    *,
    scope_sql: str,
    scope_params: list[object],
    selected_dept_ids: list[uuid.UUID],
    clean_category: str | None,
    jurisdiction_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
) -> tuple[str, list[object]]:
    """Build parameterized WHERE clauses enforcing RLS scope and user filters."""
    clauses: list[str] = [scope_sql, "g.status <> 'DRAFT'"]
    params: list[object] = list(scope_params)

    if selected_dept_ids:
        clauses.append("g.department_id = ANY(%s)")
        params.append(selected_dept_ids)

    if clean_category is not None:
        clauses.append("(cm.category_id = %s OR LOWER(cm.category_name) = LOWER(%s))")
        params.extend([clean_category, clean_category])

    if jurisdiction_id is not None:
        clauses.append("g.jurisdiction_id = %s")
        params.append(jurisdiction_id)

    if date_from is not None:
        clauses.append("g.created_at >= %s")
        params.append(datetime.combine(date_from, time.min, tzinfo=UTC))

    if date_to is not None:
        clauses.append("g.created_at <= %s")
        params.append(datetime.combine(date_to, time.max, tzinfo=UTC))

    return " AND ".join(clauses), params


def _unique_authorized_departments(
    permitted_depts: list[StaffScopeDepartment],
    requested_dept_ids: tuple[uuid.UUID, ...],
) -> list[StaffScopeDepartment]:
    """Return deduplicated authorized departments preserving deterministic order."""
    requested_set = set(requested_dept_ids)
    seen: set[uuid.UUID] = set()
    result: list[StaffScopeDepartment] = []
    for dept in permitted_depts:
        if dept.department_id in seen:
            continue
        if requested_set and dept.department_id not in requested_set:
            continue
        seen.add(dept.department_id)
        result.append(dept)
    return result


def get_department_performance_comparison(
    actor: AuthenticatedCitizen,
    query: DepartmentPerformanceQuery,
    settings: Settings | None = None,
) -> DepartmentPerformanceResponse:
    """Compute SQL-aggregated department performance metrics strictly scoped by RLS."""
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
    requested_metrics = list(query.metrics) if query.metrics else list(DEFAULT_SELECTED_METRICS)

    with open_rls_transaction(actor.user_id, settings) as conn:
        permitted_depts = _load_active_staff_scope(conn, actor.user_id)
        allowed_dept_ids = {d.department_id for d in permitted_depts}
        actor_roles = sorted({d.role for d in permitted_depts})
        can_compare_departments = "supervisor" in actor_roles

        unique_requested = list(dict.fromkeys(query.department_ids))
        for dept_id in unique_requested:
            if dept_id not in allowed_dept_ids:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cross-department analytics access is denied.",
                )

        if len(unique_requested) > 1 and not can_compare_departments:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-department comparison requires supervisor authorization.",
            )

        selected_depts = _unique_authorized_departments(permitted_depts, tuple(unique_requested))
        if not can_compare_departments and len(selected_depts) > 1:
            # Non-supervisor actors remain scoped to a single authorized department view.
            selected_depts = selected_depts[:1]

        selected_dept_ids = [d.department_id for d in selected_depts]
        scope_sql, scope_params = _build_scope_predicates(actor.user_id, permitted_depts, None)
        where_sql, where_params = _build_filter_clauses(
            scope_sql=scope_sql,
            scope_params=scope_params,
            selected_dept_ids=selected_dept_ids,
            clean_category=clean_category,
            jurisdiction_id=query.jurisdiction_id,
            date_from=query.date_from,
            date_to=query.date_to,
        )

        now_utc = datetime.now(UTC)

        dept_rows = conn.execute(
            f"""
            SELECT
                g.department_id,
                d.source_department_id,
                d.department_name,
                COUNT(*) AS total_intake,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN ('RESOLVED', 'CLOSED')
                ) AS active_backlog,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN ('RESOLVED', 'CLOSED')
                      AND g.assigned_officer_id IS NOT NULL
                ) AS assigned_active_count,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN ('RESOLVED', 'CLOSED')
                      AND g.assigned_officer_id IS NULL
                ) AS unassigned_backlog,
                COUNT(*) FILTER (WHERE g.status = 'RESOLVED') AS resolved_only_count,
                COUNT(*) FILTER (WHERE g.status = 'CLOSED') AS closed_count,
                COUNT(*) FILTER (
                    WHERE g.status IN ('RESOLVED', 'CLOSED')
                ) AS resolved_or_closed_count,
                COUNT(*) FILTER (
                    WHERE g.status = 'REOPENED'
                       OR EXISTS (
                           SELECT 1
                           FROM app.grievance_status_history h
                           WHERE h.grievance_id = g.id
                             AND h.to_status = 'REOPENED'
                       )
                ) AS reopened_count,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN ('RESOLVED', 'CLOSED')
                      AND g.sla_due_at IS NOT NULL
                      AND g.sla_due_at < %s
                ) AS overdue_timestamp_count,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN ('RESOLVED', 'CLOSED') AND g.priority = 'CRITICAL'
                ) AS backlog_critical,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN ('RESOLVED', 'CLOSED') AND g.priority = 'HIGH'
                ) AS backlog_high,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN ('RESOLVED', 'CLOSED') AND g.priority = 'MEDIUM'
                ) AS backlog_medium,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN ('RESOLVED', 'CLOSED') AND g.priority = 'LOW'
                ) AS backlog_low,
                COUNT(*) FILTER (
                    WHERE g.status NOT IN ('RESOLVED', 'CLOSED')
                      AND (
                          g.priority IS NULL
                          OR g.priority NOT IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
                      )
                ) AS backlog_unspecified,
                AVG(EXTRACT(EPOCH FROM (g.resolved_at - g.created_at)) / 3600.0) FILTER (
                    WHERE g.status IN ('RESOLVED', 'CLOSED')
                      AND g.resolved_at IS NOT NULL
                      AND g.resolved_at >= g.created_at
                ) AS avg_resolution_hours,
                PERCENTILE_CONT(0.5) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (g.resolved_at - g.created_at)) / 3600.0
                ) FILTER (
                    WHERE g.status IN ('RESOLVED', 'CLOSED')
                      AND g.resolved_at IS NOT NULL
                      AND g.resolved_at >= g.created_at
                ) AS median_resolution_hours,
                PERCENTILE_CONT(0.9) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (g.resolved_at - g.created_at)) / 3600.0
                ) FILTER (
                    WHERE g.status IN ('RESOLVED', 'CLOSED')
                      AND g.resolved_at IS NOT NULL
                      AND g.resolved_at >= g.created_at
                ) AS p90_resolution_hours,
                COUNT(*) FILTER (
                    WHERE g.status IN ('RESOLVED', 'CLOSED')
                      AND g.resolved_at IS NOT NULL
                      AND g.resolved_at >= g.created_at
                ) AS duration_sample_count,
                COUNT(*) FILTER (
                    WHERE g.status IN ('RESOLVED', 'CLOSED')
                      AND g.resolved_at IS NULL
                ) AS missing_resolved_timestamp_count,
                COUNT(*) FILTER (
                    WHERE (g.resolved_at IS NOT NULL AND g.resolved_at < g.created_at)
                       OR (g.closed_at IS NOT NULL AND g.closed_at < g.created_at)
                ) AS invalid_timestamp_count,
                COUNT(*) FILTER (WHERE g.jurisdiction_id IS NULL) AS missing_jurisdiction_count
            FROM app.grievances g
            JOIN app.departments d ON d.id = g.department_id
            JOIN app.category_master cm ON cm.category_id = g.category_id
            WHERE {where_sql}
            GROUP BY g.department_id, d.source_department_id, d.department_name
            ORDER BY d.department_name ASC;
            """,
            (now_utc, *where_params),
        ).fetchall()

        cat_rows = conn.execute(
            f"""
            SELECT
                g.department_id,
                cm.category_id,
                cm.category_name,
                COUNT(*) AS cnt
            FROM app.grievances g
            JOIN app.category_master cm ON cm.category_id = g.category_id
            WHERE {where_sql}
            GROUP BY g.department_id, cm.category_id, cm.category_name
            ORDER BY cnt DESC, cm.category_name ASC;
            """,
            tuple(where_params),
        ).fetchall()

        juris_rows = conn.execute(
            f"""
            SELECT
                g.department_id,
                COALESCE(g.jurisdiction_id::text, 'UNSPECIFIED') AS juris_key,
                COALESCE(j.name, 'Unspecified Jurisdiction') AS juris_name,
                COUNT(*) AS cnt
            FROM app.grievances g
            JOIN app.category_master cm ON cm.category_id = g.category_id
            LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
            WHERE {where_sql}
              AND g.status NOT IN ('RESOLVED', 'CLOSED')
            GROUP BY g.department_id, g.jurisdiction_id, j.name
            ORDER BY cnt DESC, juris_name ASC;
            """,
            tuple(where_params),
        ).fetchall()

        overall_median_row = conn.execute(
            f"""
            SELECT
                PERCENTILE_CONT(0.5) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (g.resolved_at - g.created_at)) / 3600.0
                ) FILTER (
                    WHERE g.status IN ('RESOLVED', 'CLOSED')
                      AND g.resolved_at IS NOT NULL
                      AND g.resolved_at >= g.created_at
                ) AS overall_median_hours
            FROM app.grievances g
            JOIN app.category_master cm ON cm.category_id = g.category_id
            WHERE {where_sql};
            """,
            tuple(where_params),
        ).fetchone()

        # Synthetic historical baseline (kept strictly separate from live operational metrics)
        hist_clauses = ["hg.department_id = ANY(%s)"]
        hist_params: list[object] = [selected_dept_ids]
        if clean_category is not None:
            hist_clauses.append("(cm.category_id = %s OR LOWER(cm.category_name) = LOWER(%s))")
            hist_params.extend([clean_category, clean_category])
        if query.jurisdiction_id is not None:
            hist_clauses.append("hg.jurisdiction_id = %s")
            hist_params.append(query.jurisdiction_id)
        if query.date_from is not None:
            hist_clauses.append("hg.submission_date >= %s")
            hist_params.append(query.date_from)
        if query.date_to is not None:
            hist_clauses.append("hg.submission_date <= %s")
            hist_params.append(query.date_to)
        hist_where_sql = " AND ".join(hist_clauses)

        hist_rows = conn.execute(
            f"""
            SELECT
                hg.department_id,
                d.source_department_id,
                d.department_name,
                COUNT(*) AS total_records,
                COUNT(*) FILTER (
                    WHERE hg.status IN ('Resolved', 'Closed')
                ) AS resolved_or_closed_count,
                COUNT(*) FILTER (WHERE hg.status IN ('Submitted', 'In Progress')) AS active_count,
                AVG((hg.resolution_date - hg.submission_date)) FILTER (
                    WHERE hg.status IN ('Resolved', 'Closed')
                      AND hg.resolution_date IS NOT NULL
                      AND hg.resolution_date >= hg.submission_date
                ) AS avg_resolution_days
            FROM app.historical_grievances hg
            JOIN app.departments d ON d.id = hg.department_id
            JOIN app.category_master cm ON cm.category_id = hg.category_id
            WHERE {hist_where_sql}
            GROUP BY hg.department_id, d.source_department_id, d.department_name
            ORDER BY d.department_name ASC;
            """,
            tuple(hist_params),
        ).fetchall()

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

    # Map breakdowns by department
    cat_by_dept: dict[uuid.UUID, list[SuppressedCountBucket]] = {}
    any_suppressed = False
    for row in cat_rows:
        dept_id, cat_id, cat_name, raw_cnt = row[0], str(row[1]), str(row[2]), int(row[3] or 0)
        val, suppressed = _suppress_small_count(raw_cnt)
        if suppressed:
            any_suppressed = True
        cat_by_dept.setdefault(dept_id, []).append(
            SuppressedCountBucket(key=cat_id, label=cat_name, count=val, suppressed=suppressed)
        )

    juris_by_dept: dict[uuid.UUID, list[SuppressedCountBucket]] = {}
    for row in juris_rows:
        dept_id, j_key, j_name, raw_cnt = row[0], str(row[1]), str(row[2]), int(row[3] or 0)
        val, suppressed = _suppress_small_count(raw_cnt)
        if suppressed:
            any_suppressed = True
        juris_by_dept.setdefault(dept_id, []).append(
            SuppressedCountBucket(key=j_key, label=j_name, count=val, suppressed=suppressed)
        )

    row_by_dept = {row[0]: row for row in dept_rows}
    sla_compliance_slot, sla_breach_slot = _sla_unavailable_slots()

    departments_out: list[DepartmentPerformanceMetrics] = []
    global_warnings: list[str] = []
    if any_suppressed:
        global_warnings.append(
            f"Subgroup cells with 1 to {SMALL_COUNT_SUPPRESSION_THRESHOLD - 1} cases are "
            "suppressed to protect privacy."
        )

    for scope_dept in selected_depts:
        row = row_by_dept.get(scope_dept.department_id)
        if row is None:
            departments_out.append(
                DepartmentPerformanceMetrics(
                    department_id=scope_dept.department_id,
                    department_code=scope_dept.department_code,
                    department_name=scope_dept.department_name,
                    priority_backlog=PriorityCountsSummary(),
                    category_distribution=[],
                    jurisdiction_backlog=[],
                    sla_compliance=sla_compliance_slot,
                    sla_breach_count=sla_breach_slot,
                    data_quality=DataQualitySummary(
                        warnings=["No live operational grievances match the selected filters."]
                    ),
                )
            )
            continue

        total_intake = int(row[3] or 0)
        active_backlog = int(row[4] or 0)
        assigned_active = int(row[5] or 0)
        unassigned_backlog = int(row[6] or 0)
        resolved_only = int(row[7] or 0)
        closed_cnt = int(row[8] or 0)
        resolved_or_closed = int(row[9] or 0)
        reopened_cnt = int(row[10] or 0)
        overdue_ts = int(row[11] or 0)

        priority_backlog = PriorityCountsSummary(
            critical=int(row[12] or 0),
            high=int(row[13] or 0),
            medium=int(row[14] or 0),
            low=int(row[15] or 0),
            unspecified=int(row[16] or 0),
            total=active_backlog,
        )

        avg_hours = round(float(row[17]), 2) if row[17] is not None else None
        median_hours = round(float(row[18]), 2) if row[18] is not None else None
        duration_sample_count = int(row[20] or 0)
        p90_hours = (
            round(float(row[19]), 2)
            if row[19] is not None and duration_sample_count >= SMALL_COUNT_SUPPRESSION_THRESHOLD
            else None
        )

        missing_resolved_ts = int(row[21] or 0)
        invalid_ts = int(row[22] or 0)
        missing_juris = int(row[23] or 0)

        dept_warnings: list[str] = []
        if missing_resolved_ts > 0:
            dept_warnings.append(
                f"{missing_resolved_ts} resolved/closed cases lack resolved_at "
                "and are excluded from duration metrics."
            )
        if invalid_ts > 0:
            dept_warnings.append(
                f"{invalid_ts} cases have resolved_at/closed_at earlier than created_at "
                "and were excluded."
            )
        if 0 < duration_sample_count < SMALL_COUNT_SUPPRESSION_THRESHOLD:
            dept_warnings.append(
                f"P90 resolution duration requires at least "
                f"{SMALL_COUNT_SUPPRESSION_THRESHOLD} valid resolved cases "
                f"(found {duration_sample_count})."
            )

        resolution_rate = (
            round((resolved_or_closed / total_intake) * 100.0, 1) if total_intake > 0 else None
        )

        departments_out.append(
            DepartmentPerformanceMetrics(
                department_id=scope_dept.department_id,
                department_code=scope_dept.department_code,
                department_name=scope_dept.department_name,
                total_intake=total_intake,
                active_backlog=active_backlog,
                assigned_active_count=assigned_active,
                unassigned_backlog=unassigned_backlog,
                resolved_only_count=resolved_only,
                closed_count=closed_cnt,
                resolved_or_closed_count=resolved_or_closed,
                reopened_count=reopened_cnt,
                resolution_rate_pct=resolution_rate,
                avg_resolution_hours=avg_hours,
                median_resolution_hours=median_hours,
                p90_resolution_hours=p90_hours,
                overdue_timestamp_count=overdue_ts,
                priority_backlog=priority_backlog,
                category_distribution=cat_by_dept.get(scope_dept.department_id, []),
                jurisdiction_backlog=juris_by_dept.get(scope_dept.department_id, []),
                sla_compliance=sla_compliance_slot,
                sla_breach_count=sla_breach_slot,
                data_quality=DataQualitySummary(
                    missing_resolved_timestamp_count=missing_resolved_ts,
                    invalid_timestamp_count=invalid_ts,
                    missing_jurisdiction_count=missing_juris,
                    reopened_count=reopened_cnt,
                    p90_sample_size=duration_sample_count,
                    warnings=dept_warnings,
                ),
            )
        )

        for w in dept_warnings:
            msg = f"{scope_dept.department_name}: {w}"
            if msg not in global_warnings:
                global_warnings.append(msg)

    sum_intake = sum(d.total_intake for d in departments_out)
    sum_active = sum(d.active_backlog for d in departments_out)
    sum_assigned_active = sum(d.assigned_active_count for d in departments_out)
    sum_unassigned = sum(d.unassigned_backlog for d in departments_out)
    sum_resolved_only = sum(d.resolved_only_count for d in departments_out)
    sum_closed = sum(d.closed_count for d in departments_out)
    sum_resolved_or_closed = sum(d.resolved_or_closed_count for d in departments_out)
    sum_reopened = sum(d.reopened_count for d in departments_out)
    sum_overdue = sum(d.overdue_timestamp_count for d in departments_out)
    overall_rate = (
        round((sum_resolved_or_closed / sum_intake) * 100.0, 1) if sum_intake > 0 else None
    )
    overall_median = (
        round(float(overall_median_row[0]), 2)
        if overall_median_row and overall_median_row[0] is not None
        else None
    )

    synthetic_out = [
        SyntheticHistoricalDepartmentSummary(
            department_id=row[0],
            department_code=str(row[1]),
            department_name=str(row[2]),
            total_records=int(row[3] or 0),
            resolved_or_closed_count=int(row[4] or 0),
            active_count=int(row[5] or 0),
            avg_resolution_days=round(float(row[6]), 2) if row[6] is not None else None,
        )
        for row in hist_rows
    ]

    filter_options = OfficerQueueFilterOptions(
        statuses=list(CANONICAL_STATUS_LABELS.keys()),
        priorities=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
        departments=permitted_depts if can_compare_departments else selected_depts,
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

    return DepartmentPerformanceResponse(
        generated_at=now_utc,
        actor_user_id=actor.user_id,
        actor_roles=actor_roles,
        can_compare_departments=can_compare_departments,
        summary=DepartmentPerformanceSummary(
            total_intake=sum_intake,
            active_backlog=sum_active,
            assigned_active_count=sum_assigned_active,
            unassigned_backlog=sum_unassigned,
            resolved_only_count=sum_resolved_only,
            closed_count=sum_closed,
            resolved_or_closed_count=sum_resolved_or_closed,
            reopened_count=sum_reopened,
            resolution_rate_pct=overall_rate,
            median_resolution_hours=overall_median,
            overdue_timestamp_count=sum_overdue,
            department_count=len(departments_out),
        ),
        departments=departments_out,
        synthetic_historical=synthetic_out,
        metric_definitions=list(METRIC_DEFINITIONS),
        unavailable_metrics=[sla_compliance_slot, sla_breach_slot],
        data_quality_warnings=global_warnings,
        filter_options=filter_options,
        applied_filters=DepartmentPerformanceAppliedFilters(
            date_from=query.date_from,
            date_to=query.date_to,
            department_ids=selected_dept_ids,
            metrics=requested_metrics,
            category=clean_category,
            jurisdiction_id=query.jurisdiction_id,
        ),
        is_empty=sum_intake == 0,
    )
