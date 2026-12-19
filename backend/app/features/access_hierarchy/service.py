"""Service logic for P6 Access Hierarchy and Role Permissions."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, status
from psycopg import Connection, errors

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.access_hierarchy.schemas import (
    AccessCheckResponse,
    RolePermissionEntry,
    RolePermissionMatrixResponse,
    StaffProvisioningRequest,
    StaffProvisioningResponse,
    TierDefinition,
    UserTier,
)
from app.features.audit.schemas import AuditEventInput
from app.features.audit.service import record_audit_event
from app.features.governance_auth import is_active_platform_admin

_CANONICAL_PERMISSIONS: dict[UserTier, list[tuple[str, str, str]]] = {
    "citizen": [
        ("grievance:view_own", "View grievances submitted by self", "Grievance"),
        ("grievance:submit", "Submit new public or sensitive grievance", "Grievance"),
        ("profile:manage", "Update personal display name and language", "Profile"),
        ("timeline:view_public", "View public grievance activity events", "Timeline"),
        ("evidence:upload", "Upload secure evidence documents or photos", "Evidence"),
    ],
    "officer": [
        ("grievance:view_dept", "View cases assigned within departmental scope", "Grievance"),
        ("grievance:transition", "Update case redressal status in department", "Grievance"),
        ("notes:create_internal", "Record staff-only private notes", "Internal Notes"),
        ("evidence:redact", "Apply visual privacy redactions to evidence", "Evidence"),
    ],
    "supervisor": [
        ("grievance:assign", "Assign or reassign cases across officers", "Assignment"),
        ("grievance:supervisor_review", "Approve or reopen resolved cases", "Review"),
        ("sla:view_metrics", "Inspect department SLA breach timelines", "SLA"),
        ("sla:escalate", "Trigger manual or automated SLA escalations", "SLA"),
    ],
    "admin": [
        ("admin:manage_staff", "Assign, promote, or revoke staff roles", "Administration"),
        ("admin:view_audit", "Access immutable global audit trails", "Administration"),
        ("admin:configure_system", "Configure department rules and calendars", "Administration"),
        ("privacy:view_anonymised_export", "Export safe de-identified data", "Privacy"),
    ],
}


def get_all_permissions_for_tier(tier: UserTier) -> list[RolePermissionEntry]:
    """Return aggregated permissions inherited down the hierarchy."""
    tier_order: list[UserTier] = ["citizen", "officer", "supervisor", "admin"]
    idx = tier_order.index(tier)
    active_tiers = tier_order[: idx + 1]

    entries: list[RolePermissionEntry] = []
    seen: set[str] = set()
    for t in active_tiers:
        for code, desc, cat in _CANONICAL_PERMISSIONS.get(t, []):
            if code not in seen:
                seen.add(code)
                entries.append(
                    RolePermissionEntry(permission_code=code, description=desc, category=cat)
                )
    return entries


def get_permission_matrix() -> RolePermissionMatrixResponse:
    """Build the global hierarchical matrix."""
    tiers = [
        TierDefinition(
            role="citizen",
            tier_level=1,
            display_title="Citizen",
            permissions=get_all_permissions_for_tier("citizen"),
        ),
        TierDefinition(
            role="officer",
            tier_level=2,
            display_title="Departmental Officer",
            permissions=get_all_permissions_for_tier("officer"),
        ),
        TierDefinition(
            role="supervisor",
            tier_level=3,
            display_title="Jurisdictional Supervisor",
            permissions=get_all_permissions_for_tier("supervisor"),
        ),
        TierDefinition(
            role="admin",
            tier_level=4,
            display_title="System Administrator",
            permissions=get_all_permissions_for_tier("admin"),
        ),
    ]
    total_perms = len({p.permission_code for t in tiers for p in t.permissions})
    return RolePermissionMatrixResponse(tiers=tiers, total_permissions=total_perms)


def resolve_actor_tier(conn: Connection[Any], user_id: uuid.UUID) -> UserTier:
    """Determine highest active staff role for a user."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT role FROM app.staff_assignments
            WHERE user_id = %s AND is_active = true
            """,
            (user_id,),
        )
        rows = cur.fetchall()

    roles = {r[0].lower() for r in rows if r[0]}
    if "admin" in roles:
        return "admin"
    if "supervisor" in roles:
        return "supervisor"
    if "officer" in roles:
        return "officer"
    return "citizen"


def evaluate_access(
    user_id: uuid.UUID,
    permission_code: str,
    settings: Settings,
) -> AccessCheckResponse:
    """Check if the calling user holds the requested permission token."""
    with open_rls_transaction(user_id, settings=settings) as conn:
        tier = resolve_actor_tier(conn, user_id)

    allowed_codes = {p.permission_code for p in get_all_permissions_for_tier(tier)}
    is_allowed = permission_code in allowed_codes
    reason = (
        f"Permission granted via '{tier}' tier."
        if is_allowed
        else f"Permission '{permission_code}' is not granted to '{tier}' tier."
    )

    return AccessCheckResponse(
        permission_code=permission_code,
        is_allowed=is_allowed,
        effective_role=tier,
        reason=reason,
    )


def _is_provisioning_admin(conn: Connection[Any], user_id: uuid.UUID) -> bool:
    """Authorize either active platform_admins or active staff_assignments admin role."""
    if is_active_platform_admin(conn, user_id):
        return True
    return resolve_actor_tier(conn, user_id) == "admin"


def provision_staff_role(
    admin_id: uuid.UUID,
    payload: StaffProvisioningRequest,
    settings: Settings,
) -> StaffProvisioningResponse:
    """Assign, modify, or scoped-revoke staff roles via canonical SECURITY DEFINER RPC."""
    if payload.target_user_id == admin_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Administrators cannot modify their own staff assignments or escalate privileges."
            ),
        )
    if payload.department_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="department_id is required when provisioning or revoking staff assignments.",
        )
    if (
        payload.action != "REVOKE"
        and payload.assigned_role == "officer"
        and payload.jurisdiction_id is None
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Officer role assignment requires a valid jurisdiction_id.",
        )

    with open_rls_transaction(admin_id, settings=settings) as conn:
        if not _is_provisioning_admin(conn, admin_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only system or platform administrators may provision staff roles.",
            )

        with conn.cursor() as cur:
            try:
                cur.execute(
                    "SELECT app.admin_provision_staff_role(%s, %s, %s, %s, %s)",
                    (
                        payload.target_user_id,
                        payload.department_id,
                        payload.jurisdiction_id,
                        payload.assigned_role,
                        payload.action,
                    ),
                )
                row = cur.fetchone()
                assignment_id = row[0] if row and row[0] is not None else None
            except errors.InsufficientPrivilege as exc:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=str(exc).split("\n")[0]
                    or "Insufficient privileges for requested provisioning operation.",
                ) from exc
            except errors.NoDataFound as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=str(exc).split("\n")[0]
                    or "No matching active staff assignment found for this scope.",
                ) from exc
            except errors.UniqueViolation as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Target user already holds an active assignment for this scope.",
                ) from exc
            except (
                errors.RaiseException,
                errors.CheckViolation,
                errors.ForeignKeyViolation,
            ) as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc).split("\n")[0],
                ) from exc

            if payload.action == "REVOKE" and row is not None and assignment_id is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No active staff assignment found for target user in this scope.",
                )

            prov_id = uuid.uuid4()
            try:
                cur.execute("SAVEPOINT p6_prov_sp;")
                cur.execute(
                    """
                    INSERT INTO app.staff_provisioning_audit (
                        id, admin_user_id, target_user_id, assigned_role,
                        department_id, action, reason
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        prov_id,
                        admin_id,
                        payload.target_user_id,
                        payload.assigned_role,
                        payload.department_id,
                        payload.action,
                        payload.reason,
                    ),
                )
                cur.execute("RELEASE SAVEPOINT p6_prov_sp;")
                audit_mode = "persisted"
            except (errors.UndefinedTable, errors.UndefinedColumn):
                cur.execute("ROLLBACK TO SAVEPOINT p6_prov_sp;")
                audit_mode = "migration_pending"
            except errors.InsufficientPrivilege as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p6_prov_sp;")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Administrator lacks RLS permission to record staff provisioning audit.",
                ) from exc
            except Exception as exc:
                cur.execute("ROLLBACK TO SAVEPOINT p6_prov_sp;")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Unable to persist immutable staff provisioning audit record.",
                ) from exc

        record_audit_event(
            conn,
            AuditEventInput(
                grievance_id=None,
                actor_user_id=admin_id,
                actor_kind="system",
                action=f"staff_role.{payload.action.lower()}",
                target_table="app.staff_assignments",
                target_id=str(assignment_id or payload.target_user_id),
                policy_version="ACCESS_HIERARCHY_V1",
                outcome="SUCCEEDED",
                safe_metadata={
                    "target_user_id": str(payload.target_user_id),
                    "assigned_role": payload.assigned_role,
                    "department_id": str(payload.department_id),
                    "jurisdiction_id": str(payload.jurisdiction_id)
                    if payload.jurisdiction_id
                    else None,
                    "action": payload.action,
                },
            ),
            allow_unprovisioned_fallback=True,
        )

    return StaffProvisioningResponse(
        provisioning_id=prov_id,
        target_user_id=payload.target_user_id,
        new_role="citizen" if payload.action == "REVOKE" else payload.assigned_role,
        action=payload.action,
        audit_storage_mode=audit_mode,  # type: ignore[arg-type]
    )
