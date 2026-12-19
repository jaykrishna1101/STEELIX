"""RLS-scoped consent capture, listing, and revocation services (LS-205 P3)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

import psycopg
from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.consent.schemas import (
    CONSENT_PURPOSE_CATALOG,
    CONSENT_PURPOSE_MAP,
    ConsentListResponse,
    ConsentRecordResponse,
    GrantConsentRequest,
    RevokeConsentRequest,
)

logger = logging.getLogger(__name__)


def _row_to_response(row: tuple[object, ...]) -> ConsentRecordResponse:
    return ConsentRecordResponse(
        id=row[0],  # type: ignore[arg-type]
        actor_user_id=row[1],  # type: ignore[arg-type]
        purpose=row[2],  # type: ignore[arg-type]
        consent_version=str(row[3]),
        grievance_id=row[4],  # type: ignore[arg-type]
        status=row[5],  # type: ignore[arg-type]
        context_note=row[6],  # type: ignore[arg-type]
        granted_at=row[7],  # type: ignore[arg-type]
        revoked_at=row[8],  # type: ignore[arg-type]
        revocation_reason=row[9],  # type: ignore[arg-type]
    )


def list_citizen_consents(
    citizen: AuthenticatedCitizen,
    settings: Settings,
) -> ConsentListResponse:
    """List authoritative consent purposes and the signed-in citizen's consent records."""
    try:
        with open_rls_transaction(citizen.user_id, settings=settings) as conn:
            rows = conn.execute(
                """
                SELECT
                    id,
                    actor_user_id,
                    purpose,
                    consent_version,
                    grievance_id,
                    status,
                    context_note,
                    granted_at,
                    revoked_at,
                    revocation_reason
                FROM app.consent_records
                WHERE actor_user_id = %s
                ORDER BY granted_at DESC, id DESC;
                """,
                (citizen.user_id,),
            ).fetchall()
    except (psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege) as exc:
        logger.warning(
            "Consent records table unavailable (%s); awaiting DB steward migration P3.",
            type(exc).__name__,
        )
        return ConsentListResponse(
            purposes=list(CONSENT_PURPOSE_CATALOG),
            records=[],
            persistence_mode="migration_pending",
        )

    return ConsentListResponse(
        purposes=list(CONSENT_PURPOSE_CATALOG),
        records=[_row_to_response(r) for r in rows],
        persistence_mode="database",
    )


def grant_citizen_consent(
    citizen: AuthenticatedCitizen,
    payload: GrantConsentRequest,
    settings: Settings,
) -> ConsentRecordResponse:
    """Persist an explicit GRANTED consent record for the authenticated citizen."""
    catalog_entry = CONSENT_PURPOSE_MAP[payload.purpose]
    if payload.consent_version != catalog_entry.active_version:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Invalid consent_version '{payload.consent_version}' for {payload.purpose}; "
                f"expected '{catalog_entry.active_version}'."
            ),
        )

    try:
        with open_rls_transaction(citizen.user_id, settings=settings) as conn:
            if payload.grievance_id is not None:
                owned = conn.execute(
                    """
                    SELECT 1
                    FROM app.grievances
                    WHERE id = %s AND citizen_user_id = %s;
                    """,
                    (payload.grievance_id, citizen.user_id),
                ).fetchone()
                if owned is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Target grievance not found.",
                    )

            row = conn.execute(
                """
                INSERT INTO app.consent_records (
                    actor_user_id,
                    purpose,
                    consent_version,
                    grievance_id,
                    status,
                    context_note,
                    granted_at
                )
                VALUES (%s, %s, %s, %s, 'GRANTED', %s, %s)
                RETURNING
                    id,
                    actor_user_id,
                    purpose,
                    consent_version,
                    grievance_id,
                    status,
                    context_note,
                    granted_at,
                    revoked_at,
                    revocation_reason;
                """,
                (
                    citizen.user_id,
                    payload.purpose,
                    payload.consent_version,
                    payload.grievance_id,
                    payload.context_note,
                    datetime.now(UTC),
                ),
            ).fetchone()
    except (psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Consent storage is awaiting database migration by the DB steward.",
        ) from exc

    assert row is not None
    return _row_to_response(row)


def revoke_citizen_consent(
    citizen: AuthenticatedCitizen,
    consent_id: uuid.UUID,
    payload: RevokeConsentRequest,
    settings: Settings,
) -> ConsentRecordResponse:
    """Revoke an active, revocable consent record belonging to the authenticated citizen."""
    try:
        with open_rls_transaction(citizen.user_id, settings=settings) as conn:
            existing = conn.execute(
                """
                SELECT purpose, status
                FROM app.consent_records
                WHERE id = %s AND actor_user_id = %s;
                """,
                (consent_id, citizen.user_id),
            ).fetchone()

            if existing is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Consent record not found.",
                )

            purpose, current_status = existing
            catalog_entry = CONSENT_PURPOSE_MAP.get(purpose)
            if catalog_entry is not None and not catalog_entry.revocable:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Mandatory submission routing consent cannot be revoked retroactively.",
                )
            if current_status == "REVOKED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Consent record has already been revoked.",
                )

            row = conn.execute(
                """
                UPDATE app.consent_records
                SET status = 'REVOKED',
                    revoked_at = %s,
                    revocation_reason = %s
                WHERE id = %s AND actor_user_id = %s AND status = 'GRANTED'
                RETURNING
                    id,
                    actor_user_id,
                    purpose,
                    consent_version,
                    grievance_id,
                    status,
                    context_note,
                    granted_at,
                    revoked_at,
                    revocation_reason;
                """,
                (datetime.now(UTC), payload.reason, consent_id, citizen.user_id),
            ).fetchone()
    except (psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Consent storage is awaiting database migration by the DB steward.",
        ) from exc

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Consent record not found.",
        )
    return _row_to_response(row)
