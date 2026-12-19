"""P7 Public Transparency Aggregate Data Service.

Reuses O15 metric definitions and enforces P4 anonymisation, k=5 primary + secondary
suppression, sensitive/identity-hidden exclusion, query differencing guards, and strict
LIVE_OPERATIONAL vs SYNTHETIC_DEMO separation.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from fastapi import HTTPException, status

from app.core.config import Settings, get_settings
from app.core.database import open_rls_transaction
from app.schemas.citizen import CANONICAL_STATUS_LABELS
from app.schemas.officer_performance import MetricDefinitionInfo, SlaMetricSlot
from app.schemas.officer_pivot import PivotDataSource
from app.schemas.public_transparency import (
    PublicCategoriesResponse,
    PublicCategoryAggregateItem,
    PublicDepartmentAggregateItem,
    PublicDepartmentsResponse,
    PublicDistributionItem,
    PublicSuppressedValue,
    PublicTransparencyProvenance,
    PublicTransparencySummaryResponse,
    PublicTrendBucketItem,
    PublicTrendGrain,
    PublicTrendsResponse,
)
from app.services.disclosure_contracts import (
    PublicAnonymisationProvider,
    SuppressedMetricValue,
    get_p4_anonymisation_provider,
)
from app.services.officer_performance_service import (
    METRIC_DEFINITIONS,
    _sla_unavailable_slots,
)

ANON_PUBLIC_SUB = uuid.UUID(int=0)

_PUBLIC_PERMITTED_METRIC_IDS = {
    "total_intake",
    "active_backlog",
    "resolved_or_closed_count",
    "resolution_rate_pct",
    "median_resolution_hours",
    "sla_compliance_rate_pct",
}

_PUBLIC_METRIC_DEFINITIONS: tuple[MetricDefinitionInfo, ...] = tuple(
    m for m in METRIC_DEFINITIONS if m.metric_id in _PUBLIC_PERMITTED_METRIC_IDS
)

_PRIORITY_LABELS: dict[str, str] = {
    "LOW": "Low",
    "MEDIUM": "Medium",
    "HIGH": "High",
    "CRITICAL": "Critical",
}


@dataclass(frozen=True)
class PublicTransparencyQuery:
    """Validated, bounded filter contract for P7 public transparency endpoints."""

    data_source: PivotDataSource = "LIVE_OPERATIONAL"
    department_id: uuid.UUID | None = None
    jurisdiction_id: uuid.UUID | None = None
    category_id: str | None = None
    date_from: date | None = None
    date_to: date | None = None


def _to_suppressed_value(s: SuppressedMetricValue, k_threshold: int) -> PublicSuppressedValue:
    return PublicSuppressedValue(
        value=s.visible_count,
        suppressed=s.suppressed,
        suppression_reason=s.suppression_reason,
        threshold=k_threshold,
    )


def _public_sla_slot() -> SlaMetricSlot:
    return _sla_unavailable_slots()[0]


def _validate_and_prepare(
    query: PublicTransparencyQuery,
    settings: Settings,
    provider: PublicAnonymisationProvider,
) -> None:
    provider.require_available()

    if query.data_source == "SYNTHETIC_DEMO" and not settings.allow_public_synthetic_demo:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Demonstration dataset (SYNTHETIC_DEMO) is disabled on public transparency "
                "endpoints to prevent blending with operational grievance records."
            ),
        )

    active_filters = sum(
        1
        for val in (query.department_id, query.jurisdiction_id, query.category_id)
        if val is not None and (not isinstance(val, str) or val.strip() != "")
    )
    provider.validate_query_differencing(
        active_filter_count=active_filters,
        max_filter_dimensions=settings.public_max_filter_dimensions,
        date_from=query.date_from,
        date_to=query.date_to,
        max_date_range_days=settings.public_max_date_range_days,
    )


def _build_live_public_where(query: PublicTransparencyQuery) -> tuple[str, list[object]]:
    """Build parameterized SQL predicates excluding drafts, sensitive, and identity-hidden rows."""
    clauses = [
        "g.status <> 'DRAFT'",
        "COALESCE(g.is_sensitive, false) = false",
        "COALESCE(g.identity_hiding, false) = false",
    ]
    params: list[object] = []

    if query.department_id is not None:
        clauses.append("g.department_id = %s")
        params.append(query.department_id)
    if query.jurisdiction_id is not None:
        clauses.append("g.jurisdiction_id = %s")
        params.append(query.jurisdiction_id)
    if query.category_id is not None and query.category_id.strip():
        clauses.append("g.category_id = %s")
        params.append(query.category_id.strip())
    if query.date_from is not None:
        clauses.append("g.created_at >= %s")
        params.append(datetime.combine(query.date_from, time.min, tzinfo=UTC))
    if query.date_to is not None:
        clauses.append("g.created_at <= %s")
        params.append(datetime.combine(query.date_to, time.max, tzinfo=UTC))

    return " AND ".join(clauses), params


def _build_synthetic_where(query: PublicTransparencyQuery) -> tuple[str, list[object]]:
    clauses = ["1=1"]
    params: list[object] = []
    if query.department_id is not None:
        clauses.append("hg.department_id = %s")
        params.append(query.department_id)
    if query.jurisdiction_id is not None:
        clauses.append("hg.jurisdiction_id = %s")
        params.append(query.jurisdiction_id)
    if query.category_id is not None and query.category_id.strip():
        clauses.append("hg.category_id = %s")
        params.append(query.category_id.strip())
    if query.date_from is not None:
        clauses.append("hg.filed_at >= %s")
        params.append(datetime.combine(query.date_from, time.min, tzinfo=UTC))
    if query.date_to is not None:
        clauses.append("hg.filed_at <= %s")
        params.append(datetime.combine(query.date_to, time.max, tzinfo=UTC))
    return " AND ".join(clauses), params


def _provenance(
    query: PublicTransparencyQuery,
    provider: PublicAnonymisationProvider,
    settings: Settings,
) -> PublicTransparencyProvenance:
    return PublicTransparencyProvenance(
        data_source=query.data_source,
        p4_provider_id=provider.provider_id,
        k_threshold=settings.public_min_cell_threshold,
        secondary_suppression_applied=True,
        sensitive_excluded=True,
        identity_hiding_excluded=True,
        drafts_excluded=True,
        synthetic_blended=False,
        generated_at=datetime.now(UTC),
    )


def _compute_resolution_rate(
    total_s: SuppressedMetricValue,
    resolved_s: SuppressedMetricValue,
    raw_total: int,
    raw_resolved: int,
) -> float | None:
    if total_s.suppressed or resolved_s.suppressed or raw_total <= 0:
        return None
    return round((raw_resolved / raw_total) * 100.0, 1)


def get_public_summary(
    query: PublicTransparencyQuery,
    settings: Settings | None = None,
    provider: PublicAnonymisationProvider | None = None,
) -> PublicTransparencySummaryResponse:
    """Return public-safe aggregate summary reusing O15 metrics & P4 suppression."""
    cfg = settings or get_settings()
    p4 = provider or get_p4_anonymisation_provider(cfg)
    _validate_and_prepare(query, cfg, p4)
    k = cfg.public_min_cell_threshold

    with open_rls_transaction(ANON_PUBLIC_SUB, cfg, role="anon") as conn:
        if query.data_source == "SYNTHETIC_DEMO":
            where_sql, params = _build_synthetic_where(query)
            agg_row = conn.execute(
                f"""
                SELECT
                    COUNT(*)::int AS total_eligible,
                    COUNT(*) FILTER (
                        WHERE COALESCE(hg.status, 'SUBMITTED') NOT IN ('RESOLVED', 'CLOSED')
                    )::int AS active_backlog,
                    COUNT(*) FILTER (
                        WHERE COALESCE(hg.status, 'SUBMITTED') IN ('RESOLVED', 'CLOSED')
                    )::int AS resolved_or_closed,
                    PERCENTILE_CONT(0.5) WITHIN GROUP (
                        ORDER BY EXTRACT(EPOCH FROM (hg.resolved_at - hg.filed_at)) / 3600.0
                    ) FILTER (
                        WHERE hg.resolved_at IS NOT NULL AND hg.resolved_at >= hg.filed_at
                    ) AS median_hours
                FROM app.historical_grievances hg
                WHERE {where_sql};
                """,
                tuple(params),
            ).fetchone()
            status_rows = conn.execute(
                f"""
                SELECT COALESCE(hg.status, 'SUBMITTED') AS st, COUNT(*)::int
                FROM app.historical_grievances hg
                WHERE {where_sql}
                GROUP BY 1
                ORDER BY 1 ASC;
                """,
                tuple(params),
            ).fetchall()
            priority_rows: list[tuple[object, ...]] = []
        else:
            where_sql, params = _build_live_public_where(query)
            agg_row = conn.execute(
                f"""
                SELECT
                    COUNT(DISTINCT g.id)::int AS total_eligible,
                    COUNT(*) FILTER (
                        WHERE g.status NOT IN ('DRAFT', 'RESOLVED', 'CLOSED')
                    )::int AS active_backlog,
                    COUNT(*) FILTER (
                        WHERE g.status IN ('RESOLVED', 'CLOSED')
                    )::int AS resolved_or_closed,
                    PERCENTILE_CONT(0.5) WITHIN GROUP (
                        ORDER BY EXTRACT(EPOCH FROM (g.resolved_at - g.created_at)) / 3600.0
                    ) FILTER (
                        WHERE g.status IN ('RESOLVED', 'CLOSED')
                          AND g.resolved_at IS NOT NULL
                          AND g.resolved_at >= g.created_at
                    ) AS median_hours
                FROM app.grievances g
                WHERE {where_sql};
                """,
                tuple(params),
            ).fetchone()
            status_rows = conn.execute(
                f"""
                SELECT g.status, COUNT(*)::int
                FROM app.grievances g
                WHERE {where_sql}
                GROUP BY g.status
                ORDER BY g.status ASC;
                """,
                tuple(params),
            ).fetchall()
            priority_rows = conn.execute(
                f"""
                SELECT COALESCE(g.priority, 'MEDIUM') AS pr, COUNT(*)::int
                FROM app.grievances g
                WHERE {where_sql}
                GROUP BY 1
                ORDER BY 1 ASC;
                """,
                tuple(params),
            ).fetchall()

    raw_total = int(agg_row[0]) if agg_row and agg_row[0] is not None else 0
    raw_backlog = int(agg_row[1]) if agg_row and agg_row[1] is not None else 0
    raw_resolved = int(agg_row[2]) if agg_row and agg_row[2] is not None else 0
    raw_median = float(agg_row[3]) if agg_row and agg_row[3] is not None else None

    top_suppressed = p4.apply_cell_suppression(
        [raw_total, raw_backlog, raw_resolved], k_threshold=k
    )
    total_s, backlog_s, resolved_s = top_suppressed[0], top_suppressed[1], top_suppressed[2]

    status_counts = [int(r[1]) for r in status_rows]
    status_suppressed = p4.apply_cell_suppression(status_counts, k_threshold=k)
    status_dist = [
        PublicDistributionItem(
            key=str(r[0]),
            label=CANONICAL_STATUS_LABELS.get(str(r[0]), str(r[0])),
            count=_to_suppressed_value(s, k),
        )
        for r, s in zip(status_rows, status_suppressed, strict=True)
    ]

    priority_counts = [int(r[1]) for r in priority_rows]
    priority_suppressed = p4.apply_cell_suppression(priority_counts, k_threshold=k)
    priority_dist = [
        PublicDistributionItem(
            key=str(r[0]),
            label=_PRIORITY_LABELS.get(str(r[0]), str(r[0])),
            count=_to_suppressed_value(s, k),
        )
        for r, s in zip(priority_rows, priority_suppressed, strict=True)
    ]

    return PublicTransparencySummaryResponse(
        provenance=_provenance(query, p4, cfg),
        total_eligible=_to_suppressed_value(total_s, k),
        active_backlog=_to_suppressed_value(backlog_s, k),
        resolved_or_closed_count=_to_suppressed_value(resolved_s, k),
        resolution_rate_pct=_compute_resolution_rate(total_s, resolved_s, raw_total, raw_resolved),
        median_resolution_hours=(
            round(raw_median, 1) if raw_median is not None and not resolved_s.suppressed else None
        ),
        sla_compliance=_public_sla_slot(),
        status_distribution=status_dist,
        priority_distribution=priority_dist,
        metric_definitions=list(_PUBLIC_METRIC_DEFINITIONS),
    )


def get_public_departments(
    query: PublicTransparencyQuery,
    settings: Settings | None = None,
    provider: PublicAnonymisationProvider | None = None,
) -> PublicDepartmentsResponse:
    """Return department-wise public aggregates with primary + secondary k=5 suppression."""
    cfg = settings or get_settings()
    p4 = provider or get_p4_anonymisation_provider(cfg)
    _validate_and_prepare(query, cfg, p4)
    k = cfg.public_min_cell_threshold

    with open_rls_transaction(ANON_PUBLIC_SUB, cfg, role="anon") as conn:
        if query.data_source == "SYNTHETIC_DEMO":
            where_sql, params = _build_synthetic_where(query)
            rows = conn.execute(
                f"""
                SELECT
                    d.id, d.source_department_id, d.department_name,
                    COUNT(*)::int AS total_eligible,
                    COUNT(*) FILTER (
                        WHERE COALESCE(hg.status, 'SUBMITTED') NOT IN ('RESOLVED', 'CLOSED')
                    )::int AS active_backlog,
                    COUNT(*) FILTER (
                        WHERE COALESCE(hg.status, 'SUBMITTED') IN ('RESOLVED', 'CLOSED')
                    )::int AS resolved_or_closed,
                    PERCENTILE_CONT(0.5) WITHIN GROUP (
                        ORDER BY EXTRACT(EPOCH FROM (hg.resolved_at - hg.filed_at)) / 3600.0
                    ) FILTER (
                        WHERE hg.resolved_at IS NOT NULL AND hg.resolved_at >= hg.filed_at
                    ) AS median_hours
                FROM app.departments d
                JOIN app.historical_grievances hg ON hg.department_id = d.id
                WHERE {where_sql}
                GROUP BY d.id, d.source_department_id, d.department_name
                ORDER BY total_eligible DESC, d.department_name ASC;
                """,
                tuple(params),
            ).fetchall()
        else:
            where_sql, params = _build_live_public_where(query)
            rows = conn.execute(
                f"""
                SELECT
                    d.id, d.source_department_id, d.department_name,
                    COUNT(DISTINCT g.id)::int AS total_eligible,
                    COUNT(*) FILTER (
                        WHERE g.status NOT IN ('DRAFT', 'RESOLVED', 'CLOSED')
                    )::int AS active_backlog,
                    COUNT(*) FILTER (
                        WHERE g.status IN ('RESOLVED', 'CLOSED')
                    )::int AS resolved_or_closed,
                    PERCENTILE_CONT(0.5) WITHIN GROUP (
                        ORDER BY EXTRACT(EPOCH FROM (g.resolved_at - g.created_at)) / 3600.0
                    ) FILTER (
                        WHERE g.status IN ('RESOLVED', 'CLOSED')
                          AND g.resolved_at IS NOT NULL
                          AND g.resolved_at >= g.created_at
                    ) AS median_hours
                FROM app.departments d
                JOIN app.grievances g ON g.department_id = d.id
                WHERE {where_sql}
                GROUP BY d.id, d.source_department_id, d.department_name
                ORDER BY total_eligible DESC, d.department_name ASC;
                """,
                tuple(params),
            ).fetchall()

    totals_s = p4.apply_cell_suppression([int(r[3]) for r in rows], k_threshold=k)
    backlogs_s = p4.apply_cell_suppression([int(r[4]) for r in rows], k_threshold=k)
    resolved_s = p4.apply_cell_suppression([int(r[5]) for r in rows], k_threshold=k)

    items = [
        PublicDepartmentAggregateItem(
            department_id=r[0],
            department_code=str(r[1]),
            department_name=str(r[2]),
            total_eligible=_to_suppressed_value(t_s, k),
            active_backlog=_to_suppressed_value(b_s, k),
            resolved_or_closed_count=_to_suppressed_value(res_s, k),
            resolution_rate_pct=_compute_resolution_rate(t_s, res_s, int(r[3]), int(r[5])),
            median_resolution_hours=(
                round(float(r[6]), 1) if r[6] is not None and not res_s.suppressed else None
            ),
            sla_compliance=_public_sla_slot(),
        )
        for r, t_s, b_s, res_s in zip(rows, totals_s, backlogs_s, resolved_s, strict=True)
    ]

    return PublicDepartmentsResponse(
        provenance=_provenance(query, p4, cfg),
        items=items,
        metric_definitions=list(_PUBLIC_METRIC_DEFINITIONS),
    )


def get_public_categories(
    query: PublicTransparencyQuery,
    settings: Settings | None = None,
    provider: PublicAnonymisationProvider | None = None,
) -> PublicCategoriesResponse:
    """Return category-wise public aggregates with primary + secondary k=5 suppression."""
    cfg = settings or get_settings()
    p4 = provider or get_p4_anonymisation_provider(cfg)
    _validate_and_prepare(query, cfg, p4)
    k = cfg.public_min_cell_threshold

    with open_rls_transaction(ANON_PUBLIC_SUB, cfg, role="anon") as conn:
        if query.data_source == "SYNTHETIC_DEMO":
            where_sql, params = _build_synthetic_where(query)
            rows = conn.execute(
                f"""
                SELECT
                    hg.category_id,
                    COALESCE(cm.category_name, hg.category_id) AS category_name,
                    COUNT(*)::int AS total_eligible,
                    COUNT(*) FILTER (
                        WHERE COALESCE(hg.status, 'SUBMITTED') IN ('RESOLVED', 'CLOSED')
                    )::int AS resolved_or_closed
                FROM app.historical_grievances hg
                LEFT JOIN app.category_master cm ON cm.category_id = hg.category_id
                WHERE {where_sql}
                GROUP BY hg.category_id, cm.category_name
                ORDER BY total_eligible DESC, category_name ASC;
                """,
                tuple(params),
            ).fetchall()
        else:
            where_sql, params = _build_live_public_where(query)
            rows = conn.execute(
                f"""
                SELECT
                    g.category_id,
                    COALESCE(cm.category_name, g.category_id) AS category_name,
                    COUNT(DISTINCT g.id)::int AS total_eligible,
                    COUNT(*) FILTER (
                        WHERE g.status IN ('RESOLVED', 'CLOSED')
                    )::int AS resolved_or_closed
                FROM app.grievances g
                LEFT JOIN app.category_master cm ON cm.category_id = g.category_id
                WHERE {where_sql}
                GROUP BY g.category_id, cm.category_name
                ORDER BY total_eligible DESC, category_name ASC;
                """,
                tuple(params),
            ).fetchall()

    totals_s = p4.apply_cell_suppression([int(r[2]) for r in rows], k_threshold=k)
    resolved_s = p4.apply_cell_suppression([int(r[3]) for r in rows], k_threshold=k)

    items = [
        PublicCategoryAggregateItem(
            category_id=str(r[0]),
            category_name=str(r[1]),
            total_eligible=_to_suppressed_value(t_s, k),
            resolved_or_closed_count=_to_suppressed_value(res_s, k),
            resolution_rate_pct=_compute_resolution_rate(t_s, res_s, int(r[2]), int(r[3])),
        )
        for r, t_s, res_s in zip(rows, totals_s, resolved_s, strict=True)
    ]

    return PublicCategoriesResponse(
        provenance=_provenance(query, p4, cfg),
        items=items,
        metric_definitions=list(_PUBLIC_METRIC_DEFINITIONS),
    )


def get_public_trends(
    query: PublicTransparencyQuery,
    *,
    grain: PublicTrendGrain = "month",
    settings: Settings | None = None,
    provider: PublicAnonymisationProvider | None = None,
) -> PublicTrendsResponse:
    """Return coarse weekly/monthly public trends (day grain disallowed to prevent differencing)."""
    cfg = settings or get_settings()
    p4 = provider or get_p4_anonymisation_provider(cfg)
    _validate_and_prepare(query, cfg, p4)
    k = cfg.public_min_cell_threshold

    trunc_unit = "week" if grain == "week" else "month"
    with open_rls_transaction(ANON_PUBLIC_SUB, cfg, role="anon") as conn:
        if query.data_source == "SYNTHETIC_DEMO":
            where_sql, params = _build_synthetic_where(query)
            rows = conn.execute(
                f"""
                SELECT
                    DATE_TRUNC('{trunc_unit}', hg.filed_at AT TIME ZONE 'Asia/Kolkata')::date AS p,
                    COUNT(*)::int AS total_eligible,
                    COUNT(*) FILTER (
                        WHERE COALESCE(hg.status, 'SUBMITTED') IN ('RESOLVED', 'CLOSED')
                    )::int AS resolved_or_closed
                FROM app.historical_grievances hg
                WHERE {where_sql}
                GROUP BY 1
                ORDER BY 1 ASC;
                """,
                tuple(params),
            ).fetchall()
        else:
            where_sql, params = _build_live_public_where(query)
            rows = conn.execute(
                f"""
                SELECT
                    DATE_TRUNC('{trunc_unit}', g.created_at AT TIME ZONE 'Asia/Kolkata')::date AS p,
                    COUNT(DISTINCT g.id)::int AS total_eligible,
                    COUNT(*) FILTER (
                        WHERE g.status IN ('RESOLVED', 'CLOSED')
                    )::int AS resolved_or_closed
                FROM app.grievances g
                WHERE {where_sql}
                GROUP BY 1
                ORDER BY 1 ASC;
                """,
                tuple(params),
            ).fetchall()

    totals_s = p4.apply_cell_suppression([int(r[1]) for r in rows], k_threshold=k)
    resolved_s = p4.apply_cell_suppression([int(r[2]) for r in rows], k_threshold=k)

    items = []
    for r, t_s, res_s in zip(rows, totals_s, resolved_s, strict=True):
        period_dt: date = r[0]
        label = period_dt.strftime("%Y-%m") if grain == "month" else f"Wk {period_dt.isoformat()}"
        items.append(
            PublicTrendBucketItem(
                period_key=period_dt.isoformat(),
                period_label=label,
                total_eligible=_to_suppressed_value(t_s, k),
                resolved_or_closed_count=_to_suppressed_value(res_s, k),
                resolution_rate_pct=_compute_resolution_rate(t_s, res_s, int(r[1]), int(r[2])),
            )
        )

    return PublicTrendsResponse(
        provenance=_provenance(query, p4, cfg),
        grain=grain,
        items=items,
        metric_definitions=list(_PUBLIC_METRIC_DEFINITIONS),
    )
