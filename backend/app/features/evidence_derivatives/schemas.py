"""Pydantic schemas for C2 Evidence Validation and Safe Derivatives."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

DerivativeType = Literal["THUMBNAIL", "PREVIEW", "CLEAN_FULL", "REDACTED"]


class DerivativeSpec(BaseModel):
    """Metadata for a generated image derivative."""

    derivative_type: DerivativeType
    mime_type: str
    width: int
    height: int
    file_size_bytes: int
    sha256: str
    content_base64: str | None = None
    storage_object_key: str | None = None


class EvidenceValidationRequest(BaseModel):
    """Payload to validate and generate safe image derivatives."""

    filename: str = Field(..., min_length=1, max_length=255)
    declared_mime_type: str | None = None
    content_base64: str = Field(..., min_length=1)
    attachment_id: uuid.UUID | None = None


class EvidenceValidationResponse(BaseModel):
    """Inspection and derivative result for uploaded evidence."""

    is_valid: bool = True
    verified_mime_type: str
    canonical_extension: str
    original_size_bytes: int
    original_dimensions: list[int] | None = None
    exif_stripped: bool = True
    orientation_corrected: bool = True
    derivatives: list[DerivativeSpec]
    storage_mode: Literal["persisted", "in_memory", "migration_pending"] = "in_memory"


class AttachmentDerivativesResponse(BaseModel):
    """Listing of available derivatives for an existing grievance attachment."""

    attachment_id: uuid.UUID
    derivatives: list[DerivativeSpec]
    storage_mode: Literal["persisted", "migration_pending"]
