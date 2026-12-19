"""Read-only P2 Before/After Audit Comparison service consuming typed P1 contract."""

from __future__ import annotations

import hashlib
import html
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any, Protocol

from fastapi import HTTPException, status
from pydantic import ValidationError

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings
from app.core.database import open_rls_transaction
from app.schemas.officer_audit import (
    ALLOWED_AUDIT_DIFF_FIELDS,
    AuditActorType,
    AuditComparisonAppliedFilters,
    AuditComparisonEvent,
    AuditComparisonPagination,
    AuditComparisonResponse,
    AuditDiffChangeKind,
    AuditFieldDiff,
    P1AuditEventRecord,
)
from app.services.officer_queue_service import (
    _build_scope_predicates,
    _load_active_staff_scope,
)

P1_UNAVAILABLE_REASON = (
    "Immutable P1 before/after audit event provider is not yet integrated in this environment. "
    "No synthetic or fabricated audit events are displayed."
)


class P1AuditEventProvider(Protocol):
    """Typed interface for Developer B's immutable P1 audit event foundation."""

    @property
    def is_available(self) -> bool:
        """Return True only when a real immutable P1 audit stream is connected."""
        ...

    def list_grievance_events(self, conn: object, grievance_id: uuid.UUID) -> list[object]:
        """Fetch immutable audit records for an authorized grievance."""
        ...


class UnavailableP1AuditProvider:
    """Default fail-closed provider used until P1 audit foundation is integrated."""

    @property
    def is_available(self) -> bool:
        return False

    def list_grievance_events(self, conn: object, grievance_id: uuid.UUID) -> list[object]:
        return []


class DatabaseP1AuditProvider:
    """Real P1 audit provider reading immutable records from app.audit_events."""

    @property
    def is_available(self) -> bool:
        return True

    def list_grievance_events(self, conn: Any, grievance_id: uuid.UUID) -> list[object]:
        rows = conn.execute(
            """
            SELECT
                id,
                grievance_id,
                actor_user_id,
                actor_kind,
                action,
                safe_metadata,
                occurred_at
            FROM app.audit_events
            WHERE grievance_id = %s
            ORDER BY occurred_at DESC, id DESC;
            """,
            (grievance_id,),
        ).fetchall()

        records: list[dict[str, object]] = []
        for row in rows:
            meta_raw = row[5]
            if isinstance(meta_raw, dict):
                meta = meta_raw
            elif isinstance(meta_raw, str):
                try:
                    meta = json.loads(meta_raw)
                except json.JSONDecodeError:
                    meta = {}
            else:
                meta = {}

            changed = (
                meta.get("changed_fields") if isinstance(meta.get("changed_fields"), list) else []
            )
            prev_vals = (
                meta.get("previous_values") if isinstance(meta.get("previous_values"), dict) else {}
            )
            new_vals = meta.get("new_values") if isinstance(meta.get("new_values"), dict) else {}

            records.append(
                {
                    "event_id": str(row[0]),
                    "grievance_id": row[1],
                    "event_type": str(row[4]),
                    "actor_id": str(row[2]) if row[2] is not None else None,
                    "actor_type": str(row[3]),
                    "occurred_at": row[6],
                    "changed_fields": changed,
                    "previous_values": prev_vals,
                    "new_values": new_vals,
                    "change_reason": (
                        str(meta["change_reason"])
                        if meta.get("change_reason") is not None
                        else None
                    ),
                    "source": "p1_audit_stream",
                    "correlation_id": (
                        str(meta["correlation_id"])
                        if meta.get("correlation_id") is not None
                        else None
                    ),
                }
            )
        return records


_DEFAULT_PROVIDER: P1AuditEventProvider = DatabaseP1AuditProvider()


@dataclass(frozen=True)
class AuditComparisonQuery:
    """Validated query parameters for P2 audit comparison."""

    event_type: str | None = None
    actor_type: AuditActorType | None = None
    field_name: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    limit: int = 20
    offset: int = 0


def _sanitize_text(value: str | None) -> str | None:
    """Escape HTML-significant characters in user-controlled strings."""
    if value is None:
        return None
    return html.escape(value, quote=False)


def _derive_safe_actor_identity(
    actor_id: str | None, actor_type: AuditActorType, current_actor_id: uuid.UUID
) -> tuple[str | None, str]:
    """Return privacy-safe actor_key and human-readable actor_label without raw UUID leaks."""
    if actor_type == "system":
        return "sys-000000", "System"
    if actor_type == "agent":
        return "agt-000000", "Automated Policy Agent"
    if actor_type == "citizen":
        return None, "Citizen Reporter"

    if actor_id and actor_id == str(current_actor_id):
        digest = hashlib.sha256(actor_id.encode("utf-8")).hexdigest()[:10]
        return f"off-{digest}", "You (Staff)"

    if actor_id:
        digest = hashlib.sha256(actor_id.encode("utf-8")).hexdigest()[:10]
        prefix = "Supervisor" if actor_type == "supervisor" else "Department Officer"
        return f"off-{digest}", f"{prefix} {digest[:6].upper()}"

    return None, "Authorized Supervisor" if actor_type == "supervisor" else "Department Officer"


def _build_field_diffs(record: P1AuditEventRecord, *, is_sensitive: bool) -> list[AuditFieldDiff]:
    """Extract allowlisted, changed-only, sanitized before/after field diffs."""
    diffs: list[AuditFieldDiff] = []
    seen: set[str] = set()

    for field_name in record.changed_fields:
        if field_name in seen:
            continue
        seen.add(field_name)

        if field_name not in ALLOWED_AUDIT_DIFF_FIELDS:
            continue
        if is_sensitive and field_name == "public_summary":
            continue

        raw_before = record.previous_values.get(field_name)
        raw_after = record.new_values.get(field_name)
        if raw_before == raw_after:
            continue

        if raw_before is None and raw_after is not None:
            change_kind: AuditDiffChangeKind = "added"
        elif raw_before is not None and raw_after is None:
            change_kind = "removed"
        else:
            change_kind = "modified"

        diffs.append(
            AuditFieldDiff(
                field_name=field_name,
                field_label=ALLOWED_AUDIT_DIFF_FIELDS[field_name],
                before_value=_sanitize_text(raw_before),
                after_value=_sanitize_text(raw_after),
                change_kind=change_kind,
            )
        )

    return diffs


def get_grievance_audit_comparison(
    actor: AuthenticatedCitizen,
    ref_or_id: str,
    query: AuditComparisonQuery,
    provider: P1AuditEventProvider | None = None,
    settings: Settings | None = None,
) -> AuditComparisonResponse:
    """Return authorized, allowlisted before/after audit comparison for one grievance."""
    if (
        query.date_from is not None
        and query.date_to is not None
        and query.date_from > query.date_to
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_from must not be later than date_to.",
        )

    clean_ref = ref_or_id.strip()
    if not clean_ref:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Grievance reference or ID is required.",
        )

    parsed_uuid: uuid.UUID | None = None
    try:
        parsed_uuid = uuid.UUID(clean_ref)
    except ValueError:
        parsed_uuid = None

    clean_event_type = (
        query.event_type.strip() if query.event_type and query.event_type.strip() else None
    )
    clean_field_name = (
        query.field_name.strip() if query.field_name and query.field_name.strip() else None
    )

    active_provider = provider if provider is not None else _DEFAULT_PROVIDER

    with open_rls_transaction(actor.user_id, settings) as conn:
        permitted_depts = _load_active_staff_scope(conn, actor.user_id)
        scope_sql, scope_params = _build_scope_predicates(actor.user_id, permitted_depts, None)

        if parsed_uuid is not None:
            row = conn.execute(
                f"""
                SELECT g.id, g.tracking_ref, g.is_sensitive
                FROM app.grievances g
                WHERE {scope_sql}
                  AND g.id = %s
                LIMIT 1;
                """,
                (*scope_params, parsed_uuid),
            ).fetchone()
        else:
            row = conn.execute(
                f"""
                SELECT g.id, g.tracking_ref, g.is_sensitive
                FROM app.grievances g
                WHERE {scope_sql}
                  AND g.tracking_ref = %s
                LIMIT 1;
                """,
                (*scope_params, clean_ref),
            ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Authorized grievance not found.",
            )

        grievance_id: uuid.UUID = row[0]
        tracking_ref = str(row[1])
        is_sensitive = bool(row[2])

        if not active_provider.is_available:
            return AuditComparisonResponse(
                grievance_id=grievance_id,
                tracking_ref=tracking_ref,
                provider_status="unavailable",
                unavailable_reason=P1_UNAVAILABLE_REASON,
                events=[],
                pagination=AuditComparisonPagination(
                    limit=query.limit, offset=query.offset, total=0, has_more=False
                ),
                available_event_types=[],
                allowed_fields=dict(ALLOWED_AUDIT_DIFF_FIELDS),
                applied_filters=AuditComparisonAppliedFilters(
                    event_type=clean_event_type,
                    actor_type=query.actor_type,
                    field_name=clean_field_name,
                    date_from=query.date_from,
                    date_to=query.date_to,
                ),
                malformed_event_count=0,
                is_empty=True,
            )

        raw_records = active_provider.list_grievance_events(conn, grievance_id)

    malformed_count = 0
    normalized_events: list[AuditComparisonEvent] = []
    event_types_set: set[str] = set()

    for raw in raw_records:
        try:
            rec = (
                raw
                if isinstance(raw, P1AuditEventRecord)
                else P1AuditEventRecord.model_validate(raw)
            )
        except ValidationError:
            malformed_count += 1
            continue

        if rec.grievance_id != grievance_id:
            continue

        diffs = _build_field_diffs(rec, is_sensitive=is_sensitive)
        if not diffs:
            continue

        event_types_set.add(rec.event_type)
        actor_key, actor_label = _derive_safe_actor_identity(
            rec.actor_id, rec.actor_type, actor.user_id
        )

        aware_ts = (
            rec.occurred_at
            if rec.occurred_at.tzinfo is not None
            else rec.occurred_at.replace(tzinfo=UTC)
        )

        normalized_events.append(
            AuditComparisonEvent(
                event_id=rec.event_id,
                grievance_id=grievance_id,
                tracking_ref=tracking_ref,
                event_type=rec.event_type,
                actor_key=actor_key,
                actor_label=actor_label,
                actor_type=rec.actor_type,
                occurred_at=aware_ts,
                change_reason=_sanitize_text(rec.change_reason),
                source=_sanitize_text(rec.source) or "p1_audit_stream",
                correlation_id=_sanitize_text(rec.correlation_id),
                changed_fields=[d.field_name for d in diffs],
                field_diffs=diffs,
            )
        )

    # Chronological ordering: newest first, deterministic tie-breaker on event_id
    normalized_events.sort(key=lambda e: (e.occurred_at, e.event_id), reverse=True)

    filtered = normalized_events
    if clean_event_type is not None:
        filtered = [e for e in filtered if e.event_type == clean_event_type]
    if query.actor_type is not None:
        filtered = [e for e in filtered if e.actor_type == query.actor_type]
    if clean_field_name is not None:
        filtered = [e for e in filtered if clean_field_name in e.changed_fields]
    if query.date_from is not None:
        start_dt = datetime.combine(query.date_from, time.min, tzinfo=UTC)
        filtered = [e for e in filtered if e.occurred_at >= start_dt]
    if query.date_to is not None:
        end_dt = datetime.combine(query.date_to, time.max, tzinfo=UTC)
        filtered = [e for e in filtered if e.occurred_at <= end_dt]

    total = len(filtered)
    paged = filtered[query.offset : query.offset + query.limit]

    return AuditComparisonResponse(
        grievance_id=grievance_id,
        tracking_ref=tracking_ref,
        provider_status="available",
        unavailable_reason=None,
        events=paged,
        pagination=AuditComparisonPagination(
            limit=query.limit,
            offset=query.offset,
            total=total,
            has_more=(query.offset + len(paged)) < total,
        ),
        available_event_types=sorted(event_types_set),
        allowed_fields=dict(ALLOWED_AUDIT_DIFF_FIELDS),
        applied_filters=AuditComparisonAppliedFilters(
            event_type=clean_event_type,
            actor_type=query.actor_type,
            field_name=clean_field_name,
            date_from=query.date_from,
            date_to=query.date_to,
        ),
        malformed_event_count=malformed_count,
        is_empty=total == 0,
    )
