"""I6 Public Grievance Data Service with strict allowlist, P4/P6 guards, and abuse logging."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException, Request, status

from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.features.identity_anonymisation.service import redact_public_free_text
from app.schemas.citizen import CANONICAL_STATUS_LABELS
from app.schemas.public_grievance import (
    PublicGrievanceListResponse,
    PublicGrievanceMetadataResponse,
    PublicGrievanceProjection,
    PublicSortOrder,
)
from app.services.disclosure_contracts import (
    PUBLIC_GRIEVANCE_ALLOWED_FIELDS,
    PUBLIC_GRIEVANCE_EXCLUDED_FIELDS,
    PublicAnonymisationProvider,
    PublicRecordDisclosurePolicy,
    get_p4_anonymisation_provider,
    get_p6_record_disclosure_policy,
)
from app.services.public_rate_limiter import (
    PublicRateLimitProvider,
    emit_public_security_event,
    extract_client_fingerprint,
    get_public_rate_limiter,
)
from app.services.public_transparency_service import ANON_PUBLIC_SUB

_PUBLIC_REF_RE = re.compile(r"^LS-\d{4}-[A-Z0-9]{4,16}$")

_ALLOWED_PUBLIC_STATUSES = frozenset(CANONICAL_STATUS_LABELS.keys()) - {"DRAFT"}


@dataclass(frozen=True)
class PublicGrievanceSearchQuery:
    """Allowlisted filter & pagination parameters for I6."""

    category_id: str | None = None
    department_code: str | None = None
    broad_taluka: str | None = None
    canonical_status: str | None = None
    q: str | None = None
    sort: PublicSortOrder = "newest"
    page: int = 1
    page_size: int = 20


def _enforce_rate_limit(
    request: Request | None,
    endpoint_key: str,
    settings: Settings,
    limiter: PublicRateLimitProvider,
) -> str:
    client_fp = extract_client_fingerprint(request, settings) if request is not None else "direct"
    limiter.check_and_consume(client_fp, endpoint_key)
    return client_fp


def get_public_grievance_metadata(
    *,
    request: Request | None,
    settings: Settings,
    limiter: PublicRateLimitProvider | None = None,
    p4: PublicAnonymisationProvider | None = None,
    p6: PublicRecordDisclosurePolicy | None = None,
) -> PublicGrievanceMetadataResponse:
    """Return I6 disclosure policy status, allowlisted fields, and excluded fields."""
    rl = limiter or get_public_rate_limiter(settings)
    p4_provider = p4 or get_p4_anonymisation_provider(settings)
    p6_policy = p6 or get_p6_record_disclosure_policy(settings)
    _enforce_rate_limit(request, "/api/v1/public/grievances/metadata", settings, rl)

    return PublicGrievanceMetadataResponse(
        p4_available=p4_provider.is_available(),
        p6_record_release_available=p6_policy.is_record_release_available(),
        rate_limiter_backend=rl.backend_id,
        max_page_size=settings.public_grievance_max_page_size,
        max_page=settings.public_grievance_max_page,
        allowed_fields=sorted(PUBLIC_GRIEVANCE_ALLOWED_FIELDS),
        excluded_fields=list(PUBLIC_GRIEVANCE_EXCLUDED_FIELDS),
        allowed_filters=[
            "category_id",
            "department_code",
            "broad_taluka",
            "canonical_status",
            "q",
        ],
        allowed_sorts=["newest", "oldest"],
    )


def _require_disclosure_and_limits(
    *,
    request: Request | None,
    endpoint_key: str,
    settings: Settings,
    limiter: PublicRateLimitProvider,
    p4: PublicAnonymisationProvider,
    p6: PublicRecordDisclosurePolicy,
) -> str:
    client_fp = _enforce_rate_limit(request, endpoint_key, settings, limiter)
    try:
        p4.require_available()
        p6.require_record_release()
    except HTTPException as exc:
        emit_public_security_event(
            "DISCLOSURE_DENIED",
            endpoint=endpoint_key,
            client_fingerprint=client_fp,
            detail=f"status={exc.status_code}",
        )
        raise
    return client_fp


def _row_to_public_projection(row: tuple[object, ...]) -> PublicGrievanceProjection:
    status_code = str(row[8])
    filed_at: datetime = row[10]  # type: ignore[assignment]
    return PublicGrievanceProjection(
        public_reference=str(row[0]),
        public_title=redact_public_free_text(str(row[1])),
        category_id=str(row[2]),
        category_name=str(row[3]),
        subcategory=str(row[4]),
        department_code=str(row[5]),
        department_name=str(row[6]),
        broad_taluka=redact_public_free_text(str(row[7])),
        canonical_status=status_code,
        status_label=CANONICAL_STATUS_LABELS.get(status_code, status_code),
        priority=str(row[9]),
        filed_month=filed_at.strftime("%Y-%m"),
        resolved_at=row[11],  # type: ignore[arg-type]
    )


def list_public_grievances(
    query: PublicGrievanceSearchQuery,
    *,
    request: Request | None,
    settings: Settings,
    limiter: PublicRateLimitProvider | None = None,
    p4: PublicAnonymisationProvider | None = None,
    p6: PublicRecordDisclosurePolicy | None = None,
) -> PublicGrievanceListResponse:
    """List approved public grievance projections with bounded pagination & allowlists."""
    rl = limiter or get_public_rate_limiter(settings)
    p4_provider = p4 or get_p4_anonymisation_provider(settings)
    p6_policy = p6 or get_p6_record_disclosure_policy(settings)
    client_fp = _require_disclosure_and_limits(
        request=request,
        endpoint_key="/api/v1/public/grievances",
        settings=settings,
        limiter=rl,
        p4=p4_provider,
        p6=p6_policy,
    )

    if query.page < 1 or query.page > settings.public_grievance_max_page:
        emit_public_security_event(
            "EXCESSIVE_PAGINATION",
            endpoint="/api/v1/public/grievances",
            client_fingerprint=client_fp,
            detail=f"page={query.page}",
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"page must be between 1 and {settings.public_grievance_max_page}.",
        )

    if query.page_size < 1 or query.page_size > settings.public_grievance_max_page_size:
        emit_public_security_event(
            "EXCESSIVE_PAGINATION",
            endpoint="/api/v1/public/grievances",
            client_fingerprint=client_fp,
            detail=f"page_size={query.page_size}",
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"page_size must be between 1 and {settings.public_grievance_max_page_size}.",
        )

    if (
        query.canonical_status is not None
        and query.canonical_status not in _ALLOWED_PUBLIC_STATUSES
    ):
        emit_public_security_event(
            "REJECTED_QUERY_PARAM",
            endpoint="/api/v1/public/grievances",
            client_fingerprint=client_fp,
            detail="invalid canonical_status",
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported canonical_status filter.",
        )

    active_filter_count = sum(
        1
        for val in (
            query.category_id,
            query.department_code,
            query.broad_taluka,
            query.canonical_status,
            query.q,
        )
        if val is not None and val.strip() != ""
    )
    if active_filter_count > settings.public_max_filter_dimensions:
        emit_public_security_event(
            "SUSPICIOUS_FILTER_COMBINATION",
            endpoint="/api/v1/public/grievances",
            client_fingerprint=client_fp,
            detail=f"active_filters={active_filter_count}",
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"At most {settings.public_max_filter_dimensions} simultaneous filters "
                "are permitted on the public grievance API."
            ),
        )

    clauses = [
        "g.status <> 'DRAFT'",
        "COALESCE(g.is_sensitive, false) = false",
        "COALESCE(g.identity_hiding, false) = false",
    ]
    params: list[object] = []

    if query.category_id and query.category_id.strip():
        clauses.append("g.category_id = %s")
        params.append(query.category_id.strip())
    if query.department_code and query.department_code.strip():
        clauses.append("d.source_department_id = %s")
        params.append(query.department_code.strip())
    if query.broad_taluka and query.broad_taluka.strip():
        clauses.append("LOWER(j.name) = LOWER(%s)")
        params.append(query.broad_taluka.strip())
    if query.canonical_status:
        clauses.append("g.status = %s")
        params.append(query.canonical_status)
    if query.q and query.q.strip():
        clean_q = query.q.strip()[:80]
        clauses.append("g.title ILIKE %s")
        params.append(f"%{clean_q}%")

    where_sql = " AND ".join(clauses)
    order_sql = "g.created_at DESC" if query.sort == "newest" else "g.created_at ASC"
    offset = (query.page - 1) * query.page_size

    with open_rls_transaction(ANON_PUBLIC_SUB, settings, role="anon") as conn:
        count_row = conn.execute(
            f"""
            SELECT COUNT(*)::int
            FROM app.grievances g
            JOIN app.departments d ON d.id = g.department_id
            JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
            WHERE {where_sql};
            """,
            tuple(params),
        ).fetchone()
        total_count = int(count_row[0]) if count_row and count_row[0] is not None else 0

        rows = conn.execute(
            f"""
            SELECT
                g.tracking_ref,
                g.title,
                g.category_id,
                COALESCE(cm.category_name, g.category_id),
                COALESCE(cm.subcategory, ''),
                d.source_department_id,
                d.department_name,
                j.name,
                g.status,
                COALESCE(g.priority, 'MEDIUM'),
                g.created_at,
                g.resolved_at
            FROM app.grievances g
            JOIN app.departments d ON d.id = g.department_id
            JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
            LEFT JOIN app.category_master cm ON cm.category_id = g.category_id
            WHERE {where_sql}
            ORDER BY {order_sql}, g.tracking_ref ASC
            LIMIT %s OFFSET %s;
            """,
            (*params, query.page_size, offset),
        ).fetchall()

    items = [_row_to_public_projection(r) for r in rows]
    return PublicGrievanceListResponse(
        page=query.page,
        page_size=query.page_size,
        total_count=total_count,
        has_more=(offset + len(items)) < total_count,
        p4_provider_id=p4_provider.provider_id,
        p6_policy_id=p6_policy.policy_id,
        items=items,
    )


def get_public_grievance_by_reference(
    public_reference: str,
    *,
    request: Request | None,
    settings: Settings,
    limiter: PublicRateLimitProvider | None = None,
    p4: PublicAnonymisationProvider | None = None,
    p6: PublicRecordDisclosurePolicy | None = None,
) -> PublicGrievanceProjection:
    """Return a single allowlisted public grievance projection by safe tracking_ref."""
    rl = limiter or get_public_rate_limiter(settings)
    p4_provider = p4 or get_p4_anonymisation_provider(settings)
    p6_policy = p6 or get_p6_record_disclosure_policy(settings)
    client_fp = _require_disclosure_and_limits(
        request=request,
        endpoint_key="/api/v1/public/grievances/{public_reference}",
        settings=settings,
        limiter=rl,
        p4=p4_provider,
        p6=p6_policy,
    )

    clean_ref = public_reference.strip().upper()
    if not _PUBLIC_REF_RE.match(clean_ref):
        emit_public_security_event(
            "REJECTED_QUERY_PARAM",
            endpoint="/api/v1/public/grievances/{public_reference}",
            client_fingerprint=client_fp,
            detail="invalid public_reference format",
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid public_reference format.",
        )

    with open_rls_transaction(ANON_PUBLIC_SUB, settings, role="anon") as conn:
        row = conn.execute(
            """
            SELECT
                g.tracking_ref,
                g.title,
                g.category_id,
                COALESCE(cm.category_name, g.category_id),
                COALESCE(cm.subcategory, ''),
                d.source_department_id,
                d.department_name,
                j.name,
                g.status,
                COALESCE(g.priority, 'MEDIUM'),
                g.created_at,
                g.resolved_at
            FROM app.grievances g
            JOIN app.departments d ON d.id = g.department_id
            JOIN app.jurisdictions j ON j.id = g.jurisdiction_id
            LEFT JOIN app.category_master cm ON cm.category_id = g.category_id
            WHERE g.tracking_ref = %s
              AND g.status <> 'DRAFT'
              AND COALESCE(g.is_sensitive, false) = false
              AND COALESCE(g.identity_hiding, false) = false;
            """,
            (clean_ref,),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Public grievance record not found.",
        )

    return _row_to_public_projection(row)
