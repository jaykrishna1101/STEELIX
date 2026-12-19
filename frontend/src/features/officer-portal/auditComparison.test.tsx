import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setAuthClientForTests } from '../../services/authService'
import type { AuditComparisonResponse } from '../../types/officer'
import { AuditComparisonPanel } from './AuditComparisonPanel'

function mockSignedInStaff() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-officer-token',
          user: {
            id: '00000000-0000-4000-8000-000000000201',
            email: 'officer@loksuno.in',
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

function buildAuditResponse(
  overrides: Partial<AuditComparisonResponse> = {},
): AuditComparisonResponse {
  return {
    grievance_id: '00000000-0000-4000-8000-00000000f001',
    tracking_ref: 'LS-AUD-001',
    provider_status: 'available',
    unavailable_reason: null,
    events: [
      {
        event_id: 'evt-002',
        grievance_id: '00000000-0000-4000-8000-00000000f001',
        tracking_ref: 'LS-AUD-001',
        event_type: 'STATUS_TRANSITION',
        actor_key: 'off-abc1234567',
        actor_label: 'You (Staff)',
        actor_type: 'officer',
        occurred_at: '2026-11-12T10:00:00Z',
        change_reason: 'Field inspection started',
        source: 'p1_audit_stream',
        correlation_id: null,
        changed_fields: ['status', 'priority'],
        field_diffs: [
          {
            field_name: 'status',
            field_label: 'Canonical Status',
            before_value: 'SUBMITTED',
            after_value: 'IN_PROGRESS',
            change_kind: 'modified',
          },
          {
            field_name: 'priority',
            field_label: 'Priority',
            before_value: 'MEDIUM',
            after_value: 'HIGH',
            change_kind: 'modified',
          },
        ],
      },
      {
        event_id: 'evt-001',
        grievance_id: '00000000-0000-4000-8000-00000000f001',
        tracking_ref: 'LS-AUD-001',
        event_type: 'MODERATION_CORRECTION',
        actor_key: 'off-sup9999',
        actor_label: 'Supervisor SUP999',
        actor_type: 'supervisor',
        occurred_at: '2026-11-10T09:00:00Z',
        change_reason: 'Corrected category',
        source: 'p1_audit_stream',
        correlation_id: null,
        changed_fields: ['category_id'],
        field_diffs: [
          {
            field_name: 'category_id',
            field_label: 'Category',
            before_value: 'C001',
            after_value: 'C003',
            change_kind: 'modified',
          },
        ],
      },
    ],
    pagination: { limit: 20, offset: 0, total: 2, has_more: false },
    available_event_types: ['MODERATION_CORRECTION', 'STATUS_TRANSITION'],
    allowed_fields: {
      category_id: 'Category',
      priority: 'Priority',
      status: 'Canonical Status',
    },
    applied_filters: {
      event_type: null,
      actor_type: null,
      field_name: null,
      date_from: null,
      date_to: null,
    },
    malformed_event_count: 0,
    is_empty: false,
    ...overrides,
  }
}

describe('AuditComparisonPanel (P2)', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
  })

  it('shows unavailable state when P1 audit provider is not integrated', async () => {
    mockSignedInStaff()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify(
          buildAuditResponse({
            provider_status: 'unavailable',
            unavailable_reason: 'Immutable P1 audit provider not yet connected.',
            events: [],
            pagination: { limit: 20, offset: 0, total: 0, has_more: false },
            is_empty: true,
          }),
        ),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    render(<AuditComparisonPanel initialRefOrId="LS-AUD-001" />)

    expect(await screen.findByText('P1 immutable audit provider unavailable')).toBeTruthy()
    expect(screen.getByText('Immutable P1 audit provider not yet connected.')).toBeTruthy()
  })

  it('renders before/after diffs, toggles details, filters events, and passes axe audit', async () => {
    mockSignedInStaff()
    const payload = buildAuditResponse()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    })

    const { container } = render(<AuditComparisonPanel initialRefOrId="LS-AUD-001" />)

    expect((await screen.findAllByText('STATUS_TRANSITION')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('Canonical Status').length).toBeGreaterThan(0)
    expect(screen.getByText('SUBMITTED')).toBeTruthy()
    expect(screen.getByText('IN_PROGRESS')).toBeTruthy()
    expect(screen.getByText('Field inspection started')).toBeTruthy()

    // Expand second event
    fireEvent.click(screen.getByRole('button', { name: /Show changes \(1\)/i }))
    expect(await screen.findByText('C001')).toBeTruthy()
    expect(screen.getByText('C003')).toBeTruthy()

    // Filter by event_type
    fireEvent.change(screen.getByLabelText('Event type'), {
      target: { value: 'MODERATION_CORRECTION' },
    })
    await waitFor(() => {
      expect(
        fetchSpy.mock.calls.some(([url]) =>
          String(url).includes('event_type=MODERATION_CORRECTION'),
        ),
      ).toBe(true)
    })

    const axeResults = await axe.run(container)
    expect(axeResults.violations).toEqual([])
  })

  it('renders empty state and recovers from API error on retry', async () => {
    mockSignedInStaff()
    let attempt = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      attempt += 1
      if (attempt === 1) {
        return new Response(JSON.stringify({ detail: 'Audit error' }), {
          status: 500,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response(
        JSON.stringify(
          buildAuditResponse({
            events: [],
            pagination: { limit: 20, offset: 0, total: 0, has_more: false },
            is_empty: true,
          }),
        ),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    })

    render(<AuditComparisonPanel initialRefOrId="LS-AUD-001" />)
    expect(await screen.findByText('Audit error')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No matching audit events')).toBeTruthy()
  })
})
