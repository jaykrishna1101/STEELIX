"""Service layer for P4 Identity Anonymisation and Privacy-Guarded Projections."""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status
from psycopg import Connection, errors

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.governance_auth import (
    authorize_grievance_staff_scope,
    get_active_staff_assignments,
)
from app.features.identity_anonymisation.schemas import (
    AnonymisedGrievanceProjection,
    BatchSafeExportRequest,
    BatchSafeExportResponse,
    DisclosureAudience,
)

_FREE_TEXT_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_FREE_TEXT_PHONE_RE = re.compile(r"(?:\+?91[\s\-]*)?(?:[6-9]\d{9}|\d{5}[\s\-]\d{5})\b")
_FREE_TEXT_AADHAAR_RE = re.compile(r"\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b")


def redact_public_free_text(raw: str | None) -> str:
    """Scrub personal emails, phone numbers, and 12-digit IDs from public-projected text."""
    text = (raw or "").strip()
    if not text:
        return ""
    text = _FREE_TEXT_EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = _FREE_TEXT_PHONE_RE.sub("[REDACTED_PHONE]", text)
    text = _FREE_TEXT_AADHAAR_RE.sub("[REDACTED_ID]", text)
    return text


def mask_contact(raw_contact: str | None) -> str | None:
    """Mask phone or email contact while retaining safe non-identifying hint."""
    if not raw_contact or not raw_contact.strip():
        return None
    val = raw_contact.strip()
    if "@" in val:
        parts = val.split("@", 1)
        user_part, domain = parts[0], parts[1]
        masked_user = user_part[:2] + "****" if len(user_part) > 2 else "****"
        return f"{masked_user}@{domain}"
    # Numeric phone hint
    digits = [c for c in val if c.isdigit()]
    if len(digits) >= 6:
        last4 = "".join(digits[-4:])
        return f"+91 ******{last4}"
    return "****"


def generate_pseudonym(tracking_ref: str, is_sensitive: bool, identity_hiding: bool) -> str:
    """Generate deterministic non-reversible pseudonymous label for complainant."""
    if is_sensitive or identity_hiding:
        return "Confidential Complainant"
    digest = hashlib.sha256(tracking_ref.encode("utf-8")).hexdigest()[:6]
    return f"Citizen #{digest}"


def log_disclosure_audit(
    conn: Connection[Any],
    grievance_id: uuid.UUID,
    user_id: uuid.UUID,
    audience: str,
    redacted_fields: list[str],
    rule: str,
) -> str:
    """Persist disclosure audit event; fail closed on auth/DB errors rather than 200."""
    with conn.cursor() as cur:
        try:
            cur.execute("SAVEPOINT p4_audit_sp;")
            cur.execute(
                """
                INSERT INTO app.data_disclosure_audit_logs (
                    grievance_id, requested_by_user_id, audience,
                    fields_redacted, anonymisation_rule_applied
                ) VALUES (%s, %s, %s, %s, %s)
                """,
                (grievance_id, user_id, audience, redacted_fields, rule),
            )
            cur.execute("RELEASE SAVEPOINT p4_audit_sp;")
            return "persisted"
        except (errors.UndefinedTable, errors.UndefinedColumn):
            cur.execute("ROLLBACK TO SAVEPOINT p4_audit_sp;")
            return "migration_pending"
        except errors.InsufficientPrivilege as exc:
            cur.execute("ROLLBACK TO SAVEPOINT p4_audit_sp;")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Disclosure audit permission denied for active user scope.",
            ) from exc
        except Exception as exc:
            cur.execute("ROLLBACK TO SAVEPOINT p4_audit_sp;")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to record privacy disclosure audit log.",
            ) from exc


def _project_anonymised_grievance_with_audit(
    ref_or_id: str,
    actor_id: uuid.UUID,
    audience: DisclosureAudience,
    settings: Settings,
) -> tuple[AnonymisedGrievanceProjection, str]:
    """Fetch grievance for active scoped staff and return privacy-safe projection + audit status."""
    with open_rls_transaction(actor_id, settings=settings) as conn:
        assignments = get_active_staff_assignments(conn, actor_id)
        if not assignments:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Active departmental staff assignment is required for case privacy inspection."
                ),
            )

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    g.id,
                    g.tracking_ref,
                    g.title,
                    g.status,
                    g.priority,
                    COALESCE(c.category_name, 'General Civic Issue'),
                    COALESCE(g.broad_locality, 'Nagpur Urban'),
                    COALESCE(g.broad_taluka, 'Nagpur'),
                    g.is_sensitive,
                    g.identity_hiding,
                    g.created_at,
                    g.updated_at,
                    g.department_id,
                    g.jurisdiction_id
                FROM app.grievances g
                LEFT JOIN app.category_master c ON c.category_id = g.category_id
                WHERE g.tracking_ref = %s OR g.id::text = %s
                LIMIT 1
                """,
                (ref_or_id, ref_or_id),
            )
            row = cur.fetchone()

        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Grievance '{ref_or_id}' not found.",
            )

        g_id, ref, raw_title, g_status, priority, cat_name, locality, taluka = row[:8]
        is_sensitive, identity_hiding, created_at, updated_at = row[8:12]
        dept_id = row[12] if len(row) > 12 and isinstance(row[12], uuid.UUID) else None
        juris_id = row[13] if len(row) > 13 and isinstance(row[13], uuid.UUID) else None

        authorize_grievance_staff_scope(
            assignments,
            department_id=dept_id,
            jurisdiction_id=juris_id,
            is_sensitive=bool(is_sensitive),
        )

        redacted_fields = [
            "exact_gps_coordinates",
            "citizen_full_name",
            "citizen_phone",
            "raw_complaint_text",
        ]

        if is_sensitive or identity_hiding:
            title = f"[Protected Redaction - {cat_name}]"
            redacted_fields.append("raw_title")
        else:
            title = redact_public_free_text(str(raw_title or ""))
            if title != str(raw_title or "").strip():
                redacted_fields.append("title_pii")

        safe_locality = redact_public_free_text(str(locality or "")) or None
        pseudonym = generate_pseudonym(ref, bool(is_sensitive), bool(identity_hiding))

        audit_status = log_disclosure_audit(
            conn=conn,
            grievance_id=g_id,
            user_id=actor_id,
            audience=audience,
            redacted_fields=redacted_fields,
            rule="DPDP_SENSITIVE_PII_REDACTION_V1",
        )

    projection = AnonymisedGrievanceProjection(
        id=g_id,
        tracking_ref=ref,
        title=title,
        canonical_status=g_status,
        priority=priority,
        category_name=cat_name,
        broad_locality=safe_locality,
        broad_taluka=taluka,
        pseudonym_reporter=pseudonym,
        masked_contact=None,
        exact_coordinates_withheld=True,
        is_sensitive=bool(is_sensitive),
        redacted_fields=redacted_fields,
        created_at=created_at or datetime.now(),
        updated_at=updated_at or datetime.now(),
    )
    return projection, audit_status


def get_anonymised_grievance(
    ref_or_id: str,
    actor_id: uuid.UUID,
    audience: DisclosureAudience,
    settings: Settings,
) -> AnonymisedGrievanceProjection:
    """Fetch grievance and return privacy-safe projection with PII stripped."""
    projection, _audit_status = _project_anonymised_grievance_with_audit(
        ref_or_id, actor_id, audience, settings
    )
    return projection


def batch_safe_export(
    actor_id: uuid.UUID,
    payload: BatchSafeExportRequest,
    settings: Settings,
) -> BatchSafeExportResponse:
    """Project grievances for authorized staff without leaking unauthorized items."""
    with open_rls_transaction(actor_id, settings=settings) as conn:
        assignments = get_active_staff_assignments(conn, actor_id)
        if not assignments:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Active departmental staff assignment is required for safe batch export.",
            )

    items: list[AnonymisedGrievanceProjection] = []
    audit_mode: str = "persisted"

    for g_id in payload.grievance_ids:
        try:
            proj, item_audit = _project_anonymised_grievance_with_audit(
                str(g_id), actor_id, payload.audience, settings
            )
            if item_audit != "persisted":
                audit_mode = "migration_pending"
            items.append(proj)
        except HTTPException as exc:
            if exc.status_code == status.HTTP_404_NOT_FOUND:
                continue
            raise

    return BatchSafeExportResponse(
        items=items,
        total_processed=len(items),
        audience=payload.audience,
        audit_storage_mode=audit_mode,  # type: ignore[arg-type]
    )
