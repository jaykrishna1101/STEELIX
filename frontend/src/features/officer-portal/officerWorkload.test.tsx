import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setAuthClientForTests } from '../../services/authService'
import type { OfficerWorkloadResponse } from '../../types/officer'
import { OfficerWorkloadDashboard } from './OfficerWorkloadDashboard'

function mockSignedInStaff() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-supervisor-token',
          user: {
            id: '00000000-0000-4000-8000-000000000301',
            email: 'supervisor.water@example.gov.in',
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

function buildWorkloadResponse(
  overrides: Partial<OfficerWorkloadResponse> = {},
): OfficerWorkloadResponse {
  return {
    actor_user_id: '00000000-0000-4000-8000-000000000301',
    staff_roles: ['supervisor'],
    permitted_departments: [
      {
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_code: 'D002',
        department_name: 'Water Supply Department',
        role: 'supervisor',
        jurisdiction_id: null,
        jurisdiction_name: null,
      },
    ],
    department_summary: {
      total_grievances: 10,
      assigned_grievances: 7,
      unassigned_grievances: 3,
      active_grievances: 8,
      resolved_grievances: 2,
      overdue_grievances: 2,
      on_track_grievances: 4,
      missing_sla_grievances: 2,
    },
    officer_workloads: [
      {
        officer_key: 'off-a1b2c3d4e5',
        display_label: 'You (Assigned Officer)',
        is_current_actor: true,
        directory_available: false,
        assigned_total: 4,
        active_assigned: 3,
        resolved_assigned: 1,
        critical_count: 1,
        high_count: 2,
        medium_count: 1,
        low_count: 0,
        unspecified_priority_count: 0,
        overdue_count: 1,
        share_of_total_percent: 40.0,
      },
      {
        officer_key: 'off-f6e5d4c3b2',
        display_label: 'Department Officer F6E5D4',
        is_current_actor: false,
        directory_available: false,
        assigned_total: 3,
        active_assigned: 3,
        resolved_assigned: 0,
        critical_count: 0,
        high_count: 1,
        medium_count: 2,
        low_count: 0,
        unspecified_priority_count: 0,
        overdue_count: 1,
        share_of_total_percent: 30.0,
      },
    ],
    unassigned_workload: {
      total_unassigned: 3,
      active_unassigned: 2,
      resolved_unassigned: 1,
      priority_breakdown: {
        critical: 0,
        high: 1,
        medium: 1,
        low: 1,
        unspecified: 0,
        total: 3,
      },
      status_breakdown: { SUBMITTED: 2, RESOLVED: 1 },
    },
    priority_breakdown: {
      critical: 1,
      high: 4,
      medium: 4,
      low: 1,
      unspecified: 0,
      total: 10,
    },
    status_breakdown: {
      SUBMITTED: 2,
      ASSIGNED: 3,
      IN_PROGRESS: 3,
      RESOLVED: 2,
    },
    sla_breakdown: {
      overdue_active: 2,
      on_track_active: 4,
      missing_sla_active: 2,
      resolved_or_closed: 2,
    },
    applied_filters: {
      department_id: null,
      officer_id: null,
      officer_key: null,
      priority: null,
      status: null,
      jurisdiction_id: null,
      sla_state: 'all',
      date_from: null,
      date_to: null,
      sort: 'highest_workload',
    },
    filter_options: {
      statuses: ['SUBMITTED', 'ASSIGNED', 'IN_PROGRESS', 'RESOLVED'],
      priorities: ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'],
      departments: [
        {
          department_id: '00000000-0000-4000-8000-00000000d001',
          department_code: 'D002',
          department_name: 'Water Supply Department',
          role: 'supervisor',
          jurisdiction_id: null,
          jurisdiction_name: null,
        },
      ],
      categories: [],
      jurisdictions: [
        {
          id: '00000000-0000-4000-8000-00000000a001',
          jurisdiction_code: 'TALUKA-NANDED',
          name: 'Nanded',
          jurisdiction_level: 'TALUKA',
        },
      ],
    },
    officer_filter_options: [
      {
        officer_key: 'off-a1b2c3d4e5',
        display_label: 'You (Assigned Officer)',
        is_current_actor: true,
      },
      {
        officer_key: 'off-f6e5d4c3b2',
        display_label: 'Department Officer F6E5D4',
        is_current_actor: false,
      },
    ],
    metric_definitions: {
      assigned_workload: 'Assigned count',
    },
    data_availability: {
      has_active_staff_assignments: true,
      staff_directory_available: false,
      sla_data_present: true,
      note: 'Staff directory display names await Developer B O2 integration.',
    },
    ...overrides,
  }
}

describe('LokSuno O8 Officer Workload Distribution Dashboard', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('denies unauthorized accounts cleanly without showing fabricated analytics', async () => {
    mockSignedInStaff()
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Active assignment required.' }), { status: 403 }),
    )

    render(<OfficerWorkloadDashboard />)

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'Department queue access restricted' }),
      ).toBeInTheDocument()
    })
    expect(screen.queryByText('Officer workload comparison')).not.toBeInTheDocument()
  })

  it('renders summary metrics, comparison bars, privacy note, filters, sorting, and passes axe audit', async () => {
    mockSignedInStaff()

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify(buildWorkloadResponse()), { status: 200 })
    })

    const { container } = render(<OfficerWorkloadDashboard />)

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'Officer workload comparison' }),
      ).toBeInTheDocument()
    })

    expect(screen.getByText('40%')).toBeInTheDocument()
    expect(screen.getByText('30%')).toBeInTheDocument()
    expect(
      screen.getByText('Staff directory display names await Developer B O2 integration.'),
    ).toBeInTheDocument()
    expect(screen.getByText('2 active unassigned')).toBeInTheDocument()

    // Expand contextual filters & apply SLA state & sort filters
    fireEvent.click(screen.getByRole('button', { name: /^Filters/i }))
    fireEvent.change(screen.getByLabelText('SLA state'), { target: { value: 'overdue' } })
    fireEvent.change(screen.getByLabelText('Sort order'), { target: { value: 'most_overdue' } })

    await waitFor(() => {
      const urls = fetchSpy.mock.calls.map(([u]) => String(u))
      expect(urls.some((u) => u.includes('sla_state=overdue') && u.includes('sort=most_overdue'))).toBe(
        true,
      )
    })

    const results = await axe.run(container, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations).toEqual([])
  })

  it('handles empty department workload and retry recovery cleanly', async () => {
    mockSignedInStaff()

    let attempt = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      attempt += 1
      if (attempt === 1) {
        return new Response(JSON.stringify({ detail: 'Analytics service error' }), { status: 503 })
      }
      return new Response(
        JSON.stringify(
          buildWorkloadResponse({
            department_summary: {
              total_grievances: 0,
              assigned_grievances: 0,
              unassigned_grievances: 0,
              active_grievances: 0,
              resolved_grievances: 0,
              overdue_grievances: 0,
              on_track_grievances: 0,
              missing_sla_grievances: 0,
            },
            officer_workloads: [],
          }),
        ),
        { status: 200 },
      )
    })

    render(<OfficerWorkloadDashboard />)

    await waitFor(() => {
      expect(screen.getByText('Analytics service error')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: 'No workload records match the selected filters' }),
      ).toBeInTheDocument()
    })
  })
})
