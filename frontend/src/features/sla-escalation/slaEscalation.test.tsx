import axe from 'axe-core'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import { SlaEscalationPanel } from './SlaEscalationPanel'

describe('O10 SlaEscalationPanel', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('lists SLA escalation items, triggers idempotent check, and passes axe check', async () => {
    setAuthClientForTests({
      signInWithOtp: vi.fn(),
      getSession: vi.fn().mockResolvedValue({
        data: { session: { access_token: 'tok', user: { id: '1', email: 's@gov.in' } } },
        error: null,
      }),
      signOut: vi.fn(),
      onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
      exchangeCodeForSession: vi.fn(),
      verifyOtp: vi.fn(),
    })

    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            evaluation_mode: 'persisted',
            total: 1,
            items: [
              {
                grievance_id: 'g-10',
                tracking_ref: 'LS-2026-ESC1',
                title: 'Major trunk leak',
                canonical_status: 'ASSIGNED',
                priority: 'CRITICAL',
                department_id: null,
                department_name: 'Water Supply',
                assigned_officer_id: null,
                sla_due_at: null,
                critical_ack_due_at: null,
                escalation_tier: 'L2_CRITICAL_ACK',
                trigger_kind: 'CRITICAL_ACK_BREACH',
                hours_remaining: -2,
                already_notified: false,
              },
            ],
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            evaluation_mode: 'persisted',
            evaluated_count: 1,
            newly_escalated_count: 1,
            duplicate_skipped_count: 0,
            items: [],
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            evaluation_mode: 'persisted',
            total: 1,
            items: [],
          }),
          { status: 200 },
        ),
      )

    const { container } = render(
      <LocaleProvider isAuthenticated>
        <SlaEscalationPanel />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('LS-2026-ESC1')).toBeTruthy()
    })

    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    expect(results.violations).toHaveLength(0)

    fireEvent.click(screen.getByRole('button', { name: 'Run escalation check' }))
    await waitFor(() => {
      expect(screen.getByRole('status')).toBeTruthy()
    })
  })
})
