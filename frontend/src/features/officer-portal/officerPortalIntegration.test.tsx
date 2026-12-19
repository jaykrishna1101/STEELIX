import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import * as adminApi from '../../services/adminApi'
import { setAuthClientForTests } from '../../services/authService'
import type { OfficerQueueCaseCardItem } from '../../types/officer'
import { AdminOperationsPage } from '../admin/AdminOperationsPage'
import { OfficerAnalyticsHubPage } from './OfficerAnalyticsHubPage'
import { OfficerCaseWorkspace } from './OfficerCaseWorkspace'
import { OfficerInboxPage } from './OfficerInboxPage'
import { getOfficerNavItems } from './officerNav'

function mockOfficerAuth() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-officer-token',
          user: {
            id: '00000000-0000-4000-8000-000000000201',
            email: 'officer@example.gov.in',
          },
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

const SAMPLE_CASE: OfficerQueueCaseCardItem = {
  id: '00000000-0000-4000-8000-000000009001',
  tracking_ref: 'LS-2026-W001',
  title: 'Burst main pipeline near Ward 7',
  public_summary: 'Water logging reported near Ward 7 crossing.',
  category_id: '00000000-0000-4000-8000-00000000c001',
  category_name: 'Water Supply',
  subcategory: 'Pipeline leakage',
  department_id: '00000000-0000-4000-8000-00000000d001',
  department_name: 'Water Supply Department',
  jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
  taluka_name: 'Nanded',
  locality: 'Ward 7 crossing',
  canonical_status: 'ASSIGNED',
  status_label: 'Assigned',
  priority: 'HIGH',
  sla_due_at: '2026-12-03T12:00:00Z',
  assigned_officer_id: '00000000-0000-4000-8000-000000000201',
  is_assigned_to_me: true,
  is_sensitive: false,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T11:00:00Z',
}

afterEach(() => {
  cleanup()
  setAuthClientForTests(null)
  vi.restoreAllMocks()
})

describe('Officer Portal unified abstraction & Admin Ops separation', () => {
  it('streamlines officer sidebar into unified canonical items and gates Supervisor Team link', () => {
    const items = getOfficerNavItems('/officer/escalations')
    const hrefs = items.map((i) => i.href)
    expect(hrefs).toEqual(['/officer', '/officer/grievances', '/officer/ai', '/officer/insights'])
    expect(items.find((i) => i.id === 'inbox')?.active).toBe(true)

    const supervisorItems = getOfficerNavItems('/officer/team', { isSupervisor: true })
    expect(supervisorItems.map((i) => i.href)).toEqual([
      '/officer',
      '/officer/grievances',
      '/officer/ai',
      '/officer/insights',
      '/officer/team',
    ])
    expect(supervisorItems.find((i) => i.id === 'team')?.active).toBe(true)

    const analyticsItems = getOfficerNavItems('/officer/trends')
    expect(analyticsItems.find((i) => i.id === 'insights')?.active).toBe(true)
  })

  it('includes Ask Department AI deep-link and switches across all 5 case workspace tabs cleanly', () => {
    mockOfficerAuth()
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/staff')) {
        return new Response(JSON.stringify({ staff: [] }), { status: 200 })
      }
      return new Response(JSON.stringify({}), { status: 200 })
    })

    render(
      <LocaleProvider>
        <OfficerCaseWorkspace item={SAMPLE_CASE} onClose={vi.fn()} />
      </LocaleProvider>,
    )

    expect(screen.getByText('LS-2026-W001')).toBeInTheDocument()
    const askAiLink = screen.getByRole('link', { name: 'Ask AI Companion' })
    expect(askAiLink).toHaveAttribute(
      'href',
      '/officer/ai?trackingRef=LS-2026-W001',
    )

    fireEvent.click(screen.getByRole('tab', { name: 'Communication' }))
    expect(screen.getByRole('heading', { name: 'Citizen–Department Thread' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Evidence & Privacy' }))
    expect(screen.getByRole('button', { name: 'Generate Safe Derivatives' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open Redaction Editor' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Activity & Copilot' }))
    expect(screen.getByRole('button', { name: 'Run Officer Copilot' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Audit History' }))
    expect(screen.getByRole('tab', { name: 'Audit History' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
  })

  it('renders unified Inbox, Insights Hub, and Admin Operations views', async () => {
    mockOfficerAuth()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({}), { status: 200 }))
    vi.spyOn(adminApi, 'verifyAdminMe').mockResolvedValue({
      user_id: 'admin-1',
      email: 'admin@nanded.gov.in',
      is_admin: true,
    })

    const inboxRender = render(<OfficerInboxPage />)
    expect(screen.getByRole('heading', { name: 'Inbox' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Inbox source filter' })).toBeInTheDocument()
    inboxRender.unmount()

    const analyticsRender = render(<OfficerAnalyticsHubPage />)
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Insights' })).toBeInTheDocument()
    })
    const insightsSelect = screen.getByRole('combobox', { name: 'Insights report view' })
    expect(insightsSelect).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Performance' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Scorecards' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Trends' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Workload' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Explore (Pivot)' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Geography' })).toBeInTheDocument()
    analyticsRender.unmount()

    render(<AdminOperationsPage />)
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { level: 1, name: /^Operations$/i }),
      ).toBeInTheDocument()
    })
    expect(screen.getByRole('radio', { name: 'Overview' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Executions' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Delivery' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Integrations' })).toBeInTheDocument()
  })
})
