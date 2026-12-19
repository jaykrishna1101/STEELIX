"""Sub-router for Phase 5 Department Email Integration (Gmail OAuth, Sync, Conversion &
Outbound).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query

from app.core.auth import AuthenticatedCitizen, get_current_citizen
from app.features.department_ai.dependencies import get_department_email_service
from app.features.department_ai.email_schemas import (
    ClaimEmailIntakeRequest,
    ClaimEmailIntakeResponse,
    DraftOutboundEmailRequest,
    EmailIntakeItemView,
    GmailPushAckResponse,
    GmailPushWebhookEnvelope,
    IssueClaimTokenRequest,
    IssueClaimTokenResponse,
    MailboxConnectionView,
    MailboxSyncResponse,
    OAuthCallbackRequest,
    OAuthCallbackResponse,
    OAuthStartRequest,
    OAuthStartResponse,
    OfficerConvertIntakeRequest,
    OfficerConvertIntakeResponse,
    OutboundEmailView,
    StaffMailboxOverviewResponse,
)
from app.features.department_ai.email_service import DepartmentEmailService

email_router = APIRouter()


@email_router.get(
    "/admin/ai/mailboxes",
    response_model=list[MailboxConnectionView],
)
def list_admin_department_mailboxes(
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> list[MailboxConnectionView]:
    return service.list_admin_mailboxes(actor)


@email_router.post(
    "/admin/ai/mailboxes/oauth/start",
    response_model=OAuthStartResponse,
)
def start_department_mailbox_oauth(
    payload: OAuthStartRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> OAuthStartResponse:
    return service.start_oauth(actor, payload)


@email_router.post(
    "/admin/ai/mailboxes/oauth/callback",
    response_model=OAuthCallbackResponse,
)
def complete_department_mailbox_oauth_callback(
    payload: OAuthCallbackRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> OAuthCallbackResponse:
    return service.complete_oauth_callback(actor, payload)


@email_router.post(
    "/admin/ai/mailboxes/{mailbox_connection_id}/watch-renew",
    response_model=MailboxConnectionView,
)
def renew_department_mailbox_watch(
    mailbox_connection_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> MailboxConnectionView:
    return service.renew_watch(actor, mailbox_connection_id)


@email_router.post(
    "/admin/ai/mailboxes/{mailbox_connection_id}/revoke",
    response_model=MailboxConnectionView,
)
def revoke_department_mailbox(
    mailbox_connection_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> MailboxConnectionView:
    return service.revoke_mailbox(actor, mailbox_connection_id)


@email_router.post(
    "/webhooks/gmail/push",
    response_model=GmailPushAckResponse,
)
def gmail_pubsub_push_webhook(
    payload: GmailPushWebhookEnvelope,
    token: str | None = Query(default=None),
    x_loksuno_webhook_token: str | None = Header(default=None),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> GmailPushAckResponse:
    return service.handle_pubsub_push(
        verification_token=token or x_loksuno_webhook_token,
        envelope=payload,
    )


@email_router.get(
    "/officer/ai/mailboxes/overview",
    response_model=StaffMailboxOverviewResponse,
)
def get_staff_mailbox_overview(
    department_id: UUID | None = Query(default=None),
    grievance_id: UUID | None = Query(default=None),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> StaffMailboxOverviewResponse:
    return service.get_staff_overview(
        actor,
        department_id=department_id,
        grievance_id=grievance_id,
    )


@email_router.post(
    "/officer/ai/mailboxes/{mailbox_connection_id}/sync",
    response_model=MailboxSyncResponse,
)
def sync_department_mailbox_manual(
    mailbox_connection_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> MailboxSyncResponse:
    return service.sync_mailbox_manual(actor, mailbox_connection_id)


@email_router.post(
    "/officer/ai/email-intake/{intake_item_id}/retry",
    response_model=EmailIntakeItemView,
)
def retry_failed_email_intake(
    intake_item_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> EmailIntakeItemView:
    return service.retry_failed_intake(actor, intake_item_id)


@email_router.post(
    "/officer/ai/email-intake/{intake_item_id}/issue-claim-token",
    response_model=IssueClaimTokenResponse,
)
def issue_email_intake_claim_token(
    intake_item_id: UUID,
    payload: IssueClaimTokenRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> IssueClaimTokenResponse:
    return service.issue_claim_token(
        actor,
        intake_item_id,
        ttl_hours=payload.ttl_hours,
    )


@email_router.post(
    "/officer/ai/email-intake/{intake_item_id}/convert",
    response_model=OfficerConvertIntakeResponse,
)
def convert_email_intake_to_grievance(
    intake_item_id: UUID,
    payload: OfficerConvertIntakeRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> OfficerConvertIntakeResponse:
    return service.officer_convert_intake(actor, intake_item_id, payload)


@email_router.post(
    "/officer/ai/email-outbound/draft",
    response_model=OutboundEmailView,
)
def draft_department_outbound_email(
    payload: DraftOutboundEmailRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> OutboundEmailView:
    return service.draft_outbound_reply(actor, payload)


@email_router.post(
    "/officer/ai/email-outbound/{outbound_id}/send",
    response_model=OutboundEmailView,
)
def send_approved_department_email(
    outbound_id: UUID,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> OutboundEmailView:
    return service.execute_approved_email_send(actor, outbound_id)


@email_router.post(
    "/officer/ai/email-outbound/{outbound_id}/reconcile",
    response_model=OutboundEmailView,
)
def reconcile_uncertain_department_email(
    outbound_id: UUID,
    confirm_resend_risk: bool = Query(default=False),
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> OutboundEmailView:
    return service.reconcile_uncertain_outbound(
        actor, outbound_id, confirm_resend_risk=confirm_resend_risk
    )


@email_router.post(
    "/citizen/email-intake/claim",
    response_model=ClaimEmailIntakeResponse,
)
def claim_citizen_email_intake(
    payload: ClaimEmailIntakeRequest,
    actor: AuthenticatedCitizen = Depends(get_current_citizen),
    service: DepartmentEmailService = Depends(get_department_email_service),
) -> ClaimEmailIntakeResponse:
    return service.claim_intake_and_route(actor, payload)
