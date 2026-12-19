"""Canonical transactional grievance intake service shared across all intake channels.

Single source of truth for:
- category_master policy enforcement (department, sensitive, identity_hiding, auto_resolution)
- calendar- & holiday-aware SLA deadline calculation (delegated to app.features.sla.service)
- sensitive public summary scrubbing & private detail isolation
- location persistence (BROWSER_GPS_CONFIRMED vs LOCALITY_FALLBACK)
- initial canonical status history (`SUBMITTED`) & immutable P1 audit event
- durable transactional Phase 3 classification workflow_jobs enqueue
- caller idempotency (`app.grievance_intake_idempotency`)
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

import psycopg
from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.audit.schemas import AuditEventInput
from app.features.audit.service import record_audit_event
from app.features.sla.service import compute_intake_sla
from app.schemas.citizen import (
    CreateGrievanceRequest,
    GrievanceDetailResponse,
    GrievanceLocationDetail,
    GrievanceStatusHistoryItem,
    status_to_label,
)

ConnFactory = Callable[..., AbstractContextManager[psycopg.Connection[Any]]]


@dataclass(frozen=True)
class CategoryPolicySnapshot:
    """Authoritative category policy loaded from app.category_master + app.departments."""

    category_id: str
    category_name: str
    subcategory: str
    department_id: uuid.UUID
    department_name: str
    is_exempt_24x7: bool
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    default_priority: str
    auto_resolution_allowed: bool


@dataclass(frozen=True)
class CreatedGrievanceRecord:
    """Result of committing a grievance inside an active DB transaction."""

    grievance_id: uuid.UUID
    tracking_ref: str
    version: int
    created_at: datetime
    updated_at: datetime
    sla_days: int
    sla_due_at: datetime
    critical_ack_due_at: datetime | None
    sla_calendar_version: str
    priority: str
    is_sensitive: bool
    identity_hiding: bool
    department_id: uuid.UUID
    department_name: str
    taluka_name: str
    category_id: str
    category_name: str
    subcategory: str
    location_detail: GrievanceLocationDetail
    status_history: list[GrievanceStatusHistoryItem]
    was_created: bool = True


def load_category_policy(
    conn: psycopg.Connection[Any],
    *,
    category_id: str,
    subcategory: str | None = None,
    jurisdiction_id: uuid.UUID | None = None,
) -> CategoryPolicySnapshot:
    """Load authoritative policy row from app.category_master + effective split overrides."""
    jur_str = str(jurisdiction_id) if jurisdiction_id else None
    cat_row = conn.execute(
        """
        SELECT
            cm.category_id,
            cm.category_name,
            cm.subcategory,
            COALESCE(ov.target_department_id, cm.responsible_department_id) AS eff_dept_id,
            d.department_name,
            d.is_exempt_24x7,
            cm.sla_days,
            cm.sensitive,
            cm.identity_hiding,
            cm.default_priority,
            cm.auto_resolution_allowed
        FROM app.category_master cm
        LEFT JOIN LATERAL (
            SELECT o.target_department_id
            FROM app.department_routing_overrides o
            WHERE o.category_id = cm.category_id
              AND o.is_active = true
              AND o.effective_from <= now()
              AND (
                  o.jurisdiction_id IS NULL
                  OR (%s::uuid IS NOT NULL AND o.jurisdiction_id = %s::uuid)
              )
            ORDER BY (o.jurisdiction_id IS NOT NULL) DESC, o.effective_from DESC
            LIMIT 1
        ) ov ON true
        JOIN app.departments d ON d.id = COALESCE(ov.target_department_id,
            cm.responsible_department_id)
        WHERE cm.category_id = %s;
        """,
        (jur_str, jur_str, category_id.strip()),
    ).fetchone()
    if cat_row is None or (subcategory is not None and cat_row[2] != subcategory):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Selected category and subcategory combination is invalid.",
        )

    return CategoryPolicySnapshot(
        category_id=str(cat_row[0]),
        category_name=str(cat_row[1]),
        subcategory=str(cat_row[2]),
        department_id=cat_row[3],
        department_name=str(cat_row[4]),
        is_exempt_24x7=bool(cat_row[5]),
        sla_days=int(cat_row[6]),
        sensitive=bool(cat_row[7]),
        identity_hiding=bool(cat_row[8]),
        default_priority=str(cat_row[9]),
        auto_resolution_allowed=bool(cat_row[10]),
    )


def manual_payload_digest(payload: CreateGrievanceRequest) -> str:
    """Compute canonical SHA-256 digest of a manual grievance payload for idempotency."""
    canonical = json.dumps(
        {
            "title": payload.title,
            "category_id": payload.category_id,
            "subcategory": payload.subcategory,
            "description": payload.description,
            "jurisdiction_id": str(payload.jurisdiction_id),
            "locality": payload.locality,
            "incident_date": (payload.incident_date.isoformat() if payload.incident_date else None),
            "incident_duration": payload.incident_duration,
            "reference_number": payload.reference_number,
            "desired_outcome": payload.desired_outcome,
            "location": (
                {
                    "latitude": payload.location.latitude,
                    "longitude": payload.location.longitude,
                    "location_source": payload.location.location_source,
                }
                if payload.location
                else None
            ),
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def create_grievance_record_in_tx(
    conn: psycopg.Connection[Any],
    *,
    citizen_user_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_kind: Literal["citizen", "officer", "supervisor", "agent", "system"],
    category: CategoryPolicySnapshot,
    jurisdiction_id: uuid.UUID | None,
    taluka_name: str | None,
    title: str,
    description: str,
    locality: str | None,
    preferred_language: str = "en",
    reporter_name: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    accuracy_metres: float | None = None,
    captured_at: datetime | None = None,
    location_source: Literal[
        "BROWSER_GPS_CONFIRMED",
        "GEOCODED_SEARCH_CONFIRMED",
        "MANUAL_MAP_PIN_CONFIRMED",
    ] = "BROWSER_GPS_CONFIRMED",
    location_consent_granted: bool | None = None,
    incident_date: Any = None,
    incident_duration: str | None = None,
    reference_number: str | None = None,
    desired_outcome: str | None = None,
    tracking_ref_override: str | None = None,
    priority_override: str | None = None,
    status_reason_code: str = "CITIZEN_SUBMITTED",
    status_safe_note: str = "Grievance submitted via LokSuno citizen portal.",
    audit_action: str = "GRIEVANCE_SUBMITTED",
    audit_extra_metadata: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    payload_sha256: str | None = None,
) -> CreatedGrievanceRecord:
    """Persist grievance, SLA deadlines, private details, location, history, audit & outbox job."""
    now_utc = datetime.now(UTC)
    effective_priority = str(priority_override or category.default_priority).upper()

    sla = compute_intake_sla(
        conn,
        department_id=category.department_id,
        sla_days=category.sla_days,
        priority=effective_priority,
        fallback_is_exempt_24x7=category.is_exempt_24x7,
        submitted_at=now_utc,
    )

    if category.sensitive:
        public_summary = (
            f"Protected sensitive grievance in {taluka_name or 'unspecified jurisdiction'} "
            f"({category.category_name})."
        )
    else:
        compact = " ".join(description.split())
        public_summary = compact[:240]

    has_extended_fields = any(
        val is not None
        for val in (incident_date, incident_duration, reference_number, desired_outcome)
    )
    g_row = None
    attempts = 1 if tracking_ref_override else 5
    for _ in range(attempts):
        candidate_ref = tracking_ref_override or f"LS-{now_utc.year}-{secrets.token_hex(4).upper()}"
        try:
            g_row = conn.execute(
                """
                INSERT INTO app.grievances (
                    tracking_ref,
                    citizen_user_id,
                    category_id,
                    department_id,
                    jurisdiction_id,
                    assigned_officer_id,
                    status,
                    priority,
                    is_sensitive,
                    identity_hiding,
                    auto_resolution_allowed,
                    title,
                    public_summary,
                    broad_taluka,
                    broad_locality,
                    preferred_language,
                    sla_due_at,
                    critical_ack_due_at,
                    sla_calendar_version,
                    incident_date,
                    incident_duration,
                    reference_number,
                    desired_outcome
                )
                VALUES (
                    %s, %s, %s, %s, %s, NULL,
                    'SUBMITTED', %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s
                )
                RETURNING id, tracking_ref, created_at, updated_at;
                """,
                (
                    candidate_ref,
                    citizen_user_id,
                    category.category_id,
                    category.department_id,
                    jurisdiction_id,
                    effective_priority,
                    category.sensitive,
                    category.identity_hiding,
                    category.auto_resolution_allowed,
                    title[:200],
                    public_summary,
                    taluka_name[:100] if taluka_name else None,
                    locality[:200] if locality else None,
                    preferred_language if preferred_language in {"en", "hi", "mr"} else "en",
                    sla.sla_due_at,
                    sla.critical_ack_due_at,
                    sla.calendar_version,
                    incident_date,
                    incident_duration,
                    reference_number[:100] if reference_number else None,
                    desired_outcome[:500] if desired_outcome else None,
                ),
            ).fetchone()
            break
        except psycopg.errors.UndefinedColumn as exc:
            if has_extended_fields:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        "Database schema for structured grievance incident details "
                        "is not available."
                    ),
                ) from exc
            g_row = conn.execute(
                """
                INSERT INTO app.grievances (
                    tracking_ref,
                    citizen_user_id,
                    category_id,
                    department_id,
                    jurisdiction_id,
                    assigned_officer_id,
                    status,
                    priority,
                    is_sensitive,
                    identity_hiding,
                    auto_resolution_allowed,
                    title,
                    public_summary,
                    broad_taluka,
                    broad_locality,
                    preferred_language,
                    sla_due_at,
                    critical_ack_due_at,
                    sla_calendar_version
                )
                VALUES (
                    %s, %s, %s, %s, %s, NULL,
                    'SUBMITTED', %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s
                )
                RETURNING id, tracking_ref, created_at, updated_at;
                """,
                (
                    candidate_ref,
                    citizen_user_id,
                    category.category_id,
                    category.department_id,
                    jurisdiction_id,
                    effective_priority,
                    category.sensitive,
                    category.identity_hiding,
                    category.auto_resolution_allowed,
                    title[:200],
                    public_summary,
                    taluka_name[:100] if taluka_name else None,
                    locality[:200] if locality else None,
                    preferred_language if preferred_language in {"en", "hi", "mr"} else "en",
                    sla.sla_due_at,
                    sla.critical_ack_due_at,
                    sla.calendar_version,
                ),
            ).fetchone()
            break
        except psycopg.errors.UniqueViolation:
            if tracking_ref_override:
                raise
            continue

    if g_row is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to allocate a unique grievance reference. Please try again.",
        )

    grievance_id: uuid.UUID = g_row[0]
    tracking_ref = str(g_row[1]) if len(g_row) > 1 and g_row[1] else candidate_ref
    created_at: datetime = g_row[2] if len(g_row) > 2 and g_row[2] else now_utc
    updated_at: datetime = g_row[3] if len(g_row) > 3 and g_row[3] else created_at

    conn.execute(
        """
        INSERT INTO app.grievance_private_details (
            grievance_id,
            raw_complaint_text,
            reporter_display_name
        )
        VALUES (%s, %s, %s);
        """,
        (
            grievance_id,
            description,
            None if category.identity_hiding else reporter_name,
        ),
    )

    if latitude is None or longitude is None:
        conn.execute(
            """
            INSERT INTO app.grievance_locations (
                grievance_id,
                exact_point,
                location_source
            )
            VALUES (%s, NULL, 'LOCALITY_FALLBACK');
            """,
            (grievance_id,),
        )
        location_detail = GrievanceLocationDetail(location_source="LOCALITY_FALLBACK")
    else:
        server_now_utc = datetime.now(UTC)
        if captured_at is None:
            captured_ts = server_now_utc
        else:
            aware_captured = (
                captured_at.replace(tzinfo=UTC)
                if captured_at.tzinfo is None
                else captured_at.astimezone(UTC)
            )
            captured_ts = min(aware_captured, server_now_utc)

        effective_location_source: Literal[
            "BROWSER_GPS_CONFIRMED",
            "GEOCODED_SEARCH_CONFIRMED",
            "MANUAL_MAP_PIN_CONFIRMED",
        ] = (
            location_source
            if location_source
            in {
                "BROWSER_GPS_CONFIRMED",
                "GEOCODED_SEARCH_CONFIRMED",
                "MANUAL_MAP_PIN_CONFIRMED",
            }
            else "BROWSER_GPS_CONFIRMED"
        )
        consent_granted_ts = (
            server_now_utc
            if effective_location_source == "BROWSER_GPS_CONFIRMED"
            and location_consent_granted is not False
            else None
        )
        # PostGIS geography Point expects (longitude, latitude) in EPSG:4326 (WGS84).
        conn.execute(
            """
            INSERT INTO app.grievance_locations (
                grievance_id,
                exact_point,
                location_source,
                accuracy_metres,
                consent_granted_at,
                captured_at,
                confirmed_by_citizen_at
            )
            VALUES (
                %s,
                extensions.ST_SetSRID(
                    extensions.ST_MakePoint(%s, %s), 4326
                )::extensions.geography,
                %s,
                %s,
                %s,
                %s,
                %s
            );
            """,
            (
                grievance_id,
                longitude,
                latitude,
                effective_location_source,
                accuracy_metres,
                consent_granted_ts,
                captured_ts,
                server_now_utc,
            ),
        )
        location_detail = GrievanceLocationDetail(
            location_source=effective_location_source,
            latitude=latitude,
            longitude=longitude,
            accuracy_metres=accuracy_metres,
            captured_at=captured_ts,
            confirmed_by_citizen_at=server_now_utc,
        )

    hist_row = conn.execute(
        """
        INSERT INTO app.grievance_status_history (
            grievance_id,
            from_status,
            to_status,
            changed_by_user_id,
            actor_kind,
            reason_code,
            safe_note
        )
        VALUES (%s, NULL, 'SUBMITTED', %s, %s, %s, %s)
        RETURNING id, created_at;
        """,
        (grievance_id, actor_user_id, actor_kind, status_reason_code, status_safe_note),
    ).fetchone()
    history_id = hist_row[0] if hist_row is not None else uuid.uuid4()
    history_created = hist_row[1] if hist_row is not None else created_at

    safe_meta: dict[str, Any] = {
        "tracking_ref": tracking_ref,
        "category_id": category.category_id,
        "department_id": str(category.department_id),
        "is_sensitive": category.sensitive,
        "identity_hiding": category.identity_hiding,
        "sla_calendar_version": sla.calendar_version,
    }
    if audit_extra_metadata:
        safe_meta.update(audit_extra_metadata)

    record_audit_event(
        conn,
        AuditEventInput(
            grievance_id=grievance_id,
            actor_user_id=actor_user_id,
            actor_kind=actor_kind,
            action=audit_action,
            target_table="app.grievances",
            target_id=str(grievance_id),
            policy_version="CATEGORY_MASTER_V1",
            outcome="SUCCEEDED",
            safe_metadata=safe_meta,
        ),
        allow_unprovisioned_fallback=True,
    )

    if idempotency_key and payload_sha256:
        try:
            conn.execute("SAVEPOINT sp_intake_idempotency")
            conn.execute(
                """
                INSERT INTO app.grievance_intake_idempotency (
                    actor_user_id,
                    idempotency_key,
                    payload_sha256,
                    grievance_id,
                    tracking_ref
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (actor_user_id, idempotency_key) DO NOTHING;
                """,
                (actor_user_id, idempotency_key, payload_sha256, grievance_id, tracking_ref),
            )
            conn.execute("RELEASE SAVEPOINT sp_intake_idempotency")
        except (psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege) as exc:
            conn.execute("ROLLBACK TO SAVEPOINT sp_intake_idempotency")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Durable intake idempotency store is unavailable.",
            ) from exc

    try:
        conn.execute("SAVEPOINT sp_enqueue_classification")
        conn.execute(
            "SELECT app.enqueue_grievance_classification_job(%s, %s)",
            (str(grievance_id), f"classify:{grievance_id}:v1"),
        )
        conn.execute("RELEASE SAVEPOINT sp_enqueue_classification")
    except (psycopg.errors.UndefinedFunction, psycopg.errors.InsufficientPrivilege):
        conn.execute("ROLLBACK TO SAVEPOINT sp_enqueue_classification")

    try:
        conn.execute("SAVEPOINT sp_auto_assign_officer")
        conn.execute(
            "SELECT app.auto_assign_grievance_to_department_officer(%s)",
            (str(grievance_id),),
        )
        conn.execute("RELEASE SAVEPOINT sp_auto_assign_officer")
    except (psycopg.errors.UndefinedFunction, psycopg.errors.InsufficientPrivilege):
        conn.execute("ROLLBACK TO SAVEPOINT sp_auto_assign_officer")

    return CreatedGrievanceRecord(
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        version=1,
        created_at=created_at,
        updated_at=updated_at,
        sla_days=category.sla_days,
        sla_due_at=sla.sla_due_at,
        critical_ack_due_at=sla.critical_ack_due_at,
        sla_calendar_version=sla.calendar_version,
        priority=effective_priority,
        is_sensitive=category.sensitive,
        identity_hiding=category.identity_hiding,
        department_id=category.department_id,
        department_name=category.department_name,
        taluka_name=taluka_name,
        category_id=category.category_id,
        category_name=category.category_name,
        subcategory=category.subcategory,
        location_detail=location_detail,
        status_history=[
            GrievanceStatusHistoryItem(
                id=history_id,
                from_status=None,
                to_status="SUBMITTED",
                to_status_label=status_to_label("SUBMITTED"),
                actor_kind=actor_kind,
                reason_code=status_reason_code,
                safe_note=status_safe_note,
                created_at=history_created,
            )
        ],
        was_created=True,
    )


def acquire_intake_idempotency_lock(
    conn: psycopg.Connection[Any],
    *,
    actor_user_id: uuid.UUID,
    idempotency_key: str,
) -> None:
    """Serialize concurrent first-requests for the same `(actor_user_id, idempotency_key)`."""
    try:
        conn.execute("SAVEPOINT sp_idem_lock")
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s), hashtext(%s));",
            (str(actor_user_id), idempotency_key),
        )
        conn.execute("RELEASE SAVEPOINT sp_idem_lock")
    except psycopg.errors.UndefinedFunction:
        conn.execute("ROLLBACK TO SAVEPOINT sp_idem_lock")


def lookup_intake_idempotency(
    conn: psycopg.Connection[Any],
    *,
    actor_user_id: uuid.UUID,
    idempotency_key: str,
    payload_sha256: str,
) -> tuple[uuid.UUID, str] | None:
    """Return existing `(grievance_id, tracking_ref)` on matching replay, or raise 409 on
    mismatch.
    """
    try:
        conn.execute("SAVEPOINT sp_lookup_idem")
        row = conn.execute(
            """
            SELECT payload_sha256, grievance_id, tracking_ref
            FROM app.grievance_intake_idempotency
            WHERE actor_user_id = %s AND idempotency_key = %s;
            """,
            (actor_user_id, idempotency_key),
        ).fetchone()
        conn.execute("RELEASE SAVEPOINT sp_lookup_idem")
    except (psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege) as exc:
        conn.execute("ROLLBACK TO SAVEPOINT sp_lookup_idem")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Durable intake idempotency store is unavailable.",
        ) from exc

    if row is None or len(row) < 3:
        return None
    saved_sha, existing_gid, existing_ref = str(row[0]), row[1], str(row[2])
    if saved_sha != payload_sha256:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Idempotency-Key was already used with a different grievance payload.",
        )
    return existing_gid, existing_ref


def create_manual_grievance_idempotent(
    citizen: AuthenticatedCitizen,
    payload: CreateGrievanceRequest,
    settings: Settings,
    *,
    idempotency_key: str | None = None,
    conn_factory: ConnFactory | None = None,
) -> tuple[GrievanceDetailResponse, bool]:
    """Create citizen grievance transactionally with optional caller Idempotency-Key support."""
    cleaned_key = (
        idempotency_key.strip()[:120] if idempotency_key and idempotency_key.strip() else None
    )
    digest = manual_payload_digest(payload) if cleaned_key else None
    effective_conn_factory = conn_factory or open_rls_transaction

    with effective_conn_factory(citizen.user_id, settings=settings) as conn:
        if cleaned_key and digest:
            acquire_intake_idempotency_lock(
                conn,
                actor_user_id=citizen.user_id,
                idempotency_key=cleaned_key,
            )
            replay = lookup_intake_idempotency(
                conn,
                actor_user_id=citizen.user_id,
                idempotency_key=cleaned_key,
                payload_sha256=digest,
            )
            if replay is not None:
                from app.services.citizen_service import get_citizen_grievance_detail

                existing_gid, _ = replay
                return get_citizen_grievance_detail(citizen, str(existing_gid), settings), False

        profile = conn.execute(
            """
            SELECT display_name, preferred_language
            FROM app.user_profiles
            WHERE id = %s;
            """,
            (citizen.user_id,),
        ).fetchone()
        if profile is None or not (profile[0] and str(profile[0]).strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please complete your citizen profile before raising a grievance.",
            )

        category = load_category_policy(
            conn,
            category_id=payload.category_id,
            subcategory=payload.subcategory,
            jurisdiction_id=payload.jurisdiction_id,
        )

        juris_row = conn.execute(
            """
            SELECT id, name
            FROM app.jurisdictions
            WHERE id = %s AND jurisdiction_level = 'TALUKA';
            """,
            (payload.jurisdiction_id,),
        ).fetchone()
        if juris_row is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Selected taluka is invalid.",
            )

        jurisdiction_id, taluka_name = juris_row
        preferred_language = str(profile[1] or "en")
        reporter_name = str(profile[0]).strip()

        created = create_grievance_record_in_tx(
            conn,
            citizen_user_id=citizen.user_id,
            actor_user_id=citizen.user_id,
            actor_kind="citizen",
            category=category,
            jurisdiction_id=jurisdiction_id,
            taluka_name=str(taluka_name),
            title=payload.title,
            description=payload.description,
            locality=payload.locality,
            preferred_language=preferred_language,
            reporter_name=reporter_name,
            latitude=payload.location.latitude if payload.location else None,
            longitude=payload.location.longitude if payload.location else None,
            accuracy_metres=payload.location.accuracy_metres if payload.location else None,
            captured_at=payload.location.captured_at if payload.location else None,
            location_source=(
                payload.location.location_source if payload.location else "BROWSER_GPS_CONFIRMED"
            ),
            location_consent_granted=(
                payload.location.consent_granted if payload.location else None
            ),
            incident_date=payload.incident_date,
            incident_duration=payload.incident_duration,
            reference_number=payload.reference_number,
            desired_outcome=payload.desired_outcome,
            status_reason_code="CITIZEN_SUBMITTED",
            status_safe_note="Grievance submitted via LokSuno citizen portal.",
            audit_action="GRIEVANCE_SUBMITTED",
            idempotency_key=cleaned_key,
            payload_sha256=digest,
        )

    return (
        GrievanceDetailResponse(
            id=created.grievance_id,
            tracking_ref=created.tracking_ref,
            title=payload.title,
            description=payload.description,
            category_id=created.category_id,
            category_name=created.category_name,
            subcategory=created.subcategory,
            department_name=created.department_name,
            taluka_name=created.taluka_name,
            locality=payload.locality,
            canonical_status="SUBMITTED",
            status_label=status_to_label("SUBMITTED"),
            priority=created.priority,  # type: ignore[arg-type]
            is_sensitive=created.is_sensitive,
            identity_hiding=created.identity_hiding,
            sla_days=created.sla_days,
            sla_due_at=created.sla_due_at,
            created_at=created.created_at,
            updated_at=created.updated_at,
            status_history=created.status_history,
            location=created.location_detail,
            incident_date=payload.incident_date,
            incident_duration=payload.incident_duration,
            reference_number=payload.reference_number,
            desired_outcome=payload.desired_outcome,
        ),
        True,
    )
