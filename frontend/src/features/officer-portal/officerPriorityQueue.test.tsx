import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setAuthClientForTests } from '../../services/authService'
import type { OfficerWorkQueueResponse } from '../../types/officer'
import { OfficerPriorityQueuePage } from './OfficerPriorityQueuePage'

function mockSignedInOfficer() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-officer-token',
          user: {
            id: '00000000-0000-4000-8000-000000000201',
            email: 'officer.water@example.gov.in',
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

function buildPriorityQueueResponse(
  overrides: Partial<OfficerWorkQueueResponse> = {},
): OfficerWorkQueueResponse {
  return {
    actor_user_id: '00000000-0000-4000-8000-000000000201',
    staff_roles: ['officer'],
    permitted_departments: [
      {
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_code: 'D002',
        department_name: 'Water Supply Department',
        role: 'officer',
        jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
        jurisdiction_name: 'Nanded',
      },
    ],
    total_count: 3,
    priority_counts: {
      critical: 1,
      high: 1,
      medium: 0,
      low: 0,
      unspecified: 1,
      total: 3,
    },
    limit: 20,
    offset: 0,
    has_more: false,
    applied_filters: {
      department_id: null,
      status: null,
      category: null,
      subcategory: null,
      jurisdiction_id: null,
      assigned_officer_id: null,
      unassigned: false,
      assigned_scope: 'all',
      priority: null,
      date_from: null,
      date_to: null,
      search: null,
      sort: 'priority_oldest',
    },
    filter_options: {
      statuses: ['SUBMITTED', 'ASSIGNED', 'IN_PROGRESS', 'RESOLVED'],
      priorities: ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'],
      departments: [
        {
          department_id: '00000000-0000-4000-8000-00000000d001',
          department_code: 'D002',
          department_name: 'Water Supply Department',
          role: 'officer',
          jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
          jurisdiction_name: 'Nanded',
        },
      ],
      categories: [
        {
          category_id: 'C003',
          category_name: 'Water Supply',
          subcategory: 'Pipeline leakage',
          responsible_department_id: '00000000-0000-4000-8000-00000000d001',
          responsible_department_code: 'D002',
          responsible_department_name: 'Water Supply Department',
          sla_days: 3,
          default_priority: 'HIGH',
          sensitive: false,
          identity_hiding: false,
        },
      ],
      jurisdictions: [
        {
          id: '00000000-0000-4000-8000-00000000a001',
          jurisdiction_code: 'TALUKA-NANDED',
          name: 'Nanded',
          jurisdiction_level: 'TALUKA',
        },
      ],
    },
    items: [
      {
        id: 'c1',
        tracking_ref: 'LS-2026-CRIT-1',
        title: 'Contaminated main line alert',
        public_summary: 'Immediate contamination report.',
        category_id: 'C004',
        category_name: 'Water Supply',
        subcategory: 'Contaminated water',
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_name: 'Water Supply Department',
        jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
        taluka_name: 'Nanded',
        locality: 'Center',
        canonical_status: 'IN_PROGRESS',
        status_label: 'In Progress',
        priority: 'CRITICAL',
        sla_due_at: '2026-12-01T10:00:00Z',
        assigned_officer_id: '00000000-0000-4000-8000-000000000201',
        is_assigned_to_me: true,
        is_sensitive: false,
        created_at: '2026-11-28T09:00:00Z',
        updated_at: '2026-11-29T09:00:00Z',
      },
      {
        id: 'h1',
        tracking_ref: 'LS-2026-HIGH-1',
        title: 'Main valve leakage',
        public_summary: 'Valve leak without SLA.',
        category_id: 'C003',
        category_name: 'Water Supply',
        subcategory: 'Pipeline leakage',
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_name: 'Water Supply Department',
        jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
        taluka_name: 'Nanded',
        locality: 'Ward 4',
        canonical_status: 'SUBMITTED',
        status_label: 'Submitted',
        priority: 'HIGH',
        sla_due_at: null,
        assigned_officer_id: null,
        is_assigned_to_me: false,
        is_sensitive: false,
        created_at: '2026-11-28T11:00:00Z',
        updated_at: '2026-11-28T11:00:00Z',
      },
      {
        id: 'u1',
        tracking_ref: 'LS-2026-UNSPEC-1',
        title: 'Legacy case missing priority',
        public_summary: 'Legacy record.',
        category_id: 'C003',
        category_name: 'Water Supply',
        subcategory: 'Pipeline leakage',
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_name: 'Water Supply Department',
        jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
        taluka_name: 'Nanded',
        locality: 'Old Town',
        canonical_status: 'SUBMITTED',
        status_label: 'Submitted',
        priority: null,
        sla_due_at: null,
        assigned_officer_id: null,
        is_assigned_to_me: false,
        is_sensitive: false,
        created_at: '2026-11-27T11:00:00Z',
        updated_at: '2026-11-27T11:00:00Z',
      },
    ],
    ...overrides,
  }
}

describe('LokSuno O13 Priority Work Queue UI', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('renders priority summary counts, tier groups, missing priority/SLA states, SLA secondary sort, and passes axe audit', async () => {
    mockSignedInOfficer()

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('priority=CRITICAL')) {
        return new Response(
          JSON.stringify(
            buildPriorityQueueResponse({
              total_count: 1,
              priority_counts: {
                critical: 1,
                high: 0,
                medium: 0,
                low: 0,
                unspecified: 0,
                total: 1,
              },
              items: [buildPriorityQueueResponse().items[0]],
            }),
          ),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify(buildPriorityQueueResponse()), { status: 200 })
    })

    const { container } = render(<OfficerPriorityQueuePage />)

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'Priority & SLA Grievances' }),
      ).toBeInTheDocument()
      // Priority summary pills & unspecified count rendered inside unified priority workspace
      expect(screen.getByRole('button', { name: /All priority tiers\s*3/i })).toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: /Critical\s*1/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /High\s*1/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Medium\s*0/i })).toBeInTheDocument()
    expect(screen.getByText('Unspecified priority')).toBeInTheDocument()

    // Missing priority & missing SLA badges rendered cleanly
    expect(screen.getByText('Priority not set')).toBeInTheDocument()
    expect(screen.getAllByText('No SLA due date').length).toBe(2)

    // Priority vs SLA distinction notice present
    expect(
      screen.getByText(
        'Canonical priority and SLA due dates are tracked separately; SLA sorting applies within each priority tier.',
      ),
    ).toBeInTheDocument()

    // Open Filters popover, change secondary sort to Earliest SLA due, and filter by Critical pill
    fireEvent.click(screen.getByRole('button', { name: /Filters/ }))
    fireEvent.change(screen.getByLabelText('Sort order'), {
      target: { value: 'priority_sla_due' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Critical\s*1/i }))

    await waitFor(() => {
      const urls = fetchSpy.mock.calls.map(([u]) => String(u))
      expect(
        urls.some((u) => u.includes('sort=priority_sla_due') && u.includes('priority=CRITICAL')),
      ).toBe(true)
    })

    const results = await axe.run(container, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations).toEqual([])
  })

  it('handles empty queue and API retry errors cleanly', async () => {
    mockSignedInOfficer()

    let attempt = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      attempt += 1
      if (attempt === 1) {
        return new Response(JSON.stringify({ detail: 'Priority queue temporarily unavailable' }), {
          status: 503,
        })
      }
      return new Response(
        JSON.stringify(
          buildPriorityQueueResponse({
            total_count: 0,
            priority_counts: { critical: 0, high: 0, medium: 0, low: 0, unspecified: 0, total: 0 },
            items: [],
          }),
        ),
        { status: 200 },
      )
    })

    render(<OfficerPriorityQueuePage />)

    await waitFor(() => {
      expect(screen.getByText('Priority queue temporarily unavailable')).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    await waitFor(() => {
      expect(
        screen.getByText('No matching cases in your department queue'),
      ).toBeInTheDocument()
    })
  })
})
