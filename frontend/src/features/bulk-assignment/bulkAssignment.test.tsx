import axe from 'axe-core'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import { BulkAssignmentPanel } from './BulkAssignmentPanel'

describe('O9 BulkAssignmentPanel', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('previews batch eligibility, commits assignment, and passes axe check', async () => {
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
            assigned_officer_id: 'off-1',
            total_requested: 1,
            eligible_count: 1,
            ineligible_count: 0,
            items: [{ grievance_id: 'g-1', tracking_ref: 'LS-1', eligible: true, reason: 'Ready' }],
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            assigned_officer_id: 'off-1',
            total_requested: 1,
            assigned_count: 1,
            skipped_count: 0,
            failed_count: 0,
            items: [
              {
                grievance_id: 'g-1',
                tracking_ref: 'LS-1',
                outcome: 'assigned',
                assignment_id: 'a-1',
                message: 'Assigned (ASSIGNED)',
              },
            ],
          }),
          { status: 200 },
        ),
      )

    const { container } = render(
      <LocaleProvider isAuthenticated>
        <BulkAssignmentPanel
          candidates={[{ id: 'g-1', trackingRef: 'LS-1', title: 'Streetlight outage' }]}
          officers={[{ userId: 'off-1', label: 'Officer Kale' }]}
        />
      </LocaleProvider>,
    )

    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    expect(results.violations).toHaveLength(0)

    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.change(screen.getByLabelText('Batch assignment reason'), {
      target: { value: 'Morning ward roster' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Preview eligibility' }))

    await waitFor(() => {
      expect(screen.getByText(/1 eligible, 0 ineligible/)).toBeTruthy()
    })

    fireEvent.click(screen.getByRole('button', { name: 'Assign selected cases' }))
    await waitFor(() => {
      expect(screen.getByText(/1 assigned, 0 skipped, 0 failed/)).toBeTruthy()
    })
  })
})
