"""Service layer for I1 Open311 GeoReport v2 Integration Adapter."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from psycopg import Connection, errors

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.open311.schemas import (
    Open311CreatedResponse,
    Open311CreateRequest,
    Open311RequestStatusResponse,
    Open311ServiceItem,
)
from app.services.grievance_intake_service import (
    CategoryPolicySnapshot,
    acquire_intake_idempotency_lock,
    create_grievance_record_in_tx,
    lookup_intake_idempotency,
)

_SERVICE_CATALOG: list[Open311ServiceItem] = [
    Open311ServiceItem(
        service_code="ROAD_POTHOLE",
        service_name="Pothole and Road Damage",
        description="Potholes, broken asphalt, or hazardous road damage.",
        metadata=False,
        group="Roads & Bridges",
    ),
    Open311ServiceItem(
        service_code="WATER_LEAK",
        service_name="Water Supply Main Leak",
        description="Burst water pipes, pipeline leakage, or contamination.",
        metadata=False,
        group="Water Supply",
    ),
    Open311ServiceItem(
        service_code="STREETLIGHT_OUT",
        service_name="Streetlight Malfunction",
        description="Non-functioning public street lights or exposed wiring.",
        metadata=False,
        group="Electrical Infrastructure",
    ),
    Open311ServiceItem(
        service_code="DRAINAGE_OVERFLOW",
        service_name="Drainage and Sewage Overflow",
        description="Blocked stormwater drains or sewage overflow on public roads.",
        metadata=False,
        group="Sanitation & Drainage",
    ),
]

_SERVICE_MAP = {s.service_code: s for s in _SERVICE_CATALOG}

_SERVICE_MATCH_KEYWORDS: dict[str, tuple[str, ...]] = {
    "ROAD_POTHOLE": ("pothole", "road", "highway", "asphalt"),
    "WATER_LEAK": ("water", "pipeline", "pipe", "leak"),
    "STREETLIGHT_OUT": ("streetlight", "street light", "electrical", "lamp"),
    "DRAINAGE_OVERFLOW": ("drain", "sewage", "sanitation", "stormwater"),
}


def list_open311_services() -> list[Open311ServiceItem]:
    """Return Open311 GeoReport v2 service catalog definitions."""
    return _SERVICE_CATALOG


def log_open311_audit(
    conn: Connection[Any],
    service_request_id: str,
    direction: str,
    endpoint: str,
    payload: dict[str, Any],
    status_code: int,
) -> None:
    """Record Open311 transaction in app.open311_delivery_audit."""
    with conn.cursor() as cur:
        try:
            cur.execute("SAVEPOINT i1_audit_sp;")
            cur.execute(
                """
                INSERT INTO app.open311_delivery_audit (
                    service_request_id, direction, endpoint, payload, status_code
                ) VALUES (%s, %s, %s, %s, %s)
                """,
                (service_request_id, direction, endpoint, json.dumps(payload), status_code),
            )
            cur.execute("RELEASE SAVEPOINT i1_audit_sp;")
        except Exception:
            cur.execute("ROLLBACK TO SAVEPOINT i1_audit_sp;")


def _resolve_open311_category_and_jurisdiction(
    conn: Connection[Any],
    service: Open311ServiceItem,
    address_string: str | None,
) -> tuple[CategoryPolicySnapshot, uuid.UUID | None, str]:
    """Resolve Open311 service_code to authoritative app.category_master and jurisdiction rows."""
    cat_row: Any = None
    try:
        conn.execute("SAVEPOINT i1_svc_map_sp")
        row = conn.execute(
            """
            SELECT
                cm.category_id,
                cm.category_name,
                cm.subcategory,
                cm.responsible_department_id,
                d.department_name,
                d.is_exempt_24x7,
                cm.sla_days,
                cm.sensitive,
                cm.identity_hiding,
                cm.default_priority,
                cm.auto_resolution_allowed
            FROM app.open311_services os
            JOIN app.category_master cm ON cm.category_id = os.category_id
            JOIN app.departments d ON d.id = cm.responsible_department_id
            WHERE os.service_code = %s
            LIMIT 1;
            """,
            (service.service_code,),
        ).fetchone()
        conn.execute("RELEASE SAVEPOINT i1_svc_map_sp")
        cat_row = row
    except (errors.UndefinedTable, errors.InsufficientPrivilege):
        conn.execute("ROLLBACK TO SAVEPOINT i1_svc_map_sp")
    except Exception:
        conn.execute("ROLLBACK TO SAVEPOINT i1_svc_map_sp")

    if cat_row is None:
        patterns = [
            f"%{kw}%" for kw in _SERVICE_MATCH_KEYWORDS.get(service.service_code, (service.group,))
        ]
        like_clauses = " OR ".join(
            [
                "LOWER(cm.category_name) LIKE LOWER(%s) "
                "OR LOWER(cm.subcategory) LIKE LOWER(%s) "
                "OR LOWER(d.department_name) LIKE LOWER(%s)"
                for _ in patterns
            ]
        )
        flat_params: list[Any] = []
        for pat in patterns:
            flat_params.extend([pat, pat, pat])
        cat_row = conn.execute(
            f"""
            SELECT
                cm.category_id,
                cm.category_name,
                cm.subcategory,
                cm.responsible_department_id,
                d.department_name,
                d.is_exempt_24x7,
                cm.sla_days,
                cm.sensitive,
                cm.identity_hiding,
                cm.default_priority,
                cm.auto_resolution_allowed
            FROM app.category_master cm
            JOIN app.departments d ON d.id = cm.responsible_department_id
            WHERE {like_clauses}
            ORDER BY cm.category_id ASC
            LIMIT 1;
            """,
            tuple(flat_params),
        ).fetchone()

    if cat_row is None or len(cat_row) < 11:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Open311 service_code '{service.service_code}' is not mapped to an "
                "active category_master policy entry."
            ),
        )

    category = CategoryPolicySnapshot(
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

    jurisdiction_id: uuid.UUID | None = None
    taluka_name = "Nagpur"
    addr = (address_string or "").strip()
    if addr:
        j_row = conn.execute(
            """
            SELECT id, name
            FROM app.jurisdictions
            WHERE jurisdiction_level = 'TALUKA'
              AND LOWER(%s) LIKE '%%' || LOWER(name) || '%%'
            ORDER BY LENGTH(name) DESC
            LIMIT 1;
            """,
            (addr,),
        ).fetchone()
        if j_row is not None:
            jurisdiction_id, taluka_name = j_row[0], str(j_row[1])
    if jurisdiction_id is None:
        j_row = conn.execute(
            """
            SELECT j.id, j.name
            FROM app.department_jurisdictions dj
            JOIN app.jurisdictions j ON j.id = dj.jurisdiction_id
            WHERE dj.department_id = %s AND j.jurisdiction_level = 'TALUKA'
            ORDER BY j.name ASC
            LIMIT 1;
            """,
            (category.department_id,),
        ).fetchone()
        if j_row is not None:
            jurisdiction_id, taluka_name = j_row[0], str(j_row[1])

    return category, jurisdiction_id, taluka_name


def ingest_service_request(
    actor_id: uuid.UUID,
    payload: Open311CreateRequest,
    settings: Settings,
) -> list[Open311CreatedResponse]:
    """Ingest standard GeoReport v2 request via canonical LokSuno grievance intake."""
    service = _SERVICE_MAP.get(payload.service_code)
    if not service:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown service_code '{payload.service_code}'.",
        )

    req_uuid = uuid.uuid4()
    tracking_ref = f"311-{req_uuid.hex[:8].upper()}"
    address = (payload.address_string or "Nagpur Civic Jurisdiction").strip()
    title = f"{service.service_name} at {address[:60]}"
    idem_token = payload.idempotency_token.strip()[:100] if payload.idempotency_token else None
    idem_key = f"open311:{idem_token}" if idem_token else None
    digest = (
        hashlib.sha256(
            json.dumps(
                {
                    "service_code": payload.service_code,
                    "description": payload.description,
                    "address_string": address,
                    "lat": payload.lat,
                    "long": payload.long,
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        if idem_key
        else None
    )

    with open_rls_transaction(actor_id, settings=settings) as conn:
        if idem_key and digest:
            acquire_intake_idempotency_lock(
                conn,
                actor_user_id=actor_id,
                idempotency_key=idem_key,
            )
            replay = lookup_intake_idempotency(
                conn,
                actor_user_id=actor_id,
                idempotency_key=idem_key,
                payload_sha256=digest,
            )
            if replay is not None:
                _, existing_ref = replay
                return [
                    Open311CreatedResponse(
                        service_request_id=existing_ref,
                        service_notice=("Existing Open311 request matched via idempotency token."),
                        account_id=str(actor_id),
                    )
                ]

        category, jurisdiction_id, taluka_name = _resolve_open311_category_and_jurisdiction(
            conn, service, payload.address_string
        )

        reporter_name = (
            " ".join(
                part.strip() for part in (payload.first_name or "", payload.last_name or "") if part
            ).strip()
            or None
        )

        created = create_grievance_record_in_tx(
            conn,
            citizen_user_id=actor_id,
            actor_user_id=actor_id,
            actor_kind="citizen",
            category=category,
            jurisdiction_id=jurisdiction_id,
            taluka_name=taluka_name,
            title=title,
            description=payload.description,
            locality=address[:200],
            reporter_name=reporter_name,
            latitude=payload.lat if payload.lat is not None and payload.long is not None else None,
            longitude=payload.long
            if payload.lat is not None and payload.long is not None
            else None,
            tracking_ref_override=tracking_ref,
            status_reason_code="OPEN311_SUBMITTED",
            status_safe_note=f"Open311 GeoReport v2 intake ({payload.service_code}).",
            audit_action="OPEN311_GRIEVANCE_SUBMITTED",
            audit_extra_metadata={"open311_service_code": payload.service_code},
            idempotency_key=idem_key,
            payload_sha256=digest,
        )

        log_open311_audit(
            conn=conn,
            service_request_id=created.tracking_ref,
            direction="INBOUND",
            endpoint="/api/v1/open311/requests.json",
            payload=payload.model_dump(),
            status_code=200,
        )

    return [
        Open311CreatedResponse(
            service_request_id=created.tracking_ref,
            service_notice="The request has been accepted by LokSuno Municipal Redressal.",
            account_id=str(actor_id),
        )
    ]


def get_service_request_status(
    actor_id: uuid.UUID,
    service_request_id: str,
    settings: Settings,
) -> Open311RequestStatusResponse:
    """Fetch status of Open311 request formatted to GeoReport v2 schema."""
    with open_rls_transaction(actor_id, settings=settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    g.id,
                    g.tracking_ref,
                    g.title,
                    g.public_summary,
                    g.status,
                    COALESCE(c.category_name, 'Municipal Service'),
                    COALESCE(g.broad_locality, 'Nagpur'),
                    COALESCE(d.department_name, 'Nagpur Municipal Corporation'),
                    g.created_at,
                    g.updated_at,
                    COALESCE(
                        (
                            SELECT os.service_code
                            FROM app.open311_services os
                            WHERE os.category_id = g.category_id
                            ORDER BY os.service_code ASC
                            LIMIT 1
                        ),
                        g.category_id
                    )
                FROM app.grievances g
                LEFT JOIN app.category_master c ON c.category_id = g.category_id
                LEFT JOIN app.departments d ON d.id = g.department_id
                WHERE g.tracking_ref = %s OR g.id::text = %s
                LIMIT 1
                """,
                (service_request_id, service_request_id),
            )
            row = cur.fetchone()

        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Service request '{service_request_id}' not found.",
            )

        (
            _g_id,
            tracking_ref,
            title,
            description,
            raw_status,
            cat_name,
            locality,
            agency,
            created_at,
            updated_at,
            resolved_service_code,
        ) = row

        open311_status = "closed" if raw_status in ("RESOLVED", "CLOSED") else "open"

        log_open311_audit(
            conn=conn,
            service_request_id=tracking_ref,
            direction="OUTBOUND",
            endpoint=f"/api/v1/open311/requests/{service_request_id}.json",
            payload={"query": service_request_id},
            status_code=200,
        )

    return Open311RequestStatusResponse(
        service_request_id=tracking_ref,
        status=open311_status,  # type: ignore[arg-type]
        status_notes=f"LokSuno canonical status: {raw_status}",
        service_name=cat_name,
        service_code=str(resolved_service_code or "GENERAL"),
        description=description or title,
        agency_responsible=agency,
        service_notice=None,
        requested_datetime=created_at or datetime.now(UTC),
        updated_datetime=updated_at or datetime.now(UTC),
        address=locality,
    )
