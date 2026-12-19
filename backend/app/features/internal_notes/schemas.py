"""Pydantic schemas for O12 Private Internal Officer Notes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

InternalNoteType = Literal["INVESTIGATION", "SUPERVISOR_GUIDANCE", "ESCALATION", "HANDOFF"]


class InternalNoteCreateRequest(BaseModel):
    """Payload to append a staff-only note."""

    note_type: InternalNoteType = "INVESTIGATION"
    note_body: str = Field(min_length=2, max_length=2000)

    @field_validator("note_body")
    @classmethod
    def _clean_body(cls, value: str) -> str:
        trimmed = value.strip()
        if len(trimmed) < 2:
            raise ValueError("note_body must contain at least 2 characters")
        return trimmed


class InternalNoteItem(BaseModel):
    """Internal staff note projection never exposed to citizens."""

    id: uuid.UUID
    grievance_id: uuid.UUID
    author_user_id: uuid.UUID
    note_type: InternalNoteType
    note_body: str
    is_internal_only: Literal[True] = True
    created_at: datetime


class InternalNotesListResponse(BaseModel):
    """List response including schema readiness mode."""

    grievance_id: uuid.UUID
    tracking_ref: str
    storage_mode: Literal["database", "migration_pending"]
    items: list[InternalNoteItem]
