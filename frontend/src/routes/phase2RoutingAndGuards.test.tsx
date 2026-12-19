import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AccessibilityProvider } from '../accessibility/AccessibilityContext'
import { useAccessibility } from '../accessibility/accessibilityContextState'
import { StatusPill } from '../components/StatusPill'
import { StatusBadge, STATUS_TONE_STYLES } from '../components/ui'
import { CitizenPortal } from '../features/citizen-portal/CitizenPortal'
import { CitizenRouteGuard } from '../features/citizen-portal/CitizenRouteGuard'
import { OfficerRouteGuard, SupervisorRouteGuard } from '../features/officer-portal/OfficerRouteGuard'
import { OfficerWorkQueuePage } from '../features/officer-portal/OfficerWorkQueuePage'
import { getAdminNavItems } from '../features/admin/adminNav'
import { LocaleProvider } from '../i18n/LocaleContext'
import { useLocale } from '../i18n/localeContextState'
import { PortalLayout } from '../layouts/PortalLayout'
import { PublicLayout } from '../layouts/PublicLayout'
import * as tourEngine from '../features/ai-support/tourEngine'
import { App } from '../App'
import { AdminOperationsPage } from '../features/admin/AdminOperationsPage'
import * as adminApi from '../services/adminApi'
import * as authService from '../services/authService'
import * as loksunoApi from '../services/loksunoApi'
import { RoleLookupError, resolveAuthenticatedPortalRole } from '../services/roleResolution'
import { ThemeProvider } from '../theme/ThemeContext'
import { useTheme } from '../theme/themeContextState'
import type { OfficerWorkQueueResponse } from '../types/officer'
import {
  getCanonicalPathForCitizenView,
  isAuthCallbackLocation,
  isRecoveryOrInviteCallbackLocation,
  mapAdminOpsTab,
  mapOfficerAiTab,
  mapOfficerAnalyticsTab,
  mapOfficerReviewTab,
  resolveCitizenRoute,
  resolveOfficerTrackingRef,
  validateSafeReturnPath,
} from './routeRegistry'

function setMatchMediaResult(matchesDesktop: boolean) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: query.includes('768px') ? matchesDesktop : false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  })
}

describe('Phase 2 Navigation, Route Compatibility, and Guard Boundaries', () => {
  afterEach(() => {
    cleanup()
    authService.setAuthClientForTests(null)
    vi.restoreAllMocks()
    window.localStorage.clear()
    window.sessionStorage.clear()
    window.history.replaceState({}, '', '/')
  })

  it('resolves legacy and canonical citizen routes and preserves tracking references', () => {
    expect(resolveCitizenRoute('/portal', '?view=new_grievance')).toMatchObject({
      view: 'new_grievance',
      canonicalPath: '/portal/report',
    })
    expect(resolveCitizenRoute('/portal/report', '')).toMatchObject({
      view: 'new_grievance',
      canonicalPath: '/portal/report',
    })
    expect(resolveCitizenRoute('/portal/grievances/LS-2026-9001', '')).toMatchObject({
      view: 'grievance_detail',
      trackingRef: 'LS-2026-9001',
      canonicalPath: '/portal/grievances/LS-2026-9001',
    })
    expect(resolveCitizenRoute('/portal', '?trackingRef=LS-2026-7777')).toMatchObject({
      view: 'grievance_detail',
      trackingRef: 'LS-2026-7777',
      canonicalPath: '/portal/grievances/LS-2026-7777',
    })
    expect(resolveCitizenRoute('/assistant/voice', '')).toMatchObject({
      view: 'assistant',
      voiceMode: true,
      canonicalPath: '/portal/assistant/voice',
    })
    expect(resolveCitizenRoute('/citizen/map', '')).toMatchObject({
      view: 'citizen_map',
      canonicalPath: '/portal/grievances?view=map',
    })
    expect(resolveCitizenRoute('/citizen/privacy', '')).toMatchObject({
      view: 'settings',
      settingsSection: 'privacy',
      canonicalPath: '/portal/settings?section=privacy',
    })
    expect(getCanonicalPathForCitizenView('grievance_detail', 'LS-2026-100')).toBe(
      '/portal/grievances/LS-2026-100',
    )
  })

  it('maps legacy officer & admin query params and trackingRef paths safely', () => {
    expect(resolveOfficerTrackingRef('/officer/grievances/LS-2026-OFF1', '')).toBe('LS-2026-OFF1')
    expect(resolveOfficerTrackingRef('/officer', '?trackingRef=LS-2026-OFF2')).toBe('LS-2026-OFF2')
    expect(resolveOfficerTrackingRef('/officer/audit', '?ref=LS-2026-OFF3')).toBe('LS-2026-OFF3')

    expect(mapOfficerReviewTab('sla')).toBe('escalations')
    expect(mapOfficerReviewTab('disputes')).toBe('closure_disputes')
    expect(mapOfficerAnalyticsTab('explore')).toBe('pivot')
    expect(mapOfficerAnalyticsTab('geography')).toBe('map')
    expect(mapOfficerAiTab('activity')).toBe('work_delegation')
    expect(mapAdminOpsTab('permissions')).toBe('access_p6')
    expect(mapAdminOpsTab('delivery')).toBe('outbox_i3')

    expect(getAdminNavItems('/admin/governance').find((i) => i.id === 'governance')?.active).toBe(true)
    expect(getAdminNavItems('/admin/departments').find((i) => i.id === 'departments')?.active).toBe(true)
  })

  it('rejects open redirects, callback loops, and cross-portal return destinations', () => {
    expect(validateSafeReturnPath('/portal/grievances/LS-2026-1', 'citizen')).toBe(
      '/portal/grievances/LS-2026-1',
    )
    expect(validateSafeReturnPath('https://evil.example/steal', 'citizen')).toBeNull()
    expect(validateSafeReturnPath('//evil.example/steal', 'citizen')).toBeNull()
    expect(validateSafeReturnPath('/\\evil.example', 'citizen')).toBeNull()
    expect(validateSafeReturnPath('/login', 'citizen')).toBeNull()
    expect(validateSafeReturnPath('/auth/callback', 'citizen')).toBeNull()
    expect(validateSafeReturnPath('/officer/grievances/LS-1', 'citizen')).toBeNull()
    expect(validateSafeReturnPath('/admin/operations', 'officer')).toBeNull()
    expect(validateSafeReturnPath('/officer/grievances/LS-1', 'admin')).toBeNull()
    expect(validateSafeReturnPath('/admin/operations', 'admin')).toBe('/admin/operations')
  })

  it('never interprets failed role lookups (500/network) as proof of citizen role', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Forbidden' }), { status: 403 }),
    )
    vi.spyOn(loksunoApi, 'checkIsActiveOfficer').mockRejectedValueOnce(
      new loksunoApi.LokSunoApiError(503, 'Service unavailable'),
    )
    authService.setAuthClientForTests({
      signInWithOtp: vi.fn(),
      getSession: vi.fn().mockResolvedValue({
        data: { session: { access_token: 'tok', user: { id: 'u-1', email: 'u@example.com' } } },
        error: null,
      }),
      signOut: vi.fn(),
      onAuthStateChange: vi.fn().mockReturnValue({
        data: { subscription: { unsubscribe: vi.fn() } },
      }),
      exchangeCodeForSession: vi.fn(),
      verifyOtp: vi.fn(),
    })

    await expect(resolveAuthenticatedPortalRole()).rejects.toBeInstanceOf(RoleLookupError)
  })

  it('blocks unauthenticated citizens at CitizenRouteGuard (BL-02)', async () => {
    window.history.replaceState({}, '', '/assistant/voice')
    vi.spyOn(authService, 'processAuthCallbackAndRestoreSession').mockResolvedValue({
      session: null,
      callbackOutcome: 'none',
    })
    vi.spyOn(authService, 'subscribeCitizenAuthState').mockReturnValue(() => {})

    render(
      <CitizenRouteGuard>
        <div>PRIVATE ASSISTANT CONTENT</div>
      </CitizenRouteGuard>,
    )

    await waitFor(() => {
      expect(
        screen.getByText(/Sign in required to access private citizen grievance tools/i),
      ).toBeInTheDocument()
    })
    expect(screen.queryByText('PRIVATE ASSISTANT CONTENT')).not.toBeInTheDocument()
  })

  it('blocks incomplete-profile citizens at CitizenRouteGuard (BL-02)', async () => {
    window.history.replaceState({}, '', '/citizen/map')
    authService.setAuthClientForTests({
      signInWithOtp: vi.fn(),
      getSession: vi.fn().mockResolvedValue({
        data: {
          session: {
            access_token: 'cit-tok-1',
            user: { id: 'cit-1', email: 'citizen@example.com' },
          },
        },
        error: null,
      }),
      signOut: vi.fn(),
      onAuthStateChange: vi.fn().mockReturnValue({
        data: { subscription: { unsubscribe: vi.fn() } },
      }),
      exchangeCodeForSession: vi.fn(),
      verifyOtp: vi.fn(),
    })
    vi.spyOn(authService, 'processAuthCallbackAndRestoreSession').mockResolvedValue({
      session: {
        email: 'citizen@example.com',
        userId: 'cit-1',
        accountRole: 'citizen',
        isAuthenticated: true,
        restoredFromStorage: false,
      },
      callbackOutcome: 'none',
    })
    vi.spyOn(authService, 'subscribeCitizenAuthState').mockReturnValue(() => {})
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Not admin' }), { status: 403 }),
    )
    vi.spyOn(loksunoApi, 'checkIsActiveOfficer').mockResolvedValue(false)
    vi.spyOn(loksunoApi, 'fetchMyProfile').mockResolvedValue({
      id: 'cit-1',
      email: 'citizen@example.com',
      display_name: null,
      preferred_language: 'en',
      profile_complete: false,
      account_role: 'citizen',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    })

    render(
      <CitizenRouteGuard>
        <div>PRIVATE ASSISTANT CONTENT</div>
      </CitizenRouteGuard>,
    )

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: /Complete Your Citizen Profile First/i }),
      ).toBeInTheDocument()
    })
    expect(screen.queryByText('PRIVATE ASSISTANT CONTENT')).not.toBeInTheDocument()
  })

  it('prevents non-supervisor officers from rendering SupervisorTeam content and distinguishes 503 errors', async () => {
    vi.spyOn(authService, 'processAuthCallbackAndRestoreSession').mockResolvedValue({
      session: {
        email: 'officer@example.com',
        userId: 'off-1',
        accountRole: 'citizen',
        isAuthenticated: true,
        restoredFromStorage: false,
      },
      callbackOutcome: 'none',
    })
    vi.spyOn(authService, 'subscribeCitizenAuthState').mockReturnValue(() => {})
    vi.spyOn(loksunoApi, 'fetchOfficerWorkQueue').mockResolvedValueOnce({
      actor_user_id: 'off-1',
      items: [],
      total_count: 0,
      limit: 1,
      offset: 0,
      has_more: false,
      permitted_departments: [],
      staff_roles: ['officer'],
    } as unknown as OfficerWorkQueueResponse)

    const guardRender = render(
      <OfficerRouteGuard>
        <SupervisorRouteGuard>
          <div>SUPERVISOR SECRET PANEL</div>
        </SupervisorRouteGuard>
      </OfficerRouteGuard>,
    )

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /Supervisor Access Required/i })).toBeInTheDocument()
    })
    expect(screen.queryByText('SUPERVISOR SECRET PANEL')).not.toBeInTheDocument()
    guardRender.unmount()

    vi.spyOn(loksunoApi, 'fetchOfficerWorkQueue').mockRejectedValueOnce(
      new loksunoApi.LokSunoApiError(503, 'Database unavailable'),
    )
    render(
      <OfficerRouteGuard>
        <div>OFFICER CONTENT</div>
      </OfficerRouteGuard>,
    )
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: /Officer Verification Unavailable/i }),
      ).toBeInTheDocument()
    })
    expect(screen.queryByText('Officer Access Denied')).not.toBeInTheDocument()
  })

  it('loads citizen grievance directly on /portal/grievances/:trackingRef refresh and supports Back/Forward', async () => {
    window.history.replaceState({}, '', '/portal/grievances/LS-2026-DIRECT1')
    vi.spyOn(authService, 'processAuthCallbackAndRestoreSession').mockResolvedValue({
      session: {
        email: 'citizen@example.com',
        userId: 'cit-2',
        accountRole: 'citizen',
        isAuthenticated: true,
        restoredFromStorage: false,
      },
      callbackOutcome: 'none',
    })
    vi.spyOn(authService, 'subscribeCitizenAuthState').mockReturnValue(() => {})
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Forbidden' }), { status: 403 }),
    )
    vi.spyOn(loksunoApi, 'checkIsActiveOfficer').mockResolvedValue(false)
    vi.spyOn(loksunoApi, 'fetchMyProfile').mockResolvedValue({
      id: 'cit-2',
      email: 'citizen@example.com',
      display_name: 'Meera Joshi',
      preferred_language: 'en',
      profile_complete: true,
      account_role: 'citizen',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    })
    vi.spyOn(loksunoApi, 'fetchMyGrievances').mockResolvedValue({
      counts: { total: 1, under_review: 1, in_progress: 0, resolved: 0, closed: 0 },
      items: [],
    })
    const fetchDetailSpy = vi.spyOn(loksunoApi, 'fetchGrievanceDetail').mockResolvedValue({
      id: 'g-2',
      tracking_ref: 'LS-2026-DIRECT1',
      title: 'Direct Refresh Case',
      description: 'Restored directly from URL trackingRef.',
      category_id: 'C003',
      category_name: 'Water Supply',
      subcategory: 'Leakage',
      department_name: 'Water Supply Department',
      taluka_name: 'Nanded',
      locality: 'Station Road',
      canonical_status: 'SUBMITTED',
      status_label: 'Submitted',
      priority: 'HIGH',
      is_sensitive: false,
      identity_hiding: false,
      sla_days: 3,
      sla_due_at: '2026-12-14T00:00:00Z',
      created_at: '2026-12-10T00:00:00Z',
      updated_at: '2026-12-10T00:00:00Z',
      status_history: [],
    })

    render(<CitizenPortal />)

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Direct Refresh Case' })).toBeInTheDocument()
    })
    expect(fetchDetailSpy).toHaveBeenCalledWith('LS-2026-DIRECT1')

    window.history.pushState({}, '', '/portal')
    fireEvent(window, new PopStateEvent('popstate'))
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /How can we help you\?/i })).toBeInTheDocument()
      expect(screen.getByText('Meera Joshi')).toBeInTheDocument()
    })
  })

  it('loads officer case directly from /officer/grievances/:trackingRef and handles denied refs gracefully', async () => {
    window.history.replaceState({}, '', '/officer/grievances/LS-2026-DENIED')
    vi.spyOn(authService, 'processAuthCallbackAndRestoreSession').mockResolvedValue({
      session: {
        email: 'officer@example.com',
        userId: 'off-2',
        accountRole: 'citizen',
        isAuthenticated: true,
        restoredFromStorage: false,
      },
      callbackOutcome: 'none',
    })
    vi.spyOn(authService, 'subscribeCitizenAuthState').mockReturnValue(() => {})
    vi.spyOn(loksunoApi, 'fetchOfficerWorkQueue').mockResolvedValue({
      actor_user_id: 'off-2',
      items: [],
      total_count: 0,
      limit: 20,
      offset: 0,
      has_more: false,
      permitted_departments: [],
      staff_roles: ['officer'],
      applied_filters: {} as OfficerWorkQueueResponse['applied_filters'],
      filter_options: { statuses: [], priorities: [], departments: [], categories: [], jurisdictions: [] },
    })
    vi.spyOn(loksunoApi, 'fetchOfficerGrievanceDetail').mockRejectedValue(
      new loksunoApi.LokSunoApiError(403, 'Outside officer jurisdiction scope.'),
    )

    render(<OfficerWorkQueuePage />)

    await waitFor(() => {
      expect(screen.getByText(/Unable to open grievance case/i)).toBeInTheDocument()
      expect(screen.getByText(/Outside officer jurisdiction scope\./i)).toBeInTheDocument()
    })
  })

  it('preserves AccessibilityProvider, ThemeProvider, and LocaleProvider state when nested providers mount', () => {
    function ConsumerCheck() {
      const a11y = useAccessibility()
      const theme = useTheme()
      const locale = useLocale()
      return (
        <div>
          <span data-testid="text-size">{a11y.preferences.textSize}</span>
          <span data-testid="appearance">{theme.theme}</span>
          <span data-testid="lang">{locale.nativeLanguage}</span>
          <button type="button" onClick={() => a11y.setTextSize('large')}>
            Large Text
          </button>
          <button type="button" onClick={() => theme.setPreference('graphite')}>
            Dark Theme
          </button>
          <button type="button" onClick={() => void locale.selectLanguage('mr')}>
            Marathi
          </button>
        </div>
      )
    }

    const { rerender } = render(
      <AccessibilityProvider>
        <ThemeProvider defaultSurface="citizen">
          <LocaleProvider>
            <AccessibilityProvider>
              <ThemeProvider defaultSurface="staff">
                <LocaleProvider>
                  <ConsumerCheck />
                </LocaleProvider>
              </ThemeProvider>
            </AccessibilityProvider>
          </LocaleProvider>
        </ThemeProvider>
      </AccessibilityProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Large Text' }))
    fireEvent.click(screen.getByRole('button', { name: 'Dark Theme' }))
    fireEvent.click(screen.getByRole('button', { name: 'Marathi' }))

    rerender(
      <AccessibilityProvider>
        <ThemeProvider defaultSurface="citizen">
          <LocaleProvider>
            <ConsumerCheck />
          </LocaleProvider>
        </ThemeProvider>
      </AccessibilityProvider>,
    )

    expect(screen.getByTestId('text-size')).toHaveTextContent('large')
    expect(screen.getByTestId('appearance')).toHaveTextContent('graphite')
    expect(screen.getByTestId('lang')).toHaveTextContent('mr')
  })

  it('renders single citizen navigation per viewport (desktop horizontal OR mobile bottom bar) and Auth header without nav', () => {
    setMatchMediaResult(true)
    const desktopRender = render(
      <AccessibilityProvider>
        <LocaleProvider>
          <PortalLayout activeRoute="dashboard">
            <div>Citizen Body</div>
          </PortalLayout>
        </LocaleProvider>
      </AccessibilityProvider>,
    )
    expect(screen.getAllByRole('navigation', { name: 'Citizen navigation' })).toHaveLength(1)
    desktopRender.unmount()

    setMatchMediaResult(false)
    const mobileRender = render(
      <AccessibilityProvider>
        <LocaleProvider>
          <PortalLayout activeRoute="dashboard">
            <div>Citizen Body</div>
          </PortalLayout>
        </LocaleProvider>
      </AccessibilityProvider>,
    )
    const mobileNavs = screen.getAllByRole('navigation', { name: 'Citizen navigation' })
    expect(mobileNavs).toHaveLength(1)
    expect(mobileNavs[0].className).toContain('fixed inset-x-0 bottom-0')
    mobileRender.unmount()

    render(
      <AccessibilityProvider>
        <LocaleProvider>
          <PublicLayout activePath="/register" variant="auth">
            <div>Auth Form</div>
          </PublicLayout>
        </LocaleProvider>
      </AccessibilityProvider>,
    )
    expect(
      within(screen.getByRole('banner')).queryByRole('link', { name: 'Services' }),
    ).not.toBeInTheDocument()
  })

  it('passes real unauthenticated session state (false) to Sahayak tour resume and detects callbacks safely', async () => {
    expect(isAuthCallbackLocation('/auth/callback', '?code=abc', '')).toBe(true)
    expect(isAuthCallbackLocation('/portal', '', '')).toBe(false)
    expect(isRecoveryOrInviteCallbackLocation('/auth/callback', '?type=invite', '')).toBe(true)
    expect(isRecoveryOrInviteCallbackLocation('/forgot-password', '', '')).toBe(true)

    window.history.replaceState({}, '', '/')
    vi.spyOn(authService, 'getCurrentCitizenSession').mockResolvedValue(null)
    vi.spyOn(authService, 'subscribeCitizenAuthState').mockReturnValue(() => {})
    const resumeSpy = vi.spyOn(tourEngine, 'resumePendingTour').mockResolvedValue(undefined)

    render(<App />)

    await waitFor(() => {
      expect(resumeSpy).toHaveBeenCalledWith(false)
    })
    expect(resumeSpy).not.toHaveBeenCalledWith(true)
  })

  it('prevents unassigned platform admins in AdminOperationsPage from navigating to /officer?trackingRef= (V-12)', async () => {
    vi.spyOn(adminApi, 'verifyAdminMe').mockResolvedValue({
      is_admin: true,
      user_id: 'adm-1',
      email: 'admin@nanded.gov.in',
    })
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          jobs: [
            {
              job_id: 'job-1',
              job_type: 'routing',
              status: 'failed',
              grievance_ref: 'LS-2026-V12',
              created_at: '2026-12-10T00:00:00Z',
            },
          ],
          splits: [],
        }),
        { status: 200 },
      ),
    )

    const navigateSpy = vi.spyOn(tourEngine, 'navigateSpa')
    render(<AdminOperationsPage />)

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { level: 1, name: /^Operations$/i }),
      ).toBeInTheDocument()
    })
    expect(navigateSpy).not.toHaveBeenCalledWith(expect.stringContaining('/officer'))
  })

  it('shares STATUS_TONE_STYLES cleanly between StatusBadge and StatusPill', () => {
    render(
      <>
        <StatusBadge tone="warning" label="Pending Badge" />
        <StatusPill canonicalStatus="NEEDS_CLARIFICATION" label="Pending Pill" />
      </>,
    )
    expect(STATUS_TONE_STYLES.warning).toContain('--ls-state-warning-bg')
    expect(screen.getByText('Pending Badge')).toBeInTheDocument()
    expect(screen.getByText('Pending Pill')).toBeInTheDocument()
  })
})
