import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as authService from '../../services/authService'
import * as loksunoApi from '../../services/loksunoApi'
import type { OfficerWorkQueueResponse } from '../../types/officer'
import { OfficerRouteGuard } from './OfficerRouteGuard'

describe('OfficerRouteGuard security boundary', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('blocks normal citizen accounts (403) without rendering any officer workspace content', async () => {
    vi.spyOn(authService, 'processAuthCallbackAndRestoreSession').mockResolvedValue({
      session: {
        email: 'citizen@example.com',
        userId: '11111111-1111-1111-1111-111111111111',
        accountRole: 'citizen',
        isAuthenticated: true,
        restoredFromStorage: false,
      },
      callbackOutcome: 'none',
    })
    vi.spyOn(authService, 'subscribeCitizenAuthState').mockReturnValue(() => {})
    vi.spyOn(loksunoApi, 'fetchOfficerWorkQueue').mockRejectedValue(
      new loksunoApi.LokSunoApiError(403, 'Forbidden'),
    )

    render(
      <OfficerRouteGuard>
        <div>SECRET OFFICER WORKSPACE CONTENT</div>
      </OfficerRouteGuard>,
    )

    await waitFor(() => {
      expect(screen.getByText('Officer Access Denied')).toBeInTheDocument()
    })
    expect(screen.queryByText('SECRET OFFICER WORKSPACE CONTENT')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Return to Citizen Portal' })).toHaveAttribute(
      'href',
      '/',
    )
  })

  it('renders officer workspace content only when backend verifies officer role (200)', async () => {
    vi.spyOn(authService, 'processAuthCallbackAndRestoreSession').mockResolvedValue({
      session: {
        email: 'officer@example.com',
        userId: '22222222-2222-2222-2222-222222222222',
        accountRole: 'citizen',
        isAuthenticated: true,
        restoredFromStorage: false,
      },
      callbackOutcome: 'none',
    })
    vi.spyOn(authService, 'subscribeCitizenAuthState').mockReturnValue(() => {})
    vi.spyOn(loksunoApi, 'fetchOfficerWorkQueue').mockResolvedValue({
      actor_user_id: '22222222-2222-2222-2222-222222222222',
      items: [],
      total_count: 0,
      limit: 1,
      offset: 0,
      has_more: false,
      permitted_departments: [],
      staff_roles: ['DEPT_OFFICER'],
    } as unknown as OfficerWorkQueueResponse)

    render(
      <OfficerRouteGuard>
        <div>OFFICER WORKSPACE CONTENT</div>
      </OfficerRouteGuard>,
    )

    await waitFor(() => {
      expect(screen.getByText('OFFICER WORKSPACE CONTENT')).toBeInTheDocument()
    })
  })
})
