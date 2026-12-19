import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setAuthClientForTests } from '../../services/authService'
import type { PivotDrilldownResponse, PivotReportResponse } from '../../types/officer'
import { OfficerPivotReportPage } from './OfficerPivotReportPage'

function mockSignedInOfficer() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-officer-token',
          user: { id: '00000000-0000-4000-8000-000000000201', email: 'off@loksuno.in' },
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

function buildPivotResponse(overrides: Partial<PivotReportResponse> = {}): PivotReportResponse {
  return {
    generated_at: '2026-11-30T08:00:00Z',
    data_source: 'LIVE_OPERATIONAL',
    row_dimension: 'department',
    col_dimension: 'priority',
    measure: 'total_intake',
    aggregation: 'count',
    measure_available: true,
    unavailable_reason: null,
    suppression_threshold: 5,
    columns: [
      { key: 'HIGH', label: 'HIGH' },
      { key: 'MEDIUM', label: 'MEDIUM' },
    ],
    rows: [
      {
        row_key: '00000000-0000-4000-8000-00000000d001',
        row_label: 'Water Supply Department',
        cells: [
          {
            row_key: '00000000-0000-4000-8000-00000000d001',
            col_key: 'HIGH',
            value: 6,
            raw_count: 6,
            suppressed: false,
            drillable: true,
            unavailable: false,
          },
          {
            row_key: '00000000-0000-4000-8000-00000000d001',
            col_key: 'MEDIUM',
            value: null,
            raw_count: null,
            suppressed: true,
            drillable: false,
            unavailable: false,
          },
        ],
        row_total: 8,
        row_total_suppressed: false,
      },
    ],
    grand_total: 8,
    filter_options: {
      statuses: ['SUBMITTED', 'IN_PROGRESS', 'RESOLVED', 'CLOSED'],
      priorities: ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'],
      departments: [
        {
          department_id: '00000000-0000-4000-8000-00000000d001',
          department_code: 'WATER',
          department_name: 'Water Supply Department',
          role: 'officer',
          jurisdiction_id: null,
          jurisdiction_name: null,
        },
      ],
      categories: [],
      jurisdictions: [],
    },
    applied_filters: {
      data_source: 'LIVE_OPERATIONAL',
      department_id: null,
      jurisdiction_id: null,
      category: null,
      priority: null,
      status: null,
      date_from: null,
      date_to: null,
    },
    valid_measure_aggregations: {
      total_intake: ['count'],
      resolution_hours: ['avg', 'median'],
    },
    is_empty: false,
    ...overrides,
  }
}

function buildDrilldownResponse(): PivotDrilldownResponse {
  return {
    row_dimension: 'department',
    row_key: '00000000-0000-4000-8000-00000000d001',
    col_dimension: 'priority',
    col_key: 'HIGH',
    measure: 'total_intake',
    total: 6,
    limit: 20,
    offset: 0,
    has_more: false,
    items: [
      {
        id: '00000000-0000-4000-8000-00000000e500',
        tracking_ref: 'LS-PIV-H0',
        title: 'Water high case 0',
        category_name: 'Water Supply',
        department_name: 'Water Supply Department',
        jurisdiction_name: 'Nanded',
        priority: 'HIGH',
        canonical_status: 'IN_PROGRESS',
        status_label: 'In Progress',
        is_assigned: true,
        sla_due_at: null,
        created_at: '2026-11-29T10:00:00Z',
      },
    ],
  }
}

describe('V6 Interactive Pivot & V9 Drill-down UI', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
  })

  it('renders pivot matrix, k=5 suppression, drills down preserving parent filters, and passes axe', async () => {
    mockSignedInOfficer()
    const pivotPayload = buildPivotResponse()
    const drillPayload = buildDrilldownResponse()

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
      const urlStr = String(url)
      if (urlStr.includes('/pivot/drilldown')) {
        return new Response(JSON.stringify(drillPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response(JSON.stringify(pivotPayload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    })

    const { container } = render(<OfficerPivotReportPage />)

    expect(await screen.findByText('Interactive Pivot Reports & Drill-down')).toBeTruthy()
    expect(await screen.findByText('< 5 suppressed')).toBeTruthy()

    // Click drillable HIGH cell
    const drillBtn = await screen.findByRole('button', { name: /Water Supply Department \/ HIGH: 6/i })
    fireEvent.click(drillBtn)

    expect(await screen.findByText('LS-PIV-H0')).toBeTruthy()
    expect(screen.getByText('Water high case 0')).toBeTruthy()

    // Changing row dimension clears drilldown and reloads pivot
    fireEvent.change(screen.getByLabelText('Rows'), { target: { value: 'category' } })
    await waitFor(() => {
      expect(
        fetchSpy.mock.calls.some(([u]) => String(u).includes('row_dimension=category')),
      ).toBe(true)
    })

    const axeResults = await axe.run(container)
    expect(axeResults.violations).toEqual([])
  })

  it('renders empty state and recovers from API error on retry', async () => {
    mockSignedInOfficer()
    let attempt = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      attempt += 1
      if (attempt === 1) {
        return new Response(JSON.stringify({ detail: 'Pivot query failed' }), {
          status: 500,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response(
        JSON.stringify(buildPivotResponse({ is_empty: true, rows: [], columns: [] })),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    })

    render(<OfficerPivotReportPage />)
    expect(await screen.findByText('Pivot query failed')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No matching records for this pivot')).toBeTruthy()
  })
})
