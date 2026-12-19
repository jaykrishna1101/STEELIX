import axe from 'axe-core'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import { StatusTransitionPanel } from './StatusTransitionPanel'

describe('O3 StatusTransitionPanel', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('loads allowed transitions, commits update, and passes axe check', async () => {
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

    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            grievance_id: '00000000-0000-4000-8000-000000000111',
            tracking_ref: 'LS-2026-O31',
            current_status: 'ASSIGNED',
            current_label: 'Assigned',
            version: 1,
            auto_resolution_allowed: true,
            allowed_transitions: [
              {
                to_status: 'IN_PROGRESS',
                label: 'In Progress',
                requires_reason: false,
                supervisor_only: false,
              },
            ],
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            grievance_id: '00000000-0000-4000-8000-000000000111',
            tracking_ref: 'LS-2026-O31',
            from_status: 'ASSIGNED',
            to_status: 'IN_PROGRESS',
            status_label: 'In Progress',
            version: 2,
            status_history_id: '00000000-0000-4000-8000-000000000222',
            resolved_at: null,
            closed_at: null,
            updated_at: '2026-11-30T10:00:00Z',
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            grievance_id: '00000000-0000-4000-8000-000000000111',
            tracking_ref: 'LS-2026-O31',
            current_status: 'IN_PROGRESS',
            current_label: 'In Progress',
            version: 2,
            auto_resolution_allowed: true,
            allowed_transitions: [],
          }),
          { status: 200 },
        ),
      )

    const { container } = render(
      <LocaleProvider isAuthenticated>
        <StatusTransitionPanel grievanceRefOrId="LS-2026-O31" />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Update status' })).toBeTruthy()
    })

    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    expect(results.violations).toHaveLength(0)

    fireEvent.click(screen.getByRole('button', { name: 'Update status' }))
    await waitFor(() => {
      expect(screen.getByRole('status')).toBeTruthy()
    })
    expect(fetchSpy).toHaveBeenCalledTimes(3)
  })
})
