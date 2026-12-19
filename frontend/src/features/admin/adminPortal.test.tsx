import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AdminDashboardPage } from './AdminDashboardPage'
import { AdminLoginPage } from './AdminLoginPage'
import { CitizenLoginPage } from '../public/AuthPages'
import * as adminApi from '../../services/adminApi'
import * as authService from '../../services/authService'
import * as loksunoApi from '../../services/loksunoApi'
import { LokSunoApiError } from '../../services/loksunoApi'

vi.mock('../../services/adminApi')
vi.mock('../../services/authService')
vi.mock('../../services/loksunoApi', async (importOriginal) => {
  const mod = await importOriginal<typeof import('../../services/loksunoApi')>()
  return {
    ...mod,
    checkIsActiveOfficer: vi.fn(),
  }
})

describe('Admin Portal (/admin/login and /admin)', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('renders /admin/login with show/hide password and blocks non-admin users', async () => {
    vi.mocked(authService.signInWithEmailPassword).mockResolvedValue({
      session: {
        isAuthenticated: true,
        userId: 'u-1',
        email: 'citizen@example.com',
        accountRole: 'citizen',
        restoredFromStorage: false,
      },
    })
    vi.mocked(adminApi.verifyAdminMe).mockRejectedValue(
      new LokSunoApiError(403, 'Active platform administrator access required.'),
    )
    vi.mocked(authService.signOutCitizenSession).mockResolvedValue({ ok: true })

    render(<AdminLoginPage />)

    expect(screen.getByRole('heading', { name: /Admin Login/i })).toBeInTheDocument()
    const passwordInput = screen.getByLabelText(/Password/i) as HTMLInputElement
    expect(passwordInput.type).toBe('password')

    fireEvent.click(screen.getByRole('button', { name: /Show/i }))
    expect(passwordInput.type).toBe('text')

    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: 'citizen@example.com' } })
    fireEvent.change(passwordInput, { target: { value: 'some-password' } })
    fireEvent.click(screen.getByRole('button', { name: /Login/i }))

    await waitFor(() => {
      expect(
        screen.getByText(/does not have active platform administrator privileges/i),
      ).toBeInTheDocument()
    })
    expect(authService.signOutCitizenSession).toHaveBeenCalledTimes(1)
  })

  it('denies /admin to non-admin users (403)', async () => {
    vi.mocked(adminApi.verifyAdminMe).mockRejectedValue(
      new LokSunoApiError(403, 'Active platform administrator access required.'),
    )

    render(<AdminDashboardPage />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /Access Denied/i })).toBeInTheDocument()
    })
  })

  it('loads summary, filters users, and appoints an officer on /admin', async () => {
    vi.mocked(adminApi.verifyAdminMe).mockResolvedValue({
      is_admin: true,
      user_id: 'admin-1',
      email: 'greviance@gmail.com',
    })
    vi.mocked(adminApi.fetchAdminOptions).mockResolvedValue({
      departments: [{ id: 'd-1', source_department_id: 'DEPT-01', department_name: 'Water Supply' }],
      jurisdictions: [
        { id: 'j-1', jurisdiction_code: 'NANDED', name: 'Nanded', jurisdiction_level: 'TALUKA' },
      ],
    })
    vi.mocked(adminApi.fetchAdminSummary).mockResolvedValue({
      total_users: 4,
      total_officers: 1,
      active_officers: 1,
    })
    vi.mocked(adminApi.fetchAdminUsers).mockResolvedValue({
      items: [
        {
          user_id: 'u-2',
          display_name: 'Citizen One',
          email: 'citizen1@example.com',
          user_type: 'Citizen',
          department_id: null,
          department_name: null,
          jurisdiction_id: null,
          jurisdiction_name: null,
          status: 'Active',
          assignment_id: null,
          created_at: '2026-11-30T10:00:00Z',
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    })
    vi.mocked(adminApi.appointExistingOfficer).mockResolvedValue({
      assignment_id: 'a-1',
      user_id: 'u-2',
      email: null,
      role: 'officer',
      status: 'APPOINTED',
      message: 'Officer appointed successfully.',
    })

    render(<AdminDashboardPage />)

    await waitFor(() => {
      expect(screen.getByText('Citizen One')).toBeInTheDocument()
    })
    expect(screen.getByText('4')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '+ Add Officer' }))
    fireEvent.change(screen.getByLabelText(/Registered User/i), { target: { value: 'u-2' } })
    fireEvent.click(screen.getByRole('button', { name: /Confirm Appointment/i }))

    await waitFor(() => {
      expect(adminApi.appointExistingOfficer).toHaveBeenCalledWith({
        user_id: 'u-2',
        source_department_id: 'DEPT-01',
        jurisdiction_code: 'NANDED',
      })
    })
    expect(screen.getByText('Officer appointed successfully.')).toBeInTheDocument()
  })

  it('redirects authenticated active admins from /login back to /admin instead of /portal or /officer', async () => {
    vi.mocked(authService.processAuthCallbackAndRestoreSession).mockResolvedValue({
      session: {
        isAuthenticated: true,
        userId: 'admin-1',
        email: 'greviance@gmail.com',
        accountRole: 'citizen',
        restoredFromStorage: true,
      },
      callbackOutcome: 'none',
    })
    vi.mocked(authService.subscribeCitizenAuthState).mockReturnValue(vi.fn())
    vi.mocked(adminApi.verifyAdminMe).mockResolvedValue({
      is_admin: true,
      user_id: 'admin-1',
      email: 'greviance@gmail.com',
    })
    vi.mocked(loksunoApi.checkIsActiveOfficer).mockResolvedValue(false)

    const onRedirect = vi.fn()
    render(<CitizenLoginPage onRedirect={onRedirect} />)

    await waitFor(() => {
      expect(onRedirect).toHaveBeenCalledWith('/admin')
    })
  })
})
