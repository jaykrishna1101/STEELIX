"""Outbound reply drafting, approved delivery & reconciliation mixin."""

from __future__ import annotations

import uuid
from uuid import UUID

from fastapi import HTTPException, status

from app.core.auth import AuthenticatedCitizen
from app.features.department_ai.email_schemas import (
    DraftOutboundEmailRequest,
    EmailIntakeItemView,
    OutboundEmailView,
)
from app.features.department_ai.gmail_client import (
    MAX_TEXT_CHARS,
    EmailError,
    build_rfc2822_raw_email,
    generate_rfc822_message_id,
)


class _EmailOutboundMixin:
    def draft_outbound_reply(
        self, actor: AuthenticatedCitizen, payload: DraftOutboundEmailRequest
    ) -> OutboundEmailView:
        department_id: UUID | None = None
        recipient_email = (payload.recipient_email or "").strip().lower()
        in_reply_to: str | None = None
        references_header: str | None = None
        provider_thread_id: str | None = None

        intake_item: EmailIntakeItemView | None = None
        if payload.intake_item_id is not None:
            intake_item = self._repo.get_intake_item(actor.user_id, payload.intake_item_id)
            department_id = intake_item.department_id
            if not recipient_email:
                recipient_email = (
                    (intake_item.reply_to_email or intake_item.sender_email).strip().lower()
                )
            in_reply_to = intake_item.rfc822_message_id
            references_header = intake_item.rfc822_message_id
            provider_thread_id = intake_item.provider_thread_id

        if payload.grievance_id is not None:
            g_ctx = self._repo.resolve_grievance_context(actor.user_id, payload.grievance_id)
            department_id = department_id or g_ctx["department_id"]
            if not recipient_email and g_ctx.get("citizen_email"):
                recipient_email = str(g_ctx["citizen_email"]).strip().lower()

        if payload.mailbox_connection_id is not None:
            mailbox = self._repo.get_mailbox_by_id_for_staff(
                actor.user_id, payload.mailbox_connection_id
            )
        elif department_id is not None:
            mailbox = self._repo.get_mailbox_for_department(actor.user_id, department_id)
            if mailbox is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="No Gmail mailbox is configured for this department.",
                )
        else:
            raise HTTPException(
                status_code=400,
                detail="Specify mailbox_connection_id, grievance_id, or intake_item_id.",
            )

        if mailbox.status != "connected":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Department mailbox must be connected before drafting sends (current: "
                    f"{mailbox.status})."
                ),
            )
        if not recipient_email or "@" not in recipient_email:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="A valid recipient email address is required.",
            )

        rfc822_id = generate_rfc822_message_id()
        idem_key = f"outbound-{uuid.uuid4()}"
        return self._repo.create_outbound_email_draft(
            actor.user_id,
            mailbox_connection_id=mailbox.id,
            department_id=mailbox.department_id,
            grievance_id=payload.grievance_id,
            intake_item_id=payload.intake_item_id,
            recipient_email=recipient_email,
            subject=payload.subject.strip(),
            body_text=payload.body_text.strip()[:MAX_TEXT_CHARS],
            in_reply_to=in_reply_to,
            references_header=references_header,
            provider_thread_id=provider_thread_id,
            rfc822_message_id=rfc822_id,
            idempotency_key=idem_key,
            propose_for_approval=payload.propose_for_approval,
            rationale=payload.rationale,
        )

    def execute_approved_email_send(
        self, actor: AuthenticatedCitizen, outbound_id: UUID
    ) -> OutboundEmailView:
        record = self._repo.get_outbound_email(actor.user_id, outbound_id)
        if record.send_status in {"SENT", "RECONCILED_ALREADY_SENT"}:
            return record
        if record.send_status == "PENDING_APPROVAL":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email send requires human supervisor approval before delivery.",
            )
        if record.send_status == "REJECTED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Rejected email draft cannot be sent.",
            )
        if record.send_status == "UNCERTAIN":
            reconciled = self.reconcile_uncertain_outbound(actor, outbound_id)
            if reconciled.send_status == "RECONCILED_ALREADY_SENT":
                return reconciled
            if reconciled.send_status == "UNCERTAIN":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Previous send outcome is uncertain and reconciliation did not confirm "
                        "absence."
                    ),
                )
            record = reconciled

        mailbox, _ = self._repo.load_tokens_system(record.mailbox_connection_id)
        if mailbox.status != "connected" or not mailbox.email_address:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Department mailbox is not connected for outbound delivery.",
            )

        access_token = self._ensure_valid_access_token(mailbox.id)
        try:
            raw_b64 = build_rfc2822_raw_email(
                from_email=mailbox.email_address,
                to_email=record.recipient_email,
                subject=record.subject,
                body_text=record.body_text,
                rfc822_message_id=record.rfc822_message_id,
                in_reply_to=record.in_reply_to,
                references_header=record.in_reply_to,
                max_bytes=self._settings.department_email_send_budget_bytes,
            )
        except EmailError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        self._repo.transition_outbound_status(
            record.id,
            expected_statuses=("DRAFT", "APPROVED", "FAILED"),
            new_status="SENDING",
        )
        try:
            sent = self._gmail.send_message(
                access_token=access_token,
                raw_base64url=raw_b64,
                thread_id=record.provider_thread_id,
            )
            return self._repo.transition_outbound_status(
                record.id,
                expected_statuses=("SENDING",),
                new_status="SENT",
                provider_message_id=sent.provider_message_id,
                provider_thread_id=sent.provider_thread_id,
                mark_sent=True,
                mark_approval_status="EXECUTED" if record.approval_id else None,
            )
        except EmailError as exc:
            if exc.code == "send_uncertain":
                return self._repo.transition_outbound_status(
                    record.id,
                    expected_statuses=("SENDING",),
                    new_status="UNCERTAIN",
                    error_code=exc.code,
                    error_detail=str(exc),
                    mark_approval_status="FAILED" if record.approval_id else None,
                )
            self._handle_mailbox_email_error(mailbox.id, exc)
            return self._repo.transition_outbound_status(
                record.id,
                expected_statuses=("SENDING",),
                new_status="FAILED",
                error_code=exc.code,
                error_detail=str(exc),
                mark_approval_status="FAILED" if record.approval_id else None,
            )

    def execute_by_approval_id(
        self, actor: AuthenticatedCitizen, approval_id: UUID
    ) -> OutboundEmailView | None:
        outbound = self._repo.get_outbound_by_approval(actor.user_id, approval_id)
        if outbound is None:
            return None
        # Ensure outbound reflects APPROVED status if not already transitioned.
        if outbound.send_status == "PENDING_APPROVAL":
            self._repo.transition_outbound_status(
                outbound.id,
                expected_statuses=("PENDING_APPROVAL",),
                new_status="APPROVED",
            )
        return self.execute_approved_email_send(actor, outbound.id)

    def reconcile_uncertain_outbound(
        self,
        actor: AuthenticatedCitizen,
        outbound_id: UUID,
        *,
        confirm_resend_risk: bool = False,
    ) -> OutboundEmailView:
        record = self._repo.get_outbound_email(actor.user_id, outbound_id)
        if record.send_status not in {"UNCERTAIN", "SENDING"}:
            return record
        access_token = self._ensure_valid_access_token(record.mailbox_connection_id)
        try:
            found = self._gmail.find_sent_by_rfc822_id(
                access_token=access_token,
                rfc822_message_id=record.rfc822_message_id,
            )
        except EmailError as exc:
            return self._repo.transition_outbound_status(
                record.id,
                expected_statuses=("UNCERTAIN", "SENDING"),
                new_status="UNCERTAIN",
                error_code=exc.code,
                error_detail=f"Reconciliation lookup failed: {exc}",
            )

        if found is not None:
            return self._repo.transition_outbound_status(
                record.id,
                expected_statuses=("UNCERTAIN", "SENDING"),
                new_status="RECONCILED_ALREADY_SENT",
                provider_message_id=found.provider_message_id,
                provider_thread_id=found.provider_thread_id,
                error_code=None,
                error_detail=None,
                mark_sent=True,
                mark_approval_status="EXECUTED" if record.approval_id else None,
            )

        if not confirm_resend_risk:
            return self._repo.transition_outbound_status(
                record.id,
                expected_statuses=("UNCERTAIN", "SENDING"),
                new_status="UNCERTAIN",
                error_code="sent_lookup_inconclusive",
                error_detail=(
                    "No Sent copy observed on RFC822 lookup; delivery remains UNCERTAIN due to "
                    "possible provider indexing lag. Retry reconciliation later or set "
                    "confirm_resend_risk=true to authorize a resend with duplicate risk."
                ),
            )

        return self._repo.transition_outbound_status(
            record.id,
            expected_statuses=("UNCERTAIN", "SENDING"),
            new_status="FAILED",
            error_code="unconfirmed_resend_authorized",
            error_detail=(
                "No Sent match observed; operator acknowledged duplicate-send risk for reviewed "
                "retry."
            ),
            mark_approval_status="FAILED" if record.approval_id else None,
        )
