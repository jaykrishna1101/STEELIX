"""P9 Complaint Correction History service with original preservation & P1 guard."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Protocol

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.audit.schemas import AuditEventInput
from app.features.audit.service import record_audit_event
from app.schemas.correction import (
    ALLOWED_CORRECTION_FIELDS,
    CitizenCorrectionHistoryResponse,
    CorrectionDecisionPayload,
    CorrectionFieldChange,
    CorrectionRequestItem,
    CorrectionRequestStatus,
    CreateCorrectionRequestPayload,
    OfficerCorrectionQueueResponse,
    OriginalSubmissionSnapshot,
)
from app.services.officer_queue_service import (
    _build_scope_predicates,
    _load_active_staff_scope,
)

P1_WRITER_UNAVAILABLE_REASON = (
    "Immutable P1 audit writer is not yet integrated. Pending requests are recorded, "
    "but approved corrections cannot be applied without a P1 audit event."
)


class P1AuditEventWriter(Protocol):
    """Typed P1 immutable audit writer interface for applying approved corrections."""

    @property
    def is_available(self) -> bool:
        """Return True only when a real immutable P1 audit writer is wired."""
        ...

    def record_correction_event(
        self,
        conn: object,
        *,
        grievance_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        actor_type: str,
        changed_fields: list[str],
        previous_values: dict[str, str | None],
        new_values: dict[str, str | None],
        correction_reason: str,
        decision_reason: str,
        correlation_id: str,
    ) -> str:
        """Persist immutable P1 audit event and return its event_id."""
        ...


class UnavailableP1AuditWriter:
    """Fail-closed default writer used until Developer B's P1 foundation lands."""

    @property
    def is_available(self) -> bool:
        return False

    def record_correction_event(
        self,
        conn: object,
        *,
        grievance_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        actor_type: str,
        changed_fields: list[str],
        previous_values: dict[str, str | None],
        new_values: dict[str, str | None],
        correction_reason: str,
        decision_reason: str,
        correlation_id: str,
    ) -> str:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=P1_WRITER_UNAVAILABLE_REASON,
        )


class DatabaseP1AuditWriter:
    """Real P1 immutable audit writer backed by app.append_audit_event."""

    @property
    def is_available(self) -> bool:
        return True

    def record_correction_event(
        self,
        conn: object,
        *,
        grievance_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        actor_type: str,
        changed_fields: list[str],
        previous_values: dict[str, str | None],
        new_values: dict[str, str | None],
        correction_reason: str,
        decision_reason: str,
        correlation_id: str,
    ) -> str:
        actor_kind = actor_type if actor_type in {"citizen", "officer", "supervisor"} else "officer"
        event_id = record_audit_event(
            conn,  # type: ignore[arg-type]
            AuditEventInput(
                grievance_id=grievance_id,
                actor_user_id=actor_user_id,
                actor_kind=actor_kind,  # type: ignore[arg-type]
                action="CORRECTION_APPROVED",
                target_table="app.grievances",
                target_id=str(grievance_id),
                policy_version="p9-correction-v1",
                outcome="SUCCEEDED",
                safe_metadata={
                    "changed_fields": changed_fields,
                    "previous_values": previous_values,
                    "new_values": new_values,
                    "change_reason": decision_reason,
                    "correction_reason": correction_reason,
                    "correlation_id": correlation_id,
                },
            ),
            allow_unprovisioned_fallback=False,
        )
        if event_id is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=P1_WRITER_UNAVAILABLE_REASON,
            )
        return str(event_id)


_DEFAULT_WRITER: P1AuditEventWriter = DatabaseP1AuditWriter()


def _safe_reviewer_label(reviewer_id: uuid.UUID | None, actor_id: uuid.UUID) -> str | None:
    if reviewer_id is None:
        return None
    if reviewer_id == actor_id:
        return "You (Staff)"
    digest = hashlib.sha256(str(reviewer_id).encode("utf-8")).hexdigest()[:6].upper()
    return f"Authorized Staff {digest}"


def _build_change_list(
    previous_values: dict[str, object], requested_changes: dict[str, object]
) -> list[CorrectionFieldChange]:
    changes: list[CorrectionFieldChange] = []
    for field_name, req_val in requested_changes.items():
        if field_name not in ALLOWED_CORRECTION_FIELDS:
            continue
        prev_val = previous_values.get(field_name)
        changes.append(
            CorrectionFieldChange(
                field_name=field_name,
                field_label=ALLOWED_CORRECTION_FIELDS[field_name],
                previous_value=str(prev_val) if prev_val is not None else None,
                requested_value=str(req_val) if req_val is not None else None,
            )
        )
    return changes


def _row_to_item(row: tuple[object, ...], actor_id: uuid.UUID) -> CorrectionRequestItem:
    prev_raw = row[3] if isinstance(row[3], dict) else json.loads(str(row[3] or "{}"))
    req_raw = row[4] if isinstance(row[4], dict) else json.loads(str(row[4] or "{}"))
    reviewer_uuid: uuid.UUID | None = row[8]  # type: ignore[assignment]
    return CorrectionRequestItem(
        id=row[0],  # type: ignore[arg-type]
        grievance_id=row[1],  # type: ignore[arg-type]
        tracking_ref=str(row[2]),
        status=str(row[6]),  # type: ignore[arg-type]
        correction_reason=str(row[5]),
        changes=_build_change_list(prev_raw, req_raw),
        grievance_version_at_request=int(row[7]),  # type: ignore[arg-type]
        reviewer_label=_safe_reviewer_label(reviewer_uuid, actor_id),
        reviewed_at=row[9],  # type: ignore[arg-type]
        decision_reason=str(row[10]) if row[10] is not None else None,
        applied_at=row[11],  # type: ignore[arg-type]
        p1_audit_event_id=str(row[12]) if row[12] is not None else None,
        created_at=row[13],  # type: ignore[arg-type]
        updated_at=row[14],  # type: ignore[arg-type]
    )


def _fetch_citizen_grievance(
    conn: object, citizen_id: uuid.UUID, ref_or_id: str
) -> tuple[object, ...]:
    clean_ref = ref_or_id.strip()
    parsed_uuid: uuid.UUID | None = None
    try:
        parsed_uuid = uuid.UUID(clean_ref)
    except ValueError:
        parsed_uuid = None

    if parsed_uuid is not None:
        row = conn.execute(  # type: ignore[attr-defined]
            """
            SELECT
                g.id, g.tracking_ref, g.citizen_user_id, g.status, g.version,
                g.title, g.public_summary, g.category_id, g.jurisdiction_id,
                g.broad_taluka, g.broad_locality, g.created_at
            FROM app.grievances g
            WHERE g.id = %s AND g.citizen_user_id = %s
            LIMIT 1;
            """,
            (parsed_uuid, citizen_id),
        ).fetchone()
    else:
        row = conn.execute(  # type: ignore[attr-defined]
            """
            SELECT
                g.id, g.tracking_ref, g.citizen_user_id, g.status, g.version,
                g.title, g.public_summary, g.category_id, g.jurisdiction_id,
                g.broad_taluka, g.broad_locality, g.created_at
            FROM app.grievances g
            WHERE g.tracking_ref = %s AND g.citizen_user_id = %s
            LIMIT 1;
            """,
            (clean_ref, citizen_id),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Grievance not found.",
        )
    return row


def create_correction_request(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    payload: CreateCorrectionRequestPayload,
    settings: Settings | None = None,
) -> CorrectionRequestItem:
    """Create a PENDING correction request while preserving the original submission."""
    with open_rls_transaction(citizen.user_id, settings) as conn:
        g_row = _fetch_citizen_grievance(conn, citizen.user_id, ref_or_id)
        g_id: uuid.UUID = g_row[0]  # type: ignore[assignment]
        tracking_ref = str(g_row[1])
        g_status = str(g_row[3])
        g_version = int(g_row[4])  # type: ignore[arg-type]

        if g_status in ("DRAFT", "CLOSED"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Correction requests cannot be submitted when status is {g_status}.",
            )

        if payload.expected_version is not None and payload.expected_version != g_version:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Grievance has been modified; refresh before submitting a correction.",
            )

        existing_pending = conn.execute(
            """
            SELECT id FROM app.grievance_correction_requests
            WHERE grievance_id = %s AND status = 'PENDING'
            LIMIT 1;
            """,
            (g_id,),
        ).fetchone()
        if existing_pending is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A pending correction request already exists for this grievance.",
            )

        current_map: dict[str, str | None] = {
            "title": str(g_row[5]),
            "public_summary": str(g_row[6]),
            "category_id": str(g_row[7]),
            "jurisdiction_id": str(g_row[8]) if g_row[8] is not None else None,
            "broad_taluka": str(g_row[9]) if g_row[9] is not None else None,
            "broad_locality": str(g_row[10]) if g_row[10] is not None else None,
        }

        if "category_id" in payload.requested_changes:
            cat_row = conn.execute(
                "SELECT category_id FROM app.category_master WHERE category_id = %s LIMIT 1;",
                (payload.requested_changes["category_id"],),
            ).fetchone()
            if cat_row is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unknown category_id.",
                )

        if "jurisdiction_id" in payload.requested_changes:
            jur_row = conn.execute(
                "SELECT id FROM app.jurisdictions WHERE id = %s LIMIT 1;",
                (uuid.UUID(str(payload.requested_changes["jurisdiction_id"])),),
            ).fetchone()
            if jur_row is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unknown jurisdiction_id.",
                )

        effective_changes: dict[str, str | None] = {}
        previous_values: dict[str, str | None] = {}
        for field_name, new_val in payload.requested_changes.items():
            cur_val = current_map.get(field_name)
            if new_val != cur_val:
                effective_changes[field_name] = new_val
                previous_values[field_name] = cur_val

        if not effective_changes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Proposed values match the current grievance values.",
            )

        # Ensure immutable original snapshot exists before recording any correction
        conn.execute(
            """
            INSERT INTO app.grievance_original_snapshots (
                grievance_id,
                original_title,
                original_public_summary,
                original_category_id,
                original_jurisdiction_id,
                original_broad_taluka,
                original_broad_locality,
                original_submitted_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (grievance_id) DO NOTHING;
            """,
            (
                g_id,
                g_row[5],
                g_row[6],
                g_row[7],
                g_row[8],
                g_row[9],
                g_row[10],
                g_row[11],
            ),
        )

        inserted = conn.execute(
            """
            INSERT INTO app.grievance_correction_requests (
                grievance_id,
                requested_by_user_id,
                previous_values,
                requested_changes,
                correction_reason,
                status,
                grievance_version_at_request
            )
            VALUES (%s, %s, %s::jsonb, %s::jsonb, %s, 'PENDING', %s)
            RETURNING
                id, grievance_id, %s AS tracking_ref, previous_values, requested_changes,
                correction_reason, status, grievance_version_at_request,
                reviewed_by_user_id, reviewed_at, decision_reason, applied_at,
                p1_audit_event_id, created_at, updated_at;
            """,
            (
                g_id,
                citizen.user_id,
                json.dumps(previous_values),
                json.dumps(effective_changes),
                payload.correction_reason,
                g_version,
                tracking_ref,
            ),
        ).fetchone()

    assert inserted is not None
    return _row_to_item(inserted, citizen.user_id)


def get_citizen_correction_history(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    writer: P1AuditEventWriter | None = None,
    settings: Settings | None = None,
) -> CitizenCorrectionHistoryResponse:
    """Return original snapshot, current accepted values, and correction history."""
    active_writer = writer if writer is not None else _DEFAULT_WRITER
    with open_rls_transaction(citizen.user_id, settings) as conn:
        g_row = _fetch_citizen_grievance(conn, citizen.user_id, ref_or_id)
        g_id: uuid.UUID = g_row[0]  # type: ignore[assignment]
        tracking_ref = str(g_row[1])
        g_version = int(g_row[4])  # type: ignore[arg-type]

        snap_row = conn.execute(
            """
            SELECT
                grievance_id, original_title, original_public_summary,
                original_category_id, original_jurisdiction_id,
                original_broad_taluka, original_broad_locality, original_submitted_at
            FROM app.grievance_original_snapshots
            WHERE grievance_id = %s
            LIMIT 1;
            """,
            (g_id,),
        ).fetchone()

        req_rows = conn.execute(
            """
            SELECT
                cr.id, cr.grievance_id, %s AS tracking_ref,
                cr.previous_values, cr.requested_changes,
                cr.correction_reason, cr.status, cr.grievance_version_at_request,
                cr.reviewed_by_user_id, cr.reviewed_at, cr.decision_reason,
                cr.applied_at, cr.p1_audit_event_id, cr.created_at, cr.updated_at
            FROM app.grievance_correction_requests cr
            WHERE cr.grievance_id = %s
            ORDER BY cr.created_at DESC, cr.id DESC;
            """,
            (tracking_ref, g_id),
        ).fetchall()

    original = (
        OriginalSubmissionSnapshot(
            grievance_id=snap_row[0],
            original_title=str(snap_row[1]),
            original_public_summary=str(snap_row[2]),
            original_category_id=str(snap_row[3]),
            original_jurisdiction_id=snap_row[4],
            original_broad_taluka=str(snap_row[5]) if snap_row[5] is not None else None,
            original_broad_locality=str(snap_row[6]) if snap_row[6] is not None else None,
            original_submitted_at=snap_row[7],
        )
        if snap_row is not None
        else OriginalSubmissionSnapshot(
            grievance_id=g_id,
            original_title=str(g_row[5]),
            original_public_summary=str(g_row[6]),
            original_category_id=str(g_row[7]),
            original_jurisdiction_id=g_row[8],  # type: ignore[arg-type]
            original_broad_taluka=str(g_row[9]) if g_row[9] is not None else None,
            original_broad_locality=str(g_row[10]) if g_row[10] is not None else None,
            original_submitted_at=g_row[11],  # type: ignore[arg-type]
        )
    )

    current_values: dict[str, str | None] = {
        "title": str(g_row[5]),
        "public_summary": str(g_row[6]),
        "category_id": str(g_row[7]),
        "jurisdiction_id": str(g_row[8]) if g_row[8] is not None else None,
        "broad_taluka": str(g_row[9]) if g_row[9] is not None else None,
        "broad_locality": str(g_row[10]) if g_row[10] is not None else None,
    }

    return CitizenCorrectionHistoryResponse(
        grievance_id=g_id,
        tracking_ref=tracking_ref,
        current_version=g_version,
        original_submission=original,
        current_values=current_values,
        requests=[_row_to_item(r, citizen.user_id) for r in req_rows],
        p1_audit_writer_available=active_writer.is_available,
        p1_unavailable_reason=(
            None if active_writer.is_available else P1_WRITER_UNAVAILABLE_REASON
        ),
    )


def cancel_correction_request(
    citizen: AuthenticatedCitizen,
    ref_or_id: str,
    request_id: uuid.UUID,
    settings: Settings | None = None,
) -> CorrectionRequestItem:
    """Allow the owning citizen to cancel their own PENDING correction request."""
    with open_rls_transaction(citizen.user_id, settings) as conn:
        g_row = _fetch_citizen_grievance(conn, citizen.user_id, ref_or_id)
        g_id: uuid.UUID = g_row[0]  # type: ignore[assignment]
        tracking_ref = str(g_row[1])

        updated = conn.execute(
            """
            UPDATE app.grievance_correction_requests
            SET status = 'CANCELLED', updated_at = %s
            WHERE id = %s AND grievance_id = %s AND requested_by_user_id = %s AND status = 'PENDING'
            RETURNING
                id, grievance_id, %s AS tracking_ref, previous_values, requested_changes,
                correction_reason, status, grievance_version_at_request,
                reviewed_by_user_id, reviewed_at, decision_reason, applied_at,
                p1_audit_event_id, created_at, updated_at;
            """,
            (datetime.now(UTC), request_id, g_id, citizen.user_id, tracking_ref),
        ).fetchone()

        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Pending correction request not found or cannot be cancelled.",
            )

    return _row_to_item(updated, citizen.user_id)


def list_officer_correction_requests(
    actor: AuthenticatedCitizen,
    status_filter: CorrectionRequestStatus | None = None,
    limit: int = 20,
    offset: int = 0,
    writer: P1AuditEventWriter | None = None,
    settings: Settings | None = None,
) -> OfficerCorrectionQueueResponse:
    """List correction requests for grievances within the officer/supervisor RLS scope."""
    active_writer = writer if writer is not None else _DEFAULT_WRITER
    with open_rls_transaction(actor.user_id, settings) as conn:
        permitted_depts = _load_active_staff_scope(conn, actor.user_id)
        scope_sql, scope_params = _build_scope_predicates(actor.user_id, permitted_depts, None)

        clauses = [scope_sql]
        params: list[object] = list(scope_params)
        if status_filter is not None:
            clauses.append("cr.status = %s")
            params.append(status_filter)

        where_sql = " AND ".join(clauses)
        total_row = conn.execute(
            f"""
            SELECT COUNT(*)
            FROM app.grievance_correction_requests cr
            JOIN app.grievances g ON g.id = cr.grievance_id
            WHERE {where_sql};
            """,
            tuple(params),
        ).fetchone()
        total = int(total_row[0]) if total_row else 0

        rows = conn.execute(
            f"""
            SELECT
                cr.id, cr.grievance_id, g.tracking_ref,
                cr.previous_values, cr.requested_changes,
                cr.correction_reason, cr.status, cr.grievance_version_at_request,
                cr.reviewed_by_user_id, cr.reviewed_at, cr.decision_reason,
                cr.applied_at, cr.p1_audit_event_id, cr.created_at, cr.updated_at
            FROM app.grievance_correction_requests cr
            JOIN app.grievances g ON g.id = cr.grievance_id
            WHERE {where_sql}
            ORDER BY cr.created_at DESC, cr.id DESC
            LIMIT %s OFFSET %s;
            """,
            (*params, limit, offset),
        ).fetchall()

    return OfficerCorrectionQueueResponse(
        requests=[_row_to_item(r, actor.user_id) for r in rows],
        total=total,
        p1_audit_writer_available=active_writer.is_available,
        p1_unavailable_reason=(
            None if active_writer.is_available else P1_WRITER_UNAVAILABLE_REASON
        ),
    )


def review_correction_request(
    actor: AuthenticatedCitizen,
    request_id: uuid.UUID,
    *,
    approve: bool,
    payload: CorrectionDecisionPayload,
    writer: P1AuditEventWriter | None = None,
    settings: Settings | None = None,
) -> CorrectionRequestItem:
    """Approve (with atomic P1 audit write) or reject a scoped correction request."""
    active_writer = writer if writer is not None else _DEFAULT_WRITER

    with open_rls_transaction(actor.user_id, settings) as conn:
        permitted_depts = _load_active_staff_scope(conn, actor.user_id)
        scope_sql, scope_params = _build_scope_predicates(actor.user_id, permitted_depts, None)
        actor_role = (
            "supervisor" if any(d.role == "supervisor" for d in permitted_depts) else "officer"
        )

        row = conn.execute(
            f"""
            SELECT
                cr.id, cr.grievance_id, g.tracking_ref,
                cr.previous_values, cr.requested_changes,
                cr.correction_reason, cr.status, cr.grievance_version_at_request,
                cr.requested_by_user_id, g.version
            FROM app.grievance_correction_requests cr
            JOIN app.grievances g ON g.id = cr.grievance_id
            WHERE {scope_sql}
              AND cr.id = %s
            LIMIT 1;
            """,
            (*scope_params, request_id),
        ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Authorized correction request not found.",
            )

        g_id: uuid.UUID = row[1]  # type: ignore[assignment]
        tracking_ref = str(row[2])
        prev_raw = row[3] if isinstance(row[3], dict) else json.loads(str(row[3] or "{}"))
        req_raw = row[4] if isinstance(row[4], dict) else json.loads(str(row[4] or "{}"))
        corr_reason = str(row[5])
        req_status = str(row[6])
        req_version = int(row[7])  # type: ignore[arg-type]
        requester_id: uuid.UUID = row[8]  # type: ignore[assignment]
        current_version = int(row[9])  # type: ignore[arg-type]

        if requester_id == actor.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Requesters cannot approve or review their own correction request.",
            )

        if req_status != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Correction request is already {req_status}.",
            )

        now_utc = datetime.now(UTC)

        if not approve:
            rejected = conn.execute(
                """
                UPDATE app.grievance_correction_requests
                SET status = 'REJECTED',
                    reviewed_by_user_id = %s,
                    reviewed_at = %s,
                    decision_reason = %s,
                    updated_at = %s
                WHERE id = %s
                RETURNING
                    id, grievance_id, %s AS tracking_ref, previous_values, requested_changes,
                    correction_reason, status, grievance_version_at_request,
                    reviewed_by_user_id, reviewed_at, decision_reason, applied_at,
                    p1_audit_event_id, created_at, updated_at;
                """,
                (
                    actor.user_id,
                    now_utc,
                    payload.decision_reason,
                    now_utc,
                    request_id,
                    tracking_ref,
                ),
            ).fetchone()
            assert rejected is not None
            return _row_to_item(rejected, actor.user_id)

        if not active_writer.is_available:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=P1_WRITER_UNAVAILABLE_REASON,
            )

        if current_version != req_version:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Grievance version changed since request submission; cannot apply.",
            )

        # Record immutable P1 audit event FIRST inside the same transaction
        changed_fields = [k for k in req_raw.keys() if k in ALLOWED_CORRECTION_FIELDS]
        p1_event_id = active_writer.record_correction_event(
            conn,
            grievance_id=g_id,
            actor_user_id=actor.user_id,
            actor_type=actor_role,
            changed_fields=changed_fields,
            previous_values={
                k: (str(prev_raw[k]) if prev_raw.get(k) is not None else None)
                for k in changed_fields
            },
            new_values={
                k: (str(req_raw[k]) if req_raw.get(k) is not None else None) for k in changed_fields
            },
            correction_reason=corr_reason,
            decision_reason=payload.decision_reason,
            correlation_id=str(request_id),
        )

        # Apply allowlisted fields atomically to app.grievances
        set_parts: list[str] = ["version = version + 1", "updated_at = %s"]
        update_params: list[object] = [now_utc]
        for col in changed_fields:
            set_parts.append(f"{col} = %s")
            val = req_raw[col]
            update_params.append(uuid.UUID(str(val)) if col == "jurisdiction_id" else val)

        update_params.extend([g_id, req_version])
        updated_g = conn.execute(
            f"""
            UPDATE app.grievances
            SET {", ".join(set_parts)}
            WHERE id = %s AND version = %s
            RETURNING version;
            """,
            tuple(update_params),
        ).fetchone()
        if updated_g is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Concurrent grievance modification detected.",
            )

        approved = conn.execute(
            """
            UPDATE app.grievance_correction_requests
            SET status = 'APPROVED',
                reviewed_by_user_id = %s,
                reviewed_at = %s,
                decision_reason = %s,
                applied_at = %s,
                p1_audit_event_id = %s,
                updated_at = %s
            WHERE id = %s
            RETURNING
                id, grievance_id, %s AS tracking_ref, previous_values, requested_changes,
                correction_reason, status, grievance_version_at_request,
                reviewed_by_user_id, reviewed_at, decision_reason, applied_at,
                p1_audit_event_id, created_at, updated_at;
            """,
            (
                actor.user_id,
                now_utc,
                payload.decision_reason,
                now_utc,
                p1_event_id,
                now_utc,
                request_id,
                tracking_ref,
            ),
        ).fetchone()
        assert approved is not None
        return _row_to_item(approved, actor.user_id)
