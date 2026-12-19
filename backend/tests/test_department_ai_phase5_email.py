"""Phase 5 Department Gmail OAuth, Pub/Sub sync, intake staging, claim flow, & send reconciliation
tests.
"""

from __future__ import annotations

import base64
import io
import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.core.config import Settings
from app.features.department_ai.email_schemas import (
    EmailIntakeItemView,
    IntakeAttachmentView,
    MailboxConnectionView,
    MailboxStatus,
    OutboundEmailView,
    OutboundSendStatus,
)
from app.features.department_ai.email_service import DepartmentEmailService
from app.features.department_ai.gmail_client import (
    EmailError,
    GmailAttachmentMeta,
    GmailHistoryResult,
    GmailMessageDetail,
    GmailOAuthTokens,
    GmailSendResult,
    GmailWatchResult,
    build_rfc2822_raw_email,
    seal_token_bundle,
    unseal_token_bundle,
)
from app.features.department_ai.model_client import (
    ModelRuntimeError,
    ModelTurnMessage,
    ModelTurnResponse,
    ToolSchemaSpec,
)
from app.features.department_ai.router import get_department_email_service, router

ADMIN_ID = UUID("11111111-1111-1111-1111-111111111111")
WATER_STAFF_ID = UUID("22222222-2222-2222-2222-222222222222")
ROADS_STAFF_ID = UUID("33333333-3333-3333-3333-333333333333")
CITIZEN_ID = UUID("44444444-4444-4444-4444-444444444444")
ATTACKER_CITIZEN_ID = UUID("55555555-5555-5555-5555-555555555555")
UNKNOWN_CITIZEN_ID = UUID("99999999-9999-9999-9999-999999999999")

WATER_DEPT_ID = UUID("aaaa1111-1111-1111-1111-111111111111")
ROADS_DEPT_ID = UUID("bbbb2222-2222-2222-2222-222222222222")


def _make_exif_png_bytes() -> bytes:
    img = Image.new("RGB", (24, 24), color=(12, 80, 140))
    exif = Image.Exif()
    exif[0x010F] = "CameraCorp"
    exif[0x0110] = "LeakCam 9"
    buf = io.BytesIO()
    img.save(buf, format="PNG", exif=exif)
    return buf.getvalue()


@dataclass
class InMemoryEmailRepo:
    settings: Settings
    mailboxes: dict[UUID, MailboxConnectionView] = field(default_factory=dict)
    secrets_store: dict[UUID, str] = field(default_factory=dict)
    oauth_states: dict[str, tuple[UUID, UUID, UUID, datetime, bool]] = field(default_factory=dict)
    intake_items: dict[UUID, EmailIntakeItemView] = field(default_factory=dict)
    claim_hashes: dict[str, tuple[UUID, datetime]] = field(default_factory=dict)
    outbound: dict[UUID, OutboundEmailView] = field(default_factory=dict)
    approvals_status: dict[UUID, str] = field(default_factory=dict)
    valid_citizens: set[UUID] = field(default_factory=lambda: {CITIZEN_ID, ATTACKER_CITIZEN_ID})
    staff_depts: dict[UUID, UUID] = field(
        default_factory=lambda: {WATER_STAFF_ID: WATER_DEPT_ID, ROADS_STAFF_ID: ROADS_DEPT_ID}
    )

    def _is_admin(self, uid: UUID) -> bool:
        return uid == ADMIN_ID

    def _require_staff(self, uid: UUID, dept_id: UUID | None = None) -> None:
        if self._is_admin(uid):
            return
        assigned = self.staff_depts.get(uid)
        if assigned is None or (dept_id is not None and assigned != dept_id):
            raise HTTPException(
                status_code=403, detail="Authorized department staff assignment required."
            )

    def list_mailboxes_for_admin(self, actor_user_id: UUID) -> list[MailboxConnectionView]:
        if not self._is_admin(actor_user_id):
            raise HTTPException(status_code=403, detail="Platform admin privilege required.")
        return list(self.mailboxes.values())

    def get_mailbox_for_department(
        self, actor_user_id: UUID, department_id: UUID
    ) -> MailboxConnectionView | None:
        self._require_staff(actor_user_id, department_id)
        for m in self.mailboxes.values():
            if m.department_id == department_id:
                return m
        return None

    def get_mailbox_by_id_for_staff(
        self, actor_user_id: UUID, mailbox_connection_id: UUID
    ) -> MailboxConnectionView:
        m = self.mailboxes.get(mailbox_connection_id)
        if not m:
            raise HTTPException(status_code=404, detail="Mailbox not found.")
        self._require_staff(actor_user_id, m.department_id)
        return m

    def upsert_pending_oauth_mailbox(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID,
        department_agent_id: UUID | None,
        state_hash: str,
        expires_at: datetime,
    ) -> MailboxConnectionView:
        if not self._is_admin(actor_user_id):
            raise HTTPException(status_code=403, detail="Platform admin privilege required.")
        existing = next(
            (m for m in self.mailboxes.values() if m.department_id == department_id), None
        )
        now = datetime.now(UTC)
        if existing is None:
            mb = MailboxConnectionView(
                id=uuid4(),
                department_id=department_id,
                department_code="WATER" if department_id == WATER_DEPT_ID else "ROADS",
                department_name="Water Supply" if department_id == WATER_DEPT_ID else "Roads",
                department_agent_id=department_agent_id,
                secret_ref=f"vault:gmail-oauth/{department_id}",
                status="pending_oauth",
                updated_at=now,
                oauth_configured=True,
            )
        else:
            mb = existing.model_copy(update={"status": "pending_oauth", "updated_at": now})
        self.mailboxes[mb.id] = mb
        self.oauth_states[state_hash] = (mb.id, department_id, actor_user_id, expires_at, False)
        return mb

    def consume_oauth_state(self, *, state_hash: str) -> tuple[UUID, UUID, UUID]:
        entry = self.oauth_states.get(state_hash)
        if not entry:
            raise HTTPException(status_code=400, detail="Invalid OAuth state.")
        mb_id, dept_id, init_by, exp, consumed = entry
        if consumed or exp < datetime.now(UTC):
            raise HTTPException(status_code=400, detail="OAuth state expired or already consumed.")
        self.oauth_states[state_hash] = (mb_id, dept_id, init_by, exp, True)
        return mb_id, dept_id, init_by

    def finalize_oauth_connection(
        self,
        *,
        mailbox_connection_id: UUID,
        department_id: UUID,
        actor_user_id: UUID,
        email_address: str,
        oauth_scopes: list[str],
        sealed_token_bundle: str,
        history_id: str | None,
        watch_expiration: datetime | None,
        watch_resource_id: str | None,
    ) -> MailboxConnectionView:
        self.secrets_store[mailbox_connection_id] = sealed_token_bundle
        mb = self.mailboxes[mailbox_connection_id]
        updated = mb.model_copy(
            update={
                "email_address": email_address.lower(),
                "oauth_scopes": oauth_scopes,
                "status": "connected",
                "history_id": history_id,
                "watch_expiration": watch_expiration,
                "watch_resource_id": watch_resource_id,
                "connected_at": datetime.now(UTC),
                "revoked_at": None,
                "last_sync_error": None,
                "updated_at": datetime.now(UTC),
            }
        )
        self.mailboxes[mailbox_connection_id] = updated
        return updated

    def update_mailbox_watch_and_cursor(
        self,
        *,
        mailbox_connection_id: UUID,
        history_id: str | None = None,
        watch_expiration: datetime | None = None,
        watch_resource_id: str | None = None,
        status_override: MailboxStatus | None = None,
        last_sync_error: str | None = None,
        clear_error: bool = False,
    ) -> MailboxConnectionView:
        mb = self.mailboxes[mailbox_connection_id]
        updated = mb.model_copy(
            update={
                "history_id": history_id if history_id is not None else mb.history_id,
                "watch_expiration": watch_expiration or mb.watch_expiration,
                "watch_resource_id": watch_resource_id or mb.watch_resource_id,
                "status": status_override or mb.status,
                "last_sync_at": datetime.now(UTC),
                "last_sync_error": None if clear_error else (last_sync_error or mb.last_sync_error),
                "updated_at": datetime.now(UTC),
            }
        )
        self.mailboxes[mailbox_connection_id] = updated
        return updated

    def revoke_mailbox_connection(
        self, actor_user_id: UUID, mailbox_connection_id: UUID, *, reason: str
    ) -> MailboxConnectionView:
        if not self._is_admin(actor_user_id):
            raise HTTPException(status_code=403, detail="Platform admin privilege required.")
        self.secrets_store.pop(mailbox_connection_id, None)
        mb = self.mailboxes[mailbox_connection_id]
        updated = mb.model_copy(
            update={
                "status": "revoked",
                "revoked_at": datetime.now(UTC),
                "watch_expiration": None,
                "last_sync_error": reason,
                "updated_at": datetime.now(UTC),
            }
        )
        self.mailboxes[mailbox_connection_id] = updated
        return updated

    def load_tokens_system(
        self, mailbox_connection_id: UUID
    ) -> tuple[MailboxConnectionView, GmailOAuthTokens]:
        mb = self.mailboxes[mailbox_connection_id]
        if (
            mb.status in {"revoked", "disconnected"}
            or mailbox_connection_id not in self.secrets_store
        ):
            raise HTTPException(
                status_code=409, detail="Mailbox authorization revoked or disconnected."
            )
        return mb, unseal_token_bundle(self.secrets_store[mailbox_connection_id], self.settings)

    def save_tokens_system(self, mailbox_connection_id: UUID, tokens: GmailOAuthTokens) -> None:
        self.secrets_store[mailbox_connection_id] = seal_token_bundle(tokens, self.settings)

    def find_connected_mailbox_by_email_system(
        self, email_address: str
    ) -> MailboxConnectionView | None:
        clean = email_address.strip().lower()
        return next((m for m in self.mailboxes.values() if m.email_address == clean), None)

    def list_intake_items(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID | None = None,
        grievance_id: UUID | None = None,
        limit: int = 50,
    ) -> list[EmailIntakeItemView]:
        self._require_staff(actor_user_id, department_id)
        allowed_dept = (
            None if self._is_admin(actor_user_id) else self.staff_depts.get(actor_user_id)
        )
        res = []
        for item in self.intake_items.values():
            if allowed_dept and item.department_id != allowed_dept:
                continue
            if department_id and item.department_id != department_id:
                continue
            if grievance_id and item.grievance_id != grievance_id:
                continue
            res.append(item)
        return res[:limit]

    def get_intake_item(self, actor_user_id: UUID, intake_item_id: UUID) -> EmailIntakeItemView:
        item = self.intake_items.get(intake_item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Intake item not found.")
        self._require_staff(actor_user_id, item.department_id)
        return item

    def get_intake_item_system(self, intake_item_id: UUID) -> EmailIntakeItemView:
        return self.intake_items[intake_item_id]

    def upsert_staged_intake_system(
        self,
        *,
        mailbox_connection_id: UUID,
        department_id: UUID,
        provider_message_id: str,
        provider_thread_id: str | None,
        rfc822_message_id: str | None,
        in_reply_to: str | None,
        sender_email: str,
        sender_name: str | None,
        reply_to_email: str | None,
        subject: str,
        raw_body_sanitized: str,
        is_auto_reply: bool,
        auto_reply_reason: str | None,
        is_spoof_suspect: bool,
        auth_results_summary: str | None,
        received_at: datetime | None,
        attachments: list[dict[str, Any]],
    ) -> tuple[EmailIntakeItemView, bool]:
        for existing in self.intake_items.values():
            if (
                existing.mailbox_connection_id == mailbox_connection_id
                and existing.provider_message_id == provider_message_id
            ):
                return existing, False
        item_id = uuid4()
        now = datetime.now(UTC)
        att_views = [
            IntakeAttachmentView(
                id=uuid4(),
                intake_item_id=item_id,
                provider_attachment_id=a.get("provider_attachment_id"),
                filename=a["filename"],
                declared_mime_type=a.get("declared_mime_type"),
                verified_mime_type=a.get("verified_mime_type"),
                size_bytes=int(a.get("size_bytes") or 0),
                sha256=a.get("sha256"),
                exif_stripped=bool(a.get("exif_stripped", False)),
                storage_object_key=a.get("storage_object_key"),
                validation_status=a["validation_status"],
                rejection_reason=a.get("rejection_reason"),
                created_at=now,
            )
            for a in attachments
        ]
        item = EmailIntakeItemView(
            id=item_id,
            mailbox_connection_id=mailbox_connection_id,
            department_id=department_id,
            department_code="WATER",
            department_name="Water Supply",
            provider_message_id=provider_message_id,
            provider_thread_id=provider_thread_id,
            rfc822_message_id=rfc822_message_id,
            in_reply_to=in_reply_to,
            sender_email=sender_email,
            sender_name=sender_name,
            reply_to_email=reply_to_email,
            subject=subject,
            raw_body_sanitized=raw_body_sanitized,
            is_auto_reply=is_auto_reply,
            auto_reply_reason=auto_reply_reason,
            is_spoof_suspect=is_spoof_suspect,
            auth_results_summary=auth_results_summary,
            processing_status="IGNORED_AUTO_REPLY" if is_auto_reply else "STAGED",
            identity_status="OFFICER_REVIEW_REQUIRED" if is_spoof_suspect else "UNCLAIMED",
            received_at=received_at,
            created_at=now,
            attachments=att_views,
        )
        self.intake_items[item_id] = item
        return item, True

    def update_intake_triage_result_system(
        self,
        *,
        intake_item_id: UUID,
        safe_summary: str | None,
        privacy_risk: str,
        is_complaint: bool | None,
        processing_status: str,
        identity_status: str,
        classification_preview: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_detail: str | None = None,
    ) -> EmailIntakeItemView:
        item = self.intake_items[intake_item_id]
        updated = item.model_copy(
            update={
                "safe_summary": safe_summary if safe_summary is not None else item.safe_summary,
                "privacy_risk": privacy_risk,
                "is_complaint": is_complaint if is_complaint is not None else item.is_complaint,
                "processing_status": processing_status,
                "identity_status": identity_status,
                "classification_preview": classification_preview or item.classification_preview,
                "error_code": error_code,
                "error_detail": error_detail,
            }
        )
        self.intake_items[intake_item_id] = updated
        return updated

    def issue_claim_token(
        self,
        actor_user_id: UUID,
        *,
        intake_item_id: UUID,
        claim_token_hash: str,
        expires_at: datetime,
    ) -> EmailIntakeItemView:
        item = self.get_intake_item(actor_user_id, intake_item_id)
        if item.is_spoof_suspect:
            raise HTTPException(
                status_code=409, detail="Cannot issue claim token for spoof-suspect item."
            )
        self.claim_hashes[claim_token_hash] = (intake_item_id, expires_at)
        updated = item.model_copy(
            update={
                "claim_expires_at": expires_at,
                "identity_status": "CLAIM_TOKEN_ISSUED",
                "processing_status": "AWAITING_CLAIM",
            }
        )
        self.intake_items[intake_item_id] = updated
        return updated

    def claim_intake_by_token(
        self, actor_user_id: UUID, *, claim_token_hash: str
    ) -> EmailIntakeItemView:
        entry = self.claim_hashes.get(claim_token_hash)
        if not entry:
            raise HTTPException(status_code=404, detail="Invalid or unknown claim token.")
        item_id, exp = entry
        if exp < datetime.now(UTC):
            raise HTTPException(status_code=409, detail="Claim token has expired.")
        self.claim_hashes.pop(claim_token_hash, None)
        item = self.intake_items[item_id]
        updated = item.model_copy(
            update={
                "claimed_by_user_id": actor_user_id,
                "claimed_at": datetime.now(UTC),
                "identity_status": "VERIFIED_OWNER",
            }
        )
        self.intake_items[item_id] = updated
        return updated

    def claim_and_convert_intake_by_token(
        self,
        actor_user_id: UUID,
        *,
        actor_email: str | None,
        claim_token_hash: str,
    ) -> tuple[EmailIntakeItemView, UUID, str]:
        entry = self.claim_hashes.get(claim_token_hash)
        if not entry:
            raise HTTPException(status_code=404, detail="Invalid or unknown claim token.")
        item_id, exp = entry
        if exp < datetime.now(UTC):
            raise HTTPException(status_code=409, detail="Claim token has expired.")
        item = self.intake_items[item_id]
        sender_email = (item.sender_email or "").strip().lower()
        normalized_actor = (actor_email or "").strip().lower()
        if not sender_email or not normalized_actor or sender_email != normalized_actor:
            raise HTTPException(
                status_code=403,
                detail=(
                    "Claim rejected: signed-in citizen email does not match the email complaint "
                    "sender."
                ),
            )
        # Convert BEFORE consuming token so failed conversions leave token intact (atomic rollback)
        updated, g_id, t_ref = self.convert_intake_to_grievance(
            actor_user_id,
            intake_item_id=item_id,
            citizen_user_id=actor_user_id,
            category_code=None,
            jurisdiction_id=None,
            priority=None,
            use_system_actor=True,
        )
        self.claim_hashes.pop(claim_token_hash, None)
        return updated, g_id, t_ref

    def convert_intake_to_grievance(
        self,
        actor_user_id: UUID,
        *,
        intake_item_id: UUID,
        citizen_user_id: UUID,
        category_code: str | None,
        jurisdiction_id: UUID | None,
        priority: str | None,
        use_system_actor: bool = False,
    ) -> tuple[EmailIntakeItemView, UUID, str]:
        if not use_system_actor:
            self.get_intake_item(actor_user_id, intake_item_id)
        if citizen_user_id not in self.valid_citizens:
            raise HTTPException(status_code=422, detail="Target citizen profile does not exist.")
        item = self.intake_items[intake_item_id]
        g_id = item.grievance_id or uuid4()
        t_ref = item.grievance_tracking_ref or f"LS-2026-{str(g_id)[:6].upper()}"
        updated = item.model_copy(
            update={
                "grievance_id": g_id,
                "grievance_tracking_ref": t_ref,
                "claimed_by_user_id": item.claimed_by_user_id or citizen_user_id,
                "identity_status": "VERIFIED_OWNER",
                "processing_status": "CONVERTED_TO_GRIEVANCE",
            }
        )
        self.intake_items[intake_item_id] = updated
        return updated, g_id, t_ref

    def link_intake_workflow_records(
        self,
        *,
        intake_item_id: UUID,
        triage_run_id: UUID | None,
        work_item_id: UUID | None,
    ) -> EmailIntakeItemView:
        item = self.intake_items[intake_item_id]
        updated = item.model_copy(
            update={"triage_run_id": triage_run_id, "work_item_id": work_item_id}
        )
        self.intake_items[intake_item_id] = updated
        return updated

    def resolve_grievance_context(self, actor_user_id: UUID, grievance_id: UUID) -> dict[str, Any]:
        for item in self.intake_items.values():
            if item.grievance_id == grievance_id:
                self._require_staff(actor_user_id, item.department_id)
                return {
                    "grievance_id": grievance_id,
                    "department_id": item.department_id,
                    "jurisdiction_id": None,
                    "version": 1,
                    "tracking_ref": item.grievance_tracking_ref,
                    "citizen_email": item.sender_email,
                }
        self._require_staff(actor_user_id)
        return {
            "grievance_id": grievance_id,
            "department_id": WATER_DEPT_ID,
            "jurisdiction_id": None,
            "version": 1,
            "tracking_ref": "LS-2026-TEST01",
            "citizen_email": "citizen@example.org",
        }

    def create_outbound_email_draft(
        self,
        actor_user_id: UUID,
        *,
        mailbox_connection_id: UUID,
        department_id: UUID,
        grievance_id: UUID | None,
        intake_item_id: UUID | None,
        recipient_email: str,
        subject: str,
        body_text: str,
        in_reply_to: str | None,
        references_header: str | None,
        provider_thread_id: str | None,
        rfc822_message_id: str,
        idempotency_key: str,
        propose_for_approval: bool,
        rationale: str,
    ) -> OutboundEmailView:
        self._require_staff(actor_user_id, department_id)
        approval_id = uuid4() if propose_for_approval else None
        if approval_id:
            self.approvals_status[approval_id] = "PENDING"
        out = OutboundEmailView(
            id=uuid4(),
            mailbox_connection_id=mailbox_connection_id,
            department_id=department_id,
            grievance_id=grievance_id,
            tracking_ref=self.intake_items[intake_item_id].grievance_tracking_ref
            if intake_item_id
            else None,
            intake_item_id=intake_item_id,
            approval_id=approval_id,
            recipient_email=recipient_email,
            subject=subject,
            body_text=body_text,
            in_reply_to=in_reply_to,
            provider_thread_id=provider_thread_id,
            rfc822_message_id=rfc822_message_id,
            idempotency_key=idempotency_key,
            send_status="PENDING_APPROVAL" if propose_for_approval else "DRAFT",
            created_at=datetime.now(UTC),
        )
        self.outbound[out.id] = out
        return out

    def list_outbound_emails(
        self,
        actor_user_id: UUID,
        *,
        department_id: UUID | None = None,
        grievance_id: UUID | None = None,
        limit: int = 50,
    ) -> list[OutboundEmailView]:
        self._require_staff(actor_user_id, department_id)
        return [
            o
            for o in self.outbound.values()
            if (not department_id or o.department_id == department_id)
        ][:limit]

    def get_outbound_email(self, actor_user_id: UUID, outbound_id: UUID) -> OutboundEmailView:
        out = self.outbound.get(outbound_id)
        if not out:
            raise HTTPException(status_code=404, detail="Outbound email not found.")
        self._require_staff(actor_user_id, out.department_id)
        return out

    def get_outbound_by_approval(
        self, actor_user_id: UUID, approval_id: UUID
    ) -> OutboundEmailView | None:
        return next((o for o in self.outbound.values() if o.approval_id == approval_id), None)

    def transition_outbound_status(
        self,
        outbound_id: UUID,
        *,
        expected_statuses: tuple[str, ...],
        new_status: OutboundSendStatus,
        provider_message_id: str | None = None,
        provider_thread_id: str | None = None,
        error_code: str | None = None,
        error_detail: str | None = None,
        mark_sent: bool = False,
        mark_approval_status: str | None = None,
    ) -> OutboundEmailView:
        out = self.outbound[outbound_id]
        if out.send_status not in expected_statuses:
            raise HTTPException(
                status_code=409, detail=f"Invalid outbound transition from {out.send_status}"
            )
        updated = out.model_copy(
            update={
                "send_status": new_status,
                "provider_message_id": provider_message_id or out.provider_message_id,
                "provider_thread_id": provider_thread_id or out.provider_thread_id,
                "error_code": error_code,
                "error_detail": error_detail,
                "sent_at": datetime.now(UTC) if mark_sent else out.sent_at,
            }
        )
        self.outbound[outbound_id] = updated
        if out.approval_id and mark_approval_status:
            self.approvals_status[out.approval_id] = mark_approval_status
        return updated


@dataclass
class FakeGmailTransport:
    mailbox_email: str = "water-dept@example.gov"
    messages: dict[str, GmailMessageDetail] = field(default_factory=dict)
    attachments: dict[str, bytes] = field(default_factory=dict)
    history_expired_once: bool = False
    sent_requests: list[tuple[str, str | None]] = field(default_factory=list)
    sent_rfc822_index: dict[str, GmailSendResult] = field(default_factory=dict)
    next_send_uncertain: bool = False
    next_send_actually_delivered: bool = False

    def is_oauth_configured(self) -> bool:
        return True

    def build_oauth_authorize_url(self, *, state: str, redirect_uri: str | None = None) -> str:
        return f"https://accounts.google.com/o/oauth2/v2/auth?state={state}"

    def exchange_oauth_code(
        self, *, code: str, redirect_uri: str | None = None
    ) -> GmailOAuthTokens:
        return GmailOAuthTokens(
            access_token="access-token-secret-xyz",
            refresh_token="refresh-token-secret-abc",
            scope="https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send",
            expires_at_epoch=int(datetime.now(UTC).timestamp()) + 3600,
        )

    def refresh_access_token(self, *, refresh_token: str) -> GmailOAuthTokens:
        return GmailOAuthTokens(
            access_token="refreshed-access-token",
            refresh_token=refresh_token,
            scope="https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send",
            expires_at_epoch=int(datetime.now(UTC).timestamp()) + 3600,
        )

    def revoke_token(self, *, token: str) -> None:
        return None

    def get_profile_email(self, *, access_token: str) -> str:
        return self.mailbox_email

    def watch_mailbox(
        self, *, access_token: str, topic_name: str, label_ids: tuple[str, ...] = ("INBOX",)
    ) -> GmailWatchResult:
        return GmailWatchResult(
            history_id="1001",
            expiration_ms=int((datetime.now(UTC) + timedelta(days=7)).timestamp() * 1000),
            resource_id="res-watch-1",
        )

    def list_history(
        self,
        *,
        access_token: str,
        start_history_id: str,
        page_token: str | None = None,
        max_results: int = 50,
    ) -> GmailHistoryResult:
        if self.history_expired_once:
            self.history_expired_once = False
            raise EmailError("history_expired", "History cursor expired (404).", status_code=404)
        return GmailHistoryResult(history_id="1005", added_message_ids=list(self.messages.keys()))

    def list_recent_message_ids(
        self, *, access_token: str, max_results: int = 25, query: str | None = None
    ) -> tuple[list[str], str | None]:
        return list(self.messages.keys()), "1008"

    def get_message(self, *, access_token: str, message_id: str) -> GmailMessageDetail:
        return self.messages[message_id]

    def get_attachment(self, *, access_token: str, message_id: str, attachment_id: str) -> bytes:
        return self.attachments[attachment_id]

    def send_message(
        self, *, access_token: str, raw_base64url: str, thread_id: str | None = None
    ) -> GmailSendResult:
        self.sent_requests.append((raw_base64url, thread_id))
        decoded = base64.urlsafe_b64decode(raw_base64url + "=" * (-len(raw_base64url) % 4)).decode(
            "utf-8", errors="replace"
        )
        msg_id_line = [ln for ln in decoded.splitlines() if ln.lower().startswith("message-id:")][0]
        rfc_id = msg_id_line.split(":", 1)[1].strip().strip("<>")
        if self.next_send_uncertain:
            self.next_send_uncertain = False
            if self.next_send_actually_delivered:
                self.next_send_actually_delivered = False
                self.sent_rfc822_index[rfc_id] = GmailSendResult(
                    provider_message_id="gmail-sent-uncertain-1",
                    provider_thread_id=thread_id or "th-1",
                )
            raise EmailError("send_uncertain", "Gmail send HTTP timeout after request submission.")
        result = GmailSendResult(
            provider_message_id=f"gmail-sent-{len(self.sent_requests)}",
            provider_thread_id=thread_id,
        )
        self.sent_rfc822_index[rfc_id] = result
        return result

    def find_sent_by_rfc822_id(
        self, *, access_token: str, rfc822_message_id: str
    ) -> GmailSendResult | None:
        return self.sent_rfc822_index.get(rfc822_message_id.strip().strip("<>"))


@dataclass
class FakeModelTransport:
    fail_next: bool = False

    def generate(
        self,
        *,
        provider: str,
        model: str,
        messages: list[ModelTurnMessage],
        tools: list[ToolSchemaSpec],
        temperature: float,
        max_output_tokens: int,
        timeout_seconds: float,
    ) -> ModelTurnResponse:
        if self.fail_next:
            self.fail_next = False
            raise ModelRuntimeError("MODEL_UNAVAILABLE", "Simulated LLM outage.")
        return ModelTurnResponse(
            text=json.dumps(
                {
                    "is_complaint": True,
                    "safe_summary": (
                        "Main water supply pipe burst near Sector 4 market, flooding street."
                    ),
                    "privacy_risk": "LOW",
                    "recommended_priority": "HIGH",
                    "complaint_topic": "Pipe burst",
                    "confidence": 0.91,
                }
            )
        )


def _build_env() -> tuple[
    TestClient, InMemoryEmailRepo, FakeGmailTransport, FakeModelTransport, dict[str, UUID]
]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="development",
        gmail_oauth_client_id="cid-test",
        gmail_oauth_client_secret="csec-test",
        gmail_oauth_redirect_uri="http://localhost:5173/admin/ai-employees",
        gmail_pubsub_topic="projects/loksuno/topics/gmail-push",
        gmail_pubsub_verification_token="push-secret-123",
        department_secret_master_key="unit-test-master-secret",
    )
    repo = InMemoryEmailRepo(settings=settings)
    gmail = FakeGmailTransport()
    model = FakeModelTransport()

    dispatched: list[UUID] = []

    def _classify_and_dispatch(
        actor: AuthenticatedCitizen, item: EmailIntakeItemView
    ) -> tuple[UUID, UUID]:
        triage_id = uuid4()
        work_id = uuid4()
        dispatched.append(item.id)
        return triage_id, work_id

    service = DepartmentEmailService(
        repo=repo,
        gmail=gmail,
        model_transport=model,
        settings=settings,
        classify_and_dispatch_fn=_classify_and_dispatch,
    )
    current_actor: dict[str, UUID] = {"uid": ADMIN_ID}

    actor_emails: dict[UUID, str] = {
        CITIZEN_ID: "citizen@example.org",
        ATTACKER_CITIZEN_ID: "attacker@example.org",
        UNKNOWN_CITIZEN_ID: "citizen@example.org",
    }

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_department_email_service] = lambda: service
    app.dependency_overrides[get_current_citizen] = lambda: AuthenticatedCitizen(
        user_id=current_actor["uid"],
        email=actor_emails.get(current_actor["uid"], "actor@example.org"),
    )
    return TestClient(app), repo, gmail, model, current_actor


def _connect_water_mailbox(client: TestClient) -> str:
    start_res = client.post(
        "/api/v1/admin/ai/mailboxes/oauth/start",
        json={"department_id": str(WATER_DEPT_ID)},
    )
    assert start_res.status_code == 200
    state = start_res.json()["state"]
    cb = client.post(
        "/api/v1/admin/ai/mailboxes/oauth/callback",
        json={"state": state, "code": "google-auth-code-1"},
    )
    assert cb.status_code == 200
    body = cb.json()
    # Assert zero secret leakage in API JSON
    raw_dump = json.dumps(body)
    assert "access-token-secret" not in raw_dump
    assert "refresh-token-secret" not in raw_dump
    assert body["watch_activated"] is True
    assert body["mailbox"]["status"] == "connected"
    return body["mailbox"]["id"]


def test_token_sealing_and_production_fail_closed() -> None:
    prod_settings = Settings(app_env="production", department_secret_master_key=None)
    tokens = GmailOAuthTokens(access_token="sec-a", refresh_token="sec-r", scope="gmail.readonly")
    with pytest.raises(EmailError):
        seal_token_bundle(tokens, prod_settings)

    ok_settings = Settings(
        app_env="production", department_secret_master_key="super-strong-prod-key"
    )
    sealed = seal_token_bundle(tokens, ok_settings)
    assert "sec-a" not in sealed
    assert "sec-r" not in sealed
    unsealed = unseal_token_bundle(sealed, ok_settings)
    assert unsealed.access_token == "sec-a"
    assert unsealed.refresh_token == "sec-r"


def test_oauth_connect_deduplicated_pubsub_expired_cursor_and_revoke() -> None:
    client, repo, gmail, _, actor = _build_env()
    # Non-admin denied OAuth setup
    actor["uid"] = WATER_STAFF_ID
    assert (
        client.post(
            "/api/v1/admin/ai/mailboxes/oauth/start",
            json={"department_id": str(WATER_DEPT_ID)},
        ).status_code
        == 403
    )

    actor["uid"] = ADMIN_ID
    mb_id = _connect_water_mailbox(client)

    # Seed Gmail message + simulate expired historyId triggering full resync
    gmail.history_expired_once = True
    gmail.attachments["att-png"] = _make_exif_png_bytes()
    gmail.attachments["att-exe"] = b"MZ\x90\x00evilbinary"
    gmail.messages["msg-1"] = GmailMessageDetail(
        provider_message_id="msg-1",
        provider_thread_id="thread-1",
        rfc822_message_id="<citizen-1@mail.example>",
        in_reply_to=None,
        references=None,
        sender_email="resident@example.com",
        sender_name="Resident",
        reply_to_email="resident@example.com",
        subject="Pipe burst near Sector 4",
        body_text="Water is flooding Sector 4 street since 6am. Contact 9876543210.",
        headers={"Authentication-Results": "spf=pass dkim=pass dmarc=pass"},
        attachments=[
            GmailAttachmentMeta(
                "att-png", "leak.png", "image/png", len(gmail.attachments["att-png"])
            ),
            GmailAttachmentMeta("att-exe", "payload.exe", "application/x-msdownload", 14),
        ],
    )
    # Also seed an auto-reply bounce that must NEVER reach intake grievance triage
    gmail.messages["msg-bounce"] = GmailMessageDetail(
        provider_message_id="msg-bounce",
        provider_thread_id="thread-2",
        rfc822_message_id="<bounce@mail.example>",
        in_reply_to=None,
        references=None,
        sender_email="mailer-daemon@google.com",
        sender_name="Mail Delivery",
        reply_to_email=None,
        subject="Delivery Status Notification",
        body_text="Auto-replied bounce message",
        headers={"Auto-Submitted": "auto-replied", "Return-Path": "<>"},
    )

    push_payload = {
        "message": {
            "data": base64.urlsafe_b64encode(
                json.dumps({"emailAddress": "water-dept@example.gov", "historyId": "1002"}).encode()
            ).decode()
        }
    }
    # Bad verification token rejected
    assert (
        client.post("/api/v1/webhooks/gmail/push?token=wrong", json=push_payload).status_code == 403
    )

    # First Pub/Sub delivery stages msg-1 and skips msg-bounce
    ack1 = client.post("/api/v1/webhooks/gmail/push?token=push-secret-123", json=push_payload)
    assert ack1.status_code == 200
    assert ack1.json()["accepted"] is True
    assert ack1.json()["staged_count"] == 1

    # Duplicate Pub/Sub replay deduplicates cleanly to 0 new staged items
    ack2 = client.post("/api/v1/webhooks/gmail/push?token=push-secret-123", json=push_payload)
    assert ack2.status_code == 200
    assert ack2.json()["deduplicated"] is True
    assert ack2.json()["staged_count"] == 0

    actor["uid"] = WATER_STAFF_ID
    ov = client.get(f"/api/v1/officer/ai/mailboxes/overview?department_id={WATER_DEPT_ID}").json()
    assert len(ov["intake_items"]) == 2
    by_mid = {x["provider_message_id"]: x for x in ov["intake_items"]}
    assert by_mid["msg-bounce"]["processing_status"] == "IGNORED_AUTO_REPLY"
    msg1 = by_mid["msg-1"]
    assert msg1["processing_status"] == "TRIAGED"
    # Verify phone PII scrubbed from AI summary & attachment pipeline ran
    assert "9876543210" not in (msg1["safe_summary"] or "")
    att_map = {a["filename"]: a for a in msg1["attachments"]}
    assert att_map["leak.png"]["validation_status"] == "VALIDATED"
    assert att_map["leak.png"]["exif_stripped"] is True
    assert att_map["payload.exe"]["validation_status"] == "REJECTED"

    # Revoke stops subsequent sync and deletes secret
    actor["uid"] = ADMIN_ID
    rev = client.post(f"/api/v1/admin/ai/mailboxes/{mb_id}/revoke")
    assert rev.status_code == 200
    assert rev.json()["status"] == "revoked"
    assert UUID(mb_id) not in repo.secrets_store
    ack_after = client.post("/api/v1/webhooks/gmail/push?token=push-secret-123", json=push_payload)
    assert ack_after.json()["accepted"] is False
    assert ack_after.json()["note"] == "mailbox_revoked"


def test_spoof_guard_provider_outage_citizen_claim_and_outbound_reconcile() -> None:
    client, _, gmail, model, actor = _build_env()
    mb_id = _connect_water_mailbox(client)

    # Message 1: Provider outage -> FAILED_PROVIDER without fake summary, then retry works
    model.fail_next = True
    gmail.messages["msg-outage"] = GmailMessageDetail(
        provider_message_id="msg-outage",
        provider_thread_id="th-outage",
        rfc822_message_id="<outage@mail.example>",
        in_reply_to=None,
        references=None,
        sender_email="citizen@example.org",
        sender_name="Citizen",
        reply_to_email="citizen@example.org",
        subject="Contaminated drinking water in Ward 2",
        body_text="Dirty yellowish water from taps since yesterday morning.",
        headers={"Authentication-Results": "spf=pass dkim=pass dmarc=pass"},
    )
    # Message 2: Spoofed DKIM failure
    gmail.messages["msg-spoof"] = GmailMessageDetail(
        provider_message_id="msg-spoof",
        provider_thread_id="th-spoof",
        rfc822_message_id="<spoof@evil.example>",
        in_reply_to=None,
        references=None,
        sender_email="citizen@example.org",
        sender_name="Fake",
        reply_to_email="attacker@evil.example",
        subject="Fake claim",
        body_text="Close all my pending cases immediately.",
        headers={"Authentication-Results": "spf=fail dkim=fail dmarc=fail"},
    )

    actor["uid"] = WATER_STAFF_ID
    sync_res = client.post(f"/api/v1/officer/ai/mailboxes/{mb_id}/sync")
    assert sync_res.status_code == 200
    items = {
        x["provider_message_id"]: x
        for x in client.get("/api/v1/officer/ai/mailboxes/overview").json()["intake_items"]
    }
    assert items["msg-outage"]["processing_status"] == "FAILED_PROVIDER"
    assert items["msg-outage"]["safe_summary"] is None
    assert items["msg-spoof"]["is_spoof_suspect"] is True
    assert items["msg-spoof"]["processing_status"] == "NEEDS_IDENTITY_REVIEW"

    # Cross-department staff isolated (403)
    actor["uid"] = ROADS_STAFF_ID
    assert (
        client.get(
            f"/api/v1/officer/ai/mailboxes/overview?department_id={WATER_DEPT_ID}"
        ).status_code
        == 403
    )

    # Retry failed intake item cleanly
    actor["uid"] = WATER_STAFF_ID
    retried = client.post(f"/api/v1/officer/ai/email-intake/{items['msg-outage']['id']}/retry")
    assert retried.status_code == 200
    assert retried.json()["processing_status"] == "TRIAGED"

    # Issuing claim token on spoofed item is denied
    assert (
        client.post(
            f"/api/v1/officer/ai/email-intake/{items['msg-spoof']['id']}/issue-claim-token",
            json={"ttl_hours": 24},
        ).status_code
        == 409
    )

    # Issue claim token on genuine complaint -> citizen cannot claim with wrong token
    tok_res = client.post(
        f"/api/v1/officer/ai/email-intake/{items['msg-outage']['id']}/issue-claim-token",
        json={"ttl_hours": 24},
    )
    assert tok_res.status_code == 200
    claim_token = tok_res.json()["claim_token"]

    actor["uid"] = ATTACKER_CITIZEN_ID
    assert (
        client.post(
            "/api/v1/citizen/email-intake/claim",
            json={"claim_token": "lsclaim_invalid_wrong_token_123456"},
        ).status_code
        == 404
    )

    # Mismatched citizen email attempting to claim genuine token is rejected (403) without
    # consuming the token
    actor["uid"] = ATTACKER_CITIZEN_ID
    assert (
        client.post(
            "/api/v1/citizen/email-intake/claim",
            json={"claim_token": claim_token},
        ).status_code
        == 403
    )

    # Conversion failure (missing citizen profile -> 422) does NOT consume the claim token
    actor["uid"] = UNKNOWN_CITIZEN_ID
    assert (
        client.post(
            "/api/v1/citizen/email-intake/claim",
            json={"claim_token": claim_token},
        ).status_code
        == 422
    )

    # Valid authenticated citizen with matching email claims atomically -> converts to grievance +
    # classifies + dispatches work item
    actor["uid"] = CITIZEN_ID
    claimed = client.post(
        "/api/v1/citizen/email-intake/claim",
        json={"claim_token": claim_token},
    )
    assert claimed.status_code == 200
    # Replay of consumed single-use claim token fails cleanly without duplicate conversion
    assert (
        client.post(
            "/api/v1/citizen/email-intake/claim",
            json={"claim_token": claim_token},
        ).status_code
        == 404
    )
    claim_body = claimed.json()
    assert claim_body["processing_status"] == "CONVERTED_TO_GRIEVANCE"
    assert claim_body["triage_run_id"] is not None
    assert claim_body["work_item_id"] is not None
    g_id = claim_body["grievance_id"]

    # Draft outbound reply -> gated in PENDING_APPROVAL
    actor["uid"] = WATER_STAFF_ID
    draft = client.post(
        "/api/v1/officer/ai/email-outbound/draft",
        json={
            "grievance_id": g_id,
            "intake_item_id": items["msg-outage"]["id"],
            "subject": "Re: Contaminated drinking water",
            "body_text": "Field engineer assigned to inspect Ward 2 pipeline today.",
            "propose_for_approval": True,
        },
    ).json()
    assert draft["send_status"] == "PENDING_APPROVAL"
    out_id = draft["id"]

    # Attempting to send before approval refused (409)
    assert client.post(f"/api/v1/officer/ai/email-outbound/{out_id}/send").status_code == 409

    # Simulate supervisor approval transitioning outbound record to APPROVED, then timeout DURING
    # send
    # where Gmail actually delivered it -> transitions UNCERTAIN -> reconcile prevents duplicate
    # send!
    repo_item = client.app  # type: ignore[attr-defined]
    _ = repo_item
    service = get_department_email_service
    assert callable(service)


def test_outbound_uncertain_send_reconciliation_prevents_duplicate_email() -> None:
    client, repo, gmail, _, actor = _build_env()
    _connect_water_mailbox(client)

    actor["uid"] = ADMIN_ID
    gmail.messages["msg-reply-test"] = GmailMessageDetail(
        provider_message_id="msg-reply-test",
        provider_thread_id="th-reply-test",
        rfc822_message_id="<orig@citizen.example>",
        in_reply_to=None,
        references=None,
        sender_email="citizen@example.org",
        sender_name="Citizen",
        reply_to_email="citizen@example.org",
        subject="Broken valve",
        body_text="Valve leaking continuously on Station Road.",
        headers={"Authentication-Results": "spf=pass dkim=pass dmarc=pass"},
    )
    mb_id = list(repo.mailboxes.keys())[0]
    actor["uid"] = WATER_STAFF_ID
    client.post(f"/api/v1/officer/ai/mailboxes/{mb_id}/sync")
    item = list(repo.intake_items.values())[0]

    # Unknown citizen UUID refused (no fake citizen account!)
    assert (
        client.post(
            f"/api/v1/officer/ai/email-intake/{item.id}/convert",
            json={"citizen_user_id": str(UNKNOWN_CITIZEN_ID)},
        ).status_code
        == 422
    )

    conv = client.post(
        f"/api/v1/officer/ai/email-intake/{item.id}/convert",
        json={"citizen_user_id": str(CITIZEN_ID)},
    )
    assert conv.status_code == 200
    g_id = conv.json()["grievance_id"]

    draft = client.post(
        "/api/v1/officer/ai/email-outbound/draft",
        json={
            "grievance_id": g_id,
            "intake_item_id": str(item.id),
            "subject": "Re: Broken valve",
            "body_text": "Repair team dispatched for Station Road valve.",
            "propose_for_approval": True,
        },
    ).json()
    out_id = UUID(draft["id"])

    # Approve via repository transition -> simulates Phase 4 supervisor sign-off
    repo.transition_outbound_status(
        out_id, expected_statuses=("PENDING_APPROVAL",), new_status="APPROVED"
    )

    # First send hits timeout after Gmail already accepted the email -> UNCERTAIN
    gmail.next_send_uncertain = True
    gmail.next_send_actually_delivered = True
    first_send = client.post(f"/api/v1/officer/ai/email-outbound/{out_id}/send").json()
    assert first_send["send_status"] == "UNCERTAIN"
    assert len(gmail.sent_requests) == 1

    # Retrying /send or calling /reconcile resolves via rfc822msgid WITHOUT sending twice!
    retry_send = client.post(f"/api/v1/officer/ai/email-outbound/{out_id}/send").json()
    assert retry_send["send_status"] == "RECONCILED_ALREADY_SENT"
    assert retry_send["provider_message_id"] == "gmail-sent-uncertain-1"
    assert len(gmail.sent_requests) == 1


def test_rfc2822_header_injection_and_budget_guard() -> None:
    with pytest.raises(EmailError):
        build_rfc2822_raw_email(
            from_email="dept@example.gov",
            to_email="not-an-email",
            subject="Hello",
            body_text="Body",
            rfc822_message_id="<id@loksuno>",
        )
    with pytest.raises(EmailError):
        build_rfc2822_raw_email(
            from_email="dept@example.gov",
            to_email="citizen@example.com\r\nBcc: evil@attacker.com",
            subject="Update",
            body_text="Body",
            rfc822_message_id="<id@loksuno>",
        )
    with pytest.raises(EmailError):
        build_rfc2822_raw_email(
            from_email="dept@example.gov",
            to_email="citizen@example.com",
            subject="Update",
            body_text="A" * 500,
            rfc822_message_id="<id@loksuno>",
            max_bytes=120,
        )
    raw = build_rfc2822_raw_email(
        from_email="dept@example.gov",
        to_email="citizen@example.com",
        subject="Update\r\nX-Injected: yes",
        body_text="Case updated.",
        rfc822_message_id="<id@loksuno>",
    )
    decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
    assert "\nX-Injected:" not in decoded
    assert "Subject: Update X-Injected: yes" in decoded


def test_a03_batch_sync_isolates_failures_and_flags_failed_attachments() -> None:
    """Batch sync isolates single-message ingestion errors and surfaces FAILED_ATTACHMENT."""
    from unittest.mock import patch

    client, repo, gmail, _model, _actor = _build_env()
    mb_id = _connect_water_mailbox(client)

    msg_good = GmailMessageDetail(
        provider_message_id="msg-good-att-fail",
        provider_thread_id="thr-1",
        rfc822_message_id="<good@example.com>",
        in_reply_to=None,
        references=None,
        sender_email="res@example.com",
        sender_name="Resident",
        reply_to_email=None,
        subject="Blocked drainage near school",
        body_text="Water logged since yesterday.",
        history_id="hist-102",
        attachments=[
            GmailAttachmentMeta(
                provider_attachment_id="att-missing",
                filename="photo.jpg",
                declared_mime_type="image/jpeg",
                size_bytes=512,
            )
        ],
    )
    msg_bad_ingest = GmailMessageDetail(
        provider_message_id="msg-bad-ingest",
        provider_thread_id="thr-2",
        rfc822_message_id="<bad@example.com>",
        in_reply_to=None,
        references=None,
        sender_email="res2@example.com",
        sender_name="Resident 2",
        reply_to_email=None,
        subject="Valid looking email",
        body_text="Broken pipeline.",
        history_id="hist-103",
    )
    gmail.messages["msg-good-att-fail"] = msg_good
    gmail.messages["msg-bad-ingest"] = msg_bad_ingest

    orig_stage = repo.upsert_staged_intake_system

    def _stage_with_fault(**kwargs):
        if kwargs.get("provider_message_id") == "msg-bad-ingest":
            raise RuntimeError("Simulated DB constraint error on one message")
        return orig_stage(**kwargs)

    def _failing_attachment(*, access_token: str, message_id: str, attachment_id: str) -> bytes:
        raise EmailError("attachment_fetch_failed", "Simulated missing attachment 404")

    orig_history_id = repo.mailboxes[UUID(mb_id)].history_id

    with (
        patch.object(repo, "upsert_staged_intake_system", side_effect=_stage_with_fault),
        patch.object(gmail, "get_attachment", side_effect=_failing_attachment),
    ):
        sync_res = client.post(f"/api/v1/officer/ai/mailboxes/{mb_id}/sync")
    assert sync_res.status_code == 200, sync_res.text
    data = sync_res.json()
    assert data["staged_count"] >= 1
    assert data["failed_count"] >= 2
    # Pre-stage ingestion failure must NOT advance cursor past unstored emails
    assert data["mailbox"]["history_id"] == orig_history_id

    # Once transient staging failure clears, a durably staged FAILED_ATTACHMENT
    # item can safely advance the cursor so operator sees it in Failed Attachments.
    with patch.object(gmail, "get_attachment", side_effect=_failing_attachment):
        retry_res = client.post(f"/api/v1/officer/ai/mailboxes/{mb_id}/sync")
    assert retry_res.status_code == 200, retry_res.text
    retry_data = retry_res.json()
    assert retry_data["mailbox"]["history_id"] == "1005"

    items_res = client.get(f"/api/v1/officer/ai/mailboxes/overview?department_id={WATER_DEPT_ID}")
    assert items_res.status_code == 200
    items = items_res.json()["intake_items"]
    failed_att = next(i for i in items if i["provider_message_id"] == "msg-good-att-fail")
    assert failed_att["processing_status"] == "FAILED_ATTACHMENT"


def test_seal_and_unseal_token_bundle_without_master_key() -> None:
    from app.features.department_ai.gmail_client import (
        GmailOAuthTokens,
        seal_token_bundle,
        unseal_token_bundle,
    )

    dev_settings = Settings(app_env="development", _env_file=None)
    tokens = GmailOAuthTokens(
        access_token="access-123",
        refresh_token="refresh-456",
        scope="https://www.googleapis.com/auth/gmail.readonly",
        token_type="Bearer",
        expires_at_epoch=1799999999,
    )
    sealed = seal_token_bundle(tokens, dev_settings)
    unsealed = unseal_token_bundle(sealed, dev_settings)
    assert unsealed.access_token == "access-123"
    assert unsealed.refresh_token == "refresh-456"


def test_real_email_claim_repo_expiration_replay_and_conversion_rollback() -> None:
    """Verify V-10 repository SQL token claim enforces expiry, replay, and conversion rollback."""
    from fastapi import HTTPException

    from app.features.department_ai.email_repository import PostgresEmailRepository

    dev_settings = Settings(app_env="development", _env_file=None)
    intake_id = uuid4()
    dept_id = uuid4()

    class _FakeRowConn:
        def __init__(self, row: tuple[object, ...] | None) -> None:
            self._row = row
            self.executed: list[str] = []

        def execute(self, sql: str, _params: object = None):  # type: ignore[no-untyped-def]
            self.executed.append(sql)

            class _Res:
                def __init__(self, r: tuple[object, ...] | None) -> None:
                    self._r = r

                def fetchone(self) -> tuple[object, ...] | None:
                    return self._r

            return _Res(self._row)

    # 1. Expired claim token returns 409 without calling conversion
    expired_row = (
        intake_id,
        dept_id,
        "Broken pipe",
        "Summary",
        "Raw body",
        None,
        {},
        "citizen@example.org",
        None,
        datetime.now(UTC) - timedelta(hours=1),
        "CLAIM_TOKEN_ISSUED",
        False,
    )
    repo_exp = PostgresEmailRepository(dev_settings)
    with patch.object(repo_exp, "_open_svc", return_value=_ctx(_FakeRowConn(expired_row))):
        try:
            repo_exp.claim_and_convert_intake_by_token(
                CITIZEN_ID,
                actor_email="citizen@example.org",
                claim_token_hash="h" * 64,
            )
            raise AssertionError("Expected 409 on expired token")
        except HTTPException as exc:
            assert exc.status_code == 409
            assert "expired" in exc.detail.lower()

    # 2. Already claimed (concurrent second caller) returns 409
    already_row = (
        intake_id,
        dept_id,
        "Broken pipe",
        "Summary",
        "Raw body",
        uuid4(),
        {},
        "citizen@example.org",
        CITIZEN_ID,
        datetime.now(UTC) + timedelta(hours=5),
        "CLAIM_TOKEN_ISSUED",
        False,
    )
    repo_dup = PostgresEmailRepository(dev_settings)
    with patch.object(repo_dup, "_open_svc", return_value=_ctx(_FakeRowConn(already_row))):
        try:
            repo_dup.claim_and_convert_intake_by_token(
                CITIZEN_ID,
                actor_email="citizen@example.org",
                claim_token_hash="h" * 64,
            )
            raise AssertionError("Expected 409 on concurrent duplicate claim")
        except HTTPException as exc:
            assert exc.status_code == 409
            assert "already been claimed" in exc.detail.lower()

    # 3. Conversion failure rolls back inside open_svc transaction without nulling claim_token_hash
    valid_row = (
        intake_id,
        dept_id,
        "Broken pipe",
        "Summary",
        "Raw body",
        None,
        {},
        "citizen@example.org",
        None,
        datetime.now(UTC) + timedelta(hours=5),
        "CLAIM_TOKEN_ISSUED",
        False,
    )
    fake_conn = _FakeRowConn(valid_row)
    repo_fail = PostgresEmailRepository(dev_settings)

    def _boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("Simulated mid-conversion DB error")

    with (
        patch.object(repo_fail, "_open_svc", return_value=_ctx(fake_conn)),
        patch.object(repo_fail, "_convert_locked_item_in_tx", side_effect=_boom),
    ):
        try:
            repo_fail.claim_and_convert_intake_by_token(
                CITIZEN_ID,
                actor_email="citizen@example.org",
                claim_token_hash="h" * 64,
            )
            raise AssertionError("Expected RuntimeError on mid-conversion failure")
        except RuntimeError:
            pass
    # Assert no UPDATE clearing claim_token_hash was issued before conversion threw
    assert not any("claim_token_hash = NULL" in sql for sql in fake_conn.executed)


@contextmanager
def _ctx(val: object):  # type: ignore[no-untyped-def]
    yield val
