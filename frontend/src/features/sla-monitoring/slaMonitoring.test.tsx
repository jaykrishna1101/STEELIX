import axe from 'axe-core'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import { SlaBreakdownCard } from './SlaBreakdownCard'

describe('O5 SlaBreakdownCard', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('renders SLA calculation details and passes axe accessibility check', async () => {
    setAuthClientForTests({
      signInWithOtp: vi.fn(),
      getSession: vi.fn().mockResolvedValue({
        data: { session: { access_token: 'tok', user: { id: '1', email: 'o@gov.in' } } },
        error: null,
      }),
      signOut: vi.fn(),
      onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
      exchangeCodeForSession: vi.fn(),
      verifyOtp: vi.fn(),
    })

    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          grievance_id: '00000000-0000-4000-8000-000000000501',
          tracking_ref: 'LS-2026-SLA1',
          canonical_status: 'ASSIGNED',
          priority: 'CRITICAL',
          sla_days: 3,
          timezone: 'Asia/Kolkata',
          calendar_version: 'NANDED-2026',
          is_24x7_exempt: false,
          working_days: [1, 2, 3, 4, 5],
          holidays_skipped: ['2026-12-07'],
          non_working_days_skipped: 3,
          sla_due_at: '2026-12-09T10:00:00Z',
          critical_ack_due_at: '2026-12-04T14:00:00Z',
          sla_health: 'APPROACHING_DUE',
          remaining_hours: 12.5,
        }),
        { status: 200 },
      ),
    )

    const { container } = render(
      <LocaleProvider isAuthenticated>
        <SlaBreakdownCard grievanceRefOrId="LS-2026-SLA1" />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText(/NANDED-2026/)).toBeTruthy()
    })
    expect(screen.getByText('Approaching due')).toBeTruthy()

    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    expect(results.violations).toHaveLength(0)
  })
})
