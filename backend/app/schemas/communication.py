"""Pydantic schemas and strict validation helpers for C8 grievance communication."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_COMMUNICATION_MESSAGE_LENGTH = 2000
MAX_INTERNAL_NOTE_LENGTH = 4000

MessageSenderType = Literal["CITIZEN", "DEPARTMENT_OFFICER", "SYSTEM"]
CitizenMessageKind = Literal["REPLY", "CLARIFICATION"]
DepartmentMessageKind = Literal["REPLY", "INFO_REQUEST", "CLARIFICATION"]
MessageKind = Literal["REPLY", "INFO_REQUEST", "CLARIFICATION", "STATUS_NOTE"]
StaffAuthorRole = Literal["officer", "supervisor", "admin"]


def _validate_non_empty_text(value: str, max_length: int, field_label: str) -> str:
    """Trim surrounding whitespace and reject blank or over-limit text."""
    trimmed = value.strip()
    if not trimmed:
        raise ValueError(f"{field_label} cannot be empty or whitespace-only.")
    if len(trimmed) > max_length:
        raise ValueError(f"{field_label} must not exceed {max_length} characters.")
    return trimmed


class CitizenReplyRequest(BaseModel):
    """Citizen-initiated reply or clarification message payload."""

    model_config = ConfigDict(extra="forbid")

    message_body: str = Field(..., min_length=1, max_length=2500)
    message_kind: CitizenMessageKind = "REPLY"

    @field_validator("message_body")
    @classmethod
    def validate_message_body(cls, value: str) -> str:
        """Normalize and bound citizen reply text cleanly."""
        return _validate_non_empty_text(value, MAX_COMMUNICATION_MESSAGE_LENGTH, "Message body")


class DepartmentMessageRequest(BaseModel):
    """Officer-initiated public reply or information request for a grievance thread."""

    model_config = ConfigDict(extra="forbid")

    message_body: str = Field(..., min_length=1, max_length=2500)
    message_kind: DepartmentMessageKind = "REPLY"

    @field_validator("message_body")
    @classmethod
    def validate_message_body(cls, value: str) -> str:
        """Normalize and bound department message text cleanly."""
        return _validate_non_empty_text(value, MAX_COMMUNICATION_MESSAGE_LENGTH, "Message body")


class InternalNoteRequest(BaseModel):
    """Staff-only internal case note payload (never visible to citizens)."""

    model_config = ConfigDict(extra="forbid")

    note_body: str = Field(..., min_length=1, max_length=4500)

    @field_validator("note_body")
    @classmethod
    def validate_note_body(cls, value: str) -> str:
        """Normalize and bound internal note text cleanly."""
        return _validate_non_empty_text(value, MAX_INTERNAL_NOTE_LENGTH, "Internal note")


class GrievanceMessageItem(BaseModel):
    """Citizen-visible grievance conversation message representation."""

    id: uuid.UUID
    grievance_id: uuid.UUID
    sender_type: MessageSenderType
    message_kind: MessageKind
    sender_label: str
    message_body: str
    read_by_citizen_at: datetime | None = None
    read_by_department_at: datetime | None = None
    created_at: datetime


class ConversationPageResponse(BaseModel):
    """Paginated chronological conversation response for a single grievance."""

    grievance_id: uuid.UUID
    tracking_ref: str
    total_count: int
    unread_for_citizen_count: int
    unread_for_department_count: int
    limit: int
    offset: int
    has_more: bool
    items: list[GrievanceMessageItem]


class InternalNoteItem(BaseModel):
    """Staff-only internal grievance note representation."""

    id: uuid.UUID
    grievance_id: uuid.UUID
    author_user_id: uuid.UUID
    author_role: StaffAuthorRole
    note_body: str
    created_at: datetime


class InternalNotePageResponse(BaseModel):
    """Paginated chronological internal notes response for authorized staff."""

    grievance_id: uuid.UUID
    tracking_ref: str
    total_count: int
    limit: int
    offset: int
    has_more: bool
    items: list[InternalNoteItem]


class MarkMessageReadResponse(BaseModel):
    """Read-receipt confirmation for a single thread message."""

    message_id: uuid.UUID
    grievance_id: uuid.UUID
    read_by_citizen_at: datetime | None = None
    read_by_department_at: datetime | None = None
