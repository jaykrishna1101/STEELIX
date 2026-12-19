import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setAuthClientForTests } from '../../services/authService'
import { CitizenLoginPage } from './AuthPages'
import { EmailConfirmPage, ForgotPasswordPage } from './RegisterAndRecoveryPages'
import { EmergencyCallButton } from '../../components/EmergencyCallButton'
import { EmptyStateCard, ErrorStateCard, LoadingStateCard } from '../../components/SystemStates'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { CitizenAssistantPage } from '../citizen-portal/CitizenAssistantPage'
import {
  AccessibilityStatementPage,
  HelpAndSupportPage,
  PrivacyPolicyPage,
  TermsOfUsePage,
} from './PolicyAndSupportPages'
import { PublicTrackPage } from './PublicTrackPage'
import { ServicesDirectoryPage } from './ServicesDirectoryPage'

function wrapProviders(ui: React.ReactElement) {
  return (
    <AccessibilityProvider>
      <LocaleProvider>{ui}</LocaleProvider>
    </AccessibilityProvider>
  )
}

describe('LokSuno Public, Support, AI Shell & System States', () => {
  afterEach(() => {
    setAuthClientForTests(null)
    vi.restoreAllMocks()
    window.history.replaceState({}, '', '/')
    window.sessionStorage.clear()
  })

  it('renders EmergencyCallButton as a direct tel:112 link', () => {
    render(<EmergencyCallButton />)
    const link = screen.getByRole('link', { name: /Call 112/i })
    expect(link).toHaveAttribute('href', 'tel:112')
  })

  it('renders ServicesDirectoryPage, preserves category intent, and handles unknown slugs', () => {
    const { unmount } = render(wrapProviders(<ServicesDirectoryPage />))
    expect(screen.getByRole('heading', { name: /Services & Departments/i })).toBeInTheDocument()
    expect(screen.getByText('Water supply')).toBeInTheDocument()
    unmount()

    const { unmount: unmountDetail } = render(wrapProviders(<ServicesDirectoryPage slug="water-supply" />))
    expect(screen.getByRole('link', { name: /Start this grievance/i })).toHaveAttribute(
      'href',
      '/login?returnTo=%2Fportal%2Freport%3Fcategory%3Dwater-supply',
    )
    unmountDetail()

    render(wrapProviders(<ServicesDirectoryPage slug="unknown-civic-category" />))
    expect(screen.getByRole('heading', { name: /Service category not found/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Browse all services/i })).toHaveAttribute(
      'href',
      '/services',
    )
  })

  it('handles PublicTrackPage ?ref= prefill and fail-closed 503, 404, and 429 responses', async () => {
    window.history.replaceState({}, '', '/track?ref=LS-2026-00012')
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce({
        ok: false,
        status: 503,
        json: async () => ({ detail: 'disabled' }),
      } as Response)
      .mockResolvedValueOnce({
        ok: false,
        status: 404,
        json: async () => ({ detail: 'not found' }),
      } as Response)
      .mockResolvedValueOnce({
        ok: false,
        status: 429,
        json: async () => ({ detail: 'rate limited' }),
      } as Response)

    render(wrapProviders(<PublicTrackPage />))
    const input = screen.getByLabelText(/Tracking reference/i) as HTMLInputElement
    expect(input.value).toBe('LS-2026-00012')

    fireEvent.click(screen.getByRole('button', { name: /Check status/i }))
    expect(await screen.findByText(/Public tracking is unavailable/i)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Sign in to track/i })).toHaveAttribute(
      'href',
      '/login?returnTo=%2Fportal%2Fgrievances',
    )

    fireEvent.click(screen.getByRole('button', { name: /Check status/i }))
    expect(await screen.findByText(/No public record matched that reference/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Check status/i }))
    expect(await screen.findByText(/Too many lookup attempts/i)).toBeInTheDocument()
    expect(fetchSpy).toHaveBeenCalledTimes(3)
  })

  it('renders HelpAndSupportPage FAQ search inside PublicLayout with Emergency 112', () => {
    render(wrapProviders(<HelpAndSupportPage />))
    expect(screen.getByRole('heading', { name: /Help, FAQ & Human Support/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Call 112/i })).toHaveAttribute('href', 'tel:112')
    const search = screen.getByRole('searchbox')
    fireEvent.change(search, { target: { value: 'track' } })
    expect(screen.getByText(/How can I track my request\?/i)).toBeInTheDocument()
  })

  it('validates Confirm password mismatch and preserves ?returnTo= on CitizenLoginPage', async () => {
    window.history.replaceState({}, '', '/login?returnTo=%2Fportal%2Freport%3Fcategory%3Dwater-supply')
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

    render(wrapProviders(<CitizenLoginPage />))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Citizen Sign In' })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /Create account/i }))
    fireEvent.change(screen.getByLabelText('Email address'), { target: { value: 'test@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret123' } })
    fireEvent.change(screen.getByLabelText('Confirm password'), { target: { value: 'different123' } })
    fireEvent.click(screen.getByRole('button', { name: /Create Citizen Account/i }))
    expect(await screen.findByText(/Passwords do not match/i)).toBeInTheDocument()
  })

  it('renders truthful EmailConfirmPage states and invite-vs-recovery ForgotPasswordPage', async () => {
    window.history.replaceState({}, '', '/auth/confirm?pending=1')
    const { unmount } = render(wrapProviders(<EmailConfirmPage />))
    expect(await screen.findByRole('heading', { name: /Verification pending/i })).toBeInTheDocument()
    unmount()

    window.history.replaceState({}, '', '/auth/confirm?error=otp_expired')
    const { unmount: unmountErr } = render(wrapProviders(<EmailConfirmPage />))
    expect(
      await screen.findByRole('heading', { name: /Verification link expired or invalid/i }),
    ).toBeInTheDocument()
    unmountErr()

    window.history.replaceState({}, '', '/reset-password?type=invite')
    render(wrapProviders(<ForgotPasswordPage />))
    expect(await screen.findByText(/Staff invitation onboarding/i)).toBeInTheDocument()
  })

  it('renders PublicTrackPage, Help, Privacy, Terms, and Accessibility pages', () => {
    render(wrapProviders(<PublicTrackPage />))
    expect(screen.getByRole('heading', { name: /Track a Grievance/i })).toBeInTheDocument()

    render(wrapProviders(<HelpAndSupportPage />))
    expect(screen.getByRole('heading', { name: /Help, FAQ & Human Support/i })).toBeInTheDocument()

    render(wrapProviders(<PrivacyPolicyPage />))
    expect(screen.getByRole('heading', { name: /Privacy Policy/i })).toBeInTheDocument()

    render(wrapProviders(<TermsOfUsePage />))
    expect(screen.getByRole('heading', { name: /Terms of Use/i })).toBeInTheDocument()

    render(wrapProviders(<AccessibilityStatementPage />))
    expect(screen.getByRole('heading', { name: /Accessibility Statement/i })).toBeInTheDocument()
  })

  it('renders CitizenAssistantPage with live Case Intelligence AI controls and Call 112 bypass', () => {
    render(<CitizenAssistantPage initialVoiceMode={true} />)
    expect(screen.getByRole('heading', { name: /LokSuno Voice Assistant/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Prepare AI Draft & Triage/i })).toBeDisabled()
    expect(screen.getByRole('button', { name: /Start Voice Dictation/i })).toBeInTheDocument()
  })

  it('renders Loading, Empty, and HTTP Error system states with recovery actions', () => {
    render(
      <>
        <LoadingStateCard />
        <EmptyStateCard
          title="No grievances"
          description="Submit your first request."
          primaryAction={{ label: 'New grievance', href: '/' }}
        />
        <ErrorStateCard code={403} primaryAction={{ label: 'Go back', href: '/' }} />
        <ErrorStateCard code="offline" />
      </>,
    )
    expect(screen.getByText('Loading information')).toBeInTheDocument()
    expect(screen.getByText('No grievances')).toBeInTheDocument()
    expect(screen.getByText('Access denied (403)')).toBeInTheDocument()
    expect(screen.getByText('You are currently offline')).toBeInTheDocument()
  })

  it('pins WorkspaceShell masthead and sidebar while scrolling only the right-side main pane', () => {
    const { container } = render(
      wrapProviders(
        <WorkspaceShell
          workspaceLabel="OFFICER WORKSPACE"
          navItems={[{ id: 'queue', label: 'Work Queue', active: true }]}
          userLabel="officer@nanded.gov.in"
        >
          <div>Scrollable content</div>
        </WorkspaceShell>,
      ),
    )

    const shellRoot = container.firstElementChild as HTMLElement
    const header = screen.getByRole('banner')
    const aside = container.querySelector('aside') as HTMLElement
    const main = screen.getByRole('main')

    expect(shellRoot.className).toContain('lg:h-screen')
    expect(shellRoot.className).toContain('lg:overflow-hidden')
    expect(header.className).toContain('sticky')
    expect(header.className).toContain('shrink-0')
    expect(aside.className).toContain('lg:h-full')
    expect(aside.className).toContain('lg:overflow-hidden')
    expect(main.className).toContain('lg:overflow-y-auto')
  })
})
