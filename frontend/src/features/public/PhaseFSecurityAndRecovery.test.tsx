import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../../App'
import { protectPrivateContentRegions } from '../../i18n/googleTranslate'
import { setAuthClientForTests } from '../../services/authService'
import { featureAuthFetch } from '../sharedAuthFetch'
import { RetentionPolicyDashboard } from '../retention-policies/RetentionPolicyDashboard'
import type { RetentionPoliciesListResponse } from '../retention-policies/types'
import { ForgotPasswordPage } from './AuthPages'

describe('Phase F Security, Recovery, Honesty & Route Safety', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    window.localStorage.clear()
    window.history.replaceState({}, '', '/')
    vi.restoreAllMocks()
  })

  it('completes password recovery workflow via updateUser on recovery callback', async () => {
    const updateUser = vi.fn().mockResolvedValue({ data: { user: { id: 'u1' } }, error: null })
    setAuthClientForTests({
      signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
      getSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
      signOut: vi.fn().mockResolvedValue({ error: null }),
      onAuthStateChange: vi.fn().mockReturnValue({
        data: { subscription: { unsubscribe: vi.fn() } },
      }),
      exchangeCodeForSession: vi.fn().mockResolvedValue({
        data: { session: { user: { id: 'u-rec', email: 'rec@example.com' } } },
        error: null,
      }),
      verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
      updateUser,
    })

    window.history.replaceState({}, '', '/auth/callback?recovery=1&code=pkce-code-123')
    render(<ForgotPasswordPage />)

    const newPwd = await screen.findByLabelText(/^New password/i)
    const confirmPwd = screen.getByLabelText(/^Confirm new password/i)
    fireEvent.change(newPwd, { target: { value: 'StrongPassword123!' } })
    fireEvent.change(confirmPwd, { target: { value: 'StrongPassword123!' } })
    fireEvent.click(screen.getByRole('button', { name: /Update Password/i }))

    await waitFor(() => {
      expect(updateUser).toHaveBeenCalledWith({ password: 'StrongPassword123!' })
    })
    expect(await screen.findByText(/Your password has been updated/i)).toBeInTheDocument()
  })

  it('does not fabricate zero-UUID execution receipts when retention execution API fails', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('503 Service Unavailable'))
    const mockData: RetentionPoliciesListResponse = {
      active_holds_count: 1,
      policies: [
        {
          data_category: 'AUDIT_LOGS',
          retention_days: 3650,
          retention_years_approx: 10,
          action_on_expiry: 'IMMUTABLE_PRESERVE',
          is_active: true,
          legal_basis: 'Statutory',
        },
      ],
    }
    render(<RetentionPolicyDashboard initialData={mockData} />)
    fireEvent.click(screen.getByRole('button', { name: /execute archival/i }))

    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.queryByText(/00000000-0000-0000-0000-000000000000/)).not.toBeInTheDocument()
  })

  it('renders intentional 404 screen for unknown routes instead of landing fallback', async () => {
    window.history.replaceState({}, '', '/some-nonexistent-route-xyz')
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })

  it('ignores legacy loksuno_token in localStorage during featureAuthFetch', async () => {
    window.localStorage.setItem('loksuno_token', 'forged-legacy-token')
    setAuthClientForTests({
      signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
      getSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
      signOut: vi.fn().mockResolvedValue({ error: null }),
      onAuthStateChange: vi.fn().mockReturnValue({
        data: { subscription: { unsubscribe: vi.fn() } },
      }),
      exchangeCodeForSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
      verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    })
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(new Response('{}', { status: 401 }))

    await featureAuthFetch('/notifications/outbox')
    const headers = fetchSpy.mock.calls[0]?.[1]?.headers as Headers
    expect(headers.get('Authorization')).toBeNull()
  })

  it('tags private inputs and containers with notranslate privacy attributes', () => {
    const host = document.createElement('div')
    const input = document.createElement('textarea')
    const detail = document.createElement('p')
    detail.setAttribute('data-private-content', 'true')
    host.append(input, detail)
    protectPrivateContentRegions(host)
    expect(input.classList.contains('notranslate')).toBe(true)
    expect(input.getAttribute('translate')).toBe('no')
    expect(detail.classList.contains('notranslate')).toBe(true)
  })
})
