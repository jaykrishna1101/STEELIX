import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import {
  mapOfficerAnalyticsTab,
  mapOfficerReviewTab,
  resolveOfficerTrackingRef,
} from '../../routes/routeRegistry'
import { setAuthClientForTests } from '../../services/authService'
import { getStoredAvatar, removeStoredAvatar, saveStoredAvatar } from '../../services/avatarStorage'
import { StaffScopeContext, type StaffScopeValue } from '../../services/staffScopeContext'
import type { OfficerQueueCaseCardItem } from '../../types/officer'
import * as deptAiApi from '../department-ai/api'
import { OfficerAiCapabilitiesPage } from '../department-ai/OfficerAiCapabilitiesPage'
import { RedactionEditor } from '../evidence-redaction/RedactionEditor'
import { StatusTransitionPanel } from '../status-transitions'
import { OfficerCaseWorkspace } from './OfficerCaseWorkspace'
import { OfficerInboxPage } from './OfficerInboxPage'
import { getOfficerNavItems } from './officerNav'
import { loadOfficerWorkspacePrefs, saveOfficerWorkspacePrefs } from './officerPrefs'
import { OfficerTeamPage } from './OfficerTeamPage'

function mockStaffAuth(uid = '00000000-0000-4000-8000-000000000201') {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-staff-token',
          user: { id: uid, email: 'staff@nanded.gov.in' },
        },
      },
      error: null,
    }),
    signOut: vi.fn().mockResolvedValue({ error: null }),
    onAuthStateChange: vi.fn().mockReturnValue({
      data: { subscription: { unsubscribe: vi.fn() } },
    }),
    exchangeCodeForSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
  })
}

const OFFICER_SCOPE: StaffScopeValue = {
  actorUserId: '00000000-0000-4000-8000-000000000201',
  primaryRole: 'officer',
  isSupervisor: false,
  isAdmin: false,
  assignments: [],
  permittedDepartments: [
    {
      department_id: 'dept-water',
      department_code: 'D002',
      department_name: 'Water Supply',
      role: 'officer',
      jurisdiction_id: 'jur-1',
      jurisdiction_name: 'Nanded',
    },
  ],
}

const SUPERVISOR_SCOPE: StaffScopeValue = {
  ...OFFICER_SCOPE,
  primaryRole: 'supervisor',
  isSupervisor: true,
  permittedDepartments: [
    {
      ...OFFICER_SCOPE.permittedDepartments[0],
      role: 'supervisor',
    },
  ],
}

const CASE_SAMPLE: OfficerQueueCaseCardItem = {
  id: 'case-1',
  tracking_ref: 'LS-2026-W101',
  title: 'Pipeline pressure failure in Sector 4',
  public_summary: 'Main distribution line pressure dropped since 5 AM.',
  category_id: 'C003',
  category_name: 'Water Supply',
  subcategory: 'Pipeline leakage',
  department_id: 'dept-water',
  department_name: 'Water Supply',
  jurisdiction_id: 'jur-1',
  taluka_name: 'Nanded',
  locality: 'Sector 4',
  canonical_status: 'ASSIGNED',
  status_label: 'Assigned',
  priority: 'HIGH',
  sla_due_at: '2026-12-12T10:00:00Z',
  assigned_officer_id: OFFICER_SCOPE.actorUserId,
  is_assigned_to_me: true,
  is_sensitive: false,
  created_at: '2026-12-10T08:00:00Z',
  updated_at: '2026-12-10T09:00:00Z',
}

afterEach(() => {
  cleanup()
  window.localStorage.clear()
  setAuthClientForTests(null)
  vi.restoreAllMocks()
})

describe('Phase 3 Officer & Supervisor Workspace Redesign', () => {
  it('gates supervisor feeds out of ordinary officer Inbox and isolates source errors', async () => {
    mockStaffAuth()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/officer/triage/queue')) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: 'triage-1',
                tracking_ref: 'LS-2026-TR1',
                grievance_title: 'Valve damage near market',
                validation_outcome: 'NEEDS_REVIEW',
                review_reasons: ['LOW_CONFIDENCE'],
                recommended_category_id: 'C003',
                current_category_id: 'C003',
                updated_at: '2026-12-11T09:00:00Z',
              },
            ],
          }),
          { status: 200 },
        )
      }
      if (url.includes('/officer/escalations')) {
        return new Response(JSON.stringify({ detail: 'Timeout' }), { status: 503 })
      }
      if (url.includes('/officer/correction-requests')) {
        return new Response(JSON.stringify({ requests: [], total: 0 }), { status: 200 })
      }
      if (url.includes('/officer/ai/incidents')) {
        return new Response(JSON.stringify({ links: [] }), { status: 200 })
      }
      if (url.includes('/officer/ai/mailboxes/overview')) {
        return new Response(
          JSON.stringify({ mailbox: null, intake_items: [], outbound_emails: [] }),
          { status: 200 },
        )
      }
      if (url.includes('/officer/work-queue')) {
        return new Response(JSON.stringify({ items: [], total_count: 0 }), { status: 200 })
      }
      if (url.includes('/officer/ai/operations')) {
        return new Response(
          JSON.stringify({ failed_or_dead_letter_jobs: [] }),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify({}), { status: 200 })
    })

    render(
      <StaffScopeContext.Provider value={OFFICER_SCOPE}>
        <OfficerInboxPage />
      </StaffScopeContext.Provider>,
    )

    await waitFor(() => {
      expect(screen.getAllByText('Valve damage near market').length).toBeGreaterThan(0)
    })
    expect(screen.getByRole('list', { name: 'Unified actionable officer inbox cards' })).toBeInTheDocument()

    expect(screen.getByText(/Some sources could not load/i)).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: 'Closure & AI Approvals' })).not.toBeInTheDocument()
    expect(screen.queryByRole('option', { name: 'Citizen Disputes' })).not.toBeInTheDocument()

    const calledUrls = fetchSpy.mock.calls.map(([u]) => String(u))
    expect(calledUrls.some((u) => u.includes('/officer/supervisor-reviews'))).toBe(false)
    expect(calledUrls.some((u) => u.includes('/officer/disputes'))).toBe(false)
    expect(calledUrls.some((u) => u.includes('/officer/ai/supervisor/overview'))).toBe(false)
  })

  it('shows supervisor options in Inbox and Team workspace cleanly', async () => {
    mockStaffAuth()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [],
          requests: [],
          links: [],
          intake_items: [],
          outbound_emails: [],
          failed_or_dead_letter_jobs: [],
          work_items: [],
          assignments: [],
          approvals: [],
          execution_events: [],
        }),
        { status: 200 },
      ),
    )

    const { unmount } = render(
      <StaffScopeContext.Provider value={SUPERVISOR_SCOPE}>
        <OfficerInboxPage />
      </StaffScopeContext.Provider>,
    )

    await waitFor(() => {
      expect(screen.getByRole('option', { name: 'Closure & AI Approvals' })).toBeInTheDocument()
    })
    expect(screen.getByRole('option', { name: 'Citizen Disputes' })).toBeInTheDocument()
    unmount()

    render(
      <StaffScopeContext.Provider value={SUPERVISOR_SCOPE}>
        <OfficerTeamPage initialSection="approvals" />
      </StaffScopeContext.Provider>,
    )
    expect(screen.getByRole('heading', { name: 'Team' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Supervisor Team view' })).toBeInTheDocument()
  })

  it('hides supervisor reassignment & approval panels from ordinary officers in Case Workspace', () => {
    mockStaffAuth()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({}), { status: 200 }))

    const { rerender } = render(
      <LocaleProvider>
        <StaffScopeContext.Provider value={OFFICER_SCOPE}>
          <OfficerCaseWorkspace item={CASE_SAMPLE} onClose={vi.fn()} />
        </StaffScopeContext.Provider>
      </LocaleProvider>,
    )
    expect(screen.queryByText(/Reassign Officer/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Cross-Department/i)).not.toBeInTheDocument()

    rerender(
      <LocaleProvider>
        <StaffScopeContext.Provider value={SUPERVISOR_SCOPE}>
          <OfficerCaseWorkspace item={CASE_SAMPLE} onClose={vi.fn()} />
        </StaffScopeContext.Provider>
      </LocaleProvider>,
    )
    expect(screen.getByRole('link', { name: 'Ask AI Companion' })).toHaveAttribute(
      'href',
      '/officer/ai?trackingRef=LS-2026-W101',
    )
  })

  it('refreshes transitions automatically on 409 optimistic concurrency conflict', async () => {
    mockStaffAuth()
    let getCount = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = init?.method ?? 'GET'
      if (url.includes('/resolution-context')) {
        return new Response(
          JSON.stringify({
            grievance_id: 'case-1',
            tracking_ref: 'LS-2026-W101',
            canonical_status: getCount <= 1 ? 'ASSIGNED' : 'IN_PROGRESS',
            active_attempt: null,
            attempts: [],
            capabilities: {
              max_resolution_files_per_attempt: 5,
              max_image_file_size_mb: 10,
              max_dispute_files: 3,
              video: {
                enabled: false,
                gated_reason: 'Video gated in test env.',
                max_file_size_mb: 25,
                max_duration_seconds: 60,
              },
            },
          }),
          { status: 200 },
        )
      }
      if (method === 'GET') {
        getCount += 1
        return new Response(
          JSON.stringify({
            grievance_id: 'case-1',
            tracking_ref: 'LS-2026-W101',
            current_status: getCount === 1 ? 'ASSIGNED' : 'IN_PROGRESS',
            current_label: getCount === 1 ? 'Assigned' : 'In Progress',
            version: getCount,
            allowed_transitions: [
              {
                to_status: 'RESOLVED',
                label: 'Mark Resolved',
                requires_reason: false,
                requires_note: false,
              },
            ],
          }),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify({ detail: 'Version conflict' }), { status: 409 })
    })

    render(
      <LocaleProvider>
        <StatusTransitionPanel grievanceRefOrId="LS-2026-W101" />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByRole('option', { name: 'Mark Resolved' })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /Review Resolution Submission/i }))
    fireEvent.click(screen.getByRole('button', { name: /Confirm & Submit Resolution/i }))

    await waitFor(() => {
      expect(screen.getByText(/Case state changed concurrently \(409\)/i)).toBeInTheDocument()
    })
    expect(getCount).toBe(2)
  })

  it('loads stored image preview, blocks out-of-bounds redaction boxes, and submits without client image_base64', async () => {
    mockStaffAuth()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.endsWith('/preview')) {
        return new Response(
          JSON.stringify({
            attachment_id: 'att-1',
            grievance_id: 'case-1',
            mime_type: 'image/png',
            width: 400,
            height: 300,
            sha256: 'a'.repeat(64),
            image_base64: 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
          }),
          { status: 200 },
        )
      }
      if (url.endsWith('/redact')) {
        return new Response(
          JSON.stringify({
            redaction_id: 'red-1',
            attachment_id: 'att-1',
            redacted_image_base64: 'AAAA',
            boxes_applied: 1,
            redacted_sha256: 'b'.repeat(64),
            storage_mode: 'persisted',
          }),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify({}), { status: 200 })
    })

    render(
      <LocaleProvider>
        <RedactionEditor attachmentId="att-1" />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('400×300')).toBeInTheDocument()
    })

    fireEvent.change(screen.getByPlaceholderText(/license plate|face/i), {
      target: { value: 'Blur license plate' },
    })
    fireEvent.change(screen.getByLabelText('Region 1 X'), {
      target: { value: '390' },
    })
    fireEvent.submit(screen.getByRole('button', { name: /Apply Redaction/i }).closest('form')!)

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/exceeds image bounds \(400x300\)/i)
    })
    expect(fetchSpy.mock.calls.some(([u]) => String(u).endsWith('/redact'))).toBe(false)

    fireEvent.change(screen.getByLabelText('Region 1 X'), {
      target: { value: '20' },
    })
    fireEvent.submit(screen.getByRole('button', { name: /Apply Redaction/i }).closest('form')!)

    await waitFor(() => {
      const redactCall = fetchSpy.mock.calls.find(([u]) => String(u).endsWith('/redact'))
      expect(redactCall).toBeTruthy()
      const sentBody = JSON.parse(String(redactCall![1]?.body ?? '{}'))
      expect(sentBody.image_base64).toBeUndefined()
      expect(sentBody.attachment_id).toBe('att-1')
    })
  })

  it('renders Department Mail in AI Companion even when department AI employee is unpublished (F-51)', async () => {
    mockStaffAuth()
    window.history.pushState({}, '', '/officer/ai?view=mail')
    vi.spyOn(deptAiApi, 'fetchOfficerAiCapabilities').mockResolvedValue({
      actor_user_id: 'officer-1',
      staff_departments: [
        {
          department_id: 'dept-water',
          department_name: 'Water Supply',
          source_department_id: 'DEPT-WATER',
          published: false,
          employee_name: null,
          purpose: null,
          model_provider: null,
          model_name: null,
          scope_mode: null,
          jurisdictions: [],
          enabled_capabilities: [],
          tool_grants: [],
          configured_connections: [],
          approval_requirements: null,
          published_revision_id: null,
          published_revision_number: null,
          published_at: null,
          runtime_health: {
            status: 'unavailable',
            detail: 'Not published yet.',
            source: 'no_runtime_telemetry',
            checked_at: null,
          },
        },
      ],
    })
    vi.spyOn(deptAiApi, 'fetchStaffMailboxOverview').mockResolvedValue({
      mailbox: null,
      intake_items: [],
      outbound_emails: [],
    })

    render(<OfficerAiCapabilitiesPage />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'AI Companion' })).toBeInTheDocument()
    })
    await waitFor(() => {
      expect(deptAiApi.fetchStaffMailboxOverview).toHaveBeenCalled()
    })
    window.history.pushState({}, '', '/')
  })

  it('partitions local avatars and workspace prefs by userId (F-62) and resolves legacy routes', async () => {
    await saveStoredAvatar('data:image/png;base64,AAA', 'user-a')
    await saveStoredAvatar('data:image/png;base64,BBB', 'user-b')
    expect(getStoredAvatar('user-a')).toBe('data:image/png;base64,AAA')
    expect(getStoredAvatar('user-b')).toBe('data:image/png;base64,BBB')
    await removeStoredAvatar('user-a')
    expect(getStoredAvatar('user-a')).toBeNull()
    expect(getStoredAvatar('user-b')).toBe('data:image/png;base64,BBB')

    saveOfficerWorkspacePrefs('user-a', {
      defaultQueue: 'work_queue',
      pageSize: 50,
      density: 'comfortable',
      slaCountdownAlerts: true,
      emailDigestEnabled: false,
    })
    expect(loadOfficerWorkspacePrefs('user-a').pageSize).toBe(50)
    expect(loadOfficerWorkspacePrefs('user-b').pageSize).toBe(20)

    expect(resolveOfficerTrackingRef('/officer/audit', '?ref=LS-2026-999')).toBe('LS-2026-999')
    expect(mapOfficerAnalyticsTab('workload')).toBe('workload')
    expect(mapOfficerReviewTab('approvals')).toBe('ai_approvals')
    expect(getOfficerNavItems('/officer/escalations').find((i) => i.id === 'inbox')?.active).toBe(true)
    expect(getOfficerNavItems('/officer/ai-capabilities').find((i) => i.id === 'ai')?.active).toBe(true)
  })
})
