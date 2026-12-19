import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from './api'
import { DepartmentEmailIntakePanel } from './components/DepartmentEmailIntakePanel'
import { DepartmentMailboxAdminPanel } from './components/DepartmentMailboxAdminPanel'

vi.mock('./api', async () => {
  const actual = await vi.importActual<typeof import('./api')>('./api')
  return {
    ...actual,
    fetchAdminMailboxes: vi.fn(),
    startDepartmentMailboxOAuth: vi.fn(),
    completeDepartmentMailboxOAuthCallback: vi.fn(),
    renewDepartmentMailboxWatch: vi.fn(),
    revokeDepartmentMailbox: vi.fn(),
    fetchStaffMailboxOverview: vi.fn(),
    syncDepartmentMailbox: vi.fn(),
    issueEmailIntakeClaimToken: vi.fn(),
    reconcileUncertainDepartmentEmail: vi.fn(),
  }
})

describe('Phase 5 Department Email UI', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('connects Gmail OAuth, displays scopes without tokens, and revokes connection', async () => {
    vi.mocked(api.fetchAdminMailboxes).mockResolvedValue([])
    vi.mocked(api.startDepartmentMailboxOAuth).mockResolvedValue({
      mailbox_connection_id: 'mb-1',
      department_id: 'dept-1',
      authorization_url: 'https://accounts.google.com/o/oauth2/v2/auth?state=s1',
      state: 'lsoauth_state_123456',
      expires_at: '2026-12-05T00:00:00Z',
      oauth_configured: true,
    })
    vi.mocked(api.completeDepartmentMailboxOAuthCallback).mockResolvedValue({
      mailbox: {
        id: 'mb-1',
        department_id: 'dept-1',
        department_code: 'WATER',
        department_name: 'Water Supply',
        department_agent_id: 'ag-1',
        connector_binding_id: 'cb-1',
        provider: 'gmail_oauth',
        email_address: 'water-dept@example.gov',
        oauth_scopes: ['https://www.googleapis.com/auth/gmail.readonly'],
        secret_ref: 'vault:gmail-oauth/dept-1',
        status: 'connected',
        history_id: '1001',
        watch_expiration: '2026-12-11T00:00:00Z',
        watch_resource_id: 'res-1',
        last_sync_at: null,
        last_sync_error: null,
        connected_at: '2026-12-04T15:00:00Z',
        revoked_at: null,
        updated_at: '2026-12-04T15:00:00Z',
        oauth_configured: true,
      },
      watch_activated: true,
    })
    vi.mocked(api.revokeDepartmentMailbox).mockResolvedValue({
      id: 'mb-1',
      department_id: 'dept-1',
      department_code: 'WATER',
      department_name: 'Water Supply',
      department_agent_id: 'ag-1',
      connector_binding_id: 'cb-1',
      provider: 'gmail_oauth',
      email_address: 'water-dept@example.gov',
      oauth_scopes: [],
      secret_ref: 'vault:gmail-oauth/dept-1',
      status: 'revoked',
      history_id: '1001',
      watch_expiration: null,
      watch_resource_id: null,
      last_sync_at: null,
      last_sync_error: 'Revoked by admin',
      connected_at: '2026-12-04T15:00:00Z',
      revoked_at: '2026-12-04T15:10:00Z',
      updated_at: '2026-12-04T15:10:00Z',
      oauth_configured: true,
    })

    render(<DepartmentMailboxAdminPanel departmentId="dept-1" departmentAgentId="ag-1" />)
    await screen.findByText(/No Gmail mailbox is connected/i)

    fireEvent.click(screen.getByRole('button', { name: /Connect Gmail via OAuth/i }))
    await screen.findByLabelText(/OAuth authorization code/i)

    fireEvent.change(screen.getByLabelText(/OAuth authorization code/i), {
      target: { value: 'google-code-99' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Complete OAuth Connection/i }))

    await screen.findByText('water-dept@example.gov')
    expect(screen.getByText(/vault:gmail-oauth\/dept-1/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Revoke Mailbox/i }))
    await waitFor(() => {
      expect(api.revokeDepartmentMailbox).toHaveBeenCalledWith('mb-1')
    })
    expect(screen.getByText('revoked')).toBeInTheDocument()
  })

  it('displays staged email intake, claim issuance, and uncertain outbound reconciliation', async () => {
    vi.mocked(api.fetchStaffMailboxOverview).mockResolvedValue({
      mailbox: {
        id: 'mb-1',
        department_id: 'dept-1',
        department_code: 'WATER',
        department_name: 'Water Supply',
        department_agent_id: 'ag-1',
        connector_binding_id: 'cb-1',
        provider: 'gmail_oauth',
        email_address: 'water-dept@example.gov',
        oauth_scopes: [],
        secret_ref: 'vault:gmail-oauth/dept-1',
        status: 'connected',
        history_id: '1005',
        watch_expiration: null,
        watch_resource_id: null,
        last_sync_at: null,
        last_sync_error: null,
        connected_at: null,
        revoked_at: null,
        updated_at: '2026-12-04T15:00:00Z',
        oauth_configured: true,
      },
      intake_items: [
        {
          id: 'in-1',
          mailbox_connection_id: 'mb-1',
          department_id: 'dept-1',
          department_code: 'WATER',
          department_name: 'Water Supply',
          provider_message_id: 'msg-1',
          provider_thread_id: 'th-1',
          rfc822_message_id: '<orig@mail>',
          in_reply_to: null,
          sender_email: 'citizen@example.org',
          sender_name: 'Citizen',
          reply_to_email: 'citizen@example.org',
          subject: 'Broken main pipe near Market',
          raw_body_sanitized: 'Main pipe leaking since morning.',
          safe_summary: 'Main pipe leak near Market road.',
          privacy_risk: 'LOW',
          is_complaint: true,
          is_auto_reply: false,
          auto_reply_reason: null,
          is_spoof_suspect: false,
          auth_results_summary: 'spf=pass',
          processing_status: 'TRIAGED',
          identity_status: 'UNCLAIMED',
          claim_expires_at: null,
          claimed_by_user_id: null,
          claimed_at: null,
          grievance_id: null,
          grievance_tracking_ref: null,
          triage_run_id: null,
          work_item_id: null,
          classification_preview: null,
          error_code: null,
          error_detail: null,
          received_at: null,
          created_at: '2026-12-04T15:00:00Z',
          attachments: [
            {
              id: 'att-1',
              intake_item_id: 'in-1',
              provider_attachment_id: 'a1',
              filename: 'leak.png',
              declared_mime_type: 'image/png',
              verified_mime_type: 'image/png',
              size_bytes: 1200,
              sha256: 'abc',
              exif_stripped: true,
              storage_object_key: 'email-intake/leak.png',
              validation_status: 'VALIDATED',
              rejection_reason: null,
              created_at: '2026-12-04T15:00:00Z',
            },
          ],
        },
      ],
      outbound_emails: [
        {
          id: 'out-1',
          mailbox_connection_id: 'mb-1',
          department_id: 'dept-1',
          grievance_id: null,
          tracking_ref: null,
          intake_item_id: 'in-1',
          approval_id: 'ap-1',
          recipient_email: 'citizen@example.org',
          subject: 'Re: Broken main pipe near Market',
          body_text: 'Inspection scheduled.',
          in_reply_to: '<orig@mail>',
          provider_thread_id: 'th-1',
          rfc822_message_id: '<out-1@loksuno>',
          provider_message_id: null,
          idempotency_key: 'idem-1',
          send_status: 'UNCERTAIN',
          error_code: 'send_uncertain',
          error_detail: 'Timeout during send',
          sent_at: null,
          created_at: '2026-12-04T15:05:00Z',
        },
      ],
    })
    vi.mocked(api.issueEmailIntakeClaimToken).mockResolvedValue({
      intake_item_id: 'in-1',
      claim_expires_at: '2026-12-07T15:00:00Z',
      claim_token: 'lsclaim_token_once_abc',
    })
    vi.mocked(api.reconcileUncertainDepartmentEmail).mockResolvedValue({
      id: 'out-1',
      mailbox_connection_id: 'mb-1',
      department_id: 'dept-1',
      grievance_id: null,
      tracking_ref: null,
      intake_item_id: 'in-1',
      approval_id: 'ap-1',
      recipient_email: 'citizen@example.org',
      subject: 'Re: Broken main pipe near Market',
      body_text: 'Inspection scheduled.',
      in_reply_to: '<orig@mail>',
      provider_thread_id: 'th-1',
      rfc822_message_id: '<out-1@loksuno>',
      provider_message_id: 'gmail-msg-1',
      idempotency_key: 'idem-1',
      send_status: 'RECONCILED_ALREADY_SENT',
      error_code: null,
      error_detail: null,
      sent_at: '2026-12-04T15:06:00Z',
      created_at: '2026-12-04T15:05:00Z',
    })

    render(<DepartmentEmailIntakePanel departmentId="dept-1" />)
    await screen.findByText('Broken main pipe near Market')
    expect(screen.getByText(/leak\.png · VALIDATED \(EXIF stripped\)/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Issue Claim Token/i }))
    await screen.findByText('lsclaim_token_once_abc')

    fireEvent.click(screen.getByRole('button', { name: /Reconcile Sent/i }))
    await waitFor(() => {
      expect(api.reconcileUncertainDepartmentEmail).toHaveBeenCalledWith('out-1')
    })
    expect(screen.getByText('RECONCILED_ALREADY_SENT')).toBeInTheDocument()
  })
})
