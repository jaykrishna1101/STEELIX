"""Pydantic v2 schemas and explicit purpose catalog for citizen consent records (LS-205 P3)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ConsentPurpose = Literal[
    "GRIEVANCE_SUBMISSION_ROUTING",
    "DEVICE_GPS_LOCATION",
    "EVIDENCE_ATTACHMENT_PROCESSING",
    "NOTIFICATION_UPDATES",
]
ConsentStatus = Literal["GRANTED", "REVOKED"]
ConsentPersistenceMode = Literal["database", "migration_pending"]


class ConsentPurposeCatalogItem(BaseModel):
    """Authoritative server definition of a consent purpose and active policy version."""

    purpose: ConsentPurpose
    active_version: str
    title: str
    description: str
    revocable: bool = True


CONSENT_PURPOSE_CATALOG: tuple[ConsentPurposeCatalogItem, ...] = (
    ConsentPurposeCatalogItem(
        purpose="GRIEVANCE_SUBMISSION_ROUTING",
        active_version="v1",
        title="Grievance Submission & Department Routing",
        description=(
            "Allows LokSuno to store your complaint details and route the grievance to the "
            "responsible department under Category Master policy."
        ),
        revocable=False,
    ),
    ConsentPurposeCatalogItem(
        purpose="DEVICE_GPS_LOCATION",
        active_version="v1",
        title="Device GPS Location Capture",
        description=(
            "Opt-in permission to capture device coordinates when you explicitly confirm the "
            "incident location. Locality fallback remains available if revoked."
        ),
        revocable=True,
    ),
    ConsentPurposeCatalogItem(
        purpose="EVIDENCE_ATTACHMENT_PROCESSING",
        active_version="v1",
        title="Supporting Evidence Attachment Handling",
        description=(
            "Allows storing and scanning uploaded photographs or PDF attachments in private "
            "case-restricted storage."
        ),
        revocable=True,
    ),
    ConsentPurposeCatalogItem(
        purpose="NOTIFICATION_UPDATES",
        active_version="v1",
        title="In-App Grievance Status Notifications",
        description=(
            "Enables in-app status updates when your grievance moves through departmental "
            "triage, review, and resolution."
        ),
        revocable=True,
    ),
)

CONSENT_PURPOSE_MAP: dict[ConsentPurpose, ConsentPurposeCatalogItem] = {
    item.purpose: item for item in CONSENT_PURPOSE_CATALOG
}


class GrantConsentRequest(BaseModel):
    """Explicit consent capture request with purpose and policy version."""

    model_config = ConfigDict(extra="forbid")

    purpose: ConsentPurpose
    consent_version: str = Field(..., min_length=1, max_length=32)
    grievance_id: uuid.UUID | None = None
    context_note: str | None = Field(default=None, max_length=300)

    @field_validator("consent_version")
    @classmethod
    def _clean_version(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("consent_version cannot be blank.")
        return cleaned

    @field_validator("context_note")
    @classmethod
    def _clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split()).strip()
        return cleaned or None


class RevokeConsentRequest(BaseModel):
    """Explicit consent revocation request."""

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=300)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split()).strip()
        return cleaned or None


class ConsentRecordResponse(BaseModel):
    """Persisted consent record with explicit actor, purpose, version, and timestamps."""

    id: uuid.UUID
    actor_user_id: uuid.UUID
    purpose: ConsentPurpose
    consent_version: str
    grievance_id: uuid.UUID | None
    status: ConsentStatus
    context_note: str | None
    granted_at: datetime
    revoked_at: datetime | None
    revocation_reason: str | None


class ConsentListResponse(BaseModel):
    """Active consent purpose catalog and citizen's recorded consent history."""

    purposes: list[ConsentPurposeCatalogItem]
    records: list[ConsentRecordResponse]
    persistence_mode: ConsentPersistenceMode = "database"
