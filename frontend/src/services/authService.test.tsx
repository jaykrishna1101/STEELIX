import { createClient } from '@supabase/supabase-js'
import { StrictMode } from 'react'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { App } from '../App'
import { CitizenAuthPanel } from '../components/CitizenAuthPanel'
import { LocaleProvider } from '../i18n/LocaleContext'
import { setAuthClientForTests, type MinimalAuthClient } from './authService'

function createMockAuthClient(overrides: Partial<MinimalAuthClient> = {}): MinimalAuthClient {
  return {
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    signOut: vi.fn().mockResolvedValue({ error: null }),
    onAuthStateChange: vi.fn().mockReturnValue({
      data: {
        subscription: {
          unsubscribe: vi.fn(),
        },
      },
    }),
    exchangeCodeForSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    ...overrides,
  }
}

describe('LokSuno Supabase Magic Link Auth (mocked client, no real emails sent)', () => {
  beforeEach(() => {
    window.history.replaceState({}, '', '/portal')
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    setAuthClientForTests(null)
    window.history.replaceState({}, '', '/portal')
  })

  it('sends passwordless Magic Link via signInWithOtp without privilege metadata and shows check-your-email screen', async () => {
    const signInWithOtp = vi
      .fn()
      .mockResolvedValue({ data: { user: null, session: null }, error: null })

    setAuthClientForTests(createMockAuthClient({ signInWithOtp }))
    render(
      <LocaleProvider>
        <CitizenAuthPanel
          isVerifyingCallback={false}
          callbackError={null}
          onClearAuthFeedback={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: '  Citizen.One@Example.com ' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Send Login Link/i }))

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /Check your email/i })).toBeInTheDocument()
    })

    expect(signInWithOtp).toHaveBeenCalledTimes(1)
    const callArg = signInWithOtp.mock.calls[0][0]
    expect(callArg).toEqual({
      email: 'citizen.one@example.com',
      options: {
        emailRedirectTo: `${window.location.origin}/auth/callback`,
        shouldCreateUser: true,
      },
    })
    expect(callArg.options).not.toHaveProperty('data')
    expect(screen.getByText('citizen.one@example.com')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Resend link in 60s/i })).toBeDisabled()
  })

  it('surfaces friendly rate-limit message on HTTP 429 response', async () => {
    const signInWithOtp = vi.fn().mockResolvedValue({
      data: { user: null, session: null },
      error: {
        message: 'For security purposes, you can only request this after 45 seconds.',
        status: 429,
        code: 'over_email_send_rate_limit',
      },
    })

    setAuthClientForTests(createMockAuthClient({ signInWithOtp }))
    render(
      <LocaleProvider>
        <CitizenAuthPanel
          isVerifyingCallback={false}
          callbackError={null}
          onClearAuthFeedback={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: 'citizen@example.com' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Send Login Link/i }))

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/wait about 45 seconds/i)
    })
  })

  it('completes /auth/callback PKCE exchange, scrubs URL, loads profile, and enters dashboard', async () => {
    window.history.replaceState({}, '', '/auth/callback?code=pkce-demo-code-123')
    let activeSession: { access_token: string; user: { id: string; email: string } } | null = null
    const exchangeCodeForSession = vi.fn().mockImplementation(() => {
      activeSession = {
        access_token: 'secret-jwt-must-never-render',
        user: {
          id: '00000000-0000-4000-8000-000000000101',
          email: 'asha.patil@example.com',
        },
      }
      return Promise.resolve({ data: { session: activeSession }, error: null })
    })
    const getSession = vi.fn().mockImplementation(() =>
      Promise.resolve({ data: { session: activeSession }, error: null }),
    )

    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.endsWith('/api/v1/me/profile')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: '00000000-0000-4000-8000-000000000101',
              email: 'asha.patil@example.com',
              display_name: 'Asha Patil',
              preferred_language: 'en',
              profile_complete: true,
              account_role: 'citizen',
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          ),
        )
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            counts: { total: 0, under_review: 0, in_progress: 0, resolved: 0, closed: 0 },
            items: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )
    })

    setAuthClientForTests(createMockAuthClient({ exchangeCodeForSession, getSession }))
    render(<App />)

    await waitFor(
      () => {
        expect(screen.getByRole('heading', { name: /How can we help you\?/i })).toBeInTheDocument()
        expect(screen.getByText('Asha Patil')).toBeInTheDocument()
      },
      { timeout: 4000 },
    )

    expect(exchangeCodeForSession).toHaveBeenCalledWith('pkce-demo-code-123')
    expect(window.location.pathname).toBe('/portal')
    expect(window.location.search).toBe('')
    expect(document.body.textContent).not.toContain('secret-jwt-must-never-render')
  })

  it('restores active session on refresh and blocks protected pages after sign-out', async () => {
    const signOut = vi.fn().mockResolvedValue({ error: null })
    setAuthClientForTests(
      createMockAuthClient({
        getSession: vi.fn().mockResolvedValue({
          data: {
            session: {
              access_token: 'secret-jwt-token',
              user: {
                id: '00000000-0000-4000-8000-000000000102',
                email: 'restored.citizen@example.com',
              },
            },
          },
          error: null,
        }),
        signOut,
      }),
    )

    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.endsWith('/api/v1/me/profile')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: '00000000-0000-4000-8000-000000000102',
              email: 'restored.citizen@example.com',
              display_name: 'Restored Citizen',
              preferred_language: 'en',
              profile_complete: true,
              account_role: 'citizen',
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          ),
        )
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            counts: { total: 0, under_review: 0, in_progress: 0, resolved: 0, closed: 0 },
            items: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )
    })

    render(<App />)

    await waitFor(
      () => {
        expect(screen.getByRole('heading', { name: /How can we help you\?/i })).toBeInTheDocument()
        expect(screen.getByText('Restored Citizen')).toBeInTheDocument()
      },
      { timeout: 4000 },
    )

    fireEvent.click(screen.getByRole('button', { name: 'User menu' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Sign Out' }))
    await waitFor(() => {
      expect(signOut).toHaveBeenCalledTimes(1)
      expect(screen.getByRole('button', { name: 'Sign In' })).toBeInTheDocument()
      expect(screen.queryByRole('navigation', { name: 'Citizen navigation' })).not.toBeInTheDocument()
    })
  })

  it('shows friendly expired/invalid link notice on failed callback and cleans URL', async () => {
    window.history.replaceState(
      {},
      '',
      '/auth/callback?error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired',
    )
    setAuthClientForTests(createMockAuthClient())
    render(<App />)

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/expired or has already been used/i)
    })

    expect(window.location.pathname).toBe('/portal')
    expect(window.location.search).toBe('')
  })

  it('deduplicates PKCE ?code= exchange under React StrictMode double-mount', async () => {
    window.history.replaceState({}, '', '/auth/callback?code=strict-mode-code-999')
    let activeSession: { access_token: string; user: { id: string; email: string } } | null = null
    const exchangeCodeForSession = vi.fn().mockImplementation(() => {
      activeSession = {
        access_token: 'secret-jwt-strict',
        user: {
          id: '00000000-0000-4000-8000-000000000103',
          email: 'strict.citizen@example.com',
        },
      }
      return Promise.resolve({ data: { session: activeSession }, error: null })
    })
    const getSession = vi.fn().mockImplementation(() =>
      Promise.resolve({ data: { session: activeSession }, error: null }),
    )

    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.endsWith('/api/v1/me/profile')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: '00000000-0000-4000-8000-000000000103',
              email: 'strict.citizen@example.com',
              display_name: 'Strict Mode Citizen',
              preferred_language: 'en',
              profile_complete: true,
              account_role: 'citizen',
            }),
            { status: 200 },
          ),
        )
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            counts: { total: 0, under_review: 0, in_progress: 0, resolved: 0, closed: 0 },
            items: [],
          }),
          { status: 200 },
        ),
      )
    })

    setAuthClientForTests(createMockAuthClient({ exchangeCodeForSession, getSession }))
    render(
      <StrictMode>
        <App />
      </StrictMode>,
    )

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /How can we help you\?/i })).toBeInTheDocument()
      expect(screen.getByText('Strict Mode Citizen')).toBeInTheDocument()
    })
    expect(exchangeCodeForSession).toHaveBeenCalledTimes(1)
  })

  it('explains browser/origin mismatch cleanly when PKCE code_verifier is missing', async () => {
    window.history.replaceState({}, '', '/auth/callback?code=mismatch-origin-code')
    const exchangeCodeForSession = vi.fn().mockResolvedValue({
      data: { session: null },
      error: {
        message: 'PKCE code verifier not found in storage.',
        code: 'pkce_code_verifier_not_found',
      },
    })

    setAuthClientForTests(createMockAuthClient({ exchangeCodeForSession }))
    render(<App />)

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/same browser and exact address/i)
    })
  })

  it('completes real @supabase/supabase-js PKCE verifier + token exchange once under React StrictMode', async () => {
    window.localStorage.clear()
    let tokenPostCount = 0

    const mockFetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/auth/v1/otp')) {
        return new Response(JSON.stringify({}), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (url.includes('/auth/v1/token?grant_type=pkce')) {
        tokenPostCount += 1
        const body = JSON.parse(String(init?.body ?? '{}')) as {
          auth_code?: string
          code_verifier?: string
        }
        expect(body.auth_code).toBe('real-pkce-code-777')
        expect(typeof body.code_verifier).toBe('string')
        expect((body.code_verifier ?? '').length).toBeGreaterThan(20)
        return new Response(
          JSON.stringify({
            access_token: 'real-supabase-access-jwt',
            token_type: 'bearer',
            expires_in: 3600,
            refresh_token: 'real-refresh-token',
            user: {
              id: '00000000-0000-4000-8000-000000000777',
              aud: 'authenticated',
              role: 'authenticated',
              email: 'real.pkce@example.com',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      if (url.endsWith('/api/v1/me/profile')) {
        return new Response(
          JSON.stringify({
            id: '00000000-0000-4000-8000-000000000777',
            email: 'real.pkce@example.com',
            display_name: 'PKCE Citizen',
            preferred_language: 'en',
            profile_complete: true,
            account_role: 'citizen',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      if (url.includes('/api/v1/grievances')) {
        return new Response(
          JSON.stringify({
            counts: { total: 0, under_review: 0, in_progress: 0, resolved: 0, closed: 0 },
            items: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      return new Response(JSON.stringify({}), { status: 200 })
    })

    vi.spyOn(globalThis, 'fetch').mockImplementation(mockFetch as typeof fetch)

    const realClient = createClient('https://mock-project.supabase.co', 'sb_publishable_mock', {
      auth: {
        flowType: 'pkce',
        autoRefreshToken: false,
        persistSession: true,
        detectSessionInUrl: false,
      },
      global: {
        fetch: mockFetch as typeof fetch,
      },
    })

    setAuthClientForTests(realClient.auth)
    const { error: otpError } = await realClient.auth.signInWithOtp({
      email: 'real.pkce@example.com',
      options: { emailRedirectTo: `${window.location.origin}/auth/callback` },
    })
    expect(otpError).toBeNull()

    window.history.replaceState({}, '', '/auth/callback?code=real-pkce-code-777')

    render(
      <StrictMode>
        <App />
      </StrictMode>,
    )

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /How can we help you\?/i })).toBeInTheDocument()
      expect(screen.getByText('PKCE Citizen')).toBeInTheDocument()
    })
    expect(tokenPostCount).toBe(1)
    expect(window.location.pathname).toBe('/portal')
    expect(window.location.search).toBe('')
  })

  it('routes Supabase invited officer links (type=invite) to Set New Password instead of signing in without password setup', async () => {
    const verifyOtp = vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'invite-access-jwt',
          refresh_token: 'invite-refresh-token',
          user: { id: 'officer-invited-1', email: 'new.officer@nanded.gov.in' },
        },
        user: { id: 'officer-invited-1', email: 'new.officer@nanded.gov.in' },
      },
      error: null,
    })

    setAuthClientForTests(createMockAuthClient({ verifyOtp }))
    window.history.replaceState({}, '', '/auth/callback?token_hash=invite-hash-99&type=invite')

    render(<App />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /Set New Password/i })).toBeInTheDocument()
    })
    expect(verifyOtp).toHaveBeenCalledWith({
      token_hash: 'invite-hash-99',
      type: 'invite',
    })
    expect(screen.getByLabelText(/^New password/i)).toBeInTheDocument()
  })
})
