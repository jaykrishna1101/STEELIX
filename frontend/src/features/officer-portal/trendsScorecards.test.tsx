import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setAuthClientForTests } from '../../services/authService'
import type { DepartmentScorecardsResponse, HistoricalTrendsResponse } from '../../types/officer'
import { DepartmentScorecardsPage } from './DepartmentScorecardsPage'
import { OfficerTrendsPage } from './OfficerTrendsPage'

function mockSignedInSupervisor() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-sup-token',
          user: { id: '00000000-0000-4000-8000-000000000099', email: 'sup@loksuno.in' },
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

function buildTrendsResponse(
  overrides: Partial<HistoricalTrendsResponse> = {},
): HistoricalTrendsResponse {
  return {
    generated_at: '2026-11-30T08:00:00Z',
    grain: 'month',
    data_source: 'LIVE_OPERATIONAL',
    can_compare_departments: true,
    suppression_threshold: 5,
    series: [
      {
        period_start: '2026-11-01',
        period_label: '2026-11',
        intake_count: 11,
        active_backlog_cohort: 3,
        resolved_only_count: 4,
        closed_count: 4,
        resolved_or_closed_count: 8,
        reopened_count: 1,
        resolution_rate_pct: 72.7,
        suppressed: false,
      },
    ],
    department_series: [],
    category_breakdown: [
      { category_id: 'C003', category_name: 'Water Supply', intake_count: 7, suppressed: false },
      { category_id: 'C004', category_name: 'Contaminated water', intake_count: null, suppressed: true },
    ],
    unavailable_metrics: [
      {
        metric_id: 'sla_compliance_rate_pct',
        label: 'Working-Day SLA Compliance',
        status: 'unavailable',
        value: null,
        reason: 'Pending O5 working-day SLA engine.',
        dependency: 'O5',
      },
    ],
    metric_definitions: [],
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
      ],
      categories: [],
      jurisdictions: [],
    },
    applied_filters: {
      grain: 'month',
      data_source: 'LIVE_OPERATIONAL',
      department_id: null,
      jurisdiction_id: null,
      category: null,
      priority: null,
      status: null,
      date_from: null,
      date_to: null,
    },
    is_empty: false,
    ...overrides,
  }
}

function buildScorecardsResponse(): DepartmentScorecardsResponse {
  return {
    generated_at: '2026-11-30T08:00:00Z',
    can_compare_departments: true,
    department_attribution: 'current_department_assignment',
    reporting_period_from: null,
    reporting_period_to: null,
    scorecards: [
      {
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_code: 'WATER',
        department_name: 'Water Supply Department',
        reporting_period_from: null,
        reporting_period_to: null,
        data_provenance: 'LIVE_OPERATIONAL',
        metrics: [
          {
            metric_id: 'total_intake',
            label: 'Total Grievances Received',
            definition: 'Submitted non-draft live grievances.',
            numerator: 'COUNT(*)',
            denominator: 'N/A',
            value: 9,
            unit: '',
            availability: 'live',
            unavailable_reason: null,
            data_provenance: 'LIVE_OPERATIONAL',
          },
          {
            metric_id: 'sla_compliance_rate_pct',
            label: 'Working-Day SLA Compliance (%)',
            definition: 'Working-day SLA compliance.',
            numerator: 'O5 compliant',
            denominator: 'O5 eligible',
            value: null,
            unit: '%',
            availability: 'unavailable',
            unavailable_reason: 'Pending O5 working-day SLA engine.',
            data_provenance: 'UNAVAILABLE',
          },
        ],
        data_quality: {
          missing_resolved_timestamp_count: 0,
          invalid_timestamp_count: 0,
          missing_jurisdiction_count: 0,
          reopened_count: 1,
          p90_sample_size: 5,
          warnings: [],
        },
      },
    ],
    unavailable_metrics: [],
    data_quality_warnings: [],
    filter_options: {
      statuses: ['SUBMITTED'],
      priorities: ['HIGH'],
      departments: [],
      categories: [],
      jurisdictions: [],
    },
    is_empty: false,
  }
}

describe('V7 Historical Trends & V8 Department Scorecards UI', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
  })

  it('renders V7 trends, grain switching, k=5 category suppression, and passes axe', async () => {
    mockSignedInSupervisor()
    const payload = buildTrendsResponse()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    })

    const { container } = render(<OfficerTrendsPage />)

    expect(await screen.findByText('Historical Trend Analysis')).toBeTruthy()
    expect(await screen.findByText('2026-11')).toBeTruthy()
    expect(screen.getByText('< 5 suppressed')).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Time grain'), { target: { value: 'week' } })
    await waitFor(() => {
      expect(fetchSpy.mock.calls.some(([u]) => String(u).includes('grain=week'))).toBe(true)
    })

    const axeResults = await axe.run(container)
    expect(axeResults.violations).toEqual([])
  })

  it('renders V8 department scorecards with metric definitions, unavailable O5 SLA, and passes axe', async () => {
    mockSignedInSupervisor()
    const payload = buildScorecardsResponse()
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    })

    const { container } = render(<DepartmentScorecardsPage />)

    expect(await screen.findByText('Department Scorecards')).toBeTruthy()
    expect(await screen.findByText('Water Supply Department')).toBeTruthy()
    expect(screen.getByText('Total Grievances Received')).toBeTruthy()
    expect(screen.getByText('Unavailable')).toBeTruthy()
    expect(screen.getByText('Pending O5 working-day SLA engine.')).toBeTruthy()

    const axeResults = await axe.run(container)
    expect(axeResults.violations).toEqual([])
  })
})
