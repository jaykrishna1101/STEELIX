import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setAuthClientForTests } from '../../services/authService'
import type { OfficerWorkQueueResponse } from '../../types/officer'
import { OfficerWorkQueuePage } from './OfficerWorkQueuePage'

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

function sampleQueueResponse(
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
    total_count: 25,
    limit: 20,
    offset: 0,
    has_more: true,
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
      sort: 'newest',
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
        id: '00000000-0000-4000-8000-000000009001',
        tracking_ref: 'LS-2026-W001',
        title: 'Burst main pipeline near Ward 7',
        public_summary: 'Ward 7 main supply valve ruptured since 6 AM.',
        category_id: 'C003',
        category_name: 'Water Supply',
        subcategory: 'Pipeline leakage',
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_name: 'Water Supply Department',
        jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
        taluka_name: 'Nanded',
        locality: 'Shivaji Nagar',
        canonical_status: 'ASSIGNED',
        status_label: 'Assigned',
        priority: 'HIGH',
        sla_due_at: '2026-12-02T10:00:00Z',
        assigned_officer_id: '00000000-0000-4000-8000-000000000201',
        is_assigned_to_me: true,
        is_sensitive: false,
        created_at: '2026-11-28T10:00:00Z',
        updated_at: '2026-11-29T10:00:00Z',
      },
    ],
    ...overrides,
  }
}

describe('LokSuno O7 Department Work Queue UI', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('denies unauthorized accounts cleanly without showing fabricated cases', async () => {
    mockSignedInOfficer()
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Active officer assignment required.' }), {
        status: 403,
      }),
    )

    render(<OfficerWorkQueuePage />)

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'Department queue access restricted' }),
      ).toBeInTheDocument()
    })
    expect(screen.queryByText(/LS-2026-/)).not.toBeInTheDocument()
  })

  it('filters, searches, sorts, paginates, opens case preview, and passes axe audit', async () => {
    mockSignedInOfficer()

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/staff')) {
        return new Response(JSON.stringify({ staff: [] }), { status: 200 })
      }
      if (url.includes('/transitions')) {
        return new Response(
          JSON.stringify({
            current_status: 'ASSIGNED',
            current_label: 'Assigned',
            version: 1,
            allowed_transitions: [],
          }),
          { status: 200 },
        )
      }
      if (url.includes('/sla')) {
        return new Response(JSON.stringify({}), { status: 404 })
      }
      if (url.includes('/notes')) {
        return new Response(JSON.stringify({ notes: [] }), { status: 200 })
      }
      if (url.includes('/assignment')) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 })
      }
      if (url.includes('offset=20')) {
        return new Response(
          JSON.stringify(
            sampleQueueResponse({
              offset: 20,
              has_more: false,
              items: [
                {
                  ...sampleQueueResponse().items[0],
                  id: '00000000-0000-4000-8000-000000009021',
                  tracking_ref: 'LS-2026-W021',
                  title: 'Page 2 leakage report',
                },
              ],
            }),
          ),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify(sampleQueueResponse()), { status: 200 })
    })

    const { container } = render(<OfficerWorkQueuePage />)

    await waitFor(() => {
      expect(screen.getByText('Burst main pipeline near Ward 7')).toBeInTheDocument()
    })
    expect(screen.getByText('LS-2026-W001')).toBeInTheDocument()
    expect(screen.getByText('Assigned to you')).toBeInTheDocument()
    expect(screen.getByText('Showing 1–1 of 25 cases')).toBeInTheDocument()

    // Open Filters popover, apply status/sort, search, and paginate
    fireEvent.click(screen.getByRole('button', { name: /Filters/ }))
    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'ASSIGNED' } })
    fireEvent.change(screen.getByLabelText('Sort order'), { target: { value: 'oldest' } })
    fireEvent.change(screen.getByLabelText('Search cases'), { target: { value: 'Ward 7' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))

    await waitFor(() => {
      const calls = fetchSpy.mock.calls.map(([u]) => String(u))
      expect(calls.some((u) => u.includes('status=ASSIGNED') && u.includes('search=Ward+7'))).toBe(
        true,
      )
    })

    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => {
      expect(screen.getByText('LS-2026-W021')).toBeInTheDocument()
    })

    // Open integrated case workspace cleanly without dev-code labels
    fireEvent.click(screen.getByRole('button', { name: 'Open case' }))
    expect(
      screen.getByRole('region', { name: 'Authorized queue case summary' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Overview & Actions' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Communication' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Evidence & Privacy' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Activity & Copilot' })).toBeInTheDocument()

    const results = await axe.run(container, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations).toEqual([])
  })

  it('handles empty queue and error retry recovery cleanly', async () => {
    mockSignedInOfficer()

    let attempt = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      attempt += 1
      if (attempt === 1) {
        return new Response(JSON.stringify({ detail: 'Queue database timeout' }), { status: 503 })
      }
      return new Response(
        JSON.stringify(sampleQueueResponse({ total_count: 0, has_more: false, items: [] })),
        { status: 200 },
      )
    })

    render(<OfficerWorkQueuePage />)

    await waitFor(() => {
      expect(screen.getByText('Queue database timeout')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    await waitFor(() => {
      expect(
        screen.getByText('No matching cases in your department queue'),
      ).toBeInTheDocument()
    })
  })

  it('clears the direct-case loading banner when the queue resolves an existing ?trackingRef= case', async () => {
    mockSignedInOfficer()
    window.history.replaceState({}, '', '/officer/grievances?trackingRef=LS-2026-00042')

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/staff')) {
        return new Response(JSON.stringify({ staff: [] }), { status: 200 })
      }
      if (url.includes('/api/v1/officer/grievances/LS-2026-00042')) {
        // Keep direct fetch slightly slower so the queue resolves first
        await new Promise((resolve) => setTimeout(resolve, 60))
        return new Response(
          JSON.stringify(
            sampleQueueResponse().items[0],
          ),
          { status: 200 },
        )
      }
      if (url.includes('/api/v1/officer/grievances')) {
        return new Response(JSON.stringify(sampleQueueResponse()), { status: 200 })
      }
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404 })
    })

    render(<OfficerWorkQueuePage initialTrackingRef="LS-2026-00042" />)

    await waitFor(() => {
      expect(screen.getByText('Workflow status update')).toBeInTheDocument()
    })
    expect(screen.queryByText('Loading requested grievance case')).not.toBeInTheDocument()
  })
})
