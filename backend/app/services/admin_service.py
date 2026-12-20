"""Service layer for Platform Admin user directory, officer appointment, and invites."""

from __future__ import annotations

import json
import re
from typing import Any, Literal
from uuid import UUID

import httpx
from fastapi import HTTPException, status
from psycopg import Connection, errors

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.admin import (
    AdminAppointOfficerRequest,
    AdminDepartmentOption,
    AdminInviteOfficerRequest,
    AdminJurisdictionOption,
    AdminOfficerActionResponse,
    AdminOptionsResponse,
    AdminSessionStatusResponse,
    AdminSummaryResponse,
    AdminUserListItem,
    AdminUserListResponse,
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _require_active_platform_admin(conn: Connection[Any], user_id: UUID) -> None:
    row = conn.execute(
        """
        SELECT is_active
        FROM app.platform_admins
        WHERE user_id = %s
          AND is_active = true;
        """,
        (user_id,),
    ).fetchone()
    if row is None or not bool(row[0]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active platform administrator access required.",
        )


def _record_admin_audit(
    conn: Connection[Any],
    *,
    action: str,
    target_table: str,
    target_id: str,
    outcome: str,
    metadata: dict[str, Any],
) -> None:
    conn.execute(
        """
        SELECT app.append_audit_event(
            NULL::uuid,
            'system',
            %s,
            %s,
            %s,
            'admin-v1',
            %s,
            %s::jsonb
        );
        """,
        (action, target_table, target_id, outcome, json.dumps(metadata)),
    )


def verify_admin_session(
    actor: AuthenticatedCitizen,
    settings: Settings,
) -> AdminSessionStatusResponse:
    """Verify that the authenticated user is an active platform administrator."""
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_active_platform_admin(conn, actor.user_id)
    return AdminSessionStatusResponse(
        is_admin=True,
        user_id=actor.user_id,
        email=actor.email,
    )


def get_admin_summary(
    actor: AuthenticatedCitizen,
    settings: Settings,
) -> AdminSummaryResponse:
    """Return live user and officer summary counts for the /admin header."""
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_active_platform_admin(conn, actor.user_id)
        row = conn.execute(
            "SELECT total_users, total_officers, active_officers FROM app.admin_get_user_summary();"
        ).fetchone()
    if row is None:
        return AdminSummaryResponse(total_users=0, total_officers=0, active_officers=0)
    return AdminSummaryResponse(
        total_users=int(row[0]),
        total_officers=int(row[1]),
        active_officers=int(row[2]),
    )


def list_admin_users(
    actor: AuthenticatedCitizen,
    settings: Settings,
    *,
    user_type: Literal["all", "citizen", "officer", "admin"] = "all",
    officer_status: Literal["all", "active", "inactive"] = "all",
    department_id: UUID | None = None,
    jurisdiction_id: UUID | None = None,
    search: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> AdminUserListResponse:
    """List and filter registered users and appointed officers."""
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_active_platform_admin(conn, actor.user_id)
        rows = conn.execute(
            """
            SELECT
                user_id,
                display_name,
                email,
                user_type,
                department_id,
                department_name,
                jurisdiction_id,
                jurisdiction_name,
                status,
                assignment_id,
                created_at,
                total_count
            FROM app.admin_list_users_and_officers(%s, %s, %s, %s, %s, %s, %s);
            """,
            (user_type, officer_status, department_id, jurisdiction_id, search, limit, offset),
        ).fetchall()

    total = int(rows[0][11]) if rows else 0
    items = [
        AdminUserListItem(
            user_id=r[0],
            display_name=str(r[1]),
            email=str(r[2]),
            user_type="Admin" if (r[0] == actor.user_id and r[3] == "Citizen") else r[3],
            department_id=r[4],
            department_name=r[5],
            jurisdiction_id=r[6],
            jurisdiction_name=r[7],
            status=r[8],
            assignment_id=r[9],
            created_at=r[10],
        )
        for r in rows
    ]
    if user_type == "citizen":
        items = [item for item in items if item.user_type == "Citizen"]
    elif user_type == "admin":
        items = [item for item in items if item.user_type == "Admin"]
    return AdminUserListResponse(items=items, total=total, limit=limit, offset=offset)


def get_admin_options(
    actor: AuthenticatedCitizen,
    settings: Settings,
) -> AdminOptionsResponse:
    """Return department and jurisdiction options for /admin filters and Add Officer form."""
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_active_platform_admin(conn, actor.user_id)
        dept_rows = conn.execute(
            """
            SELECT id, source_department_id, department_name
            FROM app.departments
            ORDER BY department_name ASC;
            """
        ).fetchall()
        jur_rows = conn.execute(
            """
            SELECT id, jurisdiction_code, name, jurisdiction_level
            FROM app.jurisdictions
            WHERE jurisdiction_code = 'DISTRICT-NAGPUR'
               OR parent_jurisdiction_id = (
                   SELECT id FROM app.jurisdictions
                   WHERE jurisdiction_code = 'DISTRICT-NAGPUR' LIMIT 1
               )
            ORDER BY name ASC;
            """
        ).fetchall()

    return AdminOptionsResponse(
        departments=[
            AdminDepartmentOption(
                id=r[0],
                source_department_id=str(r[1]),
                department_name=str(r[2]),
            )
            for r in dept_rows
        ],
        jurisdictions=[
            AdminJurisdictionOption(
                id=r[0],
                jurisdiction_code=str(r[1]),
                name=str(r[2]),
                jurisdiction_level=str(r[3]),
            )
            for r in jur_rows
        ],
    )


def appoint_existing_officer(
    actor: AuthenticatedCitizen,
    payload: AdminAppointOfficerRequest,
    settings: Settings,
) -> AdminOfficerActionResponse:
    """Appoint an existing registered user as an officer using app.admin_appoint_officer."""
    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_active_platform_admin(conn, actor.user_id)
        try:
            row = conn.execute(
                "SELECT app.admin_appoint_officer(%s, %s, %s);",
                (payload.user_id, payload.source_department_id, payload.jurisdiction_code),
            ).fetchone()
        except errors.UniqueViolation as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "User already has an active officer assignment "
                    "for this department and jurisdiction."
                ),
            ) from exc
        except errors.RaiseException as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc).split("\n")[0],
            ) from exc

        assignment_id: UUID = row[0]
        _record_admin_audit(
            conn,
            action="ADMIN_APPOINT_OFFICER",
            target_table="app.staff_assignments",
            target_id=str(assignment_id),
            outcome="SUCCEEDED",
            metadata={
                "admin_user_id": str(actor.user_id),
                "target_user_id": str(payload.user_id),
                "source_department_id": payload.source_department_id,
                "jurisdiction_code": payload.jurisdiction_code,
                "role": "officer",
            },
        )

    return AdminOfficerActionResponse(
        assignment_id=assignment_id,
        user_id=payload.user_id,
        role="officer",
        status="APPOINTED",
        message="Officer appointed successfully.",
    )


def invite_and_appoint_officer(
    actor: AuthenticatedCitizen,
    payload: AdminInviteOfficerRequest,
    settings: Settings,
) -> AdminOfficerActionResponse:
    """Invite a new user via Supabase Auth Admin API and appoint them as an officer."""
    normalized_email = payload.email.strip().lower()
    if not _EMAIL_RE.match(normalized_email):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please enter a valid email address.",
        )

    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_active_platform_admin(conn, actor.user_id)
        dept_check = conn.execute(
            """
            SELECT d.id, j.id
            FROM app.departments d
            JOIN app.department_jurisdictions dj ON dj.department_id = d.id
            JOIN app.jurisdictions j ON j.id = dj.jurisdiction_id
            WHERE d.source_department_id = %s
              AND j.jurisdiction_code = %s
            LIMIT 1;
            """,
            (payload.source_department_id, payload.jurisdiction_code),
        ).fetchone()
        if dept_check is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Department '{payload.source_department_id}' is not mapped to "
                    f"jurisdiction '{payload.jurisdiction_code}'."
                ),
            )

    if not settings.supabase_url or not settings.supabase_secret_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth Admin API is not configured on the backend.",
        )

    base_url = settings.supabase_url.rstrip("/")
    invite_body: dict[str, Any] = {"email": normalized_email}
    if payload.display_name and payload.display_name.strip():
        invite_body["data"] = {"display_name": payload.display_name.strip()}

    try:
        resp = httpx.post(
            f"{base_url}/auth/v1/invite",
            headers={
                "apikey": settings.supabase_secret_key,
                "Authorization": f"Bearer {settings.supabase_secret_key}",
                "Content-Type": "application/json",
            },
            json=invite_body,
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to reach Supabase Auth Admin invite service.",
        ) from exc

    if resp.status_code not in (200, 201):
        detail = "Failed to send officer invitation."
        try:
            err_json = resp.json()
            msg = (
                err_json.get("msg") or err_json.get("message") or err_json.get("error_description")
            )
            if msg:
                detail = str(msg)
        except Exception:
            pass
        code = (
            status.HTTP_409_CONFLICT
            if "already" in detail.lower()
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=code, detail=detail)

    invited_payload = resp.json()
    invited_id_raw = invited_payload.get("id")
    if not invited_id_raw:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Invitation succeeded but did not return a user ID.",
        )
    try:
        invited_user_id = UUID(str(invited_id_raw))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Invitation returned an invalid non-UUID user ID.",
        ) from exc

    with open_rls_transaction(actor.user_id, settings=settings) as conn:
        _require_active_platform_admin(conn, actor.user_id)
        try:
            row = conn.execute(
                "SELECT app.admin_appoint_officer(%s, %s, %s);",
                (invited_user_id, payload.source_department_id, payload.jurisdiction_code),
            ).fetchone()
            assignment_id: UUID = row[0]
            _record_admin_audit(
                conn,
                action="ADMIN_INVITE_AND_APPOINT_OFFICER",
                target_table="app.staff_assignments",
                target_id=str(assignment_id),
                outcome="SUCCEEDED",
                metadata={
                    "admin_user_id": str(actor.user_id),
                    "target_user_id": str(invited_user_id),
                    "source_department_id": payload.source_department_id,
                    "jurisdiction_code": payload.jurisdiction_code,
                    "role": "officer",
                },
            )
        except errors.UniqueViolation as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Invitation succeeded for {normalized_email} (user_id={invited_user_id}), "
                    "and the user already holds an active officer assignment for this department "
                    "and jurisdiction."
                ),
            ) from exc
        except errors.RaiseException as exc:
            err_reason = str(exc).split("\n")[0]
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Invitation succeeded for {normalized_email} (user_id={invited_user_id}), "
                    f"but officer appointment failed: {err_reason}. "
                    "Use Appoint Existing Officer with this user_id to complete setup."
                ),
            ) from exc
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"Invitation succeeded for {normalized_email} (user_id={invited_user_id}), "
                    "but local role/audit persistence failed cleanly and rolled back. "
                    "Use Appoint Existing Officer with this user_id to complete setup."
                ),
            ) from exc

    return AdminOfficerActionResponse(
        assignment_id=assignment_id,
        user_id=invited_user_id,
        email=normalized_email,
        role="officer",
        status="INVITED_AND_APPOINTED",
        message="Invitation sent and officer appointed.",
    )
