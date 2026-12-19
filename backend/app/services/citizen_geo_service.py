"""Geospatial map-layer, heatmap, radius, and area search services for citizens."""

from __future__ import annotations

import json
import math
from typing import Any

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.citizen import (
    ALLOWED_RADIUS_SEARCH_PRESETS,
    AreaSearchGrievanceItem,
    AreaSearchRequest,
    AreaSearchResponse,
    CitizenHeatmapResponse,
    CitizenMapLayersResponse,
    HeatmapCellItem,
    MapBoundaryFeatureItem,
    MapGrievanceMarkerItem,
    MapLayerMetadata,
    RadiusSearchGrievanceItem,
    RadiusSearchResponse,
    status_to_label,
)


def get_citizen_map_layers(
    citizen: AuthenticatedCitizen,
    settings: Settings,
    *,
    open_rls_tx: Any = open_rls_transaction,
) -> CitizenMapLayersResponse:
    """Return privacy-scoped overlay markers and verified administrative boundaries.

    Sensitive or identity-hiding grievances are explicitly excluded so protected
    coordinates are never emitted through map overlay APIs. Administrative boundary
    layers remain unavailable unless verified database polygons are non-NULL.
    """
    with open_rls_tx(citizen.user_id, settings=settings) as conn:
        marker_rows = conn.execute(
            """
            SELECT
                g.id,
                g.tracking_ref,
                g.title,
                g.category_id,
                cm.category_name,
                g.status,
                extensions.ST_Y(gl.exact_point::extensions.geometry) AS latitude,
                extensions.ST_X(gl.exact_point::extensions.geometry) AS longitude,
                gl.accuracy_metres,
                g.created_at
            FROM app.grievances g
            JOIN app.category_master cm ON cm.category_id = g.category_id
            JOIN app.grievance_locations gl ON gl.grievance_id = g.id
            WHERE g.citizen_user_id = %s
              AND g.is_sensitive = false
              AND g.identity_hiding = false
              AND gl.location_source IN (
                  'BROWSER_GPS_CONFIRMED',
                  'GEOCODED_SEARCH_CONFIRMED',
                  'MANUAL_MAP_PIN_CONFIRMED'
              )
              AND gl.exact_point IS NOT NULL
              AND gl.confirmed_by_citizen_at IS NOT NULL
            ORDER BY g.created_at DESC
            LIMIT 100;
            """,
            (citizen.user_id,),
        ).fetchall()

        taluka_rows = conn.execute(
            """
            SELECT
                id,
                jurisdiction_code,
                name,
                extensions.ST_AsGeoJSON(boundary)::text AS boundary_geojson
            FROM app.jurisdictions
            WHERE jurisdiction_level = 'TALUKA'
              AND boundary IS NOT NULL
            ORDER BY name ASC;
            """
        ).fetchall()

    my_grievances = [
        MapGrievanceMarkerItem(
            id=row[0],
            tracking_ref=row[1],
            title=row[2],
            category_id=row[3],
            category_name=row[4],
            canonical_status=row[5],
            status_label=status_to_label(row[5]),
            latitude=round(float(row[6]), 6),
            longitude=round(float(row[7]), 6),
            accuracy_metres=row[8],
            created_at=row[9],
        )
        for row in marker_rows
        if row[6] is not None and row[7] is not None
    ]

    taluka_boundaries: list[MapBoundaryFeatureItem] = []
    for row in taluka_rows:
        raw_geojson = row[3]
        if not raw_geojson:
            continue
        parsed_geom = json.loads(raw_geojson) if isinstance(raw_geojson, str) else raw_geojson
        if isinstance(parsed_geom, dict):
            taluka_boundaries.append(
                MapBoundaryFeatureItem(
                    id=row[0],
                    code=row[1],
                    name=row[2],
                    geometry=parsed_geom,
                )
            )

    department_service_areas: list[MapBoundaryFeatureItem] = []

    layers = [
        MapLayerMetadata(
            id="my_submitted_grievances",
            available=True,
            unavailable_reason=None,
            feature_count=len(my_grievances),
        ),
        MapLayerMetadata(
            id="grievance_clusters",
            available=True,
            unavailable_reason=None,
            feature_count=len(my_grievances),
        ),
        MapLayerMetadata(
            id="grievance_heatmap",
            available=True,
            unavailable_reason=None,
            feature_count=len(my_grievances),
        ),
        MapLayerMetadata(
            id="shared_grievance_heatmap",
            available=False,
            unavailable_reason="CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED",
            feature_count=0,
        ),
        MapLayerMetadata(
            id="taluka_boundaries",
            available=len(taluka_boundaries) > 0,
            unavailable_reason=(
                None if len(taluka_boundaries) > 0 else "NO_VERIFIED_BOUNDARY_GEOMETRY"
            ),
            feature_count=len(taluka_boundaries),
        ),
        MapLayerMetadata(
            id="department_service_areas",
            available=len(department_service_areas) > 0,
            unavailable_reason=(
                None if len(department_service_areas) > 0 else "NO_VERIFIED_SERVICE_AREA_GEOMETRY"
            ),
            feature_count=len(department_service_areas),
        ),
    ]

    return CitizenMapLayersResponse(
        layers=layers,
        my_grievances=my_grievances,
        taluka_boundaries=taluka_boundaries,
        department_service_areas=department_service_areas,
    )


def _grid_size_for_zoom(zoom: int | None, default_grid_deg: float) -> float:
    """Resolve an EPSG:4326 snap-to-grid cell size constrained to privacy bounds."""
    if zoom is None:
        return min(max(default_grid_deg, 0.0025), 0.05)
    if zoom <= 11:
        return 0.02
    if zoom <= 13:
        return 0.01
    if zoom <= 15:
        return 0.005
    return 0.0025


def get_citizen_heatmap(
    citizen: AuthenticatedCitizen,
    settings: Settings,
    category_id: str | None = None,
    zoom: int | None = None,
    open_rls_tx: Any = open_rls_transaction,
) -> CitizenHeatmapResponse:
    """Aggregate citizen-owned non-sensitive confirmed GPS records into spatial grid cells.

    - Strictly scoped to the authenticated citizen under RLS.
    - Excludes sensitive, identity-hiding, unconfirmed, or locality-fallback records.
    - Suppresses cells below `settings.heatmap_min_cell_threshold`.
    - Keeps shared/cross-citizen aggregation explicitly unavailable without policy approval.
    """
    grid_size = _grid_size_for_zoom(zoom, settings.heatmap_grid_size_deg)
    min_threshold = max(1, settings.heatmap_min_cell_threshold)
    clean_category = category_id.strip() if category_id and category_id.strip() else None

    with open_rls_tx(citizen.user_id, settings=settings) as conn:
        if clean_category is not None:
            rows = conn.execute(
                """
                SELECT
                    extensions.ST_Y(
                        extensions.ST_SnapToGrid(gl.exact_point::extensions.geometry, %s)
                    ) AS cell_lat,
                    extensions.ST_X(
                        extensions.ST_SnapToGrid(gl.exact_point::extensions.geometry, %s)
                    ) AS cell_lng,
                    COUNT(*)::int AS cell_count
                FROM app.grievances g
                JOIN app.grievance_locations gl ON gl.grievance_id = g.id
                WHERE g.citizen_user_id = %s
                  AND g.is_sensitive = false
                  AND g.identity_hiding = false
                  AND gl.location_source IN (
                  'BROWSER_GPS_CONFIRMED',
                  'GEOCODED_SEARCH_CONFIRMED',
                  'MANUAL_MAP_PIN_CONFIRMED'
              )
                  AND gl.exact_point IS NOT NULL
                  AND gl.confirmed_by_citizen_at IS NOT NULL
                  AND g.category_id = %s
                GROUP BY 1, 2
                ORDER BY cell_count DESC;
                """,
                (grid_size, grid_size, citizen.user_id, clean_category),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT
                    extensions.ST_Y(
                        extensions.ST_SnapToGrid(gl.exact_point::extensions.geometry, %s)
                    ) AS cell_lat,
                    extensions.ST_X(
                        extensions.ST_SnapToGrid(gl.exact_point::extensions.geometry, %s)
                    ) AS cell_lng,
                    COUNT(*)::int AS cell_count
                FROM app.grievances g
                JOIN app.grievance_locations gl ON gl.grievance_id = g.id
                WHERE g.citizen_user_id = %s
                  AND g.is_sensitive = false
                  AND g.identity_hiding = false
                  AND gl.location_source IN (
                  'BROWSER_GPS_CONFIRMED',
                  'GEOCODED_SEARCH_CONFIRMED',
                  'MANUAL_MAP_PIN_CONFIRMED'
              )
                  AND gl.exact_point IS NOT NULL
                  AND gl.confirmed_by_citizen_at IS NOT NULL
                GROUP BY 1, 2
                ORDER BY cell_count DESC;
                """,
                (grid_size, grid_size, citizen.user_id),
            ).fetchall()

    total_eligible = sum(int(r[2]) for r in rows)
    kept_rows = [r for r in rows if int(r[2]) >= min_threshold]
    suppressed_records = sum(int(r[2]) for r in rows if int(r[2]) < min_threshold)
    max_cell_count = max((int(r[2]) for r in kept_rows), default=0)

    cells = [
        HeatmapCellItem(
            cell_lat=round(float(r[0]), 6),
            cell_lng=round(float(r[1]), 6),
            count=int(r[2]),
            intensity=round(int(r[2]) / max_cell_count, 3) if max_cell_count > 0 else 0.0,
        )
        for r in kept_rows
        if r[0] is not None and r[1] is not None
    ]

    return CitizenHeatmapResponse(
        available=True,
        unavailable_reason=None,
        scope="citizen_own",
        grid_size_deg=grid_size,
        min_cell_threshold=min_threshold,
        total_eligible_records=total_eligible,
        suppressed_records=suppressed_records,
        max_cell_count=max_cell_count,
        cells=cells,
        shared_heatmap_available=False,
        shared_heatmap_unavailable_reason="CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED",
    )


def _validate_radius_search_params(
    *,
    latitude: float,
    longitude: float,
    radius_metres: int,
    page: int,
    page_size: int,
) -> tuple[float, float, int, int, int]:
    """Validate WGS84 coordinates, allowed preset radii, and pagination limits."""
    if not math.isfinite(latitude) or latitude < -90.0 or latitude > 90.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Latitude must be a finite WGS84 number between -90 and 90.",
        )
    if not math.isfinite(longitude) or longitude < -180.0 or longitude > 180.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Longitude must be a finite WGS84 number between -180 and 180.",
        )
    if radius_metres not in ALLOWED_RADIUS_SEARCH_PRESETS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Search radius must be one of the approved presets: "
                "250, 500, 1000, 2000, or 5000 metres."
            ),
        )
    if page < 1 or page > 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Page must be between 1 and 100.",
        )
    if page_size < 1 or page_size > 50:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Page size must be between 1 and 50.",
        )
    return round(float(latitude), 6), round(float(longitude), 6), radius_metres, page, page_size


def search_citizen_grievances_within_radius(
    citizen: AuthenticatedCitizen,
    settings: Settings,
    *,
    latitude: float,
    longitude: float,
    radius_metres: int = 1000,
    page: int = 1,
    page_size: int = 20,
    open_rls_tx: Any = open_rls_transaction,
) -> RadiusSearchResponse:
    """Search authenticated citizen's own non-sensitive confirmed GPS grievances within radius.

    Adapted from FixMyStreet `ST_DWithin` geography point queries and Sahana Eden's
    `get_features_in_radius` PostGIS filter pattern:
    - Uses GiST-indexed `ST_DWithin(exact_point, search_center::geography, radius_metres)`
      before computing `ST_Distance` (avoids full-table distance scans).
    - Preserves PostGIS (longitude, latitude) axis order in `ST_MakePoint`.
    - Strictly scoped to `citizen.user_id` under RLS; excludes NULL/unconfirmed coordinates,
      sensitive cases, and identity-hidden cases.
    """
    center_lat, center_lng, valid_radius, valid_page, valid_page_size = (
        _validate_radius_search_params(
            latitude=latitude,
            longitude=longitude,
            radius_metres=radius_metres,
            page=page,
            page_size=page_size,
        )
    )
    offset = (valid_page - 1) * valid_page_size

    with open_rls_tx(citizen.user_id, settings=settings) as conn:
        rows = conn.execute(
            """
            SELECT
                g.id,
                g.tracking_ref,
                g.title,
                g.category_id,
                cm.category_name,
                cm.subcategory,
                g.status,
                g.created_at,
                extensions.ST_Distance(
                    gl.exact_point,
                    extensions.ST_SetSRID(
                        extensions.ST_MakePoint(%s, %s), 4326
                    )::extensions.geography
                ) AS distance_metres,
                extensions.ST_Y(gl.exact_point::extensions.geometry) AS latitude,
                extensions.ST_X(gl.exact_point::extensions.geometry) AS longitude,
                COUNT(*) OVER()::int AS total_count
            FROM app.grievances g
            JOIN app.category_master cm ON cm.category_id = g.category_id
            JOIN app.grievance_locations gl ON gl.grievance_id = g.id
            WHERE g.citizen_user_id = %s
              AND g.is_sensitive = false
              AND g.identity_hiding = false
              AND gl.location_source IN (
                  'BROWSER_GPS_CONFIRMED',
                  'GEOCODED_SEARCH_CONFIRMED',
                  'MANUAL_MAP_PIN_CONFIRMED'
              )
              AND gl.exact_point IS NOT NULL
              AND gl.confirmed_by_citizen_at IS NOT NULL
              AND extensions.ST_DWithin(
                  gl.exact_point,
                  extensions.ST_SetSRID(
                      extensions.ST_MakePoint(%s, %s), 4326
                  )::extensions.geography,
                  %s
              )
            ORDER BY distance_metres ASC, g.created_at DESC, g.id ASC
            LIMIT %s OFFSET %s;
            """,
            (
                center_lng,
                center_lat,
                citizen.user_id,
                center_lng,
                center_lat,
                float(valid_radius),
                valid_page_size,
                offset,
            ),
        ).fetchall()

    total_count = int(rows[0][11]) if rows else 0
    items = [
        RadiusSearchGrievanceItem(
            id=row[0],
            tracking_ref=row[1],
            title=row[2],
            category_id=row[3],
            category_name=row[4],
            subcategory=row[5],
            canonical_status=row[6],
            status_label=status_to_label(row[6]),
            created_at=row[7],
            distance_metres=round(float(row[8]), 1),
            latitude=round(float(row[9]), 6),
            longitude=round(float(row[10]), 6),
        )
        for row in rows
    ]

    return RadiusSearchResponse(
        center_lat=center_lat,
        center_lng=center_lng,
        radius_metres=valid_radius,
        total_count=total_count,
        page=valid_page,
        page_size=valid_page_size,
        has_more=(offset + len(items)) < total_count,
        items=items,
    )


def _orientation(p: list[float], q: list[float], r: list[float]) -> int:
    val = (q[1] - p[1]) * (r[0] - q[0]) - (q[0] - p[0]) * (r[1] - q[1])
    if abs(val) <= 1e-12:
        return 0
    return 1 if val > 0 else 2


def _on_segment(p: list[float], q: list[float], r: list[float]) -> bool:
    return (
        min(p[0], r[0]) - 1e-12 <= q[0] <= max(p[0], r[0]) + 1e-12
        and min(p[1], r[1]) - 1e-12 <= q[1] <= max(p[1], r[1]) + 1e-12
    )


def _segments_intersect(p1: list[float], q1: list[float], p2: list[float], q2: list[float]) -> bool:
    o1 = _orientation(p1, q1, p2)
    o2 = _orientation(p1, q1, q2)
    o3 = _orientation(p2, q2, p1)
    o4 = _orientation(p2, q2, q1)

    if o1 != o2 and o3 != o4:
        return True
    if o1 == 0 and _on_segment(p1, p2, q1):
        return True
    if o2 == 0 and _on_segment(p1, q2, q1):
        return True
    if o3 == 0 and _on_segment(p2, p1, q2):
        return True
    if o4 == 0 and _on_segment(p2, q1, q2):
        return True
    return False


def _validate_polygon_for_search(ring: list[list[float]], max_vertices: int) -> tuple[str, int]:
    """Validate closed polygon vertex ceiling, non-zero area, and non-self-intersection."""
    unique_vertex_count = len(ring) - 1
    if unique_vertex_count < 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Selection polygon must have at least 3 distinct vertices.",
        )
    if len(ring) > max_vertices:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Selection polygon cannot exceed {max_vertices} vertices.",
        )

    for i in range(unique_vertex_count):
        a1, a2 = ring[i], ring[i + 1]
        for j in range(i + 1, unique_vertex_count):
            # Adjacent edges naturally share a vertex; skip those comparisons.
            if j == i + 1 or (i == 0 and j == unique_vertex_count - 1):
                continue
            b1, b2 = ring[j], ring[j + 1]
            if _segments_intersect(a1, a2, b1, b2):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Self-intersecting polygons are not allowed.",
                )

    signed_area = 0.0
    for idx in range(unique_vertex_count):
        x1, y1 = ring[idx]
        x2, y2 = ring[idx + 1]
        signed_area += x1 * y2 - x2 * y1
    if abs(signed_area) * 0.5 <= 1e-12:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Selection polygon encloses zero area.",
        )

    canonical_geojson = json.dumps(
        {"type": "Polygon", "coordinates": [ring]},
        separators=(",", ":"),
    )
    return canonical_geojson, unique_vertex_count


def search_citizen_grievances_within_area(
    citizen: AuthenticatedCitizen,
    payload: AreaSearchRequest,
    settings: Settings,
    open_rls_tx: Any = open_rls_transaction,
) -> AreaSearchResponse:
    """Search authenticated citizen's own GPS-confirmed grievances inside a temporary area shape.

    Adapted from Sahana Eden's `get_features_in_polygon` (`ST_Intersects` / WKT polygon
    validation) and FixMyStreet's viewport/bounding queries:
    - Uses GiST-compatible `ST_Covers(..., exact_point)` on `geography(Point, 4326)`
      so points inside or on the boundary match cleanly without full-table scans.
    - Enforces configurable max vertices and max selection area (`km^2`).
    - Temporary shape only: never mutates `app.jurisdictions` or persisted grievance routes.
    """
    max_vertices = max(4, settings.area_search_max_vertices)
    max_area_sq_km = max(0.1, settings.area_search_max_area_sq_km)
    ring = payload.geometry.coordinates[0]
    canonical_geojson, vertex_count = _validate_polygon_for_search(ring, max_vertices)
    offset = (payload.page - 1) * payload.page_size

    with open_rls_tx(citizen.user_id, settings=settings) as conn:
        geom_check = conn.execute(
            """
            SELECT
                extensions.ST_IsValid(geom),
                extensions.ST_Area(geom::extensions.geography) / 1000000.0
            FROM (
                SELECT extensions.ST_SetSRID(
                    extensions.ST_GeomFromGeoJSON(%s), 4326
                ) AS geom
            ) AS parsed;
            """,
            (canonical_geojson,),
        ).fetchone()

        if geom_check is None or not bool(geom_check[0]):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Selection geometry is invalid or self-intersecting.",
            )
        area_sq_km = float(geom_check[1] or 0.0)
        if not math.isfinite(area_sq_km) or area_sq_km <= 0.0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Selection geometry must enclose a positive geographical area.",
            )
        if area_sq_km > max_area_sq_km:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Selected area ({area_sq_km:.1f} sq km) exceeds the maximum allowed "
                    f"{max_area_sq_km:.0f} sq km limit."
                ),
            )

        rows = conn.execute(
            """
            SELECT
                g.id,
                g.tracking_ref,
                g.title,
                g.category_id,
                cm.category_name,
                cm.subcategory,
                g.status,
                g.created_at,
                extensions.ST_Y(gl.exact_point::extensions.geometry) AS latitude,
                extensions.ST_X(gl.exact_point::extensions.geometry) AS longitude,
                COUNT(*) OVER()::int AS total_count
            FROM app.grievances g
            JOIN app.category_master cm ON cm.category_id = g.category_id
            JOIN app.grievance_locations gl ON gl.grievance_id = g.id
            WHERE g.citizen_user_id = %s
              AND g.is_sensitive = false
              AND g.identity_hiding = false
              AND gl.location_source IN (
                  'BROWSER_GPS_CONFIRMED',
                  'GEOCODED_SEARCH_CONFIRMED',
                  'MANUAL_MAP_PIN_CONFIRMED'
              )
              AND gl.exact_point IS NOT NULL
              AND gl.confirmed_by_citizen_at IS NOT NULL
              AND extensions.ST_Covers(
                  extensions.ST_SetSRID(
                      extensions.ST_GeomFromGeoJSON(%s), 4326
                  )::extensions.geography,
                  gl.exact_point
              )
            ORDER BY g.created_at DESC, g.id ASC
            LIMIT %s OFFSET %s;
            """,
            (
                citizen.user_id,
                canonical_geojson,
                payload.page_size,
                offset,
            ),
        ).fetchall()

    total_count = int(rows[0][10]) if rows else 0
    items = [
        AreaSearchGrievanceItem(
            id=row[0],
            tracking_ref=row[1],
            title=row[2],
            category_id=row[3],
            category_name=row[4],
            subcategory=row[5],
            canonical_status=row[6],
            status_label=status_to_label(row[6]),
            created_at=row[7],
            latitude=round(float(row[8]), 6),
            longitude=round(float(row[9]), 6),
        )
        for row in rows
    ]

    return AreaSearchResponse(
        shape_kind=payload.shape_kind,
        vertex_count=vertex_count,
        area_sq_km=round(area_sq_km, 3),
        total_count=total_count,
        page=payload.page,
        page_size=payload.page_size,
        has_more=(offset + len(items)) < total_count,
        items=items,
    )
