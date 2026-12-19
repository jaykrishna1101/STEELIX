"""Server-enforced lifecycle evidence orchestration for Resolution Attempts & Formal Disputes.

Responsibilities:
- Separate complaint attachment rules (`app.grievance_attachments`) from resolution & dispute
  counter-evidence (`app.grievance_resolution_attempts` & `app.grievance_lifecycle_evidence`).
- Enforce DB-derived citizen ownership or active staff assignment + sensitive-case scoping on
  every stage, finalize, delete, list, and signed-URL call.
- Prevent citizen exposure of staged, pending-review, or returned officer evidence.
- Handle staged upload cleanup with active legal-hold checks (`app.retention_holds`) without
  touching finalized evidence.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_backend_service_transaction, open_rls_transaction
from app.features.audit.schemas import AuditEventInput
from app.features.audit.service import record_audit_event, staff_actor_kind
from app.features.officer_dashboard.service import _authorize_officer_grievance
from app.schemas.citizen import EvidenceSignedUrlResponse
from app.schemas.lifecycle_evidence import (
    CitizenResolutionViewResponse,
    LifecycleEvidenceCapabilities,
    LifecycleEvidenceItem,
    LifecycleSignedUrlResponse,
    OfficerResolutionContextResponse,
    ResolutionAttemptSummary,
    StagedCleanupResponse,
    VideoCapabilityStatus,
)
from app.services.evidence_service import (
    create_signed_url_server_side,
    delete_storage_object_server_side,
    upload_storage_object_server_side,
)
from app.services.evidence_validation import (
    EvidenceValidationError,
    validate_lifecycle_media_payload,
)

logger = logging.getLogger(__name__)

_VIDEO_GATED_REASON = (
    "Video uploads remain gated until dedicated private media storage and server-side "
    "metadata sanitization are enabled on hosted infrastructure."
)


def build_lifecycle_capabilities(settings: Settings) -> LifecycleEvidenceCapabilities:
    """Return authoritative resolution/dispute upload limits and honest video gating."""
    return LifecycleEvidenceCapabilities(
        max_resolution_files_per_attempt=max(1, settings.lifecycle_evidence_max_files_per_attempt),
        max_dispute_files_per_dispute=max(1, settings.dispute_evidence_max_files_per_dispute),
        max_image_file_size_mb=max(1, settings.resolution_image_max_file_size_mb),
        max_image_dimension_px=max(256, settings.resolution_image_max_dimension_px),
        allowed_resolution_mime_types=(
            ["image/jpeg", "image/png", "image/webp", "video/mp4", "video/webm"]
            if settings.resolution_video_evidence_enabled
            else ["image/jpeg", "image/png", "image/webp"]
        ),
        allowed_dispute_mime_types=["image/jpeg", "image/png", "image/webp", "application/pdf"],
        video=VideoCapabilityStatus(
            enabled=bool(settings.resolution_video_evidence_enabled),
            max_file_size_mb=max(1, settings.resolution_video_max_file_size_mb),
            max_duration_seconds=max(1, settings.resolution_video_max_duration_seconds),
            allowed_mime_types=(
                ["video/mp4", "video/webm"] if settings.resolution_video_evidence_enabled else []
            ),
            gated_reason=(
                None if settings.resolution_video_evidence_enabled else _VIDEO_GATED_REASON
            ),
        ),
    )


def lifecycle_tables_available(conn: psycopg.Connection[Any]) -> bool:
    """Detect whether Phase 4R tables exist in real Postgres or opt-in test connections."""
    if not isinstance(conn, psycopg.Connection) and not getattr(
        conn, "_supports_lifecycle_evidence", False
    ):
        return False
    try:
        row = conn.execute(
            """
            SELECT
                to_regclass('app.grievance_resolution_attempts') IS NOT NULL
                AND to_regclass('app.grievance_lifecycle_evidence') IS NOT NULL
            """
        ).fetchone()
        return bool(row and row[0])
    except Exception:
        return False


def _require_lifecycle_tables(conn: psycopg.Connection[Any]) -> None:
    if isinstance(conn, psycopg.Connection) or getattr(conn, "_supports_lifecycle_evidence", False):
        if not lifecycle_tables_available(conn):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Database migration 20261212000100_resolution_and_dispute_evidence.sql is "
                    "required before persisting resolution or dispute evidence."
                ),
            )
        return
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=(
            "Database migration 20261212000100_resolution_and_dispute_evidence.sql is "
            "required before persisting resolution or dispute evidence."
        ),
    )


def _row_to_evidence_item(row: tuple[Any, ...]) -> LifecycleEvidenceItem:
    return LifecycleEvidenceItem(
        id=row[0],
        grievance_id=row[1],
        evidence_purpose=row[2],
        resolution_attempt_id=row[3],
        dispute_id=row[4],
        uploaded_by=row[5],
        actor_role=row[6],
        original_filename=str(row[7]),
        verified_mime_type=str(row[8]),
        media_kind=row[9],
        file_size_bytes=int(row[10]),
        sha256=str(row[11]),
        exif_stripped=bool(row[12]),
        metadata_sanitized=bool(row[13]),
        image_width=int(row[14]) if row[14] is not None else None,
        image_height=int(row[15]) if row[15] is not None else None,
        visibility=row[16],
        upload_state=row[17],
        created_at=row[18],
        finalized_at=row[19],
    )


def _row_to_attempt_summary(
    row: tuple[Any, ...], evidence: list[LifecycleEvidenceItem]
) -> ResolutionAttemptSummary:
    return ResolutionAttemptSummary(
        id=row[0],
        grievance_id=row[1],
        attempt_number=int(row[2]),
        submitted_by_user_id=row[3],
        resolution_note=str(row[4] or ""),
        target_status=row[5],
        status_history_id=row[6],
        review_outcome=row[7],
        is_citizen_visible=bool(row[8]),
        review_note=str(row[9]) if row[9] is not None else None,
        created_at=row[10],
        finalized_at=row[11],
        reviewed_at=row[12],
        evidence=evidence,
    )


_EVIDENCE_SELECT = """
    SELECT
        id, grievance_id, evidence_purpose, resolution_attempt_id, dispute_id,
        uploaded_by, actor_role, original_filename, verified_mime_type, media_kind,
        file_size_bytes, sha256, exif_stripped, metadata_sanitized,
        image_width, image_height, visibility, upload_state, created_at, finalized_at
    FROM app.grievance_lifecycle_evidence
"""

_ATTEMPT_SELECT = """
    SELECT
        id, grievance_id, attempt_number, submitted_by_user_id, resolution_note,
        target_status, status_history_id, review_outcome, is_citizen_visible,
        review_note, created_at, finalized_at, reviewed_at
    FROM app.grievance_resolution_attempts
"""


def _load_attempt_bundle(
    conn: psycopg.Connection[Any],
    *,
    grievance_id: uuid.UUID,
    citizen_visible_only: bool,
) -> list[ResolutionAttemptSummary]:
    attempt_sql = f"{_ATTEMPT_SELECT} WHERE grievance_id = %s"
    if citizen_visible_only:
        attempt_sql += " AND is_citizen_visible = true"
    attempt_sql += " ORDER BY attempt_number DESC, created_at DESC;"
    attempt_rows = conn.execute(attempt_sql, (grievance_id,)).fetchall()
    if not attempt_rows:
        return []

    ev_sql = (
        f"{_EVIDENCE_SELECT} "
        "WHERE grievance_id = %s AND evidence_purpose = 'RESOLUTION_EVIDENCE' "
        "AND deleted_at IS NULL "
    )
    if citizen_visible_only:
        ev_sql += "AND upload_state = 'FINALIZED' AND visibility = 'CASE_PARTICIPANTS' "
    else:
        ev_sql += "AND upload_state IN ('STAGED', 'FINALIZED') "
    ev_sql += "ORDER BY created_at ASC;"
    ev_rows = conn.execute(ev_sql, (grievance_id,)).fetchall()

    attempt_by_id = {arow[0]: arow for arow in attempt_rows}
    by_attempt: dict[uuid.UUID, list[LifecycleEvidenceItem]] = {}
    for erow in ev_rows:
        item = _row_to_evidence_item(erow)
        if item.resolution_attempt_id is not None:
            parent_attempt = attempt_by_id.get(item.resolution_attempt_id)
            if item.upload_state == "STAGED" and parent_attempt and parent_attempt[7] != "PENDING":
                continue
            by_attempt.setdefault(item.resolution_attempt_id, []).append(item)

    return [_row_to_attempt_summary(arow, by_attempt.get(arow[0], [])) for arow in attempt_rows]


# ---------------------------------------------------------------------------
# Officer & Supervisor Resolution Attempts and Evidence
# ---------------------------------------------------------------------------


def create_or_get_pending_resolution_attempt(
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
) -> ResolutionAttemptSummary:
    """Return existing active PENDING resolution attempt for actor/case or allocate next attempt."""
    grievance_id, _, _, _ = _authorize_officer_grievance(actor, ref_or_id, settings)
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_lifecycle_tables(conn)
        case_row = conn.execute(
            "SELECT status FROM app.grievances WHERE id = %s FOR UPDATE;",
            (grievance_id,),
        ).fetchone()
        if case_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found or outside your operational scope.",
            )
        if str(case_row[0]) not in {"IN_PROGRESS", "REOPENED"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Resolution staging requires grievance status IN_PROGRESS or REOPENED "
                    f"(current: {case_row[0]})."
                ),
            )

        existing = conn.execute(
            f"""
            {_ATTEMPT_SELECT}
            WHERE grievance_id = %s
              AND submitted_by_user_id = %s
              AND review_outcome = 'PENDING'
            ORDER BY attempt_number DESC
            LIMIT 1;
            """,
            (grievance_id, actor.user_id),
        ).fetchone()
        if existing is not None:
            ev_rows = conn.execute(
                f"""
                {_EVIDENCE_SELECT}
                WHERE resolution_attempt_id = %s
                  AND deleted_at IS NULL
                  AND upload_state IN ('STAGED', 'FINALIZED')
                ORDER BY created_at ASC;
                """,
                (existing[0],),
            ).fetchall()
            return _row_to_attempt_summary(existing, [_row_to_evidence_item(r) for r in ev_rows])

        max_row = conn.execute(
            """
            SELECT COALESCE(MAX(attempt_number), 0)
            FROM app.grievance_resolution_attempts
            WHERE grievance_id = %s;
            """,
            (grievance_id,),
        ).fetchone()
        next_number = int(max_row[0] if max_row else 0) + 1
        inserted = conn.execute(
            """
            INSERT INTO app.grievance_resolution_attempts (
                grievance_id,
                attempt_number,
                submitted_by_user_id,
                review_outcome
            )
            VALUES (%s, %s, %s, 'PENDING')
            RETURNING
                id, grievance_id, attempt_number, submitted_by_user_id, resolution_note,
                target_status, status_history_id, review_outcome, is_citizen_visible,
                review_note, created_at, finalized_at, reviewed_at;
            """,
            (grievance_id, next_number, actor.user_id),
        ).fetchone()
        assert inserted is not None
        return _row_to_attempt_summary(inserted, [])


def get_officer_resolution_context(
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
) -> OfficerResolutionContextResponse:
    """Return resolution attempts, staged draft, and finalized citizen dispute counter-evidence."""
    grievance_id, _, _, _ = _authorize_officer_grievance(actor, ref_or_id, settings)
    caps = build_lifecycle_capabilities(settings)
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        case_row = conn.execute(
            "SELECT tracking_ref, status, version FROM app.grievances WHERE id = %s;",
            (grievance_id,),
        ).fetchone()
        if case_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found or outside your operational scope.",
            )
        tracking_ref = str(case_row[0])
        canonical_status = str(case_row[1])
        version = int(case_row[2])

        if not lifecycle_tables_available(conn):
            return OfficerResolutionContextResponse(
                grievance_id=grievance_id,
                tracking_ref=tracking_ref,
                canonical_status=canonical_status,
                version=version,
                capabilities=caps,
            )

        attempts = _load_attempt_bundle(conn, grievance_id=grievance_id, citizen_visible_only=False)
        dispute_rows = conn.execute(
            f"""
            {_EVIDENCE_SELECT}
            WHERE grievance_id = %s
              AND evidence_purpose = 'DISPUTE_EVIDENCE'
              AND upload_state = 'FINALIZED'
              AND visibility = 'CASE_PARTICIPANTS'
              AND deleted_at IS NULL
            ORDER BY created_at ASC;
            """,
            (grievance_id,),
        ).fetchall()

    active_attempt = next(
        (
            a
            for a in attempts
            if a.review_outcome == "PENDING" and a.submitted_by_user_id == actor.user_id
        ),
        None,
    )
    return OfficerResolutionContextResponse(
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        canonical_status=canonical_status,
        version=version,
        capabilities=caps,
        active_attempt=active_attempt,
        attempts=[a for a in attempts if a.review_outcome != "PENDING" or a == active_attempt],
        dispute_evidence=[_row_to_evidence_item(r) for r in dispute_rows],
    )


def stage_resolution_evidence(
    *,
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    attempt_id: uuid.UUID,
    raw_bytes: bytes,
    raw_filename: str | None,
    declared_mime_type: str | None,
    settings: Settings,
    upload_fn: Callable[..., None] | None = None,
    delete_fn: Callable[..., None] | None = None,
) -> LifecycleEvidenceItem:
    """Validate, sanitize EXIF/dimensions, upload private binary, and stage attempt evidence."""
    resolved_upload = upload_fn or upload_storage_object_server_side
    resolved_delete = delete_fn or delete_storage_object_server_side
    grievance_id, _, _, primary_role = _authorize_officer_grievance(actor, ref_or_id, settings)

    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_lifecycle_tables(conn)
        attempt_row = conn.execute(
            """
            SELECT id, grievance_id, submitted_by_user_id, review_outcome
            FROM app.grievance_resolution_attempts
            WHERE id = %s AND grievance_id = %s
            FOR UPDATE;
            """,
            (attempt_id, grievance_id),
        ).fetchone()
        if attempt_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Resolution attempt not found for this grievance.",
            )
        if str(attempt_row[3]) != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Finalized or reviewed attempts cannot accept additional uploads.",
            )
        if attempt_row[2] != actor.user_id and primary_role not in {"supervisor", "admin"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the submitting staff member or supervisor may stage attempt evidence.",
            )

        existing = conn.execute(
            """
            SELECT sha256
            FROM app.grievance_lifecycle_evidence
            WHERE resolution_attempt_id = %s
              AND deleted_at IS NULL
              AND upload_state IN ('STAGED', 'FINALIZED');
            """,
            (attempt_id,),
        ).fetchall()

    max_files = max(1, settings.lifecycle_evidence_max_files_per_attempt)
    if len(existing) >= max_files:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Maximum of {max_files} evidence files allowed per resolution attempt.",
        )

    try:
        validated = validate_lifecycle_media_payload(
            raw_bytes=raw_bytes,
            raw_filename=raw_filename,
            declared_mime_type=declared_mime_type,
            purpose="RESOLUTION_EVIDENCE",
            grievance_id=grievance_id,
            scope_id=attempt_id,
            max_image_size_mb=settings.resolution_image_max_file_size_mb,
            max_image_dimension_px=settings.resolution_image_max_dimension_px,
            video_enabled=settings.resolution_video_evidence_enabled,
            max_video_size_mb=settings.resolution_video_max_file_size_mb,
            allow_pdf=False,
        )
    except EvidenceValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    if validated.sha256 in {str(r[0]) for r in existing}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Identical resolution evidence file is already staged for this attempt.",
        )

    resolved_upload(
        settings=settings,
        bucket=settings.evidence_storage_bucket,
        object_key=validated.storage_object_key,
        data=validated.sanitized_bytes,
        content_type=validated.verified_mime_type,
        upsert=False,
    )

    expires_at = datetime.now(UTC) + timedelta(hours=max(1, settings.lifecycle_staging_ttl_hours))
    try:
        with open_rls_transaction(actor.user_id, settings=settings) as conn:
            inserted = conn.execute(
                """
                INSERT INTO app.grievance_lifecycle_evidence (
                    grievance_id,
                    evidence_purpose,
                    resolution_attempt_id,
                    uploaded_by,
                    actor_role,
                    storage_bucket,
                    storage_object_key,
                    original_filename,
                    declared_mime_type,
                    verified_mime_type,
                    media_kind,
                    file_size_bytes,
                    sha256,
                    exif_stripped,
                    metadata_sanitized,
                    image_width,
                    image_height,
                    visibility,
                    upload_state,
                    staging_expires_at,
                    legal_hold_protected
                )
                VALUES (
                    %s, 'RESOLUTION_EVIDENCE', %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, 'STAFF_ONLY_STAGED', 'STAGED', %s,
                    EXISTS (
                        SELECT 1
                        FROM app.retention_holds h
                        WHERE h.grievance_id = %s
                          AND h.is_active = true
                    )
                )
                RETURNING
                    id, grievance_id, evidence_purpose, resolution_attempt_id, dispute_id,
                    uploaded_by, actor_role, original_filename, verified_mime_type, media_kind,
                    file_size_bytes, sha256, exif_stripped, metadata_sanitized,
                    image_width, image_height, visibility, upload_state, created_at, finalized_at;
                """,
                (
                    grievance_id,
                    attempt_id,
                    actor.user_id,
                    primary_role,
                    settings.evidence_storage_bucket,
                    validated.storage_object_key,
                    validated.original_filename,
                    validated.declared_mime_type,
                    validated.verified_mime_type,
                    validated.media_kind,
                    validated.file_size_bytes,
                    validated.sha256,
                    validated.exif_stripped,
                    validated.metadata_sanitized,
                    validated.image_width,
                    validated.image_height,
                    expires_at,
                    grievance_id,
                ),
            ).fetchone()
    except Exception as exc:
        try:
            resolved_delete(
                settings=settings,
                bucket=settings.evidence_storage_bucket,
                object_key=validated.storage_object_key,
            )
        except Exception:
            logger.warning(
                "Compensating storage delete failed for resolution staging key %s",
                validated.storage_object_key,
            )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to record staged resolution evidence safely; upload rolled back.",
        ) from exc

    assert inserted is not None
    return _row_to_evidence_item(inserted)


def delete_staged_resolution_evidence(
    *,
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    attempt_id: uuid.UUID,
    evidence_id: uuid.UUID,
    settings: Settings,
    delete_fn: Callable[..., None] | None = None,
) -> None:
    """Remove un-finalized staged resolution evidence; refuses deletion of finalized history."""
    resolved_delete = delete_fn or delete_storage_object_server_side
    grievance_id, _, _, primary_role = _authorize_officer_grievance(actor, ref_or_id, settings)
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_lifecycle_tables(conn)
        row = conn.execute(
            """
            SELECT id, uploaded_by, upload_state, storage_bucket, storage_object_key
            FROM app.grievance_lifecycle_evidence
            WHERE id = %s
              AND grievance_id = %s
              AND resolution_attempt_id = %s
              AND evidence_purpose = 'RESOLUTION_EVIDENCE'
              AND deleted_at IS NULL
            FOR UPDATE;
            """,
            (evidence_id, grievance_id, attempt_id),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Staged resolution evidence item not found.",
            )
        if str(row[2]) != "STAGED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Finalized resolution evidence is immutable and cannot be deleted.",
            )
        if row[1] != actor.user_id and primary_role not in {"supervisor", "admin"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the uploading staff member or supervisor can remove staged files.",
            )
        bucket = str(row[3])
        object_key = str(row[4])
        conn.execute(
            "DELETE FROM app.grievance_lifecycle_evidence WHERE id = %s;",
            (evidence_id,),
        )

    try:
        resolved_delete(settings=settings, bucket=bucket, object_key=object_key)
    except Exception:
        logger.warning(
            "Staged resolution object cleanup failed after DB delete for key %s", object_key
        )


def finalize_resolution_attempt_in_tx(
    conn: psycopg.Connection[Any],
    *,
    grievance_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_kind_str: str,
    to_status: str,
    safe_note: str | None,
    status_history_id: uuid.UUID,
    attempt_id: uuid.UUID | None,
    staged_evidence_ids: list[uuid.UUID] | None,
) -> uuid.UUID | None:
    """Atomically finalize staged resolution evidence alongside the O3 status transition."""
    if to_status not in {"RESOLUTION_PENDING_REVIEW", "RESOLVED"}:
        return None

    has_explicit_evidence = attempt_id is not None or bool(staged_evidence_ids)
    if has_explicit_evidence:
        _require_lifecycle_tables(conn)
    elif not lifecycle_tables_available(conn):
        return None

    now = datetime.now(UTC)
    target_outcome = "APPROVED" if to_status == "RESOLVED" else "SUBMITTED"
    citizen_visible = to_status == "RESOLVED"
    final_visibility = "CASE_PARTICIPANTS" if citizen_visible else "STAFF_REVIEW_ONLY"
    resolved_note = (safe_note or "").strip()

    resolved_attempt_id = attempt_id
    if resolved_attempt_id is not None:
        attempt_row = conn.execute(
            """
            SELECT id, review_outcome
            FROM app.grievance_resolution_attempts
            WHERE id = %s AND grievance_id = %s
            FOR UPDATE;
            """,
            (resolved_attempt_id, grievance_id),
        ).fetchone()
        if attempt_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Resolution attempt does not belong to this grievance.",
            )
        if str(attempt_row[1]) != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Resolution attempt has already been submitted or closed.",
            )
        conn.execute(
            """
            UPDATE app.grievance_resolution_attempts
            SET resolution_note = %s,
                target_status = %s,
                status_history_id = %s,
                review_outcome = %s,
                is_citizen_visible = %s,
                finalized_at = %s,
                reviewed_at = CASE WHEN %s THEN %s ELSE reviewed_at END
            WHERE id = %s;
            """,
            (
                resolved_note,
                to_status,
                status_history_id,
                target_outcome,
                citizen_visible,
                now,
                citizen_visible,
                now,
                resolved_attempt_id,
            ),
        )
    else:
        max_row = conn.execute(
            """
            SELECT COALESCE(MAX(attempt_number), 0)
            FROM app.grievance_resolution_attempts
            WHERE grievance_id = %s;
            """,
            (grievance_id,),
        ).fetchone()
        next_num = int(max_row[0] if max_row else 0) + 1
        created = conn.execute(
            """
            INSERT INTO app.grievance_resolution_attempts (
                grievance_id,
                attempt_number,
                submitted_by_user_id,
                resolution_note,
                target_status,
                status_history_id,
                review_outcome,
                is_citizen_visible,
                finalized_at,
                reviewed_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id;
            """,
            (
                grievance_id,
                next_num,
                actor_user_id,
                resolved_note,
                to_status,
                status_history_id,
                target_outcome,
                citizen_visible,
                now,
                now if citizen_visible else None,
            ),
        ).fetchone()
        resolved_attempt_id = created[0] if created else None

    if resolved_attempt_id is None:
        return None

    requested_ids = list(dict.fromkeys(staged_evidence_ids or []))
    staged_rows = conn.execute(
        """
        SELECT id
        FROM app.grievance_lifecycle_evidence
        WHERE grievance_id = %s
          AND resolution_attempt_id = %s
          AND evidence_purpose = 'RESOLUTION_EVIDENCE'
          AND upload_state = 'STAGED'
          AND deleted_at IS NULL
        FOR UPDATE;
        """,
        (grievance_id, resolved_attempt_id),
    ).fetchall()
    staged_id_set = {row[0] for row in staged_rows}

    if requested_ids:
        unknown_ids = [eid for eid in requested_ids if eid not in staged_id_set]
        if unknown_ids:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="One or more resolution evidence IDs are invalid, missing, or un-staged.",
            )
        target_ids = requested_ids
    else:
        target_ids = list(staged_id_set)

    if target_ids:
        conn.execute(
            """
            UPDATE app.grievance_lifecycle_evidence
            SET upload_state = 'FINALIZED',
                visibility = %s,
                staging_expires_at = NULL,
                finalized_at = %s
            WHERE id = ANY(%s::uuid[]);
            """,
            (final_visibility, now, target_ids),
        )
        unselected_ids = sorted(staged_id_set - set(target_ids), key=str)
        if unselected_ids:
            conn.execute(
                """
                UPDATE app.grievance_lifecycle_evidence
                SET upload_state = 'ABANDONED',
                    staging_expires_at = COALESCE(staging_expires_at, %s)
                WHERE id = ANY(%s::uuid[])
                  AND upload_state = 'STAGED';
                """,
                (now, unselected_ids),
            )
        record_audit_event(
            conn,
            AuditEventInput(
                grievance_id=grievance_id,
                actor_user_id=actor_user_id,
                actor_kind=staff_actor_kind(actor_kind_str),
                action="grievance.resolution_evidence_finalized",
                target_table="app.grievance_resolution_attempts",
                target_id=str(resolved_attempt_id),
                safe_metadata={
                    "evidence_count": len(target_ids),
                    "target_status": to_status,
                    "citizen_visible": citizen_visible,
                },
            ),
            allow_unprovisioned_fallback=True,
        )

    return resolved_attempt_id


def update_attempt_on_supervisor_decision_in_tx(
    conn: psycopg.Connection[Any],
    *,
    grievance_id: uuid.UUID,
    decision: str,
    decision_note: str,
    reviewer_user_id: uuid.UUID,
    history_id: uuid.UUID,
) -> None:
    """Promote or return latest SUBMITTED resolution attempt and enforce citizen visibility."""
    if not lifecycle_tables_available(conn):
        return

    now = datetime.now(UTC)
    row = conn.execute(
        """
        SELECT id
        FROM app.grievance_resolution_attempts
        WHERE grievance_id = %s
          AND review_outcome IN ('SUBMITTED', 'APPROVED')
        ORDER BY attempt_number DESC
        LIMIT 1
        FOR UPDATE;
        """,
        (grievance_id,),
    ).fetchone()
    if row is None:
        return

    attempt_id = row[0]
    if decision in {"APPROVE_RESOLUTION", "CLOSE_CASE"}:
        next_outcome = "APPROVED" if decision == "APPROVE_RESOLUTION" else "CLOSED"
        conn.execute(
            """
            UPDATE app.grievance_resolution_attempts
            SET review_outcome = %s,
                is_citizen_visible = true,
                reviewed_by_user_id = %s,
                review_note = %s,
                reviewed_at = %s,
                status_history_id = COALESCE(status_history_id, %s)
            WHERE id = %s;
            """,
            (next_outcome, reviewer_user_id, decision_note, now, history_id, attempt_id),
        )
        conn.execute(
            """
            UPDATE app.grievance_lifecycle_evidence
            SET visibility = 'CASE_PARTICIPANTS'
            WHERE resolution_attempt_id = %s
              AND evidence_purpose = 'RESOLUTION_EVIDENCE'
              AND upload_state = 'FINALIZED';
            """,
            (attempt_id,),
        )
    elif decision == "RETURN_TO_OFFICER":
        # Preserve returned resolution attempt & evidence for staff audit without citizen exposure
        conn.execute(
            """
            UPDATE app.grievance_resolution_attempts
            SET review_outcome = 'RETURNED',
                is_citizen_visible = false,
                reviewed_by_user_id = %s,
                review_note = %s,
                reviewed_at = %s
            WHERE id = %s;
            """,
            (reviewer_user_id, decision_note, now, attempt_id),
        )


def create_staff_lifecycle_signed_url(
    *,
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    evidence_id: uuid.UUID,
    settings: Settings,
    sign_fn: Callable[..., str] | None = None,
) -> LifecycleSignedUrlResponse:
    """Issue short-lived authorized signed URL for scoped staff viewing resolution/dispute proof."""
    resolved_sign = sign_fn or create_signed_url_server_side
    grievance_id, _, _, _ = _authorize_officer_grievance(actor, ref_or_id, settings)
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_lifecycle_tables(conn)
        row = conn.execute(
            """
            SELECT
                id,
                evidence_purpose,
                upload_state,
                visibility,
                storage_bucket,
                storage_object_key,
                original_filename,
                verified_mime_type
            FROM app.grievance_lifecycle_evidence
            WHERE id = %s
              AND grievance_id = %s
              AND deleted_at IS NULL;
            """,
            (evidence_id, grievance_id),
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence item not found for this grievance.",
        )
    if row[1] == "DISPUTE_EVIDENCE" and (row[2] != "FINALIZED" or row[3] != "CASE_PARTICIPANTS"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Un-submitted citizen dispute drafts are not visible to staff.",
        )

    ttl = max(15, min(int(settings.evidence_signed_url_ttl_seconds), 300))
    signed = resolved_sign(
        settings=settings,
        bucket=str(row[4]),
        object_key=str(row[5]),
        expires_in_seconds=ttl,
    )
    return LifecycleSignedUrlResponse(
        evidence_id=row[0],
        signed_url=signed,
        expires_in_seconds=ttl,
        filename=str(row[6]),
        verified_mime_type=str(row[7]),
    )


def create_staff_attachment_signed_url(
    *,
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    attachment_id: uuid.UUID,
    settings: Settings,
    sign_fn: Callable[..., str] | None = None,
) -> EvidenceSignedUrlResponse:
    """Allow scoped staff (officer/supervisor) to inspect stored complaint attachments cleanly."""
    resolved_sign = sign_fn or create_signed_url_server_side
    grievance_id, _, _, _ = _authorize_officer_grievance(actor, ref_or_id, settings)
    with open_backend_service_transaction(settings, actor_user_id=actor.user_id) as conn:
        row = conn.execute(
            """
            SELECT
                id,
                storage_bucket,
                storage_object_key,
                original_filename,
                COALESCE(verified_mime_type, declared_mime_type),
                visibility
            FROM app.grievance_attachments
            WHERE id = %s
              AND grievance_id = %s
              AND deleted_at IS NULL;
            """,
            (attachment_id, grievance_id),
        ).fetchone()
    if row is None or str(row[5] or "") == "PRIVATE_REDACTED":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Complaint attachment not found or redacted.",
        )

    ttl = max(15, min(int(settings.evidence_signed_url_ttl_seconds), 300))
    signed = resolved_sign(
        settings=settings,
        bucket=str(row[1]),
        object_key=str(row[2]),
        expires_in_seconds=ttl,
    )
    return EvidenceSignedUrlResponse(
        attachment_id=row[0],
        signed_url=signed,
        expires_in_seconds=ttl,
        filename=str(row[3]),
        verified_mime_type=str(row[4]),
    )


# ---------------------------------------------------------------------------
# Citizen Resolution View & Dispute Counter-Evidence
# ---------------------------------------------------------------------------


def _lookup_where(ref_or_id: str) -> tuple[str, Any]:
    cleaned = ref_or_id.strip()
    try:
        return "g.id = %s", uuid.UUID(cleaned)
    except ValueError:
        return "UPPER(g.tracking_ref) = UPPER(%s)", cleaned


def _resolve_citizen_owned_grievance(
    conn: psycopg.Connection[Any],
    citizen_user_id: uuid.UUID,
    ref_or_id: str,
) -> tuple[uuid.UUID, str, str]:
    where_sql, lookup_val = _lookup_where(ref_or_id)
    row = conn.execute(
        f"""
        SELECT g.id, g.tracking_ref, g.status
        FROM app.grievances g
        WHERE {where_sql} AND g.citizen_user_id = %s;
        """,
        (lookup_val, citizen_user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grievance not found.",
        )
    return row[0], str(row[1]), str(row[2])


def get_citizen_resolution_view(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    settings: Settings,
) -> CitizenResolutionViewResponse:
    """Return approved resolution attempts + evidence and citizen dispute counter-evidence."""
    caps = build_lifecycle_capabilities(settings)
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        grievance_id, tracking_ref, canonical_status = _resolve_citizen_owned_grievance(
            conn, citizen.user_id, ref_or_id
        )
        if not lifecycle_tables_available(conn):
            return CitizenResolutionViewResponse(
                grievance_id=grievance_id,
                tracking_ref=tracking_ref,
                canonical_status=canonical_status,
                capabilities=caps,
            )

        attempts = _load_attempt_bundle(conn, grievance_id=grievance_id, citizen_visible_only=True)
        dispute_rows = conn.execute(
            f"""
            {_EVIDENCE_SELECT}
            WHERE grievance_id = %s
              AND evidence_purpose = 'DISPUTE_EVIDENCE'
              AND uploaded_by = %s
              AND deleted_at IS NULL
              AND upload_state IN ('STAGED', 'FINALIZED')
            ORDER BY created_at ASC;
            """,
            (grievance_id, citizen.user_id),
        ).fetchall()

    dispute_items = [_row_to_evidence_item(r) for r in dispute_rows]
    return CitizenResolutionViewResponse(
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        canonical_status=canonical_status,
        capabilities=caps,
        attempts=attempts,
        staged_dispute_evidence=[d for d in dispute_items if d.upload_state == "STAGED"],
        finalized_dispute_evidence=[d for d in dispute_items if d.upload_state == "FINALIZED"],
    )


def stage_dispute_evidence(
    *,
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    raw_bytes: bytes,
    raw_filename: str | None,
    declared_mime_type: str | None,
    settings: Settings,
    upload_fn: Callable[..., None] | None = None,
    delete_fn: Callable[..., None] | None = None,
) -> LifecycleEvidenceItem:
    """Stage citizen-owned counter-evidence prior to formal dispute submission."""
    resolved_upload = upload_fn or upload_storage_object_server_side
    resolved_delete = delete_fn or delete_storage_object_server_side
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        _require_lifecycle_tables(conn)
        grievance_id, _, canonical_status = _resolve_citizen_owned_grievance(
            conn, citizen.user_id, ref_or_id
        )
        if canonical_status not in {"RESOLVED", "CLOSED"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Dispute evidence can only be staged when grievance is RESOLVED or CLOSED.",
            )
        active_dispute = conn.execute(
            """
            SELECT id
            FROM app.grievance_disputes
            WHERE grievance_id = %s AND review_status IN ('PENDING', 'UNDER_REVIEW');
            """,
            (grievance_id,),
        ).fetchone()
        if active_dispute is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active dispute review request is already pending for this grievance.",
            )

        existing = conn.execute(
            """
            SELECT sha256
            FROM app.grievance_lifecycle_evidence
            WHERE grievance_id = %s
              AND evidence_purpose = 'DISPUTE_EVIDENCE'
              AND upload_state = 'STAGED'
              AND uploaded_by = %s
              AND deleted_at IS NULL;
            """,
            (grievance_id, citizen.user_id),
        ).fetchall()

    max_files = max(1, settings.dispute_evidence_max_files_per_dispute)
    if len(existing) >= max_files:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Maximum of {max_files} counter-evidence files allowed per dispute.",
        )

    try:
        validated = validate_lifecycle_media_payload(
            raw_bytes=raw_bytes,
            raw_filename=raw_filename,
            declared_mime_type=declared_mime_type,
            purpose="DISPUTE_EVIDENCE",
            grievance_id=grievance_id,
            scope_id=citizen.user_id,
            max_image_size_mb=settings.resolution_image_max_file_size_mb,
            max_image_dimension_px=settings.resolution_image_max_dimension_px,
            video_enabled=False,
            max_video_size_mb=settings.resolution_video_max_file_size_mb,
            allow_pdf=True,
        )
    except EvidenceValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    if validated.sha256 in {str(r[0]) for r in existing}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Identical dispute counter-evidence file is already staged.",
        )

    resolved_upload(
        settings=settings,
        bucket=settings.evidence_storage_bucket,
        object_key=validated.storage_object_key,
        data=validated.sanitized_bytes,
        content_type=validated.verified_mime_type,
        upsert=False,
    )

    expires_at = datetime.now(UTC) + timedelta(hours=max(1, settings.lifecycle_staging_ttl_hours))
    try:
        with open_rls_transaction(citizen.user_id, settings=settings) as conn:
            inserted = conn.execute(
                """
                INSERT INTO app.grievance_lifecycle_evidence (
                    grievance_id,
                    evidence_purpose,
                    uploaded_by,
                    actor_role,
                    storage_bucket,
                    storage_object_key,
                    original_filename,
                    declared_mime_type,
                    verified_mime_type,
                    media_kind,
                    file_size_bytes,
                    sha256,
                    exif_stripped,
                    metadata_sanitized,
                    image_width,
                    image_height,
                    visibility,
                    upload_state,
                    staging_expires_at,
                    legal_hold_protected
                )
                VALUES (
                    %s, 'DISPUTE_EVIDENCE', %s, 'citizen', %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, 'CITIZEN_OWNER_STAGED', 'STAGED', %s,
                    EXISTS (
                        SELECT 1
                        FROM app.retention_holds h
                        WHERE h.grievance_id = %s
                          AND h.is_active = true
                    )
                )
                RETURNING
                    id, grievance_id, evidence_purpose, resolution_attempt_id, dispute_id,
                    uploaded_by, actor_role, original_filename, verified_mime_type, media_kind,
                    file_size_bytes, sha256, exif_stripped, metadata_sanitized,
                    image_width, image_height, visibility, upload_state, created_at, finalized_at;
                """,
                (
                    grievance_id,
                    citizen.user_id,
                    settings.evidence_storage_bucket,
                    validated.storage_object_key,
                    validated.original_filename,
                    validated.declared_mime_type,
                    validated.verified_mime_type,
                    validated.media_kind,
                    validated.file_size_bytes,
                    validated.sha256,
                    validated.exif_stripped,
                    validated.metadata_sanitized,
                    validated.image_width,
                    validated.image_height,
                    expires_at,
                    grievance_id,
                ),
            ).fetchone()
    except Exception as exc:
        try:
            resolved_delete(
                settings=settings,
                bucket=settings.evidence_storage_bucket,
                object_key=validated.storage_object_key,
            )
        except Exception:
            logger.warning(
                "Compensating storage delete failed for dispute staging key %s",
                validated.storage_object_key,
            )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to record staged dispute evidence safely; upload rolled back.",
        ) from exc

    assert inserted is not None
    return _row_to_evidence_item(inserted)


def delete_staged_dispute_evidence(
    *,
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    evidence_id: uuid.UUID,
    settings: Settings,
    delete_fn: Callable[..., None] | None = None,
) -> None:
    """Remove staged citizen dispute counter-evidence prior to formal submission."""
    resolved_delete = delete_fn or delete_storage_object_server_side
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        _require_lifecycle_tables(conn)
        grievance_id, _, _ = _resolve_citizen_owned_grievance(conn, citizen.user_id, ref_or_id)
        row = conn.execute(
            """
            SELECT id, upload_state, storage_bucket, storage_object_key
            FROM app.grievance_lifecycle_evidence
            WHERE id = %s
              AND grievance_id = %s
              AND evidence_purpose = 'DISPUTE_EVIDENCE'
              AND uploaded_by = %s
              AND deleted_at IS NULL
            FOR UPDATE;
            """,
            (evidence_id, grievance_id, citizen.user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Staged dispute evidence not found.",
            )
        if str(row[1]) != "STAGED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Submitted dispute evidence is immutable and cannot be removed.",
            )
        bucket = str(row[2])
        object_key = str(row[3])
        conn.execute("DELETE FROM app.grievance_lifecycle_evidence WHERE id = %s;", (evidence_id,))

    try:
        resolved_delete(settings=settings, bucket=bucket, object_key=object_key)
    except Exception:
        logger.warning(
            "Staged dispute object cleanup failed after DB delete for key %s", object_key
        )


def finalize_dispute_evidence_in_tx(
    conn: psycopg.Connection[Any],
    *,
    grievance_id: uuid.UUID,
    citizen_user_id: uuid.UUID,
    dispute_id: uuid.UUID,
    requested_evidence_ids: list[uuid.UUID],
    requested_attempt_id: uuid.UUID | None,
) -> tuple[uuid.UUID | None, int]:
    """Attach citizen-owned staged counter-evidence atomically inside dispute creation tx."""
    if not requested_evidence_ids and not lifecycle_tables_available(conn):
        return None, 0

    if requested_evidence_ids:
        _require_lifecycle_tables(conn)

    resolved_attempt_id = requested_attempt_id
    if resolved_attempt_id is not None:
        att_row = conn.execute(
            """
            SELECT id
            FROM app.grievance_resolution_attempts
            WHERE id = %s AND grievance_id = %s AND is_citizen_visible = true;
            """,
            (resolved_attempt_id, grievance_id),
        ).fetchone()
        if att_row is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Referenced resolution attempt is not valid for this grievance.",
            )
    else:
        latest_att = conn.execute(
            """
            SELECT id
            FROM app.grievance_resolution_attempts
            WHERE grievance_id = %s AND is_citizen_visible = true
            ORDER BY attempt_number DESC
            LIMIT 1;
            """,
            (grievance_id,),
        ).fetchone()
        resolved_attempt_id = latest_att[0] if latest_att else None

    if resolved_attempt_id is not None:
        conn.execute(
            """
            UPDATE app.grievance_disputes
            SET resolution_attempt_id = %s
            WHERE id = %s;
            """,
            (resolved_attempt_id, dispute_id),
        )

    if not requested_evidence_ids:
        return resolved_attempt_id, 0

    clean_ids = list(dict.fromkeys(requested_evidence_ids))
    staged_rows = conn.execute(
        """
        SELECT id
        FROM app.grievance_lifecycle_evidence
        WHERE id = ANY(%s::uuid[])
          AND grievance_id = %s
          AND evidence_purpose = 'DISPUTE_EVIDENCE'
          AND uploaded_by = %s
          AND upload_state = 'STAGED'
          AND deleted_at IS NULL
        FOR UPDATE;
        """,
        (clean_ids, grievance_id, citizen_user_id),
    ).fetchall()
    if len(staged_rows) != len(clean_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="One or more dispute evidence items are invalid or already finalized.",
        )

    now = datetime.now(UTC)
    conn.execute(
        """
        UPDATE app.grievance_lifecycle_evidence
        SET dispute_id = %s,
            resolution_attempt_id = %s,
            upload_state = 'FINALIZED',
            visibility = 'CASE_PARTICIPANTS',
            staging_expires_at = NULL,
            finalized_at = %s
        WHERE id = ANY(%s::uuid[]);
        """,
        (dispute_id, resolved_attempt_id, now, clean_ids),
    )
    return resolved_attempt_id, len(clean_ids)


def create_citizen_lifecycle_signed_url(
    *,
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    evidence_id: uuid.UUID,
    settings: Settings,
    sign_fn: Callable[..., str] | None = None,
) -> LifecycleSignedUrlResponse:
    """Issue a short-lived signed URL for dispute proof or approved resolution proof."""
    resolved_sign = sign_fn or create_signed_url_server_side
    with open_rls_transaction(citizen.user_id, settings=settings) as conn:
        _require_lifecycle_tables(conn)
        grievance_id, _, _ = _resolve_citizen_owned_grievance(conn, citizen.user_id, ref_or_id)
        row = conn.execute(
            """
            SELECT
                id,
                evidence_purpose,
                upload_state,
                visibility,
                uploaded_by,
                storage_bucket,
                storage_object_key,
                original_filename,
                verified_mime_type
            FROM app.grievance_lifecycle_evidence
            WHERE id = %s
              AND grievance_id = %s
              AND deleted_at IS NULL;
            """,
            (evidence_id, grievance_id),
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence item not found.",
        )

    is_own_dispute = row[1] == "DISPUTE_EVIDENCE" and row[4] == citizen.user_id
    is_visible_finalized = row[2] == "FINALIZED" and row[3] == "CASE_PARTICIPANTS"
    if not (is_own_dispute or is_visible_finalized):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unapproved staff resolution evidence is not accessible to citizens.",
        )

    ttl = max(15, min(int(settings.evidence_signed_url_ttl_seconds), 300))
    signed = resolved_sign(
        settings=settings,
        bucket=str(row[5]),
        object_key=str(row[6]),
        expires_in_seconds=ttl,
    )
    return LifecycleSignedUrlResponse(
        evidence_id=row[0],
        signed_url=signed,
        expires_in_seconds=ttl,
        filename=str(row[7]),
        verified_mime_type=str(row[8]),
    )


def cleanup_expired_staged_lifecycle_evidence(
    *,
    settings: Settings,
    delete_fn: Callable[..., None] | None = None,
) -> StagedCleanupResponse:
    """Safely clean expired STAGED uploads without deleting finalized or legally held items."""
    resolved_delete = delete_fn or delete_storage_object_server_side
    cleaned = 0
    skipped_hold = 0
    storage_errors = 0

    with open_backend_service_transaction(settings) as conn:
        if not lifecycle_tables_available(conn):
            return StagedCleanupResponse(cleaned_count=0, skipped_hold_count=0, storage_errors=0)

        expired_rows = conn.execute(
            """
            SELECT
                e.id,
                e.grievance_id,
                e.storage_bucket,
                e.storage_object_key,
                (
                    e.legal_hold_protected
                    OR EXISTS (
                        SELECT 1
                        FROM app.retention_holds h
                        WHERE (h.grievance_id = e.grievance_id OR h.attachment_id = e.id)
                          AND h.is_active = true
                    )
                ) AS is_held
            FROM app.grievance_lifecycle_evidence e
            WHERE e.upload_state = 'STAGED'
              AND e.deleted_at IS NULL
              AND e.staging_expires_at IS NOT NULL
              AND e.staging_expires_at < now()
            FOR UPDATE SKIP LOCKED;
            """
        ).fetchall()

        now = datetime.now(UTC)
        for ev_id, _g_id, bucket, object_key, is_held in expired_rows:
            if bool(is_held):
                skipped_hold += 1
                continue
            try:
                resolved_delete(settings=settings, bucket=str(bucket), object_key=str(object_key))
            except Exception:
                storage_errors += 1
                conn.execute(
                    """
                    UPDATE app.grievance_lifecycle_evidence
                    SET upload_state = 'ABANDONED'
                    WHERE id = %s AND upload_state = 'STAGED';
                    """,
                    (ev_id,),
                )
                continue

            res = conn.execute(
                """
                UPDATE app.grievance_lifecycle_evidence
                SET upload_state = 'CLEANED_UP',
                    deleted_at = %s
                WHERE id = %s
                  AND upload_state = 'STAGED'
                  AND legal_hold_protected = false
                  AND NOT EXISTS (
                      SELECT 1
                      FROM app.retention_holds h
                      WHERE (h.grievance_id = %s OR h.attachment_id = %s)
                        AND h.is_active = true
                  );
                """,
                (now, ev_id, _g_id, ev_id),
            )
            if getattr(res, "rowcount", 1) == 0:
                skipped_hold += 1
                continue
            cleaned += 1

    return StagedCleanupResponse(
        cleaned_count=cleaned,
        skipped_hold_count=skipped_hold,
        storage_errors=storage_errors,
    )
