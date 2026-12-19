import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setAuthClientForTests } from '../../services/authService'
import type { DepartmentPerformanceResponse } from '../../types/officer'
import { DepartmentPerformanceDashboard } from './DepartmentPerformanceDashboard'

function mockSignedInSupervisor() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-supervisor-token',
          user: {
            id: '00000000-0000-4000-8000-000000000099',
            email: 'supervisor@loksuno.in',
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

function buildPerformanceResponse(
  overrides: Partial<DepartmentPerformanceResponse> = {},
): DepartmentPerformanceResponse {
  const unavailableSla = {
    metric_id: 'sla_compliance_rate_pct',
    label: 'Working-Day SLA Compliance',
    status: 'unavailable' as const,
    value: null,
    reason:
      'Pending O5 working-day SLA engine and department holiday calendar integration. Calendar-day subtraction is intentionally not used.',
    dependency: 'O5 Working-Day SLA Engine & Department Calendar',
  }
  const unavailableBreach = {
    metric_id: 'sla_breach_count',
    label: 'Working-Day SLA Breaches',
    status: 'unavailable' as const,
    value: null,
    reason:
      'Pending O5 working-day SLA engine and department holiday calendar integration. Calendar-day subtraction is intentionally not used.',
    dependency: 'O5 Working-Day SLA Engine & Department Calendar',
  }

  return {
    generated_at: '2026-11-30T06:00:00Z',
    actor_user_id: '00000000-0000-4000-8000-000000000099',
    actor_roles: ['supervisor'],
    can_compare_departments: true,
    department_attribution: 'current_department_assignment',
    suppression_threshold: 5,
    data_provenance: 'LIVE_OPERATIONAL',
    summary: {
      data_provenance: 'LIVE_OPERATIONAL',
      total_intake: 11,
      active_backlog: 3,
      assigned_active_count: 2,
      unassigned_backlog: 1,
      resolved_only_count: 4,
      closed_count: 4,
      resolved_or_closed_count: 8,
      reopened_count: 1,
      resolution_rate_pct: 72.7,
      median_resolution_hours: 24,
      overdue_timestamp_count: 1,
      department_count: 2,
    },
    departments: [
      {
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_code: 'WATER',
        department_name: 'Water Supply Department',
        data_provenance: 'LIVE_OPERATIONAL',
        total_intake: 9,
        active_backlog: 2,
        assigned_active_count: 1,
        unassigned_backlog: 1,
        resolved_only_count: 3,
        closed_count: 4,
        resolved_or_closed_count: 7,
        reopened_count: 1,
        resolution_rate_pct: 77.8,
        avg_resolution_hours: 30,
        median_resolution_hours: 30,
        p90_resolution_hours: 46,
        overdue_timestamp_count: 1,
        priority_backlog: {
          critical: 1,
          high: 1,
          medium: 0,
          low: 0,
          unspecified: 0,
          total: 2,
        },
        category_distribution: [
          { key: 'C003', label: 'Pipeline leakage', count: 5, suppressed: false },
          { key: 'C004', label: 'Contaminated water', count: null, suppressed: true },
        ],
        jurisdiction_backlog: [],
        sla_compliance: unavailableSla,
        sla_breach_count: unavailableBreach,
        data_quality: {
          missing_resolved_timestamp_count: 1,
          invalid_timestamp_count: 1,
          missing_jurisdiction_count: 1,
          reopened_count: 1,
          p90_sample_size: 5,
          warnings: ['1 resolved/closed cases lack resolved_at.'],
        },
      },
      {
        department_id: '00000000-0000-4000-8000-00000000d002',
        department_code: 'ROADS',
        department_name: 'Roads & Transport Department',
        data_provenance: 'LIVE_OPERATIONAL',
        total_intake: 2,
        active_backlog: 1,
        assigned_active_count: 1,
        unassigned_backlog: 0,
        resolved_only_count: 1,
        closed_count: 0,
        resolved_or_closed_count: 1,
        reopened_count: 0,
        resolution_rate_pct: 50,
        avg_resolution_hours: 12,
        median_resolution_hours: 12,
        p90_resolution_hours: null,
        overdue_timestamp_count: 0,
        priority_backlog: {
          critical: 0,
          high: 1,
          medium: 0,
          low: 0,
          unspecified: 0,
          total: 1,
        },
        category_distribution: [],
        jurisdiction_backlog: [],
        sla_compliance: unavailableSla,
        sla_breach_count: unavailableBreach,
        data_quality: {
          missing_resolved_timestamp_count: 0,
          invalid_timestamp_count: 0,
          missing_jurisdiction_count: 0,
          reopened_count: 0,
          p90_sample_size: 1,
          warnings: [],
        },
      },
    ],
    synthetic_historical: [
      {
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_code: 'WATER',
        department_name: 'Water Supply Department',
        data_provenance: 'SYNTHETIC_DEMO',
        total_records: 50,
        resolved_or_closed_count: 42,
        active_count: 8,
        avg_resolution_days: 4.5,
      },
    ],
    metric_definitions: [],
    unavailable_metrics: [unavailableSla, unavailableBreach],
    data_quality_warnings: ['Water Supply Department: 1 resolved/closed cases lack resolved_at.'],
    filter_options: {
      statuses: ['SUBMITTED', 'IN_PROGRESS', 'RESOLVED', 'CLOSED'],
      priorities: ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'],
      departments: [
        {
          department_id: '00000000-0000-4000-8000-00000000d001',
          department_code: 'WATER',
          department_name: 'Water Supply Department',
          role: 'supervisor',
          jurisdiction_id: null,
          jurisdiction_name: null,
        },
        {
          department_id: '00000000-0000-4000-8000-00000000d002',
          department_code: 'ROADS',
          department_name: 'Roads & Transport Department',
          role: 'supervisor',
          jurisdiction_id: null,
          jurisdiction_name: null,
        },
      ],
      categories: [],
      jurisdictions: [],
    },
    applied_filters: {
      date_from: null,
      date_to: null,
      department_ids: [],
      metrics: ['resolution_rate_pct'],
      category: null,
      jurisdiction_id: null,
    },
    is_empty: false,
    ...overrides,
  }
}

describe('DepartmentPerformanceDashboard (O15)', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
  })

  it('shows access-denied message when backend returns 403', async () => {
    mockSignedInSupervisor()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Access denied' }), {
        status: 403,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    render(<DepartmentPerformanceDashboard />)

    expect(await screen.findByRole('alert')).toBeTruthy()
  })

  it('renders comparison metrics, unavailable SLA notice, synthetic separation, suppression, drill-in, and passes axe', async () => {
    mockSignedInSupervisor()
    const payload = buildPerformanceResponse()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    })

    const { container } = render(<DepartmentPerformanceDashboard />)

    expect(await screen.findByText('Department Performance Comparison')).toBeTruthy()
    expect((await screen.findAllByText('Water Supply Department')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('Roads & Transport Department').length).toBeGreaterThan(0)

    // Unavailable SLA notice (O5 dependency)
    expect(screen.getByText(/Working-day SLA compliance \(O5 pending\)/i)).toBeTruthy()
    expect(screen.getByText('Unavailable')).toBeTruthy()

    // Synthetic historical baseline is separated & tagged SYNTHETIC_DEMO
    expect(screen.getByText('SYNTHETIC_DEMO')).toBeTruthy()
    expect(screen.getByText('50')).toBeTruthy()

    // Small-count suppression badge rendered
    expect(screen.getByText('< 5 suppressed')).toBeTruthy()

    // Drill-in links to O7 work queue preserve department_id
    const drillLinks = screen.getAllByRole('link', { name: 'Open queue' })
    expect(drillLinks[0].getAttribute('href')).toContain(
      '/officer?department_id=00000000-0000-4000-8000-00000000d002',
    )

    // Expand contextual filters and trigger new API request
    fireEvent.click(screen.getByRole('button', { name: /^Filters/i }))
    fireEvent.change(screen.getByLabelText('Department'), {
      target: { value: '00000000-0000-4000-8000-00000000d001' },
    })
    await waitFor(() => {
      expect(
        fetchSpy.mock.calls.some(([url]) =>
          String(url).includes('department_ids=00000000-0000-4000-8000-00000000d001'),
        ),
      ).toBe(true)
    })

    const axeResults = await axe.run(container)
    expect(axeResults.violations).toEqual([])
  })

  it('renders empty state and recovers from API error on retry', async () => {
    mockSignedInSupervisor()
    let attempt = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      attempt += 1
      if (attempt === 1) {
        return new Response(JSON.stringify({ detail: 'Temporary error' }), {
          status: 500,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response(
        JSON.stringify(
          buildPerformanceResponse({
            is_empty: true,
            departments: [],
            synthetic_historical: [],
            data_quality_warnings: [],
            summary: {
              data_provenance: 'LIVE_OPERATIONAL',
              total_intake: 0,
              active_backlog: 0,
              assigned_active_count: 0,
              unassigned_backlog: 0,
              resolved_only_count: 0,
              closed_count: 0,
              resolved_or_closed_count: 0,
              reopened_count: 0,
              resolution_rate_pct: null,
              median_resolution_hours: null,
              overdue_timestamp_count: 0,
              department_count: 0,
            },
          }),
        ),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    })

    render(<DepartmentPerformanceDashboard />)

    expect(await screen.findByText('Temporary error')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('No operational grievances in this scope')).toBeTruthy()
  })
})
