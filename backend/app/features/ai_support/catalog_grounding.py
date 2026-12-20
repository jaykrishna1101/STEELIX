"""Deterministic catalog loading and grievance draft grounding helpers."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.core.auth import AuthenticatedCitizen
from app.core.config import Settings, get_settings
from app.core.database import open_backend_service_transaction, open_rls_transaction
from app.features.ai_support.schemas import PrefilledGrievanceDraft

_CATALOG_TTL_SECONDS = 60.0
_CACHE_TS: float = 0.0
_CACHE_SNAPSHOT: CatalogSnapshot | None = None


@dataclass(frozen=True)
class CatalogCategoryEntry:
    """Single approved category/subcategory -> responsible department mapping."""

    category_id: str
    category_name: str
    subcategory: str
    department_code: str
    department_name: str
    sla_days: int
    default_priority: str


@dataclass(frozen=True)
class CatalogJurisdictionEntry:
    """Approved Taluka/Jurisdiction record."""

    id: str
    jurisdiction_code: str
    name: str
    jurisdiction_level: str


@dataclass(frozen=True)
class CatalogSnapshot:
    """Authoritative catalog snapshot loaded from Postgres when available."""

    categories: tuple[CatalogCategoryEntry, ...] = ()
    jurisdictions: tuple[CatalogJurisdictionEntry, ...] = ()


def load_catalog_snapshot(
    *,
    settings: Settings | None = None,
    citizen: AuthenticatedCitizen | None = None,
) -> CatalogSnapshot:
    """Load public categories, responsible departments, and jurisdictions safely."""
    global _CACHE_TS, _CACHE_SNAPSHOT
    now = time.monotonic()
    if _CACHE_SNAPSHOT is not None and (now - _CACHE_TS) < _CATALOG_TTL_SECONDS:
        return _CACHE_SNAPSHOT

    cfg = settings or get_settings()
    if not cfg.database_url:
        return CatalogSnapshot()

    try:
        tx = (
            open_rls_transaction(citizen.user_id, settings=cfg)
            if citizen is not None
            else open_backend_service_transaction(cfg)
        )
        with tx as conn:
            cat_rows = conn.execute(
                """
                SELECT
                    cm.category_id,
                    cm.category_name,
                    COALESCE(cm.subcategory, ''),
                    COALESCE(d.source_department_id, ''),
                    d.department_name,
                    COALESCE(cm.sla_days, 7),
                    COALESCE(cm.default_priority, 'MEDIUM')
                FROM app.category_master cm
                JOIN app.departments d ON d.id = cm.responsible_department_id
                ORDER BY cm.category_id ASC
                LIMIT 150;
                """
            ).fetchall()
            jur_rows = conn.execute(
                """
                SELECT id, jurisdiction_code, name, jurisdiction_level
                FROM app.jurisdictions
                WHERE jurisdiction_level = 'TALUKA'
                ORDER BY name ASC
                LIMIT 50;
                """
            ).fetchall()

        snap = CatalogSnapshot(
            categories=tuple(
                CatalogCategoryEntry(
                    category_id=str(r[0]),
                    category_name=str(r[1]),
                    subcategory=str(r[2] or ""),
                    department_code=str(r[3] or ""),
                    department_name=str(r[4]),
                    sla_days=int(r[5]),
                    default_priority=str(r[6]),
                )
                for r in cat_rows
            ),
            jurisdictions=tuple(
                CatalogJurisdictionEntry(
                    id=str(r[0]),
                    jurisdiction_code=str(r[1]),
                    name=str(r[2]),
                    jurisdiction_level=str(r[3]),
                )
                for r in jur_rows
            ),
        )
        _CACHE_SNAPSHOT = snap
        _CACHE_TS = now
        return snap
    except Exception:
        return CatalogSnapshot()


def format_catalog_prompt_context(snapshot: CatalogSnapshot) -> str:
    """Render a compact non-PII catalog index for LLM department/category/jurisdiction selection."""
    if not snapshot.categories and not snapshot.jurisdictions:
        return ""
    lines: list[str] = ["LIVE LOKSUNO MASTER CATALOG (use exact IDs/names when drafting):"]
    if snapshot.categories:
        lines.append("Categories -> Responsible Department:")
        for c in snapshot.categories[:80]:
            sub_part = f" / {c.subcategory}" if c.subcategory else ""
            lines.append(
                f"- id={c.category_id} | {c.category_name}{sub_part} -> "
                f"{c.department_name} (SLA {c.sla_days}d, priority={c.default_priority})"
            )
    if snapshot.jurisdictions:
        talukas = ", ".join(f"{j.name} [id={j.id}]" for j in snapshot.jurisdictions[:40])
        lines.append(f"Taluka Jurisdictions: {talukas}")
    return "\n".join(lines)


_PLACEHOLDER_LOCALITIES = frozenset(
    {
        "current gps location",
        "gps location",
        "current location",
        "live location",
        "user location",
        "my location",
        "location",
        "unknown",
        "not provided",
        "not specified",
        "n/a",
        "na",
        "none",
        "null",
    }
)


def is_placeholder_locality(value: str | None) -> bool:
    """Return True if a locality string is an invented placeholder rather than a real place."""
    if not value:
        return True
    cleaned = " ".join(value.strip().lower().split())
    return cleaned in _PLACEHOLDER_LOCALITIES


def sanitize_locality_value(value: str | None) -> str:
    """Strip placeholder locality text cleanly to empty string so citizens fill manually."""
    if not value or is_placeholder_locality(value):
        return ""
    return value.strip()


def format_dual_landmark_locality(local_name: str, official_name: str | None = None) -> str:
    """Preserve a citizen's local landmark/road alias alongside an official map road name."""
    local_clean = sanitize_locality_value(local_name)
    official_clean = sanitize_locality_value(official_name)
    if not local_clean:
        return official_clean[:200]
    if not official_clean:
        return local_clean[:200]
    if local_clean.lower() in official_clean.lower():
        return official_clean[:200]
    if official_clean.lower() in local_clean.lower():
        return local_clean[:200]
    combined = f"{local_clean} (Map: {official_clean})"
    return combined[:200]


_IST_TZ = ZoneInfo("Asia/Kolkata")
_ALLOWED_DURATIONS = frozenset(
    {
        "today_new",
        "days_1_7",
        "weeks_1_4",
        "months_1_6",
        "months_6_plus",
        "ongoing",
        "unknown",
    }
)
_DURATION_ALIASES: dict[str, str] = {
    "today": "today_new",
    "new": "today_new",
    "few_days": "days_1_7",
    "1_7_days": "days_1_7",
    "days": "days_1_7",
    "weeks": "weeks_1_4",
    "1_4_weeks": "weeks_1_4",
    "months": "months_1_6",
    "1_6_months": "months_1_6",
    "over_6_months": "months_6_plus",
    "recurring": "ongoing",
    "not_sure": "unknown",
}


def sanitize_incident_date_value(value: str | None) -> str | None:
    """Validate optional YYYY-MM-DD incident date (not before 1950 and not in the future IST)."""
    if not value:
        return None
    cleaned = value.strip()[:16]
    if not cleaned:
        return None
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError:
        return None
    today_ist = datetime.now(_IST_TZ).date()
    if parsed < date(1950, 1, 1) or parsed > today_ist:
        return None
    return parsed.isoformat()


def sanitize_incident_duration_value(value: str | None) -> str | None:
    """Normalize optional incident duration code against allowed domain values."""
    if not value:
        return None
    cleaned = re.sub(r"[\s\-]+", "_", value.strip().lower())[:32]
    if cleaned in _ALLOWED_DURATIONS:
        return cleaned
    return _DURATION_ALIASES.get(cleaned)


_NO_REFERENCE_LITERALS = frozenset(
    {
        "none",
        "no",
        "nil",
        "na",
        "n/a",
        "not applicable",
        "nothing",
        "no reference",
        "no prior reference",
    }
)


def sanitize_reference_number_value(value: str | None) -> str:
    """Normalize optional prior reference ID, dropping placeholder 'none'/'N/A' replies."""
    cleaned = " ".join((value or "").split())[:100]
    if cleaned.lower() in _NO_REFERENCE_LITERALS:
        return ""
    return cleaned


def ground_grievance_draft(
    draft: PrefilledGrievanceDraft,
    snapshot: CatalogSnapshot,
) -> PrefilledGrievanceDraft:
    """Deterministically normalize category, department, and jurisdiction fields against catalog."""
    cat_match: CatalogCategoryEntry | None = None
    if snapshot.categories:
        raw_id = draft.category_id.strip().lower()
        if raw_id:
            cat_match = next(
                (c for c in snapshot.categories if c.category_id.lower() == raw_id),
                None,
            )
        if cat_match is None:
            hints = " ".join(
                p
                for p in (
                    draft.subcategory,
                    draft.category_name,
                    draft.category_hint,
                    draft.department_name,
                )
                if p
            ).lower()
            best_score = 0
            for c in snapshot.categories:
                score = 0
                if c.subcategory and c.subcategory.lower() in hints:
                    score += 10
                if c.category_name.lower() in hints:
                    score += 6
                if c.department_name.lower() in hints:
                    score += 4
                for tok in hints.split():
                    if len(tok) >= 3:
                        if tok in c.subcategory.lower():
                            score += 3
                        elif tok in c.category_name.lower():
                            score += 2
                        elif tok in c.department_name.lower():
                            score += 1
                if score > best_score:
                    best_score = score
                    cat_match = c

    jur_match: CatalogJurisdictionEntry | None = None
    if snapshot.jurisdictions:
        raw_jid = draft.jurisdiction_id.strip().lower()
        if raw_jid:
            jur_match = next((j for j in snapshot.jurisdictions if j.id.lower() == raw_jid), None)
        if jur_match is None:
            loc_text = f"{draft.taluka_name} {draft.locality}".lower()
            jur_match = next(
                (j for j in snapshot.jurisdictions if j.name.lower() in loc_text),
                None,
            )

    updates: dict[str, Any] = {}
    cleaned_locality = sanitize_locality_value(draft.locality)
    if cleaned_locality != draft.locality:
        updates["locality"] = cleaned_locality
    clean_date = sanitize_incident_date_value(draft.incident_date)
    if clean_date != draft.incident_date:
        updates["incident_date"] = clean_date
    clean_duration = sanitize_incident_duration_value(draft.incident_duration)
    if clean_duration != draft.incident_duration:
        updates["incident_duration"] = clean_duration
    clean_ref = sanitize_reference_number_value(draft.reference_number)
    if clean_ref != draft.reference_number:
        updates["reference_number"] = clean_ref
    clean_outcome = (draft.desired_outcome or "").strip()[:500]
    if clean_outcome != draft.desired_outcome:
        updates["desired_outcome"] = clean_outcome
    if cat_match is None and snapshot.categories:
        cat_match = next(
            (c for c in snapshot.categories if c.category_id in {"C029", "C016"}),
            snapshot.categories[0],
        )

    if cat_match is not None:
        updates["category_id"] = cat_match.category_id
        updates["category_name"] = cat_match.category_name
        updates["subcategory"] = cat_match.subcategory
        updates["department_name"] = cat_match.department_name
        if not draft.category_hint:
            updates["category_hint"] = cat_match.category_name
    if jur_match is not None:
        updates["jurisdiction_id"] = jur_match.id
        updates["taluka_name"] = jur_match.name

    return draft.model_copy(update=updates) if updates else draft
