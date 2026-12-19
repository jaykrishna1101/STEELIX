import axe from 'axe-core'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import { OfficerDashboardShell } from './OfficerDashboardShell'

function mockAuthenticatedStaff() {
  setAuthClientForTests({
    signInWithOtp: vi.fn(),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-staff-token',
          user: { id: '00000000-0000-4000-8000-000000000901', email: 'officer@nanded.gov.in' },
        },
      },
      error: null,
    }),
    signOut: vi.fn(),
    onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
    exchangeCodeForSession: vi.fn(),
    verifyOtp: vi.fn(),
  })
}

describe('O1 OfficerDashboardShell', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('renders officer workspace context and assigned cases with zero axe violations', async () => {
    mockAuthenticatedStaff()
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.endsWith('/api/v1/officer/me')) {
        return new Response(
          JSON.stringify({
            user_id: '00000000-0000-4000-8000-000000000901',
            display_name: 'Officer Kulkarni',
            email: 'officer@nanded.gov.in',
            primary_role: 'officer',
            assignments: [
              {
                assignment_id: '00000000-0000-4000-8000-000000000902',
                role: 'officer',
                department_id: '00000000-0000-4000-8000-000000000903',
                department_code: 'WATER',
                department_name: 'Water Supply',
                jurisdiction_id: '00000000-0000-4000-8000-000000000904',
                jurisdiction_name: 'Nanded',
                is_active: true,
              },
            ],
            assigned_open_count: 2,
            assigned_overdue_count: 1,
          }),
          { status: 200 },
        )
      }
      return new Response(
        JSON.stringify({
          items: [
            {
              id: '00000000-0000-4000-8000-000000000905',
              tracking_ref: 'LS-2026-WTR100',
              title: 'Pipe burst near railway station',
              canonical_status: 'IN_PROGRESS',
              status_label: 'In Progress',
              priority: 'HIGH',
              category_name: 'Water Supply',
              department_id: '00000000-0000-4000-8000-000000000903',
              department_name: 'Water Supply',
              jurisdiction_id: '00000000-0000-4000-8000-000000000904',
              taluka_name: 'Nanded',
              locality: 'Station Road',
              is_sensitive: false,
              identity_hiding: false,
              sla_due_at: '2026-12-01T12:00:00Z',
              critical_ack_due_at: null,
              updated_at: '2026-11-30T10:00:00Z',
            },
          ],
          total: 1,
          limit: 25,
          offset: 0,
        }),
        { status: 200 },
      )
    })

    const { container } = render(
      <LocaleProvider isAuthenticated>
        <OfficerDashboardShell />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('LS-2026-WTR100')).toBeTruthy()
    })
    expect(screen.getByText(/Officer Kulkarni/)).toBeTruthy()

    const results = await axe.run(container, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations).toHaveLength(0)
  })

  it('shows forbidden alert when caller lacks active staff assignment', async () => {
    mockAuthenticatedStaff()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Active officer assignment required.' }), {
        status: 403,
      }),
    )

    render(
      <LocaleProvider isAuthenticated>
        <OfficerDashboardShell />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeTruthy()
    })
  })
})
