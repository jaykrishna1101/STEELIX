import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setAuthClientForTests } from '../../services/authService'
import type { OfficerWorkloadCalendarResponse } from '../../types/officer'
import { OfficerWorkloadCalendar } from './OfficerWorkloadCalendar'

function mockSignedInOfficer() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-officer-token',
          user: {
            id: '00000000-0000-4000-8000-000000000201',
            email: 'officer.nanded@loksuno.in',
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

function buildCalendarResponse(
  overrides: Partial<OfficerWorkloadCalendarResponse> = {},
): OfficerWorkloadCalendarResponse {
  return {
    actor_user_id: '00000000-0000-4000-8000-000000000201',
    view: 'month',
    start_date: '2026-11-01',
    end_date: '2026-11-30',
    summary: {
      total_grievances_in_period: 2,
      total_events: 3,
      assigned_count: 1,
      unassigned_count: 1,
      critical_high_count: 2,
      upcoming_verified_deadlines: 0,
      overdue_verified_deadlines: 1,
      missing_sla_count: 1,
    },
    daily_summaries: [
      {
        date: '2026-11-05',
        total_events: 1,
        submission_count: 1,
        sla_due_count: 0,
        overdue_count: 0,
        critical_high_count: 1,
        unassigned_count: 0,
      },
      {
        date: '2026-11-10',
        total_events: 1,
        submission_count: 0,
        sla_due_count: 1,
        overdue_count: 1,
        critical_high_count: 1,
        unassigned_count: 0,
      },
      {
        date: '2026-11-16',
        total_events: 1,
        submission_count: 1,
        sla_due_count: 0,
        overdue_count: 0,
        critical_high_count: 1,
        unassigned_count: 1,
      },
    ],
    events: [
      {
        event_id: 'g1:SUBMISSION',
        event_type: 'SUBMISSION',
        event_date: '2026-11-05',
        event_timestamp: '2026-11-05T08:00:00Z',
        grievance_id: '00000000-0000-4000-8000-00000000e001',
        tracking_ref: 'LS-CAL-001',
        title: 'Water pipe leak Ward 1',
        category_id: 'C003',
        category_name: 'Water Supply',
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_name: 'Water Supply Department',
        jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
        jurisdiction_name: 'Nanded',
        priority: 'CRITICAL',
        canonical_status: 'IN_PROGRESS',
        status_label: 'In Progress',
        assignment_state: 'assigned_to_me',
        assigned_officer_key: 'off-abc1234567',
        assigned_officer_label: 'You (Assigned Officer)',
        sla_due_at: '2026-11-10T10:00:00Z',
        sla_status: 'overdue',
        is_overdue: true,
        is_sensitive: false,
      },
      {
        event_id: 'g1:SLA_DUE',
        event_type: 'SLA_DUE',
        event_date: '2026-11-10',
        event_timestamp: '2026-11-10T10:00:00Z',
        grievance_id: '00000000-0000-4000-8000-00000000e001',
        tracking_ref: 'LS-CAL-001',
        title: 'Water pipe leak Ward 1',
        category_id: 'C003',
        category_name: 'Water Supply',
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_name: 'Water Supply Department',
        jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
        jurisdiction_name: 'Nanded',
        priority: 'CRITICAL',
        canonical_status: 'IN_PROGRESS',
        status_label: 'In Progress',
        assignment_state: 'assigned_to_me',
        assigned_officer_key: 'off-abc1234567',
        assigned_officer_label: 'You (Assigned Officer)',
        sla_due_at: '2026-11-10T10:00:00Z',
        sla_status: 'overdue',
        is_overdue: true,
        is_sensitive: false,
      },
      {
        event_id: 'g2:SUBMISSION',
        event_type: 'SUBMISSION',
        event_date: '2026-11-16',
        event_timestamp: '2026-11-15T20:00:00Z',
        grievance_id: '00000000-0000-4000-8000-00000000e002',
        tracking_ref: 'LS-CAL-002',
        title: 'Unassigned water pressure issue',
        category_id: 'C003',
        category_name: 'Water Supply',
        department_id: '00000000-0000-4000-8000-00000000d001',
        department_name: 'Water Supply Department',
        jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
        jurisdiction_name: 'Nanded',
        priority: 'HIGH',
        canonical_status: 'SUBMITTED',
        status_label: 'Submitted',
        assignment_state: 'unassigned',
        assigned_officer_key: null,
        assigned_officer_label: 'Unassigned',
        sla_due_at: null,
        sla_status: 'unavailable',
        is_overdue: false,
        is_sensitive: false,
      },
    ],
    officer_filter_options: [
      {
        officer_key: 'off-abc1234567',
        display_label: 'You (Assigned Officer)',
        is_current_actor: true,
      },
    ],
    filter_options: {
      statuses: ['SUBMITTED', 'IN_PROGRESS', 'RESOLVED', 'CLOSED'],
      priorities: ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'],
      departments: [
        {
          department_id: '00000000-0000-4000-8000-00000000d001',
          department_code: 'WATER',
          department_name: 'Water Supply Department',
          role: 'officer',
          jurisdiction_id: '00000000-0000-4000-8000-00000000a001',
          jurisdiction_name: 'Nanded',
        },
      ],
      categories: [],
      jurisdictions: [],
    },
    applied_filters: {
      start_date: '2026-11-01',
      end_date: '2026-11-30',
      view: 'month',
      department_id: null,
      officer_id: null,
      officer_key: null,
      priority: null,
      status: null,
      jurisdiction_id: null,
      assigned_scope: 'all',
    },
    data_availability: {
      timezone: 'Asia/Kolkata',
      sla_engine_integrated: false,
      assignment_timestamps_available: false,
      sla_unavailable_reason:
        'Pending O5 working-day SLA engine. Unverified deadlines are unavailable.',
    },
    is_empty: false,
    ...overrides,
  }
}

describe('OfficerWorkloadCalendar (O16)', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
  })

  it('denies unauthorized accounts cleanly on 403', async () => {
    mockSignedInOfficer()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Forbidden' }), {
        status: 403,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    render(<OfficerWorkloadCalendar />)
    expect(await screen.findByRole('alert')).toBeTruthy()
  })

  it('switches between Month, Week, and Day views, preserves filters, inspects events, and passes axe', async () => {
    mockSignedInOfficer()
    const payload = buildCalendarResponse()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    })

    const { container } = render(<OfficerWorkloadCalendar />)

    expect(await screen.findByText('Officer Workload Calendar')).toBeTruthy()
    expect((await screen.findAllByText('LS-CAL-001')).length).toBeGreaterThan(0)
    expect(screen.getByText('LS-CAL-002')).toBeTruthy()

    // Apply priority filter
    fireEvent.change(screen.getByLabelText('Priority'), { target: { value: 'CRITICAL' } })
    await waitFor(() => {
      expect(fetchSpy.mock.calls.some(([url]) => String(url).includes('priority=CRITICAL'))).toBe(
        true,
      )
    })

    // Switch to Week view while preserving filter
    fireEvent.click(screen.getByRole('button', { name: 'Week' }))
    await waitFor(() => {
      expect(
        fetchSpy.mock.calls.some(
          ([url]) => String(url).includes('view=week') && String(url).includes('priority=CRITICAL'),
        ),
      ).toBe(true,
      )
    })

    // Switch to Day view by clicking day 10
    fireEvent.click(screen.getByRole('button', { name: 'Day' }))
    await waitFor(() => {
      expect(fetchSpy.mock.calls.some(([url]) => String(url).includes('view=day'))).toBe(true)
    })

    // Navigate previous/next
    fireEvent.click(screen.getByRole('button', { name: 'Previous' }))
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    fireEvent.click(screen.getByRole('button', { name: 'Today' }))

    const axeResults = await axe.run(container)
    expect(axeResults.violations).toEqual([])
  })

  it('renders empty state and recovers from API error on retry', async () => {
    mockSignedInOfficer()
    let attempt = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      attempt += 1
      if (attempt === 1) {
        return new Response(JSON.stringify({ detail: 'Calendar service unavailable' }), {
          status: 500,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response(
        JSON.stringify(
          buildCalendarResponse({
            is_empty: true,
            events: [],
            summary: {
              total_grievances_in_period: 0,
              total_events: 0,
              assigned_count: 0,
              unassigned_count: 0,
              critical_high_count: 0,
              upcoming_verified_deadlines: 0,
              overdue_verified_deadlines: 0,
              missing_sla_count: 0,
            },
          }),
        ),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    })

    render(<OfficerWorkloadCalendar />)
    expect(await screen.findByText('Calendar service unavailable')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No calendar events in this period')).toBeTruthy()
  })
})
