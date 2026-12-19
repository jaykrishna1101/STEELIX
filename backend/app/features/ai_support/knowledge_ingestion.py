"""Approved citizen knowledge ingestion, extraction, chunking, and catalogue loading (A02)."""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_DISALLOWED_SOURCE_PREFIXES = (
    "docs/reports",
    "docs/db",
    "backend/",
    ".env",
    "supabase/migrations",
)


@dataclass(frozen=True)
class KnowledgeDocument:
    """Approved citizen-facing source document with provenance and validity metadata."""

    doc_id: str
    title: str
    source_type: str
    content: str
    authority_rank: int = 80
    jurisdiction_scope: str = "nanded_municipal"
    locale: str = "en"
    version: str = "1.0"
    is_approved: bool = True
    is_obsolete: bool = False
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    source_uri: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def content_sha256(self) -> str:
        return hashlib.sha256(self.content.encode("utf-8")).hexdigest()

    def is_valid_at(self, now: datetime | None = None) -> bool:
        if not self.is_approved or self.is_obsolete:
            return False
        ts = now or datetime.now(UTC)
        if self.effective_from and ts < self.effective_from:
            return False
        if self.effective_to and ts > self.effective_to:
            return False
        return True


def is_allowed_knowledge_path(path_str: str) -> bool:
    """Reject internal developer/DB/secret paths from citizen knowledge ingestion."""
    normalized = path_str.replace("\\", "/").lstrip("/").lower()
    if normalized.startswith("./"):
        normalized = normalized[2:]
    return not any(normalized.startswith(prefix) for prefix in _DISALLOWED_SOURCE_PREFIXES)


def extract_text_from_bytes(filename: str, raw_bytes: bytes) -> str:
    """Extract clean text from supported Markdown, text, CSV, or PDF sources."""
    ext = Path(filename).suffix.lower()
    if ext in {".md", ".markdown", ".txt"}:
        return raw_bytes.decode("utf-8", errors="replace").strip()
    if ext == ".csv":
        text = raw_bytes.decode("utf-8", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        rows = []
        for row in reader:
            parts = [f"{k.strip()}: {str(v).strip()}" for k, v in row.items() if k and v]
            if parts:
                rows.append(" | ".join(parts))
        return "\n".join(rows)
    if ext == ".pdf":
        try:
            from pypdf import PdfReader  # type: ignore[import-not-found]

            reader = PdfReader(io.BytesIO(raw_bytes))
            return "\n".join((page.extract_text() or "").strip() for page in reader.pages).strip()
        except ImportError:
            return raw_bytes.decode("utf-8", errors="ignore").strip()
    raise ValueError(f"Unsupported knowledge source format: {ext}")


def chunk_text(text: str, *, max_chars: int = 550, overlap_chars: int = 80) -> list[str]:
    """Split text into bounded, overlapping chunks preserving paragraph boundaries."""
    cleaned = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + max_chars)
        if end < len(cleaned):
            split_at = cleaned.rfind("\n", start, end)
            if split_at <= start + max_chars // 3:
                split_at = cleaned.rfind(". ", start, end)
            if split_at > start + max_chars // 3:
                end = split_at + 1
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(cleaned):
            break
        start = max(end - overlap_chars, start + 1)
    return chunks


def load_approved_loksuno_knowledge() -> list[KnowledgeDocument]:
    """Return curated, approved citizen-facing LokSuno guides, policies, and contacts."""
    return [
        KnowledgeDocument(
            doc_id="guide-grievance-submission",
            title="LokSuno Citizen Guide: Submitting a Grievance",
            source_type="user_guide",
            authority_rank=100,
            locale="en",
            version="2.0",
            source_uri="loksuno://guide/submission",
            content=(
                "To submit a grievance on LokSuno: 1) Sign in at /login using your email "
                "Magic Link. 2) Open Submit Grievance (/?view=new_grievance). 3) Select the "
                "grievance category, describe the issue, and pin the location or taluka "
                "jurisdiction. 4) Optionally attach up to 5 evidence files (JPEG, PNG, WEBP, "
                "or PDF, max 10 MB each). 5) Submit to receive your tracking reference and "
                "downloadable PDF receipt.\n"
                "Hindi: शिकायत दर्ज करने के लिए /login से साइन इन करें, /?view=new_grievance "
                "खोलें, श्रेणी और स्थान चुनें, और सबूत (अधिकतम 5 फाइलें) जोड़कर जमा करें।\n"
                "Marathi: तक्रार नोंदवण्यासाठी /login वर साइन इन करा, /?view=new_grievance "
                "उघडा, श्रेणी व ठिकाण निवडा आणि पुरावे जोडून सबमिट करा."
            ),
        ),
        KnowledgeDocument(
            doc_id="guide-tracking-and-receipts",
            title="LokSuno Citizen Guide: Tracking Grievances & PDF Receipts",
            source_type="faq",
            authority_rank=95,
            locale="en",
            version="2.0",
            source_uri="loksuno://guide/tracking",
            content=(
                "Citizens can check public grievance status without signing in at /track using "
                "their grievance tracking reference. Signed-in citizens can view full personal "
                "grievances, officer messages, and download PDF receipts from My Grievances "
                "(/?view=my_grievances). Canonical statuses are SUBMITTED, ASSIGNED, "
                "IN_PROGRESS, PENDING_CITIZEN_INFO, RESOLVED, REOPENED, and CLOSED.\n"
                "Hindi: अपनी शिकायत की स्थिति /track या /?view=my_grievances पर देखें और "
                "PDF रसीद डाउनलोड करें।\n"
                "Marathi: तक्रारीची सद्यस्थिती /track किंवा /?view=my_grievances येथे पहा आणि "
                "PDF पावती डाउनलोड करा."
            ),
        ),
        KnowledgeDocument(
            doc_id="policy-privacy-and-consent",
            title="LokSuno Privacy, Consent & Data Protection Policy",
            source_type="policy",
            authority_rank=100,
            locale="en",
            version="1.2",
            source_uri="/policies/privacy",
            content=(
                "LokSuno isolates personal grievance records per authenticated citizen using "
                "Supabase JWT authentication and PostgreSQL Row-Level Security (RLS). "
                "Internal officer notes, private citizen contact details, and exact GPS "
                "coordinates are never disclosed publicly or to unauthorized users. Evidence "
                "files are stored in private storage with short-lived signed URLs (60s TTL)."
            ),
        ),
        KnowledgeDocument(
            doc_id="policy-accessibility-multilingual",
            title="LokSuno Accessibility & Multilingual Support",
            source_type="accessibility",
            authority_rank=95,
            locale="en",
            version="1.1",
            source_uri="/accessibility",
            content=(
                "LokSuno supports English (en), Hindi (hi), and Marathi (mr) across citizen "
                "workflows. Display and accessibility settings—including text scaling and "
                "high-contrast options—are available at /accessibility."
            ),
        ),
        KnowledgeDocument(
            doc_id="public-emergency-contacts",
            title="Verified Emergency & Civic Helpline Guidance",
            source_type="public_contact",
            authority_rank=100,
            locale="en",
            version="1.0",
            source_uri="loksuno://contacts/emergency",
            content=(
                "For immediate life-safety, fire, police, or medical emergencies, dial 112 "
                "(National Emergency Number), 100 (Police), 101 (Fire), or 108 (Ambulance) "
                "directly from your phone dialer. LokSuno is a municipal grievance redressal "
                "portal and not an emergency dispatch service."
            ),
        ),
        KnowledgeDocument(
            doc_id="catalogue-application-features",
            title="LokSuno Application Features & Navigation Capabilities",
            source_type="navigation",
            authority_rank=100,
            locale="en",
            version="2.0",
            source_uri="/",
            content=(
                "LokSuno citizen features: "
                "1) Dashboard (/, target citizen.nav.dashboard): overview & quick entry. "
                "2) New Grievance (/?view=new_grievance, target citizen.nav.new_grievance): "
                "requires sign-in; submit complaint with category, location, and up to 5 evidence "
                "files (target citizen.upload_evidence, citizen.submit_grievance). "
                "3) My Grievances (/?view=my_grievances, target citizen.nav.my_grievances): "
                "requires sign-in; filter grievances, view status history, download PDF receipt "
                "(target citizen.download_receipt), and submit resolution feedback or dispute. "
                "4) Public Track (/track, target citizen.track_reference_input, "
                "citizen.track_submit): public status lookup without sign-in. "
                "5) Profile (/?view=profile, target citizen.nav.profile): "
                "edit display name & language. "
                "6) Map View (/citizen/map, target citizen.nav.citizen_map): civic map layers. "
                "7) Settings & Privacy (/citizen/settings, target citizen.nav.settings): "
                "notification preferences, consent, and accessibility (/accessibility). "
                "8) Language Selector (target citizen.language_selector): "
                "switch English/Hindi/Marathi. "
                "9) Emergency Call 112 (target citizen.emergency_112): direct device dialler."
            ),
        ),
    ]


def fetch_authoritative_catalogue_documents(database_url: str | None) -> list[KnowledgeDocument]:
    """Query non-PII public department and category catalogue from PostgreSQL if available."""
    if not database_url:
        return []
    try:
        import psycopg

        docs: list[KnowledgeDocument] = []
        with psycopg.connect(database_url, connect_timeout=3) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT source_department_id, department_name, service_scope,
                           jurisdiction_type, is_exempt_24x7
                    FROM app.departments
                    ORDER BY department_name
                    LIMIT 50
                    """
                )
                dept_rows = cur.fetchall()
                if dept_rows:
                    lines = [
                        f"- {name} ({code}): scope={scope}, jurisdiction={jur}, "
                        f"24x7_exempt={exempt}"
                        for code, name, scope, jur, exempt in dept_rows
                    ]
                    docs.append(
                        KnowledgeDocument(
                            doc_id="catalogue-departments-live",
                            title="Authoritative LokSuno Municipal Departments Catalogue",
                            source_type="department_catalogue",
                            authority_rank=110,
                            version="live",
                            source_uri="/departments",
                            content="\n".join(lines),
                        )
                    )

                cur.execute(
                    """
                    SELECT category_id, category_name, subcategory, sla_days, default_priority
                    FROM app.category_master
                    ORDER BY category_name, subcategory
                    LIMIT 100
                    """
                )
                cat_rows = cur.fetchall()
                if cat_rows:
                    lines = [
                        f"- {cat} / {sub or 'General'} ({cid}): SLA {sla} days, priority={prio}"
                        for cid, cat, sub, sla, prio in cat_rows
                    ]
                    docs.append(
                        KnowledgeDocument(
                            doc_id="catalogue-categories-live",
                            title="Authoritative LokSuno Grievance Categories & SLA Policy",
                            source_type="category_catalogue",
                            authority_rank=110,
                            version="live",
                            source_uri="loksuno://catalogue/categories",
                            content="\n".join(lines),
                        )
                    )
        return docs
    except Exception:
        return []
