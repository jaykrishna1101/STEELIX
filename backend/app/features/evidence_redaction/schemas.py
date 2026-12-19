"""Pydantic schemas for P5 Evidence Redaction Workflow."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

RedactionStyle = Literal["SOLID_BLACK", "BLUR", "PIXELATE"]


class BoundingBox(BaseModel):
    """Region coordinates to redact."""

    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)


class EvidenceRedactionRequest(BaseModel):
    """Request to redact sensitive visual features from an authoritative stored attachment."""

    attachment_id: uuid.UUID
    reason: str = Field(..., min_length=3, max_length=500)
    redaction_style: RedactionStyle = "SOLID_BLACK"
    bounding_boxes: list[BoundingBox] = Field(..., min_length=1)
    image_base64: str | None = Field(default=None, min_length=1)


class EvidenceRedactionResponse(BaseModel):
    """Result of visual redaction processing."""

    redaction_id: uuid.UUID
    attachment_id: uuid.UUID
    redacted_image_base64: str
    boxes_applied: int
    redacted_sha256: str
    source_sha256: str | None = None
    redacted_storage_object_key: str | None = None
    storage_mode: Literal["persisted", "in_memory", "migration_pending"] = "in_memory"


class EvidencePreviewResponse(BaseModel):
    """Authorized staff preview of an uploaded image attachment with exact dimensions."""

    attachment_id: uuid.UUID
    grievance_id: uuid.UUID
    mime_type: str
    width: int
    height: int
    sha256: str
    image_base64: str


class RedactionEventRecord(BaseModel):
    """Historical redaction audit event."""

    id: uuid.UUID
    attachment_id: uuid.UUID
    redacted_by_user_id: uuid.UUID
    reason: str
    redaction_style: str
    boxes_count: int
    source_sha256: str | None = None
    created_at: datetime


class AttachmentRedactionHistoryResponse(BaseModel):
    """List of all redaction events for an attachment."""

    attachment_id: uuid.UUID
    events: list[RedactionEventRecord]
    storage_mode: Literal["persisted", "migration_pending"]
