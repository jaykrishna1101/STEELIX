"""Transactional PostgreSQL data-access services for LokSuno citizen API."""

from __future__ import annotations

import uuid

import psycopg.errors
from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.audit.schemas import AuditEventInput
from app.features.audit.service import record_audit_event
from app.schemas.citizen import (
    AreaSearchRequest,
    AreaSearchResponse,
    CategoryMasterItem,
    CitizenDepartmentHandoffItem,
    CitizenHeatmapResponse,
    CitizenMapLayersResponse,
    CitizenOutstandingWorkItem,
    CitizenOutstandingWorkResponse,
    CitizenProfileResponse,
    CreateGrievanceRequest,
    GrievanceAttachmentItem,
    GrievanceDetailResponse,
    GrievanceFilterGroup,
    GrievanceListItem,
    GrievanceListResponse,
    GrievanceLocationDetail,
    GrievanceStatusHistoryItem,
    GrievanceSummaryCounts,
    JurisdictionItem,
    RadiusSearchResponse,
    UpdateCitizenProfileRequest,
    status_to_filter_group,
    status_to_label,
)
from app.services.citizen_geo_service import (
    get_citizen_heatmap as _geo_get_citizen_heatmap,
)
from app.services.citizen_geo_service import (
    get_citizen_map_layers as _geo_get_citizen_map_layers,
)
from app.services.citizen_geo_service import (
    search_citizen_grievances_within_area as _geo_search_area,
)
from app.services.citizen_geo_service import (
    search_citizen_grievances_within_radius as _geo_search_radius,
)
from app.services.grievance_intake_service import create_manual_grievance_idempotent

_DEFAULT_TZ = "Asia/Kolkata"


def _build_citizen_profile_response(
    citizen: AuthenticatedCitizen,
    row: tuple[object, ...] | None,
    settings: Settings,
    *,
    home_taluka_name: str | None = None,
) -> CitizenProfileResponse:
    if row is None:
        return CitizenProfileResponse(
            id=citizen.user_id,
            email=citizen.email,
            display_name=None,
            preferred_language="en",
            profile_complete=False,
            home_district_name=settings.deployment_district_name,
            home_state_name=settings.deployment_state_name,
        )

    display_name = (
        row[1] if isinstance(row[1], str) else (str(row[1]) if row[1] is not None else None)
    )
    resolved_taluka = str(row[9]) if len(row) > 9 and row[9] is not None else home_taluka_name
    return CitizenProfileResponse(
        id=row[0],  # type: ignore[arg-type]
        email=citizen.email,
        display_name=display_name,
        preferred_language=row[2],  # type: ignore[arg-type]
        profile_complete=bool(display_name and display_name.strip()),
        contact_phone=row[5] if len(row) > 5 else None,  # type: ignore[arg-type]
        home_jurisdiction_id=row[6] if len(row) > 6 else None,  # type: ignore[arg-type]
        home_taluka_name=resolved_taluka,
        home_locality=row[7] if len(row) > 7 else None,  # type: ignore[arg-type]
        home_postal_code=row[8] if len(row) > 8 else None,  # type: ignore[arg-type]
        home_district_name=settings.deployment_district_name,
        home_state_name=settings.deployment_state_name,
        created_at=row[3],  # type: ignore[arg-type]
        updated_at=row[4],  # type: ignore[arg-type]
    )


def get_citizen_profile(
    citizen: AuthenticatedCitizen,
    settings: Settings,
) -> CitizenProfileResponse:
    """Return current authenticated citizen profile strictly via RLS."""
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        try:
            row = conn.execute(
                """
                SELECT
                    p.id,
                    p.display_name,
                    p.preferred_language,
                    p.created_at,
                    p.updated_at,
                    p.contact_phone,
                    p.home_jurisdiction_id,
                    p.home_locality,
                    p.home_postal_code,
                    j.name AS home_taluka_name
                FROM app.user_profiles p
                LEFT JOIN app.jurisdictions j ON j.id = p.home_jurisdiction_id
                WHERE p.id = %s;
                """,
                (citizen.user_id,),
            ).fetchone()
        except psycopg.errors.UndefinedColumn:
            row = conn.execute(
                """
                SELECT id, display_name, preferred_language, created_at, updated_at
                FROM app.user_profiles
                WHERE id = %s;
                """,
                (citizen.user_id,),
            ).fetchone()

    return _build_citizen_profile_response(citizen, row, settings)


def upsert_citizen_profile(
    citizen: AuthenticatedCitizen,
    payload: UpdateCitizenProfileRequest,
    settings: Settings,
) -> CitizenProfileResponse:
    """Create or update permitted profile fields for the authenticated citizen only."""
    fields_set = payload.model_fields_set
    apply_phone = "contact_phone" in fields_set
    apply_jurisdiction = "home_jurisdiction_id" in fields_set
    apply_locality = "home_locality" in fields_set
    apply_postal = "home_postal_code" in fields_set
    writes_extended_values = any(
        (
            apply_phone and payload.contact_phone is not None,
            apply_jurisdiction and payload.home_jurisdiction_id is not None,
            apply_locality and payload.home_locality is not None,
            apply_postal and payload.home_postal_code is not None,
        )
    )

    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        home_taluka_name: str | None = None
        if apply_jurisdiction and payload.home_jurisdiction_id is not None:
            jur_row = conn.execute(
                """
                SELECT id, name
                FROM app.jurisdictions
                WHERE id = %s AND active = true AND jurisdiction_level = 'TALUKA';
                """,
                (payload.home_jurisdiction_id,),
            ).fetchone()
            if jur_row is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Selected home taluka jurisdiction is invalid or inactive.",
                )
            home_taluka_name = str(jur_row[1])

        try:
            row = conn.execute(
                """
                INSERT INTO app.user_profiles (
                    id,
                    display_name,
                    preferred_language,
                    contact_phone,
                    home_jurisdiction_id,
                    home_locality,
                    home_postal_code
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE
                SET display_name = EXCLUDED.display_name,
                    preferred_language = EXCLUDED.preferred_language,
                    contact_phone = CASE
                        WHEN %s THEN EXCLUDED.contact_phone
                        ELSE app.user_profiles.contact_phone
                    END,
                    home_jurisdiction_id = CASE
                        WHEN %s THEN EXCLUDED.home_jurisdiction_id
                        ELSE app.user_profiles.home_jurisdiction_id
                    END,
                    home_locality = CASE
                        WHEN %s THEN EXCLUDED.home_locality
                        ELSE app.user_profiles.home_locality
                    END,
                    home_postal_code = CASE
                        WHEN %s THEN EXCLUDED.home_postal_code
                        ELSE app.user_profiles.home_postal_code
                    END,
                    updated_at = now()
                RETURNING
                    id,
                    display_name,
                    preferred_language,
                    created_at,
                    updated_at,
                    contact_phone,
                    home_jurisdiction_id,
                    home_locality,
                    home_postal_code;
                """,
                (
                    citizen.user_id,
                    payload.display_name,
                    payload.preferred_language,
                    payload.contact_phone if apply_phone else None,
                    payload.home_jurisdiction_id if apply_jurisdiction else None,
                    payload.home_locality if apply_locality else None,
                    payload.home_postal_code if apply_postal else None,
                    apply_phone,
                    apply_jurisdiction,
                    apply_locality,
                    apply_postal,
                ),
            ).fetchone()
            if home_taluka_name is None and row is not None and len(row) > 6 and row[6] is not None:
                jur_lookup = conn.execute(
                    "SELECT name FROM app.jurisdictions WHERE id = %s;",
                    (row[6],),
                ).fetchone()
                if jur_lookup is not None:
                    home_taluka_name = str(jur_lookup[0])
        except (psycopg.errors.UndefinedColumn, psycopg.errors.InsufficientPrivilege) as exc:
            if writes_extended_values:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Database schema for extended citizen profile fields is not available.",
                ) from exc
            row = conn.execute(
                """
                INSERT INTO app.user_profiles (id, display_name, preferred_language)
                VALUES (%s, %s, %s)
                ON CONFLICT (id) DO UPDATE
                SET display_name = EXCLUDED.display_name,
                    preferred_language = EXCLUDED.preferred_language,
                    updated_at = now()
                RETURNING id, display_name, preferred_language, created_at, updated_at;
                """,
                (citizen.user_id, payload.display_name, payload.preferred_language),
            ).fetchone()

        assert row is not None
        record_audit_event(
            conn,
            AuditEventInput(
                grievance_id=None,
                actor_user_id=citizen.user_id,
                actor_kind="citizen",
                action="CITIZEN_PROFILE_UPDATED",
                target_table="app.user_profiles",
                target_id=str(citizen.user_id),
                outcome="SUCCEEDED",
                safe_metadata={
                    "preferred_language": payload.preferred_language,
                    "has_contact_phone": bool(row[5]) if len(row) > 5 else False,
                    "has_home_jurisdiction": bool(row[6]) if len(row) > 6 else False,
                },
            ),
            allow_unprovisioned_fallback=True,
        )

    return _build_citizen_profile_response(
        citizen, row, settings, home_taluka_name=home_taluka_name
    )


def list_categories(
    citizen: AuthenticatedCitizen,
    settings: Settings,
) -> list[CategoryMasterItem]:
    """Load approved categories and read-only department mappings from PostgreSQL."""
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        rows = conn.execute(
            """
            SELECT
                cm.category_id,
                cm.category_name,
                cm.subcategory,
                d.id,
                d.source_department_id,
                d.department_name,
                cm.sla_days,
                cm.default_priority,
                cm.sensitive,
                cm.identity_hiding
            FROM app.category_master cm
            JOIN app.departments d ON d.id = cm.responsible_department_id
            ORDER BY cm.category_id ASC;
            """
        ).fetchall()

    return [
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
        for r in rows
    ]


def list_taluka_jurisdictions(
    citizen: AuthenticatedCitizen,
    settings: Settings,
) -> list[JurisdictionItem]:
    """Load approved TALUKA-level jurisdictions from PostgreSQL."""
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        rows = conn.execute(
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

    return [
        JurisdictionItem(
            id=r[0],
            jurisdiction_code=r[1],
            name=r[2],
            jurisdiction_level=r[3],
        )
        for r in rows
    ]


def create_manual_grievance(
    citizen: AuthenticatedCitizen,
    payload: CreateGrievanceRequest,
    settings: Settings,
) -> GrievanceDetailResponse:
    """Create grievance, private details, locality record, and initial status atomically."""
    detail, _created = create_manual_grievance_idempotent(
        citizen,
        payload,
        settings,
        conn_factory=open_rls_transaction,
    )
    return detail


def list_citizen_grievances(
    citizen: AuthenticatedCitizen,
    status_filter: GrievanceFilterGroup,
    settings: Settings,
) -> GrievanceListResponse:
    """List grievances belonging only to the signed-in citizen with live database counts."""
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        rows = conn.execute(
            """
            SELECT
                g.id,
                g.tracking_ref,
                g.title,
                g.category_id,
                cm.category_name,
                cm.subcategory,
                d.department_name,
                COALESCE(g.broad_taluka, j.name, '') AS taluka_name,
                COALESCE(g.broad_locality, '') AS locality,
                g.status,
                g.is_sensitive,
                cm.sla_days,
                g.sla_due_at,
                g.created_at,
                g.updated_at
            FROM app.grievances g
            JOIN app.category_master cm ON cm.category_id = g.category_id
            JOIN app.departments d ON d.id = g.department_id
            LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
            WHERE g.citizen_user_id = %s
            ORDER BY g.created_at DESC;
            """,
            (citizen.user_id,),
        ).fetchall()

    counts_map = {"under_review": 0, "in_progress": 0, "resolved": 0, "closed": 0}
    all_items: list[GrievanceListItem] = []

    for r in rows:
        canonical = str(r[9])
        group = status_to_filter_group(canonical)
        counts_map[group] += 1
        item = GrievanceListItem(
            id=r[0],
            tracking_ref=r[1],
            title=r[2],
            category_id=r[3],
            category_name=r[4],
            subcategory=r[5],
            department_name=r[6],
            taluka_name=r[7],
            locality=r[8],
            canonical_status=canonical,
            status_label=status_to_label(canonical),
            status_group=group,
            is_sensitive=r[10],
            sla_days=r[11],
            sla_due_at=r[12],
            created_at=r[13],
            updated_at=r[14],
        )
        if status_filter == "all" or item.status_group == status_filter:
            all_items.append(item)

    return GrievanceListResponse(
        counts=GrievanceSummaryCounts(
            total=len(rows),
            under_review=counts_map["under_review"],
            in_progress=counts_map["in_progress"],
            resolved=counts_map["resolved"],
            closed=counts_map["closed"],
        ),
        items=all_items,
    )


def get_citizen_grievance_detail(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
) -> GrievanceDetailResponse:
    """Fetch a single citizen-owned grievance by UUID or tracking_ref with status history."""
    lookup = ref_or_id.strip()
    try:
        parsed_uuid: uuid.UUID | None = uuid.UUID(lookup)
    except ValueError:
        parsed_uuid = None

    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        if parsed_uuid is not None:
            try:
                row = conn.execute(
                    """
                    SELECT
                        g.id,
                        g.tracking_ref,
                        g.title,
                        COALESCE(pd.raw_complaint_text, g.public_summary) AS full_description,
                        g.category_id,
                        cm.category_name,
                        cm.subcategory,
                        d.department_name,
                        COALESCE(g.broad_taluka, j.name, '') AS taluka_name,
                        COALESCE(g.broad_locality, '') AS locality,
                        g.status,
                        g.priority,
                        g.is_sensitive,
                        g.identity_hiding,
                        cm.sla_days,
                        g.sla_due_at,
                        g.created_at,
                        g.updated_at,
                        g.incident_date,
                        g.incident_duration,
                        g.reference_number,
                        g.desired_outcome
                    FROM app.grievances g
                    JOIN app.category_master cm ON cm.category_id = g.category_id
                    JOIN app.departments d ON d.id = g.department_id
                    LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
                    LEFT JOIN app.grievance_private_details pd ON pd.grievance_id = g.id
                    WHERE g.id = %s AND g.citizen_user_id = %s;
                    """,
                    (parsed_uuid, citizen.user_id),
                ).fetchone()
            except psycopg.errors.UndefinedColumn:
                row = conn.execute(
                    """
                    SELECT
                        g.id,
                        g.tracking_ref,
                        g.title,
                        COALESCE(pd.raw_complaint_text, g.public_summary) AS full_description,
                        g.category_id,
                        cm.category_name,
                        cm.subcategory,
                        d.department_name,
                        COALESCE(g.broad_taluka, j.name, '') AS taluka_name,
                        COALESCE(g.broad_locality, '') AS locality,
                        g.status,
                        g.priority,
                        g.is_sensitive,
                        g.identity_hiding,
                        cm.sla_days,
                        g.sla_due_at,
                        g.created_at,
                        g.updated_at
                    FROM app.grievances g
                    JOIN app.category_master cm ON cm.category_id = g.category_id
                    JOIN app.departments d ON d.id = g.department_id
                    LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
                    LEFT JOIN app.grievance_private_details pd ON pd.grievance_id = g.id
                    WHERE g.id = %s AND g.citizen_user_id = %s;
                    """,
                    (parsed_uuid, citizen.user_id),
                ).fetchone()
        else:
            try:
                row = conn.execute(
                    """
                    SELECT
                        g.id,
                        g.tracking_ref,
                        g.title,
                        COALESCE(pd.raw_complaint_text, g.public_summary) AS full_description,
                        g.category_id,
                        cm.category_name,
                        cm.subcategory,
                        d.department_name,
                        COALESCE(g.broad_taluka, j.name, '') AS taluka_name,
                        COALESCE(g.broad_locality, '') AS locality,
                        g.status,
                        g.priority,
                        g.is_sensitive,
                        g.identity_hiding,
                        cm.sla_days,
                        g.sla_due_at,
                        g.created_at,
                        g.updated_at,
                        g.incident_date,
                        g.incident_duration,
                        g.reference_number,
                        g.desired_outcome
                    FROM app.grievances g
                    JOIN app.category_master cm ON cm.category_id = g.category_id
                    JOIN app.departments d ON d.id = g.department_id
                    LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
                    LEFT JOIN app.grievance_private_details pd ON pd.grievance_id = g.id
                    WHERE g.tracking_ref = %s AND g.citizen_user_id = %s;
                    """,
                    (lookup, citizen.user_id),
                ).fetchone()
            except psycopg.errors.UndefinedColumn:
                row = conn.execute(
                    """
                    SELECT
                        g.id,
                        g.tracking_ref,
                        g.title,
                        COALESCE(pd.raw_complaint_text, g.public_summary) AS full_description,
                        g.category_id,
                        cm.category_name,
                        cm.subcategory,
                        d.department_name,
                        COALESCE(g.broad_taluka, j.name, '') AS taluka_name,
                        COALESCE(g.broad_locality, '') AS locality,
                        g.status,
                        g.priority,
                        g.is_sensitive,
                        g.identity_hiding,
                        cm.sla_days,
                        g.sla_due_at,
                        g.created_at,
                        g.updated_at
                    FROM app.grievances g
                    JOIN app.category_master cm ON cm.category_id = g.category_id
                    JOIN app.departments d ON d.id = g.department_id
                    LEFT JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
                    LEFT JOIN app.grievance_private_details pd ON pd.grievance_id = g.id
                    WHERE g.tracking_ref = %s AND g.citizen_user_id = %s;
                    """,
                    (lookup, citizen.user_id),
                ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found.",
            )

        grievance_id = row[0]
        hist_rows = conn.execute(
            """
            SELECT id, from_status, to_status, actor_kind, reason_code, safe_note, created_at
            FROM app.grievance_status_history
            WHERE grievance_id = %s
            ORDER BY created_at ASC;
            """,
            (grievance_id,),
        ).fetchall()

        attachment_rows = conn.execute(
            """
            SELECT
                id,
                grievance_id,
                original_filename,
                COALESCE(verified_mime_type, declared_mime_type),
                file_size_bytes,
                sha256,
                scan_status,
                visibility,
                created_at
            FROM app.grievance_attachments
            WHERE grievance_id = %s AND deleted_at IS NULL
            ORDER BY created_at ASC;
            """,
            (grievance_id,),
        ).fetchall()

        loc_row = conn.execute(
            """
            SELECT
                location_source,
                CASE
                    WHEN exact_point IS NOT NULL
                        THEN extensions.ST_Y(exact_point::extensions.geometry)
                    ELSE NULL
                END AS latitude,
                CASE
                    WHEN exact_point IS NOT NULL
                        THEN extensions.ST_X(exact_point::extensions.geometry)
                    ELSE NULL
                END AS longitude,
                accuracy_metres,
                captured_at,
                confirmed_by_citizen_at
            FROM app.grievance_locations
            WHERE grievance_id = %s;
            """,
            (grievance_id,),
        ).fetchone()

    location_detail = (
        GrievanceLocationDetail(
            location_source=loc_row[0],
            latitude=round(float(loc_row[1]), 6) if loc_row[1] is not None else None,
            longitude=round(float(loc_row[2]), 6) if loc_row[2] is not None else None,
            accuracy_metres=loc_row[3],
            captured_at=loc_row[4],
            confirmed_by_citizen_at=loc_row[5],
        )
        if loc_row is not None
        else None
    )

    return GrievanceDetailResponse(
        id=row[0],
        tracking_ref=row[1],
        title=row[2],
        description=row[3],
        category_id=row[4],
        category_name=row[5],
        subcategory=row[6],
        department_name=row[7],
        taluka_name=row[8],
        locality=row[9],
        canonical_status=row[10],
        status_label=status_to_label(row[10]),
        priority=row[11],
        is_sensitive=row[12],
        identity_hiding=row[13],
        sla_days=row[14],
        sla_due_at=row[15],
        created_at=row[16],
        updated_at=row[17],
        status_history=[
            GrievanceStatusHistoryItem(
                id=h[0],
                from_status=h[1],
                to_status=h[2],
                to_status_label=status_to_label(h[2]),
                actor_kind=h[3],
                reason_code=h[4],
                safe_note=h[5],
                created_at=h[6],
            )
            for h in hist_rows
        ],
        attachments=[
            GrievanceAttachmentItem(
                id=a[0],
                grievance_id=a[1],
                original_filename=a[2],
                verified_mime_type=str(a[3]),
                file_size_bytes=int(a[4]),
                sha256=a[5],
                scan_status=a[6],
                visibility=a[7],
                exif_stripped=str(a[3]).startswith("image/"),
                created_at=a[8],
            )
            for a in attachment_rows
        ],
        location=location_detail,
        incident_date=row[18] if len(row) > 18 else None,
        incident_duration=row[19] if len(row) > 19 else None,
        reference_number=row[20] if len(row) > 20 else None,
        desired_outcome=row[21] if len(row) > 21 else None,
    )


def get_citizen_map_layers(
    citizen: AuthenticatedCitizen,
    settings: Settings,
) -> CitizenMapLayersResponse:
    return _geo_get_citizen_map_layers(citizen, settings, open_rls_tx=open_rls_transaction)


def get_citizen_heatmap(
    citizen: AuthenticatedCitizen,
    settings: Settings,
    category_id: str | None = None,
    zoom: int | None = None,
) -> CitizenHeatmapResponse:
    return _geo_get_citizen_heatmap(
        citizen,
        settings,
        category_id=category_id,
        zoom=zoom,
        open_rls_tx=open_rls_transaction,
    )


def search_citizen_grievances_within_radius(
    citizen: AuthenticatedCitizen,
    settings: Settings,
    *,
    latitude: float,
    longitude: float,
    radius_metres: int = 1000,
    page: int = 1,
    page_size: int = 20,
) -> RadiusSearchResponse:
    return _geo_search_radius(
        citizen,
        settings,
        latitude=latitude,
        longitude=longitude,
        radius_metres=radius_metres,
        page=page,
        page_size=page_size,
        open_rls_tx=open_rls_transaction,
    )


def search_citizen_grievances_within_area(
    citizen: AuthenticatedCitizen,
    settings: Settings,
    payload: AreaSearchRequest,
) -> AreaSearchResponse:
    return _geo_search_area(citizen, settings, payload, open_rls_tx=open_rls_transaction)


def _map_work_item_status(raw_status: str) -> str:
    upper = raw_status.strip().upper()
    if upper in {"HANDLED", "COMPLETED", "DONE"}:
        return "completed"
    if upper in {"RUNNING", "ACKNOWLEDGED_BY_STAFF", "IN_PROGRESS"}:
        return "in_progress"
    if upper in {"WAITING_FOR_REVIEW", "PENDING_APPROVAL"}:
        return "awaiting_review"
    if upper in {"BLOCKED_EMPLOYEE_UNAVAILABLE", "FAILED", "BLOCKED"}:
        return "blocked"
    return "pending"


def get_my_grievance_outstanding_work(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
) -> CitizenOutstandingWorkResponse:
    """Return citizen-safe department ownership, outstanding work items, and closure status."""
    clean_ref = ref_or_id.strip()
    is_uuid = False
    try:
        parsed_id = uuid.UUID(clean_ref)
        is_uuid = True
    except ValueError:
        parsed_id = None

    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        if is_uuid and parsed_id is not None:
            g_row = conn.execute(
                """
                SELECT g.id, g.tracking_ref, g.canonical_status, g.assigned_officer_id,
                       d.department_name, g.updated_at
                FROM app.grievances g
                JOIN app.departments d ON d.id = g.department_id
                WHERE g.citizen_user_id = %s AND g.id = %s
                LIMIT 1;
                """,
                (citizen.user_id, parsed_id),
            ).fetchone()
        else:
            g_row = conn.execute(
                """
                SELECT g.id, g.tracking_ref, g.canonical_status, g.assigned_officer_id,
                       d.department_name, g.updated_at
                FROM app.grievances g
                JOIN app.departments d ON d.id = g.department_id
                WHERE g.citizen_user_id = %s AND g.tracking_ref = %s
                LIMIT 1;
                """,
                (citizen.user_id, clean_ref),
            ).fetchone()

        if g_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found.",
            )

        grievance_id, tracking_ref, canonical_status, assigned_officer_id, dept_name, updated_at = (
            g_row
        )
        canonical_status_str = str(canonical_status)
        dept_name_str = str(dept_name)

        history_rows = conn.execute(
            """
            SELECT COALESCE(d.department_name, %s) AS dept_name,
                   h.new_status,
                   h.changed_at
            FROM app.grievance_status_history h
            LEFT JOIN app.departments d ON d.id = h.department_id
            WHERE h.grievance_id = %s
            ORDER BY h.changed_at ASC;
            """,
            (dept_name_str, grievance_id),
        ).fetchall()

        handoffs = [
            CitizenDepartmentHandoffItem(
                department_name=str(hr[0]),
                canonical_status=str(hr[1]),
                status_label=status_to_label(str(hr[1])),
                changed_at=hr[2],
            )
            for hr in history_rows
        ]

        outstanding_items: list[CitizenOutstandingWorkItem] = []
        try:
            wi_rows = conn.execute(
                """
                SELECT wi.id, d.department_name, wi.status, wi.priority, wi.updated_at
                FROM app.department_ai_work_items wi
                JOIN app.departments d ON d.id = wi.department_id
                WHERE wi.grievance_id = %s
                ORDER BY wi.created_at ASC;
                """,
                (grievance_id,),
            ).fetchall()
            for wi in wi_rows:
                mapped_st = _map_work_item_status(str(wi[2]))
                outstanding_items.append(
                    CitizenOutstandingWorkItem(
                        item_id=str(wi[0]),
                        department_name=str(wi[1]),
                        work_summary=(
                            f"Department coordination task ({str(wi[1])}) — "
                            f"{mapped_st.replace('_', ' ')}"
                        ),
                        status=mapped_st,  # type: ignore[arg-type]
                        priority=str(wi[3]) if wi[3] is not None else None,
                        updated_at=wi[4],
                    )
                )
        except psycopg.errors.UndefinedTable:
            pass

        if not outstanding_items:
            primary_st = (
                "completed"
                if canonical_status_str in {"RESOLVED", "CLOSED"}
                else ("in_progress" if assigned_officer_id is not None else "pending")
            )
            outstanding_items.append(
                CitizenOutstandingWorkItem(
                    item_id=f"primary-{grievance_id}",
                    department_name=dept_name_str,
                    work_summary=(
                        f"Primary resolution by {dept_name_str}"
                        if primary_st != "pending"
                        else f"Awaiting officer assignment in {dept_name_str}"
                    ),
                    status=primary_st,  # type: ignore[arg-type]
                    updated_at=updated_at,
                )
            )

        res_evidence_count = 0
        disp_evidence_count = 0
        try:
            ev_rows = conn.execute(
                """
                SELECT evidence_stage, COUNT(*)
                FROM app.grievance_lifecycle_evidence
                WHERE grievance_id = %s
                GROUP BY evidence_stage;
                """,
                (grievance_id,),
            ).fetchall()
            for stage_val, cnt in ev_rows:
                if str(stage_val) == "officer_resolution":
                    res_evidence_count = int(cnt)
                elif str(stage_val) == "citizen_dispute":
                    disp_evidence_count = int(cnt)
        except psycopg.errors.UndefinedTable:
            pass

        open_disputes_count = 0
        try:
            disp_row = conn.execute(
                """
                SELECT COUNT(*)
                FROM app.grievance_disputes
                WHERE grievance_id = %s AND dispute_status IN ('OPEN', 'UNDER_REVIEW');
                """,
                (grievance_id,),
            ).fetchone()
            if disp_row:
                open_disputes_count = int(disp_row[0])
        except psycopg.errors.UndefinedTable:
            pass

        if open_disputes_count > 0 or canonical_status_str == "REOPENED":
            ownership_status = "disputed_under_review"
        elif canonical_status_str == "RESOLVED":
            ownership_status = "resolved_pending_confirmation"
        elif canonical_status_str == "CLOSED":
            ownership_status = "closed"
        elif assigned_officer_id is not None:
            ownership_status = "assigned"
        else:
            ownership_status = "pending_assignment"

        closure_disputable = canonical_status_str in {"RESOLVED", "CLOSED"}
        pending_count = sum(1 for item in outstanding_items if item.status != "completed")

        if ownership_status == "disputed_under_review":
            summary_message = (
                f"Closure is under official review ({open_disputes_count} open dispute(s)) "
                f"with {dept_name_str}."
            )
        elif ownership_status == "resolved_pending_confirmation":
            summary_message = (
                f"{dept_name_str} marked this grievance resolved ({res_evidence_count} completion "
                "evidence item(s)). Review the proof and confirm or dispute closure."
            )
        elif pending_count > 0:
            summary_message = (
                f"{pending_count} department work item(s) still outstanding under {dept_name_str}."
            )
        else:
            summary_message = f"All recorded work items under {dept_name_str} are complete."

        return CitizenOutstandingWorkResponse(
            grievance_id=grievance_id,
            tracking_ref=str(tracking_ref),
            current_status=canonical_status_str,
            status_label=status_to_label(canonical_status_str),
            current_department_name=dept_name_str,
            ownership_status=ownership_status,  # type: ignore[arg-type]
            closure_disputable=closure_disputable,
            resolution_evidence_count=res_evidence_count,
            dispute_evidence_count=disp_evidence_count,
            open_disputes_count=open_disputes_count,
            outstanding_items=outstanding_items,
            department_handoffs=handoffs,
            summary_message=summary_message,
        )
