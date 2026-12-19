"""G10 Time-based Geographic Views — server-side spatial-temporal aggregation.

Aggregates grievance counts strictly at jurisdiction level in Asia/Kolkata,
enforces active staff authorization (officer/supervisor/admin) and department/
jurisdiction scope, excludes sensitive/identity-hiding records, enforces k=5
suppression, separates LIVE_OPERATIONAL vs SYNTHETIC_DEMO data, and never
fabricates point coordinates or missing boundary polygons.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from fastapi import HTTPException, status

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.temporal_geo import (
    DataSourceKind,
    MissingBoundaryJurisdiction,
    TemporalComparisonSummary,
    TemporalGeoViewResponse,
    TemporalJurisdictionAggregate,
    TemporalLegendBucket,
    TemporalPeriodBucket,
    TemporalProvenance,
    TimeGrain,
)

K_SUPPRESSION_THRESHOLD = 5
MAX_DAILY_SPAN_DAYS = 366

GRAIN_TO_PG_TRUNC: dict[TimeGrain, str] = {
    "daily": "day",
    "weekly": "week",
    "monthly": "month",
}

TEMPORAL_LEGEND: list[TemporalLegendBucket] = [
    TemporalLegendBucket(
        id="low",
        label="Low volume",
        color="#93c5fd",
        min_intensity=0.0,
        max_intensity=0.33,
    ),
    TemporalLegendBucket(
        id="medium",
        label="Moderate volume",
        color="#3b82f6",
        min_intensity=0.34,
        max_intensity=0.66,
    ),
    TemporalLegendBucket(
        id="high",
        label="High volume",
        color="#1e3a8a",
        min_intensity=0.67,
        max_intensity=1.0,
    ),
    TemporalLegendBucket(
        id="suppressed",
        label="Suppressed (< 5) / Missing boundary",
        color="#94a3b8",
        min_intensity=-1.0,
        max_intensity=-1.0,
    ),
]


@dataclass(frozen=True)
class StaffScope:
    role: str
    department_ids: set[UUID]
    jurisdiction_ids: set[UUID]
    has_unrestricted_jurisdiction: bool


def _load_staff_scope(conn, user_id: UUID) -> StaffScope:
    rows = conn.execute(
        """
        SELECT role, department_id, jurisdiction_id
        FROM app.staff_assignments
        WHERE user_id = %s
          AND is_active = true;
        """,
        (user_id,),
    ).fetchall()

    if not rows:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active officer, supervisor, or admin assignment required.",
        )

    roles = {str(r[0]) for r in rows}
    top_role = (
        "admin" if "admin" in roles else ("supervisor" if "supervisor" in roles else "officer")
    )
    dept_ids = {r[1] for r in rows if r[1] is not None}
    jur_ids = {r[2] for r in rows if r[2] is not None}
    has_unrestricted_jur = any(r[2] is None for r in rows) or top_role == "admin"
    return StaffScope(
        role=top_role,
        department_ids=dept_ids,
        jurisdiction_ids=jur_ids,
        has_unrestricted_jurisdiction=has_unrestricted_jur,
    )


def _validate_date_range(grain: TimeGrain, date_from: date, date_to: date) -> None:
    if date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_from must be on or before date_to.",
        )
    if grain == "daily" and (date_to - date_from) > timedelta(days=MAX_DAILY_SPAN_DAYS):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Daily grain cannot exceed {MAX_DAILY_SPAN_DAYS} days.",
        )


def _format_period_label(grain: TimeGrain, period_start: date) -> str:
    if grain == "monthly":
        return period_start.strftime("%b %Y")
    if grain == "weekly":
        return f"Week of {period_start.isoformat()}"
    return period_start.isoformat()


def get_temporal_geo_views(
    *,
    actor_user_id: UUID,
    settings: Settings,
    grain: TimeGrain,
    data_source: DataSourceKind,
    date_from: date,
    date_to: date,
    department_id: UUID | None = None,
    jurisdiction_id: UUID | None = None,
    active_period: date | None = None,
    compare_period: date | None = None,
) -> TemporalGeoViewResponse:
    """Compute jurisdiction-level spatial-temporal grievance aggregates."""
    _validate_date_range(grain, date_from, date_to)
    pg_trunc = GRAIN_TO_PG_TRUNC[grain]

    with open_rls_transaction(actor_user_id, settings=settings) as conn:
        scope = _load_staff_scope(conn, actor_user_id)

        if (
            department_id is not None
            and scope.role != "admin"
            and department_id not in scope.department_ids
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorised for the requested department.",
            )

        if (
            jurisdiction_id is not None
            and not scope.has_unrestricted_jurisdiction
            and jurisdiction_id not in scope.jurisdiction_ids
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorised for the requested jurisdiction.",
            )

        # Build scope predicates
        where_clauses: list[str] = []
        params: list[object] = []

        if data_source == "LIVE_OPERATIONAL":
            table_alias = "g"
            where_clauses.extend(
                [
                    "g.jurisdiction_id IS NOT NULL",
                    "g.is_sensitive = false",
                    "g.identity_hiding = false",
                    "timezone('Asia/Kolkata', g.created_at)::date BETWEEN %s AND %s",
                ]
            )
            params.extend([date_from, date_to])
            period_expr = f"date_trunc('{pg_trunc}', timezone('Asia/Kolkata', g.created_at))::date"
            from_sql = "FROM app.grievances g"
        else:
            table_alias = "hg"
            where_clauses.extend(
                [
                    "hg.jurisdiction_id IS NOT NULL",
                    "hg.sensitive = false",
                    "hg.identity_hiding = false",
                    "hg.data_origin = 'SYNTHETIC_DEMO'",
                    "hg.submission_date BETWEEN %s AND %s",
                ]
            )
            params.extend([date_from, date_to])
            period_expr = f"date_trunc('{pg_trunc}', hg.submission_date::timestamp)::date"
            from_sql = "FROM app.historical_grievances hg"

        if department_id is not None:
            where_clauses.append(f"{table_alias}.department_id = %s")
            params.append(department_id)
        elif scope.role != "admin":
            where_clauses.append(f"{table_alias}.department_id = ANY(%s)")
            params.append(sorted(scope.department_ids, key=str))

        if jurisdiction_id is not None:
            where_clauses.append(f"{table_alias}.jurisdiction_id = %s")
            params.append(jurisdiction_id)
        elif not scope.has_unrestricted_jurisdiction:
            where_clauses.append(f"{table_alias}.jurisdiction_id = ANY(%s)")
            params.append(sorted(scope.jurisdiction_ids, key=str))

        where_sql = " AND ".join(where_clauses)
        rows = conn.execute(
            f"""
            SELECT
                {period_expr} AS period_start,
                j.id AS jurisdiction_id,
                j.jurisdiction_code,
                j.name AS jurisdiction_name,
                j.jurisdiction_level,
                COUNT(*)::integer AS raw_count,
                extensions.ST_AsGeoJSON(j.boundary)::text AS boundary_geojson
            {from_sql}
            JOIN app.jurisdictions j ON j.id = {table_alias}.jurisdiction_id
            WHERE {where_sql}
            GROUP BY
                period_start,
                j.id,
                j.jurisdiction_code,
                j.name,
                j.jurisdiction_level,
                j.boundary
            ORDER BY period_start ASC, j.name ASC;
            """,
            tuple(params),
        ).fetchall()

    # Group rows by period_start
    period_totals: dict[date, int] = {}
    period_jur_counts: dict[date, int] = {}
    parsed_rows: list[tuple[date, UUID, str, str, str, int, dict | None]] = []

    for row in rows:
        p_start: date = row[0]
        j_id: UUID = row[1]
        j_code: str = row[2]
        j_name: str = row[3]
        j_level: str = row[4]
        raw_count = int(row[5] or 0)
        raw_geojson = row[6]
        parsed_geom: dict | None = None
        if raw_geojson:
            candidate = json.loads(raw_geojson) if isinstance(raw_geojson, str) else raw_geojson
            if isinstance(candidate, dict):
                parsed_geom = candidate

        period_totals[p_start] = period_totals.get(p_start, 0) + raw_count
        period_jur_counts[p_start] = period_jur_counts.get(p_start, 0) + 1
        parsed_rows.append((p_start, j_id, j_code, j_name, j_level, raw_count, parsed_geom))

    periods: list[TemporalPeriodBucket] = []
    for p_start in sorted(period_totals.keys()):
        total = period_totals[p_start]
        suppressed = 0 < total < K_SUPPRESSION_THRESHOLD
        periods.append(
            TemporalPeriodBucket(
                period_start=p_start,
                period_label=_format_period_label(grain, p_start),
                total_count=None if suppressed else total,
                suppressed=suppressed,
                jurisdiction_count=period_jur_counts[p_start],
            )
        )

    resolved_active = active_period
    if resolved_active is None and periods:
        resolved_active = periods[-1].period_start

    # Compute max non-suppressed count for intensity normalization
    visible_counts = [
        r[5]
        for r in parsed_rows
        if r[5] >= K_SUPPRESSION_THRESHOLD and (resolved_active is None or r[0] == resolved_active)
    ]
    max_visible = max(visible_counts) if visible_counts else 1

    aggregates: list[TemporalJurisdictionAggregate] = []
    missing_boundaries_map: dict[UUID, MissingBoundaryJurisdiction] = {}

    for p_start, j_id, j_code, j_name, j_level, raw_count, parsed_geom in parsed_rows:
        suppressed = 0 < raw_count < K_SUPPRESSION_THRESHOLD
        boundary_available = parsed_geom is not None
        if not boundary_available and j_id not in missing_boundaries_map:
            missing_boundaries_map[j_id] = MissingBoundaryJurisdiction(
                jurisdiction_id=j_id,
                jurisdiction_code=j_code,
                jurisdiction_name=j_name,
                jurisdiction_level=j_level,
            )

        intensity = (
            0.0
            if suppressed or not boundary_available
            else round(min(1.0, raw_count / max(1, max_visible)), 3)
        )

        aggregates.append(
            TemporalJurisdictionAggregate(
                period_start=p_start,
                jurisdiction_id=j_id,
                jurisdiction_code=j_code,
                jurisdiction_name=j_name,
                jurisdiction_level=j_level,
                count=None if suppressed else raw_count,
                suppressed=suppressed,
                intensity=intensity,
                boundary_available=boundary_available,
                geometry=parsed_geom if boundary_available else None,
            )
        )

    comparison_summary: TemporalComparisonSummary | None = None
    if resolved_active is not None and compare_period is not None:
        active_raw = period_totals.get(resolved_active, 0)
        compare_raw = period_totals.get(compare_period, 0)
        comp_suppressed = (0 < active_raw < K_SUPPRESSION_THRESHOLD) or (
            0 < compare_raw < K_SUPPRESSION_THRESHOLD
        )
        comparison_summary = TemporalComparisonSummary(
            active_period=resolved_active,
            compare_period=compare_period,
            active_total=None if comp_suppressed else active_raw,
            compare_total=None if comp_suppressed else compare_raw,
            delta=None if comp_suppressed else (active_raw - compare_raw),
            suppressed=comp_suppressed,
        )

    source_label = (
        "Live Operational Grievances (app.grievances)"
        if data_source == "LIVE_OPERATIONAL"
        else "Historical Demo Dataset (app.historical_grievances / SYNTHETIC_DEMO)"
    )

    return TemporalGeoViewResponse(
        grain=grain,
        data_source=data_source,
        date_from=date_from,
        date_to=date_to,
        department_id=department_id,
        jurisdiction_id=jurisdiction_id,
        active_period=resolved_active,
        compare_period=compare_period,
        periods=periods,
        jurisdiction_aggregates=aggregates,
        missing_boundary_jurisdictions=list(missing_boundaries_map.values()),
        comparison_summary=comparison_summary,
        legend=TEMPORAL_LEGEND,
        source_provenance=TemporalProvenance(
            data_source=data_source,
            source_label=source_label,
            is_synthetic=data_source == "SYNTHETIC_DEMO",
            boundary_disclaimer=(
                "Jurisdiction boundaries are visual reference boundaries only. "
                "Jurisdictions without imported geometry are marked unavailable without "
                "fabricating coordinates."
            ),
        ),
    )
