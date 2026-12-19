"""Shared V7 Historical Trends & V8 Department Scorecards service reusing O15."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.citizen import CANONICAL_STATUS_LABELS, CategoryMasterItem, JurisdictionItem
from app.schemas.officer_performance import SMALL_COUNT_SUPPRESSION_THRESHOLD
from app.schemas.officer_pivot import PivotDataSource
from app.schemas.officer_queue import CanonicalStatus, OfficerQueueFilterOptions, PriorityLevel
from app.schemas.officer_trends_scorecards import (
    CategoryTrendItem,
    DepartmentScorecard,
    DepartmentScorecardsResponse,
    DepartmentTrendSeries,
    HistoricalTrendsResponse,
    ScorecardMetricEntry,
    TrendGrain,
    TrendPeriodBucket,
    TrendsAppliedFilters,
)
from app.services import officer_performance_service
from app.services.officer_performance_service import (
    METRIC_DEFINITIONS,
    O5_UNAVAILABLE_REASON,
    DepartmentPerformanceQuery,
    _sla_unavailable_slots,
)
from app.services.officer_pivot_service import _build_live_where
from app.services.officer_queue_service import (
    _build_scope_predicates,
    _load_active_staff_scope,
)


@dataclass(frozen=True)
class HistoricalTrendsQuery:
    """Validated query parameters for V7 historical trends."""

    grain: TrendGrain = "month"
    data_source: PivotDataSource = "LIVE_OPERATIONAL"
    department_id: uuid.UUID | None = None
    jurisdiction_id: uuid.UUID | None = None
    category: str | None = None
    priority: PriorityLevel | None = None
    status_filter: CanonicalStatus | None = None
    date_from: date | None = None
    date_to: date | None = None


def _format_period_label(period_dt: date, grain: TrendGrain) -> str:
    if grain == "month":
        return period_dt.strftime("%Y-%m")
    if grain == "week":
        return f"Wk {period_dt.isoformat()}"
    return period_dt.isoformat()


def get_historical_trends(
    actor: AuthenticatedCitizen,
    query: HistoricalTrendsQuery,
    settings: Settings | None = None,
) -> HistoricalTrendsResponse:
    """Compute time-bucketed trends using O15 metric definitions without fabricating gaps."""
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

    with open_rls_transaction(actor.user_id, settings) as conn:
        permitted_depts = _load_active_staff_scope(conn, actor.user_id)
        allowed_dept_ids = {d.department_id for d in permitted_depts}
        can_compare_departments = any(d.role == "supervisor" for d in permitted_depts)

        if query.department_id is not None and query.department_id not in allowed_dept_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-department trend access is denied.",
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

        if query.data_source == "SYNTHETIC_DEMO":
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
            hist_where = " AND ".join(hist_clauses)

            bucket_rows = conn.execute(
                f"""
                SELECT
                    DATE_TRUNC(%s, hg.submission_date::timestamp)::date AS bucket_date,
                    COUNT(*) AS intake_count,
                    COUNT(*) FILTER (WHERE hg.status IN ('Submitted', 'In Progress')) AS active_c,
                    COUNT(*) FILTER (WHERE hg.status = 'Resolved') AS res_only,
                    COUNT(*) FILTER (WHERE hg.status = 'Closed') AS closed_c,
                    COUNT(*) FILTER (WHERE hg.status IN ('Resolved', 'Closed')) AS res_closed,
                    0 AS reopened_c
                FROM app.historical_grievances hg
                JOIN app.category_master cm ON cm.category_id = hg.category_id
                WHERE {hist_where}
                GROUP BY bucket_date
                ORDER BY bucket_date ASC;
                """,
                (query.grain, *hist_params),
            ).fetchall()

            dept_bucket_rows: list[tuple[object, ...]] = []
            cat_rows = conn.execute(
                f"""
                SELECT cm.category_id, cm.category_name, COUNT(*) AS cnt
                FROM app.historical_grievances hg
                JOIN app.category_master cm ON cm.category_id = hg.category_id
                WHERE {hist_where}
                GROUP BY cm.category_id, cm.category_name
                ORDER BY cnt DESC, cm.category_name ASC;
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

            bucket_rows = conn.execute(
                f"""
                SELECT
                    DATE_TRUNC(%s, g.created_at AT TIME ZONE 'Asia/Kolkata')::date AS bucket_date,
                    COUNT(*) AS intake_count,
                    COUNT(*) FILTER (WHERE g.status NOT IN ('RESOLVED', 'CLOSED')) AS active_c,
                    COUNT(*) FILTER (WHERE g.status = 'RESOLVED') AS res_only,
                    COUNT(*) FILTER (WHERE g.status = 'CLOSED') AS closed_c,
                    COUNT(*) FILTER (WHERE g.status IN ('RESOLVED', 'CLOSED')) AS res_closed,
                    COUNT(*) FILTER (
                        WHERE g.status = 'REOPENED'
                           OR EXISTS (
                               SELECT 1 FROM app.grievance_status_history h
                               WHERE h.grievance_id = g.id AND h.to_status = 'REOPENED'
                           )
                    ) AS reopened_c
                FROM app.grievances g
                JOIN app.category_master cm ON cm.category_id = g.category_id
                WHERE {where_sql}
                GROUP BY bucket_date
                ORDER BY bucket_date ASC;
                """,
                (query.grain, *where_params),
            ).fetchall()

            dept_bucket_rows = (
                conn.execute(
                    f"""
                    SELECT
                        g.department_id,
                        d.department_name,
                        DATE_TRUNC(%s, g.created_at AT TIME ZONE 'Asia/Kolkata')::date AS b_date,
                        COUNT(*) AS intake_count,
                        COUNT(*) FILTER (WHERE g.status NOT IN ('RESOLVED', 'CLOSED')) AS active_c,
                        COUNT(*) FILTER (WHERE g.status = 'RESOLVED') AS res_only,
                        COUNT(*) FILTER (WHERE g.status = 'CLOSED') AS closed_c,
                        COUNT(*) FILTER (WHERE g.status IN ('RESOLVED', 'CLOSED')) AS res_closed,
                        COUNT(*) FILTER (
                            WHERE g.status = 'REOPENED'
                               OR EXISTS (
                                   SELECT 1 FROM app.grievance_status_history h
                                   WHERE h.grievance_id = g.id AND h.to_status = 'REOPENED'
                               )
                        ) AS reopened_c
                    FROM app.grievances g
                    JOIN app.departments d ON d.id = g.department_id
                    JOIN app.category_master cm ON cm.category_id = g.category_id
                    WHERE {where_sql}
                    GROUP BY g.department_id, d.department_name, b_date
                    ORDER BY d.department_name ASC, b_date ASC;
                    """,
                    (query.grain, *where_params),
                ).fetchall()
                if can_compare_departments
                else []
            )

            cat_rows = conn.execute(
                f"""
                SELECT cm.category_id, cm.category_name, COUNT(*) AS cnt
                FROM app.grievances g
                JOIN app.category_master cm ON cm.category_id = g.category_id
                WHERE {where_sql}
                GROUP BY cm.category_id, cm.category_name
                ORDER BY cnt DESC, cm.category_name ASC;
                """,
                tuple(where_params),
            ).fetchall()

    def _to_bucket(
        b_date: date,
        intake: int,
        active_c: int,
        res_only: int,
        closed_c: int,
        res_closed: int,
        reopened_c: int,
    ) -> TrendPeriodBucket:
        rate = round((res_closed / intake) * 100.0, 1) if intake > 0 else None
        return TrendPeriodBucket(
            period_start=b_date,
            period_label=_format_period_label(b_date, query.grain),
            intake_count=intake,
            active_backlog_cohort=active_c,
            resolved_only_count=res_only,
            closed_count=closed_c,
            resolved_or_closed_count=res_closed,
            reopened_count=reopened_c,
            resolution_rate_pct=rate,
            suppressed=False,
        )

    series = [
        _to_bucket(
            r[0],
            int(r[1] or 0),
            int(r[2] or 0),
            int(r[3] or 0),
            int(r[4] or 0),
            int(r[5] or 0),
            int(r[6] or 0),
        )
        for r in bucket_rows
    ]

    dept_map: dict[uuid.UUID, tuple[str, list[TrendPeriodBucket]]] = {}
    for r in dept_bucket_rows:
        d_id: uuid.UUID = r[0]  # type: ignore[assignment]
        d_name = str(r[1])
        bucket = _to_bucket(
            r[2],  # type: ignore[arg-type]
            int(r[3] or 0),
            int(r[4] or 0),
            int(r[5] or 0),
            int(r[6] or 0),
            int(r[7] or 0),
            int(r[8] or 0),
        )
        if d_id not in dept_map:
            dept_map[d_id] = (d_name, [])
        dept_map[d_id][1].append(bucket)

    dept_series = [
        DepartmentTrendSeries(department_id=d_id, department_name=d_name, buckets=buckets)
        for d_id, (d_name, buckets) in dept_map.items()
    ]

    category_breakdown: list[CategoryTrendItem] = []
    for r in cat_rows:
        cnt = int(r[2] or 0)
        suppressed = 0 < cnt < SMALL_COUNT_SUPPRESSION_THRESHOLD
        category_breakdown.append(
            CategoryTrendItem(
                category_id=str(r[0]),
                category_name=str(r[1]),
                intake_count=None if suppressed else cnt,
                suppressed=suppressed,
            )
        )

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
            JurisdictionItem(id=r[0], jurisdiction_code=r[1], name=r[2], jurisdiction_level=r[3])
            for r in juris_option_rows
        ],
    )

    sla_comp, sla_breach = _sla_unavailable_slots()

    return HistoricalTrendsResponse(
        generated_at=datetime.now(UTC),
        grain=query.grain,
        data_source=query.data_source,
        can_compare_departments=can_compare_departments,
        series=series,
        department_series=dept_series,
        category_breakdown=category_breakdown,
        unavailable_metrics=[sla_comp, sla_breach],
        metric_definitions=list(METRIC_DEFINITIONS),
        filter_options=filter_options,
        applied_filters=TrendsAppliedFilters(
            grain=query.grain,
            data_source=query.data_source,
            department_id=query.department_id,
            jurisdiction_id=query.jurisdiction_id,
            category=clean_category,
            priority=query.priority,
            status=query.status_filter,
            date_from=query.date_from,
            date_to=query.date_to,
        ),
        is_empty=len(series) == 0,
    )


def get_department_scorecards(
    actor: AuthenticatedCitizen,
    *,
    department_ids: tuple[uuid.UUID, ...] = (),
    date_from: date | None = None,
    date_to: date | None = None,
    category: str | None = None,
    jurisdiction_id: uuid.UUID | None = None,
    settings: Settings | None = None,
) -> DepartmentScorecardsResponse:
    """Build V8 Department Scorecards directly from O15 authoritative metrics."""
    o15 = officer_performance_service.get_department_performance_comparison(
        actor,
        DepartmentPerformanceQuery(
            date_from=date_from,
            date_to=date_to,
            department_ids=department_ids,
            category=category,
            jurisdiction_id=jurisdiction_id,
        ),
        settings=settings,
    )

    defs_by_id = {m.metric_id: m for m in o15.metric_definitions}

    def _entry(
        metric_id: str,
        value: float | int | None,
        *,
        unit: str = "",
        force_unavailable: bool = False,
        reason: str | None = None,
    ) -> ScorecardMetricEntry:
        meta = defs_by_id[metric_id]
        is_unavail = force_unavailable or meta.availability == "unavailable"
        return ScorecardMetricEntry(
            metric_id=metric_id,
            label=meta.label,
            definition=meta.definition,
            numerator=meta.numerator,
            denominator=meta.denominator,
            value=None if is_unavail else value,
            unit=unit,
            availability="unavailable" if is_unavail else "live",
            unavailable_reason=reason,
            data_provenance="UNAVAILABLE" if is_unavail else "LIVE_OPERATIONAL",
        )

    scorecards: list[DepartmentScorecard] = []
    for dept in o15.departments:
        metrics = [
            _entry("total_intake", dept.total_intake),
            _entry("active_backlog", dept.active_backlog),
            _entry("unassigned_backlog", dept.unassigned_backlog),
            _entry("resolved_or_closed_count", dept.resolved_or_closed_count),
            _entry(
                "resolution_rate_pct",
                dept.resolution_rate_pct,
                unit="%",
                force_unavailable=(dept.resolution_rate_pct is None),
                reason="No intake cases in reporting period."
                if dept.resolution_rate_pct is None
                else None,
            ),
            _entry(
                "median_resolution_hours",
                dept.median_resolution_hours,
                unit="h",
                force_unavailable=(dept.median_resolution_hours is None),
                reason=(
                    "No valid resolved timestamps in reporting period."
                    if dept.median_resolution_hours is None
                    else None
                ),
            ),
            _entry(
                "p90_resolution_hours",
                dept.p90_resolution_hours,
                unit="h",
                force_unavailable=(dept.p90_resolution_hours is None),
                reason=(
                    f"Requires at least {SMALL_COUNT_SUPPRESSION_THRESHOLD} valid resolved cases."
                    if dept.p90_resolution_hours is None
                    else None
                ),
            ),
            _entry(
                "sla_compliance_rate_pct",
                None,
                unit="%",
                force_unavailable=True,
                reason=O5_UNAVAILABLE_REASON,
            ),
        ]
        scorecards.append(
            DepartmentScorecard(
                department_id=dept.department_id,
                department_code=dept.department_code,
                department_name=dept.department_name,
                reporting_period_from=date_from,
                reporting_period_to=date_to,
                metrics=metrics,
                data_quality=dept.data_quality,
            )
        )

    return DepartmentScorecardsResponse(
        generated_at=o15.generated_at,
        can_compare_departments=o15.can_compare_departments,
        reporting_period_from=date_from,
        reporting_period_to=date_to,
        scorecards=scorecards,
        unavailable_metrics=o15.unavailable_metrics,
        data_quality_warnings=o15.data_quality_warnings,
        filter_options=o15.filter_options,
        is_empty=o15.is_empty,
    )
