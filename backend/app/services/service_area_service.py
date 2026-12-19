"""G9 Department Service-Area Visualisation provider & service layer.

Strictly separates authoritative departmental service-area polygons from
synthetic uniform `app.department_jurisdictions` mappings and OSM reference
boundaries, and never queries or emits individual citizen grievance locations.
"""

from __future__ import annotations

import json
from typing import Protocol
from uuid import UUID

from fastapi import HTTPException, status

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.service_area import (
    DepartmentCatalogItem,
    DepartmentServiceAreaFeature,
    DepartmentServiceAreasResponse,
    ServiceAreaLegendItem,
    ServiceAreaProvenance,
)

OSM_REFERENCE_DISCLAIMER = (
    "OSM jurisdiction boundaries are visual reference boundaries only and are not "
    "legally authoritative departmental service-area polygons."
)

DEFAULT_LEGEND: list[ServiceAreaLegendItem] = [
    ServiceAreaLegendItem(
        id="selected_service_area",
        label="Verified Department Service Area",
        color="#1d4ed8",
        style="solid",
    ),
    ServiceAreaLegendItem(
        id="jurisdiction_reference",
        label="Jurisdiction Reference Boundary (OSM)",
        color="#0f2942",
        style="dashed",
    ),
    ServiceAreaLegendItem(
        id="unavailable_coverage",
        label="Unverified / Unavailable Coverage",
        color="#64748b",
        style="muted",
    ),
]


class ServiceAreaProvider(Protocol):
    """Typed provider contract so future authoritative coverage data can be plugged in."""

    def list_departments(
        self,
        *,
        actor_user_id: UUID,
        settings: Settings,
    ) -> list[DepartmentCatalogItem]:
        """Return departments available for selection."""

    def get_department_service_areas(
        self,
        *,
        actor_user_id: UUID,
        settings: Settings,
        department_id: UUID,
        jurisdiction_id: UUID | None = None,
    ) -> DepartmentServiceAreasResponse:
        """Return verified service-area coverage or an explicit unavailable state."""


class PostgresServiceAreaProvider:
    """PostgreSQL/PostGIS implementation reading department & jurisdiction tables."""

    def list_departments(
        self,
        *,
        actor_user_id: UUID,
        settings: Settings,
    ) -> list[DepartmentCatalogItem]:
        with open_rls_transaction(actor_user_id, settings=settings) as conn:
            rows = conn.execute(
                """
                SELECT
                    id,
                    source_department_id,
                    department_name,
                    service_scope,
                    jurisdiction_type
                FROM app.departments
                ORDER BY department_name ASC;
                """
            ).fetchall()

        return [
            DepartmentCatalogItem(
                id=row[0],
                source_department_id=row[1],
                department_name=row[2],
                service_scope=row[3],
                jurisdiction_type=row[4],
            )
            for row in rows
        ]

    def get_department_service_areas(
        self,
        *,
        actor_user_id: UUID,
        settings: Settings,
        department_id: UUID,
        jurisdiction_id: UUID | None = None,
    ) -> DepartmentServiceAreasResponse:
        with open_rls_transaction(actor_user_id, settings=settings) as conn:
            dept_row = conn.execute(
                """
                SELECT
                    id,
                    source_department_id,
                    department_name,
                    service_scope,
                    jurisdiction_type
                FROM app.departments
                WHERE id = %s;
                """,
                (department_id,),
            ).fetchone()

            if dept_row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Department not found.",
                )

            department = DepartmentCatalogItem(
                id=dept_row[0],
                source_department_id=dept_row[1],
                department_name=dept_row[2],
                service_scope=dept_row[3],
                jurisdiction_type=dept_row[4],
            )

            if jurisdiction_id is not None:
                jur_exists = conn.execute(
                    "SELECT 1 FROM app.jurisdictions WHERE id = %s;",
                    (jurisdiction_id,),
                ).fetchone()
                if jur_exists is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Jurisdiction not found.",
                    )

            # Check whether the imported department_jurisdictions matrix is a uniform
            # synthetic cross-product (e.g. all 20 departments linked to the same 16 talukas).
            matrix_stats = conn.execute(
                """
                WITH dept_counts AS (
                    SELECT department_id, COUNT(DISTINCT jurisdiction_id) AS jur_count
                    FROM app.department_jurisdictions
                    GROUP BY department_id
                )
                SELECT
                    (SELECT COUNT(*) FROM app.departments) AS total_departments,
                    (SELECT COUNT(*) FROM dept_counts) AS mapped_departments,
                    (
                        SELECT COUNT(DISTINCT jurisdiction_id)
                        FROM app.department_jurisdictions
                    ) AS distinct_jurisdictions,
                    (SELECT COUNT(*) FROM app.department_jurisdictions) AS total_links,
                    COALESCE((SELECT MIN(jur_count) FROM dept_counts), 0) AS min_jur_per_dept,
                    COALESCE((SELECT MAX(jur_count) FROM dept_counts), 0) AS max_jur_per_dept;
                """
            ).fetchone()

            total_depts = int(matrix_stats[0] or 0) if matrix_stats else 0
            mapped_depts = int(matrix_stats[1] or 0) if matrix_stats else 0
            distinct_jurs = int(matrix_stats[2] or 0) if matrix_stats else 0
            total_links = int(matrix_stats[3] or 0) if matrix_stats else 0
            min_jur = int(matrix_stats[4] or 0) if matrix_stats else 0
            max_jur = int(matrix_stats[5] or 0) if matrix_stats else 0

            is_uniform_synthetic = (
                total_depts > 1
                and mapped_depts == total_depts
                and distinct_jurs > 1
                and min_jur == max_jur == distinct_jurs
                and total_links == total_depts * distinct_jurs
            )

            if is_uniform_synthetic:
                return DepartmentServiceAreasResponse(
                    department=department,
                    jurisdiction_id=jurisdiction_id,
                    coverage_available=False,
                    availability_status="UNAVAILABLE_SYNTHETIC_UNIFORM_MAPPING",
                    verification_status="UNVERIFIED_SYNTHETIC_UNIFORM",
                    unavailable_reason="SYNTHETIC_UNIFORM_MAPPING_NOT_VERIFIED",
                    source_provenance=ServiceAreaProvenance(
                        source_label="app.department_jurisdictions (synthetic uniform import)",
                        is_authoritative=False,
                        is_synthetic_uniform_mapping=True,
                        osm_reference_only_disclaimer=OSM_REFERENCE_DISCLAIMER,
                        notes=(
                            f"All {total_depts} departments are uniformly linked to the same "
                            f"{distinct_jurs} jurisdictions ({total_links} links). "
                            "Uniform mappings are synthetic and cannot be displayed as "
                            "verified department-specific service coverage."
                        ),
                    ),
                    features=[],
                    legend=DEFAULT_LEGEND,
                )

            # Check if authoritative verification columns exist in app.department_jurisdictions
            # (proposed unapplied migration). Without verified provenance columns, do not
            # misrepresent raw links as authoritative departmental service areas.
            col_rows = conn.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'app'
                  AND table_name = 'department_jurisdictions'
                  AND column_name IN (
                      'verification_status',
                      'coverage_source',
                      'is_authoritative',
                      'service_area_boundary',
                      'verified_at'
                  );
                """
            ).fetchall()
            available_cols = {str(r[0]) for r in col_rows}

            if "verification_status" not in available_cols:
                return DepartmentServiceAreasResponse(
                    department=department,
                    jurisdiction_id=jurisdiction_id,
                    coverage_available=False,
                    availability_status="UNAVAILABLE_NO_COVERAGE",
                    verification_status="UNAVAILABLE",
                    unavailable_reason="NO_AUTHORITATIVE_COVERAGE_SCHEMA_OR_DATA",
                    source_provenance=ServiceAreaProvenance(
                        source_label="app.department_jurisdictions (unverified schema)",
                        is_authoritative=False,
                        is_synthetic_uniform_mapping=False,
                        osm_reference_only_disclaimer=OSM_REFERENCE_DISCLAIMER,
                        notes=(
                            "Authoritative department service-area provenance and polygon "
                            "columns are not yet populated in the database."
                        ),
                    ),
                    features=[],
                    legend=DEFAULT_LEGEND,
                )

            # Authoritative schema path (activated once verified migration & data land)
            params: list[object] = [department_id]
            jur_filter_sql = ""
            if jurisdiction_id is not None:
                jur_filter_sql = "AND dj.jurisdiction_id = %s"
                params.append(jurisdiction_id)

            verified_rows = conn.execute(
                f"""
                SELECT
                    j.id,
                    j.jurisdiction_code,
                    j.name,
                    j.jurisdiction_level,
                    dj.coverage_source,
                    dj.verified_at,
                    extensions.ST_AsGeoJSON(
                        COALESCE(dj.service_area_boundary, j.boundary)
                    )::text AS area_geojson
                FROM app.department_jurisdictions dj
                JOIN app.jurisdictions j ON j.id = dj.jurisdiction_id
                WHERE dj.department_id = %s
                  AND dj.verification_status = 'VERIFIED'
                  AND dj.is_authoritative = true
                  {jur_filter_sql}
                ORDER BY j.name ASC;
                """,
                tuple(params),
            ).fetchall()

        if not verified_rows:
            return DepartmentServiceAreasResponse(
                department=department,
                jurisdiction_id=jurisdiction_id,
                coverage_available=False,
                availability_status="UNAVAILABLE_NO_COVERAGE",
                verification_status="UNAVAILABLE",
                unavailable_reason="NO_VERIFIED_COVERAGE_FOR_SELECTION",
                source_provenance=ServiceAreaProvenance(
                    source_label="Authoritative Department Coverage Registry",
                    is_authoritative=False,
                    is_synthetic_uniform_mapping=False,
                    osm_reference_only_disclaimer=OSM_REFERENCE_DISCLAIMER,
                    notes=(
                        "No verified service-area records exist for the selected "
                        "department or jurisdiction."
                    ),
                ),
                features=[],
                legend=DEFAULT_LEGEND,
            )

        features: list[DepartmentServiceAreaFeature] = []
        missing_polygon_count = 0
        for row in verified_rows:
            raw_geojson = row[6]
            if not raw_geojson:
                missing_polygon_count += 1
                continue
            parsed_geom = json.loads(raw_geojson) if isinstance(raw_geojson, str) else raw_geojson
            if not isinstance(parsed_geom, dict):
                missing_polygon_count += 1
                continue
            features.append(
                DepartmentServiceAreaFeature(
                    id=row[0],
                    department_id=department.id,
                    department_name=department.department_name,
                    jurisdiction_id=row[0],
                    jurisdiction_code=row[1],
                    jurisdiction_name=row[2],
                    jurisdiction_level=row[3],
                    coverage_source=row[4] or "Authoritative Department Coverage Registry",
                    verification_status="VERIFIED",
                    verified_at=row[5],
                    highlighted=True,
                    geometry=parsed_geom,
                )
            )

        if not features:
            return DepartmentServiceAreasResponse(
                department=department,
                jurisdiction_id=jurisdiction_id,
                coverage_available=False,
                availability_status="UNAVAILABLE_MISSING_POLYGON",
                verification_status="UNAVAILABLE",
                unavailable_reason="VERIFIED_COVERAGE_MISSING_POLYGON_GEOMETRY",
                source_provenance=ServiceAreaProvenance(
                    source_label="Authoritative Department Coverage Registry",
                    is_authoritative=True,
                    is_synthetic_uniform_mapping=False,
                    osm_reference_only_disclaimer=OSM_REFERENCE_DISCLAIMER,
                    notes=(
                        f"{missing_polygon_count} verified coverage link(s) found, "
                        "but polygon geometry is currently NULL."
                    ),
                ),
                features=[],
                legend=DEFAULT_LEGEND,
            )

        return DepartmentServiceAreasResponse(
            department=department,
            jurisdiction_id=jurisdiction_id,
            coverage_available=True,
            availability_status="VERIFIED_AVAILABLE",
            verification_status="VERIFIED",
            unavailable_reason=None,
            source_provenance=ServiceAreaProvenance(
                source_label=features[0].coverage_source,
                is_authoritative=True,
                is_synthetic_uniform_mapping=False,
                osm_reference_only_disclaimer=OSM_REFERENCE_DISCLAIMER,
                notes=(
                    f"Showing {len(features)} verified service-area polygon(s) "
                    f"for {department.department_name}."
                ),
            ),
            features=features,
            legend=DEFAULT_LEGEND,
        )


def get_service_area_provider() -> ServiceAreaProvider:
    """FastAPI dependency returning the active G9 ServiceAreaProvider."""
    return PostgresServiceAreaProvider()
