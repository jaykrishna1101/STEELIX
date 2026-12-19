"""Service layer for P8 Data Retention, Legal Holds, and Safe Archival Execution."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from psycopg import Connection, errors

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.audit.schemas import AuditEventInput
from app.features.audit.service import record_audit_event
from app.features.governance_auth import require_governance_admin_or_supervisor
from app.features.retention_policies.schemas import (
    LegalHoldListResponse,
    LegalHoldRecord,
    LegalHoldRequest,
    LegalHoldResponse,
    RetentionExecutionRequest,
    RetentionExecutionResponse,
    RetentionPoliciesListResponse,
    RetentionPolicyItem,
    RetentionSimulationRequest,
    RetentionSimulationResponse,
    StagedCleanupExecutionResponse,
)

_RETENTION_AUTH_DETAIL = (
    "Active platform administrator or supervisor access is required for retention governance."
)

_DEFAULT_POLICIES: list[RetentionPolicyItem] = [
    RetentionPolicyItem(
        data_category="GRIEVANCE_CASE_DATA",
        retention_days=2555,
        retention_years_approx=7.0,
        action_on_expiry="ARCHIVE",
        is_active=True,
        legal_basis="Public Records Act & Maharashtra e-Governance Policy",
    ),
    RetentionPolicyItem(
        data_category="EVIDENCE_ATTACHMENTS",
        retention_days=1095,
        retention_years_approx=3.0,
        action_on_expiry="SOFT_DELETE",
        is_active=True,
        legal_basis="DPDP Storage Limitation & Evidence Retention Rules",
    ),
    RetentionPolicyItem(
        data_category="CITIZEN_PII_PRIVATE_DETAILS",
        retention_days=365,
        retention_years_approx=1.0,
        action_on_expiry="PURGE_PII",
        is_active=True,
        legal_basis="DPDP Section 8(7) Purpose Fulfillment & Minimisation",
    ),
    RetentionPolicyItem(
        data_category="AUDIT_LOGS",
        retention_days=3650,
        retention_years_approx=10.0,
        action_on_expiry="IMMUTABLE_PRESERVE",
        is_active=True,
        legal_basis="Comptroller & Auditor General Audit Trail Regulations",
    ),
]


def _sync_lifecycle_hold_flag(
    cur: object,
    grievance_id: uuid.UUID,
    *,
    force_active: bool | None = None,
) -> None:
    """Keep app.grievance_lifecycle_evidence.legal_hold_protected synchronized under lock."""
    try:
        cur.execute("SAVEPOINT p8_lifecycle_hold_sp;")  # type: ignore[attr-defined]
        if force_active is True:
            cur.execute(  # type: ignore[attr-defined]
                """
                UPDATE app.grievance_lifecycle_evidence
                SET legal_hold_protected = true
                WHERE grievance_id = %s
                """,
                (grievance_id,),
            )
        else:
            cur.execute(  # type: ignore[attr-defined]
                """
                UPDATE app.grievance_lifecycle_evidence e
                SET legal_hold_protected = EXISTS (
                    SELECT 1 FROM app.retention_holds h
                    WHERE h.grievance_id = e.grievance_id
                      AND h.is_active = true
                      AND (h.attachment_id IS NULL OR h.attachment_id = e.id)
                )
                WHERE e.grievance_id = %s
                """,
                (grievance_id,),
            )
        cur.execute("RELEASE SAVEPOINT p8_lifecycle_hold_sp;")  # type: ignore[attr-defined]
    except (errors.UndefinedTable, errors.UndefinedColumn):
        cur.execute("ROLLBACK TO SAVEPOINT p8_lifecycle_hold_sp;")  # type: ignore[attr-defined]


def _authorize_retention(conn: Connection[object], user_id: uuid.UUID) -> None:
    require_governance_admin_or_supervisor(conn, user_id, detail=_RETENTION_AUTH_DETAIL)


def list_retention_policies(
    user_id: uuid.UUID,
    settings: Settings,
) -> RetentionPoliciesListResponse:
    """Return active statutory retention schedules and count of active legal holds."""
    with open_rls_transaction(user_id, settings=settings) as conn:
        _authorize_retention(conn, user_id)
        with conn.cursor() as cur:
            try:
                cur.execute("SAVEPOINT p8_holds_sp;")
                cur.execute("SELECT COUNT(*) FROM app.retention_holds WHERE is_active = true")
                active_holds = int((cur.fetchone() or (0,))[0])
                cur.execute("RELEASE SAVEPOINT p8_holds_sp;")
            except errors.InsufficientPrivilege as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_holds_sp;")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_RETENTION_AUTH_DETAIL,
                ) from exc
            except (errors.UndefinedTable, errors.UndefinedColumn) as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_holds_sp;")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Retention holds storage table is not provisioned on this database.",
                ) from exc
            except Exception as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_holds_sp;")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Unable to load active retention hold count.",
                ) from exc

    return RetentionPoliciesListResponse(
        policies=_DEFAULT_POLICIES,
        active_holds_count=active_holds,
    )


def simulate_retention_run(
    user_id: uuid.UUID,
    payload: RetentionSimulationRequest,
    settings: Settings,
) -> RetentionSimulationResponse:
    """Compute dry-run metrics for records eligible for archival vs protected by hold."""
    if payload.data_category != "EVIDENCE_ATTACHMENTS":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Automated simulation is currently implemented only for 'EVIDENCE_ATTACHMENTS'; "
                f"category '{payload.data_category}' requires manual evaluation."
            ),
        )

    policy = next((p for p in _DEFAULT_POLICIES if p.data_category == payload.data_category), None)
    retention_days = policy.retention_days if policy else 1095

    with open_rls_transaction(user_id, settings=settings) as conn:
        _authorize_retention(conn, user_id)
        with conn.cursor() as cur:
            try:
                cur.execute("SAVEPOINT p8_sim_sp;")
                cur.execute(
                    "SELECT COUNT(*) FROM app.grievance_attachments WHERE deleted_at IS NULL"
                )
                total_items = int((cur.fetchone() or (0,))[0])

                cutoff = datetime.now(UTC) - timedelta(days=retention_days)
                cur.execute(
                    """
                    SELECT COUNT(*) FROM app.grievance_attachments a
                    WHERE a.deleted_at IS NULL AND a.created_at < %s
                      AND NOT EXISTS (
                          SELECT 1 FROM app.retention_holds h
                          WHERE (h.attachment_id = a.id OR h.grievance_id = a.grievance_id)
                            AND h.is_active = true
                      )
                    """,
                    (cutoff,),
                )
                eligible_items = int((cur.fetchone() or (0,))[0])

                cur.execute(
                    """
                    SELECT COUNT(*) FROM app.grievance_attachments a
                    WHERE a.deleted_at IS NULL AND a.created_at < %s
                      AND EXISTS (
                          SELECT 1 FROM app.retention_holds h
                          WHERE (h.attachment_id = a.id OR h.grievance_id = a.grievance_id)
                            AND h.is_active = true
                      )
                    """,
                    (cutoff,),
                )
                held_items = int((cur.fetchone() or (0,))[0])
                cur.execute("RELEASE SAVEPOINT p8_sim_sp;")
            except errors.InsufficientPrivilege as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_sim_sp;")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_RETENTION_AUTH_DETAIL,
                ) from exc
            except Exception as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_sim_sp;")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Unable to evaluate retention simulation against database policy state.",
                ) from exc

    return RetentionSimulationResponse(
        data_category=payload.data_category,
        retention_days=retention_days,
        items_evaluated=total_items,
        items_eligible_for_archival=eligible_items,
        items_protected_by_hold=held_items,
        simulation_timestamp=datetime.now(UTC),
    )


def execute_retention_policy(
    user_id: uuid.UUID,
    payload: RetentionExecutionRequest,
    settings: Settings,
) -> RetentionExecutionResponse:
    """Soft-delete expired complaint attachment rows only while enforcing active legal holds.

    Never touches `app.grievance_lifecycle_evidence`, `app.grievance_resolution_attempts`,
    or `app.grievance_disputes`, and never deletes Supabase Storage binaries.
    """
    if payload.data_category != "EVIDENCE_ATTACHMENTS":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Automated execution is currently implemented only for 'EVIDENCE_ATTACHMENTS'; "
                f"category '{payload.data_category}' requires manual archival workflow."
            ),
        )

    exec_id = uuid.uuid4()
    archived_count = 0
    held_count = 0
    storage_mode = "persisted"

    with open_rls_transaction(user_id, settings=settings) as conn:
        _authorize_retention(conn, user_id)
        with conn.cursor() as cur:
            try:
                cur.execute("SAVEPOINT p8_exec_sp;")
                policy = next(
                    (p for p in _DEFAULT_POLICIES if p.data_category == payload.data_category), None
                )
                days = policy.retention_days if policy else 1095
                cutoff = datetime.now(UTC) - timedelta(days=days)

                # Recheck active holds live inside the write transaction; never touch
                # lifecycle resolution/dispute evidence or binary storage objects.
                cur.execute(
                    """
                    UPDATE app.grievance_attachments a
                    SET deleted_at = now()
                    WHERE a.deleted_at IS NULL AND a.created_at < %s
                      AND NOT EXISTS (
                          SELECT 1 FROM app.retention_holds h
                          WHERE (h.attachment_id = a.id OR h.grievance_id = a.grievance_id)
                            AND h.is_active = true
                      )
                    """,
                    (cutoff,),
                )
                archived_count = cur.rowcount or 0

                cur.execute(
                    """
                    SELECT COUNT(*) FROM app.grievance_attachments a
                    WHERE a.deleted_at IS NULL AND a.created_at < %s
                      AND EXISTS (
                          SELECT 1 FROM app.retention_holds h
                          WHERE (h.attachment_id = a.id OR h.grievance_id = a.grievance_id)
                            AND h.is_active = true
                      )
                    """,
                    (cutoff,),
                )
                held_count = int((cur.fetchone() or (0,))[0])

                cur.execute(
                    """
                    INSERT INTO app.retention_execution_logs (
                        id, data_category, items_evaluated, items_archived,
                        items_held, execution_mode, executed_by
                    ) VALUES (%s, %s, %s, %s, %s, 'EXECUTION', %s)
                    """,
                    (
                        exec_id,
                        payload.data_category,
                        archived_count + held_count,
                        archived_count,
                        held_count,
                        user_id,
                    ),
                )
                cur.execute("RELEASE SAVEPOINT p8_exec_sp;")
            except errors.InsufficientPrivilege as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_exec_sp;")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_RETENTION_AUTH_DETAIL,
                ) from exc
            except (errors.UndefinedTable, errors.UndefinedColumn):
                cur.execute("ROLLBACK TO SAVEPOINT p8_exec_sp;")
                archived_count = 0
                held_count = 0
                storage_mode = "migration_pending"
            except (
                errors.RaiseException,
                errors.CheckViolation,
                errors.ForeignKeyViolation,
            ) as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_exec_sp;")
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc).split("\n")[0],
                ) from exc
            except Exception as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_exec_sp;")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Retention execution failed and rolled back cleanly.",
                ) from exc

    return RetentionExecutionResponse(
        execution_id=exec_id,
        data_category=payload.data_category,
        items_archived=archived_count,
        items_held=held_count,
        audit_storage_mode=storage_mode,  # type: ignore[arg-type]
    )


def toggle_legal_hold(
    user_id: uuid.UUID,
    payload: LegalHoldRequest,
    settings: Settings,
) -> LegalHoldResponse:
    """Place a new active legal hold OR release existing matching active hold(s)."""
    hold_id = uuid.uuid4()
    storage_mode = "persisted"

    with open_rls_transaction(user_id, settings=settings) as conn:
        _authorize_retention(conn, user_id)
        with conn.cursor() as cur:
            try:
                cur.execute("SAVEPOINT p8_hold_sp;")
                if payload.is_active:
                    cur.execute(
                        """
                        INSERT INTO app.retention_holds (
                            id, grievance_id, attachment_id, hold_reason,
                            placed_by_user_id, is_active
                        ) VALUES (%s, %s, %s, %s, %s, true)
                        """,
                        (
                            hold_id,
                            payload.grievance_id,
                            payload.attachment_id,
                            payload.hold_reason,
                            user_id,
                        ),
                    )
                    _sync_lifecycle_hold_flag(
                        cur,
                        payload.grievance_id,
                        force_active=True if payload.attachment_id is None else None,
                    )
                else:
                    if payload.hold_id is not None:
                        cur.execute(
                            """
                            UPDATE app.retention_holds
                            SET is_active = false,
                                released_at = now()
                            WHERE id = %s
                              AND grievance_id = %s
                              AND is_active = true
                            """,
                            (
                                payload.hold_id,
                                payload.grievance_id,
                            ),
                        )
                    else:
                        cur.execute(
                            """
                            UPDATE app.retention_holds
                            SET is_active = false,
                                released_at = now()
                            WHERE grievance_id = %s
                              AND is_active = true
                              AND (
                                  (%s::uuid IS NULL AND attachment_id IS NULL)
                                  OR attachment_id = %s::uuid
                              )
                            """,
                            (
                                payload.grievance_id,
                                payload.attachment_id,
                                payload.attachment_id,
                            ),
                        )
                    if getattr(cur, "rowcount", 1) == 0:
                        raise HTTPException(
                            status_code=status.HTTP_404_NOT_FOUND,
                            detail="No active legal hold found to release for that record.",
                        )
                    _sync_lifecycle_hold_flag(cur, payload.grievance_id, force_active=None)
                cur.execute("RELEASE SAVEPOINT p8_hold_sp;")
            except HTTPException:
                cur.execute("ROLLBACK TO SAVEPOINT p8_hold_sp;")
                raise
            except errors.InsufficientPrivilege as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_hold_sp;")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_RETENTION_AUTH_DETAIL,
                ) from exc
            except errors.ForeignKeyViolation as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_hold_sp;")
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target grievance or attachment does not exist.",
                ) from exc
            except (errors.RaiseException, errors.CheckViolation) as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_hold_sp;")
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc).split("\n")[0],
                ) from exc
            except (errors.UndefinedTable, errors.UndefinedColumn) as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_hold_sp;")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Retention holds storage table is not provisioned on this database.",
                ) from exc
            except Exception as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_hold_sp;")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Unable to update legal hold state.",
                ) from exc

    return LegalHoldResponse(
        hold_id=payload.hold_id
        if (not payload.is_active and payload.hold_id is not None)
        else hold_id,
        grievance_id=payload.grievance_id,
        attachment_id=payload.attachment_id,
        is_active=payload.is_active,
        storage_mode=storage_mode,  # type: ignore[arg-type]
    )


def list_legal_holds(
    user_id: uuid.UUID,
    settings: Settings,
    *,
    include_released: bool = False,
    limit: int = 100,
) -> LegalHoldListResponse:
    """List real persisted holds from app.retention_holds without synthesizing entries."""
    with open_rls_transaction(user_id, settings=settings) as conn:
        _authorize_retention(conn, user_id)
        with conn.cursor() as cur:
            try:
                cur.execute("SAVEPOINT p8_list_holds_sp;")
                where_clause = "" if include_released else "WHERE h.is_active = true"
                cur.execute(
                    f"""
                    SELECT
                        h.id,
                        h.grievance_id,
                        g.tracking_ref,
                        h.attachment_id,
                        h.hold_reason,
                        h.placed_by_user_id,
                        h.is_active,
                        h.created_at,
                        h.released_at
                    FROM app.retention_holds h
                    LEFT JOIN app.grievances g ON g.id = h.grievance_id
                    {where_clause}
                    ORDER BY h.is_active DESC, h.created_at DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
                rows = cur.fetchall()
                cur.execute("RELEASE SAVEPOINT p8_list_holds_sp;")
            except errors.InsufficientPrivilege as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_list_holds_sp;")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_RETENTION_AUTH_DETAIL,
                ) from exc
            except (errors.UndefinedTable, errors.UndefinedColumn) as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_list_holds_sp;")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Retention holds storage table is not provisioned on this database.",
                ) from exc
            except Exception as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p8_list_holds_sp;")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Unable to retrieve persisted legal holds.",
                ) from exc

    items = [
        LegalHoldRecord(
            id=r[0],
            grievance_id=r[1],
            tracking_ref=str(r[2]) if r[2] is not None else None,
            attachment_id=r[3],
            hold_reason=str(r[4]),
            placed_by_user_id=r[5],
            is_active=bool(r[6]),
            created_at=r[7],
            released_at=r[8],
        )
        for r in rows
    ]
    return LegalHoldListResponse(items=items, total=len(items))


def run_staged_evidence_cleanup(
    user_id: uuid.UUID,
    settings: Settings,
) -> StagedCleanupExecutionResponse:
    """Authorize governance admin/supervisor and clean expired STAGED lifecycle uploads."""
    from app.services.lifecycle_evidence_service import cleanup_expired_staged_lifecycle_evidence

    with open_rls_transaction(user_id, settings=settings) as conn:
        _authorize_retention(conn, user_id)
        result = cleanup_expired_staged_lifecycle_evidence(settings=settings)
        record_audit_event(
            conn,
            AuditEventInput(
                grievance_id=None,
                actor_user_id=user_id,
                actor_kind="system",
                action="retention.cleanup_staged_lifecycle_evidence",
                target_table="app.grievance_lifecycle_evidence",
                target_id="staged-cleanup",
                policy_version="RETENTION_P8_V2",
                outcome="SUCCEEDED",
                safe_metadata={
                    "cleaned_count": result.cleaned_count,
                    "skipped_hold_count": result.skipped_hold_count,
                    "storage_errors": result.storage_errors,
                },
            ),
            allow_unprovisioned_fallback=True,
        )

    return StagedCleanupExecutionResponse(
        cleaned_count=result.cleaned_count,
        skipped_hold_count=result.skipped_hold_count,
        storage_errors=result.storage_errors,
    )
