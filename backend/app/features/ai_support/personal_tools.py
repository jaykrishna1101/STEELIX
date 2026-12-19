"""Authorised, owner-scoped read-only personal grievance tools (A03)."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from typing import Any, Protocol

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.core.database import open_rls_transaction
from app.features.ai_support.errors import SupportErrorCode, SupportRuntimeError
from app.features.ai_support.schemas import SupportedLocale
from app.features.ai_support.tool_validation import PersonalGrievanceLookupInput
from app.services import citizen_service

_CITIZEN_VISIBLE_LIST_FIELDS = (
    "tracking_ref",
    "title",
    "category_name",
    "subcategory",
    "department_name",
    "taluka_name",
    "locality",
    "canonical_status",
    "status_label",
    "status_group",
    "sla_days",
    "sla_due_at",
    "created_at",
    "updated_at",
)


class PersonalGrievanceGateway(Protocol):
    """Abstraction over authorised citizen grievance APIs / RLS transactions."""

    def list_grievances(
        self,
        citizen: AuthenticatedCitizen,
        *,
        status_filter: str = "all",
    ) -> list[dict[str, Any]]:
        """Return citizen-owned grievance summaries."""

    def get_grievance_detail(
        self,
        citizen: AuthenticatedCitizen,
        tracking_ref: str,
    ) -> dict[str, Any] | None:
        """Return citizen-owned grievance detail (never officer internal notes or exact GPS)."""

    def list_notifications(
        self,
        citizen: AuthenticatedCitizen,
        *,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Return citizen-owned notifications."""


def _iso_or_none(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _sanitize_list_item(item: Any) -> dict[str, Any]:
    """Project only explicitly allow-listed citizen-visible fields."""
    if isinstance(item, dict):
        src = item
    else:
        src = {k: getattr(item, k, None) for k in _CITIZEN_VISIBLE_LIST_FIELDS}
    return {
        "tracking_ref": src.get("tracking_ref"),
        "title": src.get("title"),
        "category_name": src.get("category_name"),
        "subcategory": src.get("subcategory"),
        "department_name": src.get("department_name"),
        "taluka_name": src.get("taluka_name"),
        "locality": src.get("locality"),
        "canonical_status": src.get("canonical_status"),
        "status_label": src.get("status_label"),
        "status_group": src.get("status_group"),
        "sla_days": src.get("sla_days"),
        "sla_due_at": _iso_or_none(src.get("sla_due_at")),
        "created_at": _iso_or_none(src.get("created_at")),
        "updated_at": _iso_or_none(src.get("updated_at")),
    }


def _sanitize_detail_item(detail: Any) -> dict[str, Any]:
    """Project allow-listed detail fields; exclude internal notes, GPS, and private attachments."""
    if isinstance(detail, dict):
        src = detail
        history_raw = src.get("status_history") or []
    else:
        src = {
            k: getattr(detail, k, None)
            for k in (
                "tracking_ref",
                "title",
                "category_name",
                "subcategory",
                "department_name",
                "taluka_name",
                "locality",
                "canonical_status",
                "status_label",
                "sla_days",
                "sla_due_at",
                "created_at",
                "updated_at",
            )
        }
        history_raw = getattr(detail, "status_history", []) or []

    permitted_history: list[dict[str, Any]] = []
    pending_clarifications: list[dict[str, Any]] = []
    for entry in history_raw:
        e = entry if isinstance(entry, dict) else entry.model_dump(mode="json")
        to_status = e.get("to_status") or e.get("canonical_status")
        note = e.get("citizen_note") or e.get("note") or e.get("reason")
        changed_at = _iso_or_none(e.get("changed_at") or e.get("created_at"))
        row = {
            "to_status": to_status,
            "changed_at": changed_at,
            "citizen_visible_note": note,
        }
        permitted_history.append(row)
        if to_status == "NEEDS_CLARIFICATION":
            pending_clarifications.append(row)

    latest_update = permitted_history[-1] if permitted_history else None
    return {
        **_sanitize_list_item(src),
        "latest_citizen_update": latest_update,
        "pending_clarification_requests": pending_clarifications,
        "permitted_status_history": permitted_history,
    }


class CitizenServicePersonalGrievanceGateway:
    """Production gateway delegating to existing RLS-enforced citizen_service & DB."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def list_grievances(
        self,
        citizen: AuthenticatedCitizen,
        *,
        status_filter: str = "all",
    ) -> list[dict[str, Any]]:
        resp = citizen_service.list_citizen_grievances(
            citizen,
            status_filter=status_filter,  # type: ignore[arg-type]
            settings=self._settings,
        )
        return [_sanitize_list_item(item) for item in resp.items]

    def get_grievance_detail(
        self,
        citizen: AuthenticatedCitizen,
        tracking_ref: str,
    ) -> dict[str, Any] | None:
        detail = citizen_service.get_citizen_grievance_detail(
            citizen,
            tracking_ref,
            self._settings,
        )
        return _sanitize_detail_item(detail)

    def list_notifications(
        self,
        citizen: AuthenticatedCitizen,
        *,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        if not self._settings.database_url:
            return []
        try:
            with open_rls_transaction(citizen.user_id, self._settings) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT id, grievance_id, title, body, is_read, created_at
                        FROM app.notifications
                        WHERE user_id = %s
                        ORDER BY created_at DESC
                        LIMIT %s
                        """,
                        (str(citizen.user_id), limit),
                    )
                    rows = cur.fetchall()
            return [
                {
                    "notification_id": str(r[0]),
                    "title": r[2],
                    "body": r[3],
                    "is_read": bool(r[4]),
                    "created_at": _iso_or_none(r[5]),
                }
                for r in rows
            ]
        except Exception:
            return []


def _parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def execute_personal_grievance_query(
    gateway: PersonalGrievanceGateway,
    citizen: AuthenticatedCitizen,
    args: PersonalGrievanceLookupInput,
    *,
    locale: SupportedLocale = "en",
) -> dict[str, Any]:
    """Execute a validated, owner-scoped read-only personal grievance query."""
    if citizen is None:
        raise SupportRuntimeError(SupportErrorCode.AUTH_REQUIRED, locale=locale)

    if args.lookup_mode == "by_reference":
        if not args.tracking_ref:
            raise SupportRuntimeError(
                SupportErrorCode.TOOL_VALIDATION_FAILED,
                "tracking_ref is required for by_reference lookup.",
                locale=locale,
            )
        detail = gateway.get_grievance_detail(citizen, args.tracking_ref)
        sanitized_detail = _sanitize_detail_item(detail) if detail is not None else None
        notifications = (
            gateway.list_notifications(citizen, limit=5) if args.include_notifications else []
        )
        return {
            "lookup_mode": "by_reference",
            "found": sanitized_detail is not None,
            "total_matching": 1 if sanitized_detail is not None else 0,
            "grievances": [sanitized_detail] if sanitized_detail is not None else [],
            "notifications": notifications,
        }

    raw_items = gateway.list_grievances(citizen, status_filter=args.status_filter)
    sanitized = [_sanitize_list_item(i) for i in raw_items]

    # Dynamic in-memory filtering on structured parameters (after RLS owner-scoped fetch)
    d_from = _parse_iso_date(args.date_from)
    d_to = _parse_iso_date(args.date_to)
    filtered: list[dict[str, Any]] = []
    for item in sanitized:
        if args.canonical_status and item.get("canonical_status") != args.canonical_status:
            continue
        if args.category_name and (
            args.category_name.lower() not in str(item.get("category_name") or "").lower()
        ):
            continue
        if args.department_name and (
            args.department_name.lower() not in str(item.get("department_name") or "").lower()
        ):
            continue
        created_d = _parse_iso_date(item.get("created_at"))
        if d_from and (created_d is None or created_d < d_from):
            continue
        if d_to and (created_d is None or created_d > d_to):
            continue
        filtered.append(item)

    filtered.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
    counts_by_status = dict(Counter(str(i.get("canonical_status") or "UNKNOWN") for i in filtered))

    if args.lookup_mode == "summary_counts":
        selected = filtered[: args.limit]
    elif args.lookup_mode == "latest":
        selected = filtered[:1]
        if selected and selected[0].get("tracking_ref"):
            detail = gateway.get_grievance_detail(citizen, str(selected[0]["tracking_ref"]))
            if detail is not None:
                selected = [_sanitize_detail_item(detail)]
    else:
        selected = filtered[: args.limit]

    notifications = (
        gateway.list_notifications(citizen, limit=5) if args.include_notifications else []
    )
    return {
        "lookup_mode": args.lookup_mode,
        "total_matching": len(filtered),
        "counts_by_status": counts_by_status,
        "grievances": selected,
        "notifications": notifications,
    }


def format_personal_grievance_card(data: dict[str, Any], locale: SupportedLocale = "en") -> str:
    """Deterministically format citizen-visible personal results without cloud LLM PII."""
    total = int(data.get("total_matching", 0))
    grievances: list[dict[str, Any]] = data.get("grievances") or []
    counts: dict[str, int] = data.get("counts_by_status") or {}

    if total == 0 or not grievances:
        if locale == "hi":
            return "आपके खाते में इस फ़िल्टर से संबंधित कोई शिकायत नहीं मिली।"
        if locale == "mr":
            return "तुमच्या खात्यात या फिल्टरशी जुळणारी कोणतीही तक्रार आढळली नाही."
        return "No grievances matching your request were found in your account."

    if data.get("lookup_mode") == "summary_counts":
        breakdown = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
        if locale == "hi":
            return f"आपके खाते में कुल {total} शिकायतें हैं ({breakdown})।"
        if locale == "mr":
            return f"तुमच्या खात्यात एकूण {total} तक्रारी आहेत ({breakdown})।"
        return f"You have {total} grievance(s) on record ({breakdown})."

    lines: list[str] = []
    for g in grievances[:5]:
        ref = g.get("tracking_ref") or "N/A"
        status = g.get("status_label") or g.get("canonical_status") or "Unknown"
        dept = g.get("department_name") or "Pending assignment"
        due = g.get("sla_due_at") or "Not recorded"
        title = g.get("title") or ""
        if locale == "hi":
            lines.append(f"• {ref} ({title}): स्थिति {status}, विभाग {dept}, SLA देय तिथि: {due}")
        elif locale == "mr":
            lines.append(f"• {ref} ({title}): स्थिती {status}, विभाग {dept}, SLA अंतिम तारीख: {due}")
        else:
            lines.append(f"• {ref} ({title}): Status {status}, Department: {dept}, SLA due: {due}")
    return "\n".join(lines)
