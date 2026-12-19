"""Pydantic contracts for Phase 5 Department Gmail OAuth & Email Integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

MailboxStatus = Literal["pending_oauth", "connected", "revoked", "error", "disconnected"]
EmailProcessingStatus = Literal[
    "STAGED",
    "TRIAGED",
    "AWAITING_CLAIM",
    "NEEDS_IDENTITY_REVIEW",
    "CONVERTED_TO_GRIEVANCE",
    "IGNORED_AUTO_REPLY",
    "NON_COMPLAINT",
    "FAILED_PROVIDER",
    "FAILED_ATTACHMENT",
]
EmailIdentityStatus = Literal[
    "UNCLAIMED",
    "CLAIM_TOKEN_ISSUED",
    "VERIFIED_OWNER",
    "OFFICER_REVIEW_REQUIRED",
]
OutboundSendStatus = Literal[
    "DRAFT",
    "PENDING_APPROVAL",
    "APPROVED",
    "SENDING",
    "SENT",
    "UNCERTAIN",
    "FAILED",
    "RECONCILED_ALREADY_SENT",
    "REJECTED",
]
AttachmentValidationStatus = Literal["VALIDATED", "REJECTED", "FAILED_FETCH", "FAILED_UPLOAD"]


class MailboxConnectionView(BaseModel):
    """Non-secret mailbox status and cursor view returned to admins and staff."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    department_id: UUID
    department_code: str | None = None
    department_name: str | None = None
    department_agent_id: UUID | None = None
    connector_binding_id: UUID | None = None
    provider: Literal["gmail_oauth"] = "gmail_oauth"
    email_address: str | None = None
    oauth_scopes: list[str] = Field(default_factory=list)
    secret_ref: str
    status: MailboxStatus
    history_id: str | None = None
    watch_expiration: datetime | None = None
    watch_resource_id: str | None = None
    last_sync_at: datetime | None = None
    last_sync_error: str | None = None
    connected_at: datetime | None = None
    revoked_at: datetime | None = None
    updated_at: datetime
    oauth_configured: bool = False


class OAuthStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_id: UUID
    department_agent_id: UUID | None = None
    redirect_uri: str | None = Field(default=None, max_length=500)


class OAuthStartResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mailbox_connection_id: UUID
    department_id: UUID
    authorization_url: str
    state: str
    expires_at: datetime
    oauth_configured: bool


class OAuthCallbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: str = Field(min_length=16, max_length=256)
    code: str = Field(min_length=4, max_length=2048)
    redirect_uri: str | None = Field(default=None, max_length=500)


class OAuthCallbackResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mailbox: MailboxConnectionView
    watch_activated: bool = False


class GmailPubSubMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    data: str
    messageId: str | None = None
    publishTime: str | None = None


class GmailPushWebhookEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: GmailPubSubMessage
    subscription: str | None = None


class GmailPushAckResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accepted: bool
    mailbox_connection_id: UUID | None = None
    deduplicated: bool = False
    staged_count: int = 0
    note: str | None = None


class IntakeAttachmentView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    intake_item_id: UUID
    provider_attachment_id: str | None = None
    filename: str
    declared_mime_type: str | None = None
    verified_mime_type: str | None = None
    size_bytes: int = 0
    sha256: str | None = None
    exif_stripped: bool = False
    storage_object_key: str | None = None
    validation_status: AttachmentValidationStatus
    rejection_reason: str | None = None
    created_at: datetime


class EmailIntakeItemView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    mailbox_connection_id: UUID
    department_id: UUID
    department_code: str | None = None
    department_name: str | None = None
    provider_message_id: str
    provider_thread_id: str | None = None
    rfc822_message_id: str | None = None
    in_reply_to: str | None = None
    sender_email: str
    sender_name: str | None = None
    reply_to_email: str | None = None
    subject: str
    raw_body_sanitized: str
    safe_summary: str | None = None
    privacy_risk: Literal["NONE", "LOW", "HIGH"] = "NONE"
    is_complaint: bool | None = None
    is_auto_reply: bool = False
    auto_reply_reason: str | None = None
    is_spoof_suspect: bool = False
    auth_results_summary: str | None = None
    processing_status: EmailProcessingStatus
    identity_status: EmailIdentityStatus
    claim_expires_at: datetime | None = None
    claimed_by_user_id: UUID | None = None
    claimed_at: datetime | None = None
    grievance_id: UUID | None = None
    grievance_tracking_ref: str | None = None
    triage_run_id: UUID | None = None
    work_item_id: UUID | None = None
    classification_preview: dict[str, Any] | None = None
    error_code: str | None = None
    error_detail: str | None = None
    received_at: datetime | None = None
    created_at: datetime
    attachments: list[IntakeAttachmentView] = Field(default_factory=list)


class MailboxSyncResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mailbox: MailboxConnectionView
    fetched_count: int = 0
    staged_count: int = 0
    deduplicated_count: int = 0
    ignored_auto_reply_count: int = 0
    failed_count: int = 0
    cursor_reset_triggered: bool = False


class IssueClaimTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ttl_hours: int = Field(default=72, ge=1, le=336)


class IssueClaimTokenResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intake_item_id: UUID
    claim_expires_at: datetime
    claim_token: str


class ClaimEmailIntakeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_token: str = Field(min_length=16, max_length=256)


class ClaimEmailIntakeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intake_item_id: UUID
    grievance_id: UUID
    tracking_ref: str
    identity_status: EmailIdentityStatus
    processing_status: EmailProcessingStatus
    triage_run_id: UUID | None = None
    work_item_id: UUID | None = None


class OfficerConvertIntakeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    citizen_user_id: UUID
    jurisdiction_id: UUID | None = None
    category_code: str | None = Field(default=None, max_length=64)
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None


class OfficerConvertIntakeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intake_item_id: UUID
    grievance_id: UUID
    tracking_ref: str
    processing_status: EmailProcessingStatus
    triage_run_id: UUID | None = None
    work_item_id: UUID | None = None


class DraftOutboundEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mailbox_connection_id: UUID | None = None
    grievance_id: UUID | None = None
    intake_item_id: UUID | None = None
    recipient_email: str | None = Field(default=None, max_length=320)
    subject: str = Field(min_length=2, max_length=240)
    body_text: str = Field(min_length=5, max_length=8000)
    rationale: str = Field(
        default="Department response to citizen intake.", min_length=3, max_length=500
    )
    propose_for_approval: bool = True


class OutboundEmailView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    mailbox_connection_id: UUID
    department_id: UUID
    grievance_id: UUID | None = None
    tracking_ref: str | None = None
    intake_item_id: UUID | None = None
    approval_id: UUID | None = None
    recipient_email: str
    subject: str
    body_text: str
    in_reply_to: str | None = None
    provider_thread_id: str | None = None
    rfc822_message_id: str
    provider_message_id: str | None = None
    idempotency_key: str
    send_status: OutboundSendStatus
    error_code: str | None = None
    error_detail: str | None = None
    reconcile_attempt_count: int = 0
    last_reconcile_at: datetime | None = None
    sent_at: datetime | None = None
    created_at: datetime


class StaffMailboxOverviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mailbox: MailboxConnectionView | None = None
    intake_items: list[EmailIntakeItemView] = Field(default_factory=list)
    outbound_emails: list[OutboundEmailView] = Field(default_factory=list)
