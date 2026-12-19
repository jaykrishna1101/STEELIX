import axe from 'axe-core'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import { AssignmentControlPanel } from './AssignmentControlPanel'

describe('O2 AssignmentControlPanel', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('loads department officers, submits assignment, and passes axe check', async () => {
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

    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            department_id: '00000000-0000-4000-8000-000000000301',
            directory_mode: 'department_directory',
            staff: [
              {
                user_id: '00000000-0000-4000-8000-000000000302',
                display_name: 'Officer Shinde',
                role: 'officer',
                department_id: '00000000-0000-4000-8000-000000000301',
                jurisdiction_id: null,
                jurisdiction_name: 'Nanded',
              },
            ],
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            assignment_id: '00000000-0000-4000-8000-000000000399',
            grievance_id: '00000000-0000-4000-8000-000000000311',
            tracking_ref: 'LS-2026-O21',
            department_id: '00000000-0000-4000-8000-000000000301',
            jurisdiction_id: null,
            assigned_officer_id: '00000000-0000-4000-8000-000000000302',
            canonical_status: 'ASSIGNED',
            assignment_reason: 'Taluka roster',
            effective_from: '2026-11-30T10:00:00Z',
          }),
          { status: 200 },
        ),
      )

    const { container } = render(
      <LocaleProvider isAuthenticated>
        <AssignmentControlPanel
          grievanceRefOrId="LS-2026-O21"
          departmentId="00000000-0000-4000-8000-000000000301"
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Assign officer' })).toBeTruthy()
    })

    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    expect(results.violations).toHaveLength(0)

    fireEvent.click(screen.getByRole('button', { name: 'Assign officer' }))
    await waitFor(() => {
      expect(screen.getByRole('status')).toBeTruthy()
    })
  })
})
