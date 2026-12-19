import { Component, type ErrorInfo, type ReactNode, Suspense, lazy, useEffect, useState } from 'react'
import { AccessibilityProvider } from './accessibility/AccessibilityContext'
import { CitizenRouteGuard } from './features/citizen-portal/CitizenRouteGuard'
import { OfficerRouteGuard, SupervisorRouteGuard } from './features/officer-portal/OfficerRouteGuard'
import { getOfficerNavItems } from './features/officer-portal/officerNav'
import { navigateSpa, resumePendingTour, startApprovedTour } from './features/ai-support/tourEngine'
import { LocaleProvider } from './i18n/LocaleContext'
import {
  CITIZEN_LEGACY_VIEW_KEYS,
  isAuthCallbackLocation,
  isRecoveryOrInviteCallbackLocation,
  mapAdminOpsTab,
  mapOfficerAnalyticsTab,
  mapOfficerReviewTab,
  resolveOfficerTrackingRef,
  splitPathAndQuery,
} from './routes/routeRegistry'
import { getCurrentCitizenSession, subscribeCitizenAuthState } from './services/authService'
import { ThemeProvider } from './theme/ThemeContext'

const OfficerInboxPage = lazy(() =>
  import('./features/officer-portal/OfficerInboxPage').then((m) => ({
    default: m.OfficerInboxPage,
  })),
)
const OfficerTeamPage = lazy(() =>
  import('./features/officer-portal/OfficerTeamPage').then((m) => ({
    default: m.OfficerTeamPage,
  })),
)
const AdminOperationsPage = lazy(() =>
  import('./features/admin/AdminOperationsPage').then((m) => ({ default: m.AdminOperationsPage })),
)
const AdminPeoplePage = lazy(() =>
  import('./features/admin/AdminPeoplePage').then((m) => ({ default: m.AdminPeoplePage })),
)
const AdminGovernancePage = lazy(() =>
  import('./features/admin/AdminGovernancePage').then((m) => ({ default: m.AdminGovernancePage })),
)
const AdminSettingsPage = lazy(() =>
  import('./features/admin/AdminSettingsPage').then((m) => ({ default: m.AdminSettingsPage })),
)
const AdminDepartmentsPage = lazy(() =>
  import('./features/department-ai/AdminDepartmentsPage').then((m) => ({
    default: m.AdminDepartmentsPage,
  })),
)
const AdminAiEmployeesPage = lazy(() =>
  import('./features/department-ai/AdminAiEmployeesPage').then((m) => ({
    default: m.AdminAiEmployeesPage,
  })),
)
const OfficerAiCapabilitiesPage = lazy(() =>
  import('./features/department-ai/OfficerAiCapabilitiesPage').then((m) => ({
    default: m.OfficerAiCapabilitiesPage,
  })),
)
const AdminLoginPage = lazy(() =>
  import('./features/admin/AdminLoginPage').then((m) => ({ default: m.AdminLoginPage })),
)
const CitizenSupportCompanion = lazy(() =>
  import('./features/ai-support/CitizenSupportCompanion').then((m) => ({
    default: m.CitizenSupportCompanion,
  })),
)
const CitizenAssistantPage = lazy(() =>
  import('./features/citizen-portal/CitizenAssistantPage').then((m) => ({
    default: m.CitizenAssistantPage,
  })),
)
const CitizenMapPage = lazy(() =>
  import('./features/citizen-portal/CitizenMapPage').then((m) => ({ default: m.CitizenMapPage })),
)
const CitizenPortal = lazy(() =>
  import('./features/citizen-portal/CitizenPortal').then((m) => ({ default: m.CitizenPortal })),
)
const CitizenSettingsPage = lazy(() =>
  import('./features/citizen-portal/CitizenSettingsPage').then((m) => ({
    default: m.CitizenSettingsPage,
  })),
)
const AuditComparisonPanel = lazy(() =>
  import('./features/officer-portal/AuditComparisonPanel').then((m) => ({
    default: m.AuditComparisonPanel,
  })),
)
const OfficerAnalyticsHubPage = lazy(() =>
  import('./features/officer-portal/OfficerAnalyticsHubPage').then((m) => ({
    default: m.OfficerAnalyticsHubPage,
  })),
)
const OfficerPriorityQueuePage = lazy(() =>
  import('./features/officer-portal/OfficerPriorityQueuePage').then((m) => ({
    default: m.OfficerPriorityQueuePage,
  })),
)
const OfficerProfileSettingsPage = lazy(() =>
  import('./features/officer-portal/OfficerProfileSettingsPage').then((m) => ({
    default: m.OfficerProfileSettingsPage,
  })),
)
const OfficerWorkQueuePage = lazy(() =>
  import('./features/officer-portal/OfficerWorkQueuePage').then((m) => ({
    default: m.OfficerWorkQueuePage,
  })),
)
const OfficerWorkloadCalendar = lazy(() =>
  import('./features/officer-portal/OfficerWorkloadCalendar').then((m) => ({
    default: m.OfficerWorkloadCalendar,
  })),
)
const CitizenLoginPage = lazy(() =>
  import('./features/public/AuthPages').then((m) => ({ default: m.CitizenLoginPage })),
)
const CitizenRegisterPage = lazy(() =>
  import('./features/public/AuthPages').then((m) => ({ default: m.CitizenRegisterPage })),
)
const EmailConfirmPage = lazy(() =>
  import('./features/public/AuthPages').then((m) => ({ default: m.EmailConfirmPage })),
)
const ForgotPasswordPage = lazy(() =>
  import('./features/public/AuthPages').then((m) => ({ default: m.ForgotPasswordPage })),
)
const AccessibilityStatementPage = lazy(() =>
  import('./features/public/PolicyAndSupportPages').then((m) => ({
    default: m.AccessibilityStatementPage,
  })),
)
const HelpAndSupportPage = lazy(() =>
  import('./features/public/PolicyAndSupportPages').then((m) => ({
    default: m.HelpAndSupportPage,
  })),
)
const PrivacyPolicyPage = lazy(() =>
  import('./features/public/PolicyAndSupportPages').then((m) => ({
    default: m.PrivacyPolicyPage,
  })),
)
const TermsOfUsePage = lazy(() =>
  import('./features/public/PolicyAndSupportPages').then((m) => ({ default: m.TermsOfUsePage })),
)
const PublicTrackPage = lazy(() =>
  import('./features/public/PublicTrackPage').then((m) => ({ default: m.PublicTrackPage })),
)
const HaldenLandingPage = lazy(() =>
  import('./features/public/HaldenLandingPage').then((m) => ({ default: m.HaldenLandingPage })),
)
const ServicesDirectoryPage = lazy(() =>
  import('./features/public/ServicesDirectoryPage').then((m) => ({
    default: m.ServicesDirectoryPage,
  })),
)

const RouteLoadingFallback = () => {
  const path = typeof window !== 'undefined' ? window.location.pathname : '/'
  const isOfficer =
    path.startsWith('/officer') && path !== '/officer/profile' && path !== '/officer/settings'
  const isAssistant = path.startsWith('/assistant')
  const isMap = path.startsWith('/citizen/map')
  const officerNavItems = isOfficer ? getOfficerNavItems(path) : []
  return (
    <div
      role="status"
      aria-live="polite"
      aria-label="Loading page"
      className="min-h-screen bg-[var(--ls-canvas)] text-[var(--ls-ink)]"
    >
      <header className="relative z-30 border-b border-[var(--ls-divider)] bg-[var(--ls-surface)]">
        <div className="flex min-h-14 items-center justify-between px-4 py-2 sm:px-6">
          <span className="ls-serif text-xl font-semibold text-[var(--ls-brand)]">LokSuno</span>
        </div>
      </header>
      <div className="flex min-h-[calc(100vh-3.6rem)]">
        <aside className="hidden w-60 shrink-0 border-r border-[var(--ls-divider)] bg-[var(--ls-surface-subtle)] px-3 py-4 lg:block">
          <div className="space-y-4">
            <div className="border-b border-[var(--ls-divider)] px-2 pb-2.5">
              <p className="text-xs font-semibold text-[var(--ls-ink)]">
                {isOfficer ? 'OFFICER WORKSPACE' : 'CITIZEN WORKSPACE'}
              </p>
              <p className="mt-0.5 text-[11px] text-[var(--ls-muted)]">
                Nanded Municipal Corporation
              </p>
            </div>
            {isOfficer ? (
              <nav className="space-y-1 text-sm font-medium">
                {officerNavItems.map((item) => (
                  <div
                    key={item.id}
                    className={`rounded-[var(--ls-radius-control)] border-l-[3px] px-3 py-2 ${
                      item.active
                        ? 'border-[var(--ls-brand)] bg-[var(--ls-selected)] font-semibold text-[var(--ls-ink)]'
                        : 'border-transparent text-[var(--ls-ink-secondary)]'
                    }`}
                  >
                    {item.label}
                  </div>
                ))}
              </nav>
            ) : (
              <>
                <nav className="space-y-1 text-sm font-medium">
                  <div className="rounded-[var(--ls-radius-control)] px-3 py-2 text-[var(--ls-ink-secondary)]">Home</div>
                  <div className="rounded-[var(--ls-radius-control)] px-3 py-2 text-[var(--ls-ink-secondary)]">Report an issue</div>
                  <div className="rounded-[var(--ls-radius-control)] px-3 py-2 text-[var(--ls-ink-secondary)]">My grievances</div>
                </nav>
                <div className="space-y-1 border-t border-[var(--ls-divider)] pt-3 text-sm font-medium">
                  <div
                    className={`rounded-[var(--ls-radius-control)] border-l-[3px] px-3 py-2 ${
                      isAssistant
                        ? 'border-[var(--ls-brand)] bg-[var(--ls-selected)] font-semibold text-[var(--ls-ink)]'
                        : 'border-transparent text-[var(--ls-ink-secondary)]'
                    }`}
                  >
                    AI Assistant
                  </div>
                  <div
                    className={`rounded-[var(--ls-radius-control)] border-l-[3px] px-3 py-2 ${
                      isMap
                        ? 'border-[var(--ls-brand)] bg-[var(--ls-selected)] font-semibold text-[var(--ls-ink)]'
                        : 'border-transparent text-[var(--ls-ink-secondary)]'
                    }`}
                  >
                    Map View
                  </div>
                </div>
              </>
            )}
          </div>
        </aside>
        <main className="ls-workspace-pattern-bg min-w-0 flex-1 px-4 py-5 sm:px-6 lg:px-8">
          <div className="motion-safe:animate-pulse mx-auto max-w-[1360px] space-y-6">
            <div className="h-24 space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6">
              <div className="h-3 w-28 rounded bg-[var(--ls-hover)]" />
              <div className="h-6 w-56 rounded bg-[var(--ls-hover)]" />
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {[0, 1, 2, 3].map((i) => (
                <div
                  key={i}
                  className="h-28 space-y-3 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-5"
                >
                  <div className="h-3 w-24 rounded bg-[var(--ls-hover)]" />
                  <div className="h-7 w-16 rounded bg-[var(--ls-selected)]" />
                </div>
              ))}
            </div>
            <div className="h-64 space-y-4 rounded-[var(--ls-radius-panel)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6">
              <div className="h-5 w-48 rounded bg-[var(--ls-hover)]" />
              <div className="h-4 w-full rounded bg-[var(--ls-hover)]" />
              <div className="h-4 w-5/6 rounded bg-[var(--ls-hover)]" />
            </div>
          </div>
        </main>
      </div>
      <span className="sr-only">Loading...</span>
    </div>
  )
}

export function App() {
  const [locationUrl, setLocationUrl] = useState(() =>
    typeof window !== 'undefined' ? `${window.location.pathname}${window.location.search}` : '/',
  )

  useEffect(() => {
    if (typeof window === 'undefined') return
    const syncLocation = () => {
      setLocationUrl(`${window.location.pathname}${window.location.search}`)
    }
    const handleInternalLinkClick = (ev: MouseEvent) => {
      if (
        ev.defaultPrevented ||
        ev.button !== 0 ||
        ev.metaKey ||
        ev.ctrlKey ||
        ev.shiftKey ||
        ev.altKey
      ) {
        return
      }
      const target = ev.target as HTMLElement | null
      const anchor = target?.closest('a[href]') as HTMLAnchorElement | null
      if (!anchor) return
      if (anchor.target && anchor.target !== '_self') return
      if (anchor.hasAttribute('download')) return
      const hrefAttr = anchor.getAttribute('href')
      if (!hrefAttr || hrefAttr.startsWith('#') || hrefAttr.startsWith('mailto:') || hrefAttr.startsWith('tel:')) {
        return
      }
      try {
        const parsed = new URL(anchor.href, window.location.origin)
        if (parsed.origin !== window.location.origin) return
        if (parsed.pathname.startsWith('/api/')) return
        ev.preventDefault()
        navigateSpa(`${parsed.pathname}${parsed.search}${parsed.hash}`)
      } catch {
        // Allow browser default for malformed URLs
      }
    }
    window.addEventListener('popstate', syncLocation)
    document.addEventListener('click', handleInternalLinkClick)
    return () => {
      window.removeEventListener('popstate', syncLocation)
      document.removeEventListener('click', handleInternalLinkClick)
    }
  }, [])

  const [isAuthenticated, setIsAuthenticated] = useState(false)

  useEffect(() => {
    let active = true
    void getCurrentCitizenSession().then((session) => {
      if (active) {
        setIsAuthenticated(Boolean(session?.isAuthenticated))
      }
    })
    const unsubscribe = subscribeCitizenAuthState((session) => {
      if (active) {
        setIsAuthenticated(Boolean(session?.isAuthenticated))
      }
    })
    return () => {
      active = false
      unsubscribe()
    }
  }, [])

  const { pathname: rawPathname, search } = splitPathAndQuery(locationUrl)
  const pathname =
    rawPathname.length > 1 && rawPathname.endsWith('/')
      ? rawPathname.slice(0, -1)
      : rawPathname || '/'
  const hash = typeof window !== 'undefined' ? window.location.hash : ''
  const searchParams = new URLSearchParams(search)

  const rawCitizenView = (searchParams.get('view') ?? '').trim().toLowerCase()
  const hasInlineSahayakSurface =
    (pathname === '/portal' &&
      (!rawCitizenView || rawCitizenView === 'dashboard' || rawCitizenView === 'assistant')) ||
    pathname.startsWith('/assistant') ||
    pathname.startsWith('/portal/assistant')

  const isAuthUtilityRoute =
    pathname.startsWith('/login') ||
    pathname.startsWith('/register') ||
    pathname.startsWith('/forgot-password') ||
    pathname.startsWith('/reset-password') ||
    pathname.startsWith('/auth/confirm') ||
    pathname.startsWith('/auth/callback')

  const showCitizenCompanion =
    !pathname.startsWith('/admin') &&
    !pathname.startsWith('/officer') &&
    !isAuthUtilityRoute &&
    !hasInlineSahayakSurface

  useEffect(() => {
    if (showCitizenCompanion) {
      void resumePendingTour(isAuthenticated)
    }
  }, [showCitizenCompanion, locationUrl, isAuthenticated])

  const renderPage = () => {
    // Admin Portal (Phase 5 canonical workspaces + legacy query compatibility)
    if (pathname.startsWith('/admin/login')) {
      return <AdminLoginPage />
    }
    if (pathname.startsWith('/admin/ai-employees')) {
      return <AdminAiEmployeesPage key="admin-ai-legacy" activeNavPath="/admin/departments" />
    }
    if (pathname.startsWith('/admin/departments/')) {
      const rest = pathname.slice('/admin/departments/'.length).replace(/\/+$/, '')
      const parts = rest.split('/').filter(Boolean)
      const rawKey = parts[0] ? decodeURIComponent(parts[0]) : null
      const isEmployeeStudio = parts[1] === 'employee'
      if (rawKey) {
        return (
          <AdminAiEmployeesPage
            key={`admin-dept-${rawKey}-${isEmployeeStudio ? 'emp' : 'ws'}`}
            departmentKey={rawKey}
            initialSection={searchParams.get('section') ?? searchParams.get('tab')}
            employeeStudioMode={isEmployeeStudio}
            activeNavPath="/admin/departments"
          />
        )
      }
      return <AdminDepartmentsPage />
    }
    if (pathname === '/admin/departments') {
      return <AdminDepartmentsPage />
    }
    if (pathname.startsWith('/admin/people/')) {
      const rawMember = pathname.slice('/admin/people/'.length).split('/')[0]
      const memberKey = rawMember ? decodeURIComponent(rawMember) : null
      return (
        <AdminPeoplePage
          key={`admin-people-${memberKey ?? 'list'}`}
          initialView={searchParams.get('view') ?? searchParams.get('tab')}
          selectedMemberKey={memberKey}
          activeNavPath="/admin/people"
        />
      )
    }
    if (pathname === '/admin/people') {
      return (
        <AdminPeoplePage
          key="admin-people"
          initialView={searchParams.get('view') ?? searchParams.get('tab')}
          activeNavPath="/admin/people"
        />
      )
    }
    if (pathname.startsWith('/admin/governance')) {
      return (
        <AdminGovernancePage
          key="admin-governance"
          initialView={searchParams.get('view') ?? searchParams.get('tab') ?? 'permissions'}
        />
      )
    }
    if (pathname.startsWith('/admin/settings')) {
      return <AdminSettingsPage key="admin-settings" />
    }
    if (pathname.startsWith('/admin/operations')) {
      return (
        <AdminOperationsPage
          key="admin-ops"
          initialTab={mapAdminOpsTab(searchParams.get('view') ?? searchParams.get('tab'))}
          activeNavPath="/admin/operations"
        />
      )
    }
    if (pathname === '/admin' || pathname === '/admin/' || pathname.startsWith('/admin')) {
      const legacyTab = (searchParams.get('view') ?? searchParams.get('tab') ?? '').trim().toLowerCase()
      if (
        legacyTab === 'permissions' ||
        legacyTab === 'access_p6' ||
        legacyTab === 'retention' ||
        legacyTab === 'retention_p8' ||
        legacyTab === 'holds' ||
        legacyTab === 'suppressions'
      ) {
        return <AdminGovernancePage key="admin-gov-legacy" initialView={legacyTab} />
      }
      return (
        <AdminOperationsPage
          key="admin-ops-default"
          initialTab={mapAdminOpsTab(legacyTab || 'overview')}
          activeNavPath="/admin/operations"
        />
      )
    }

    // Auth Callbacks & Recovery / Invite Links
    if (isRecoveryOrInviteCallbackLocation(pathname, search, hash)) {
      return <ForgotPasswordPage />
    }
    if (
      pathname.endsWith('/auth/callback') ||
      ((pathname === '/' || pathname === '') && isAuthCallbackLocation(pathname, search, hash))
    ) {
      return <CitizenPortal />
    }

    // Public & Auth Routes
    if (pathname.startsWith('/services/')) {
      const slug = pathname.slice('/services/'.length).split('/')[0]
      return <ServicesDirectoryPage slug={slug} />
    }
    if (pathname === '/services') {
      return <ServicesDirectoryPage />
    }
    if (pathname.startsWith('/track')) {
      return <PublicTrackPage />
    }
    if (pathname.startsWith('/login')) {
      return <CitizenLoginPage onRedirect={navigateSpa} />
    }
    if (pathname.startsWith('/register')) {
      return <CitizenRegisterPage />
    }
    if (pathname.startsWith('/auth/confirm')) {
      return <EmailConfirmPage />
    }

    // Policies & Support
    if (pathname.startsWith('/help')) {
      return <HelpAndSupportPage />
    }
    if (pathname.startsWith('/policies/privacy')) {
      return <PrivacyPolicyPage />
    }
    if (pathname.startsWith('/policies/terms')) {
      return <TermsOfUsePage />
    }
    if (pathname.startsWith('/accessibility')) {
      return <AccessibilityStatementPage />
    }

    // Guarded Citizen Standalone & Canonical Subroutes (BL-02)
    if (pathname.startsWith('/assistant/voice') || pathname.startsWith('/portal/assistant/voice')) {
      return (
        <CitizenRouteGuard currentPath={locationUrl}>
          <CitizenAssistantPage initialVoiceMode={true} />
        </CitizenRouteGuard>
      )
    }
    if (pathname.startsWith('/assistant') || pathname.startsWith('/portal/assistant')) {
      return (
        <CitizenRouteGuard currentPath={locationUrl}>
          <CitizenAssistantPage />
        </CitizenRouteGuard>
      )
    }
    if (pathname.startsWith('/citizen/map') || pathname.startsWith('/portal/map')) {
      return (
        <CitizenRouteGuard currentPath={locationUrl}>
          <CitizenMapPage />
        </CitizenRouteGuard>
      )
    }
    if (
      pathname.startsWith('/citizen/privacy') ||
      pathname.startsWith('/citizen/settings') ||
      (pathname.startsWith('/portal/settings') && searchParams.get('section') !== 'profile')
    ) {
      return (
        <CitizenRouteGuard currentPath={locationUrl}>
          <CitizenSettingsPage />
        </CitizenRouteGuard>
      )
    }

    // Officer & Supervisor Portal (strictly guarded before any officer UI mounts)
    if (pathname.startsWith('/officer')) {
      const officerView = (searchParams.get('view') ?? '').trim().toLowerCase()
      const officerLayout = (searchParams.get('layout') ?? '').trim().toLowerCase()
      const officerTab = searchParams.get('tab')
      const officerTrackingRef = resolveOfficerTrackingRef(pathname, search)

      let officerNode: React.ReactNode = <OfficerInboxPage />

      if (pathname.startsWith('/officer/grievances/')) {
        officerNode = (
          <OfficerWorkQueuePage
            key={`case-${officerTrackingRef ?? 'unknown'}`}
            initialTrackingRef={officerTrackingRef}
          />
        )
      } else if (pathname === '/officer/grievances') {
        officerNode = (
          <OfficerWorkQueuePage
            key={`queue-${officerLayout || officerView || 'all'}`}
            initialViewMode={
              officerView === 'priority' || officerView === 'sla' ? 'priority_queue' : 'work_queue'
            }
            initialTrackingRef={officerTrackingRef}
          />
        )
      } else if (pathname.startsWith('/officer/team')) {
        officerNode = (
          <SupervisorRouteGuard>
            <OfficerTeamPage />
          </SupervisorRouteGuard>
        )
      } else if (pathname.startsWith('/officer/ai-supervisor')) {
        officerNode = (
          <SupervisorRouteGuard>
            <OfficerTeamPage initialSection="approvals" />
          </SupervisorRouteGuard>
        )
      } else if (pathname.startsWith('/officer/ai')) {
        officerNode = <OfficerAiCapabilitiesPage />
      } else if (pathname.startsWith('/officer/escalations')) {
        officerNode = (
          <OfficerInboxPage
            initialSection={
              mapOfficerReviewTab(officerTab ?? officerView) === 'closure_disputes' ||
              mapOfficerReviewTab(officerTab ?? officerView) === 'ai_approvals'
                ? 'approvals'
                : mapOfficerReviewTab(officerTab ?? officerView) === 'corrections'
                  ? 'corrections'
                  : mapOfficerReviewTab(officerTab ?? officerView) === 'triage' ||
                      mapOfficerReviewTab(officerTab ?? officerView) === 'related_incidents'
                    ? 'triage'
                    : 'escalations'
            }
          />
        )
      } else if (pathname.startsWith('/officer/corrections')) {
        officerNode = <OfficerInboxPage key="corrections" initialSection="corrections" />
      } else if (pathname.startsWith('/officer/insights')) {
        officerNode = (
          <OfficerAnalyticsHubPage
            key={`insights-${officerView || officerTab || 'performance'}`}
            initialTab={mapOfficerAnalyticsTab(officerTab ?? officerView)}
          />
        )
      } else if (pathname.startsWith('/officer/analytics')) {
        officerNode = (
          <OfficerAnalyticsHubPage
            key="analytics"
            initialTab={mapOfficerAnalyticsTab(officerTab ?? officerView)}
          />
        )
      } else if (pathname.startsWith('/officer/map')) {
        officerNode = <OfficerAnalyticsHubPage key="map" initialTab="map" />
      } else if (pathname.startsWith('/officer/profile')) {
        officerNode = <OfficerProfileSettingsPage mode="profile" />
      } else if (pathname.startsWith('/officer/settings')) {
        officerNode = (
          <OfficerProfileSettingsPage
            mode={searchParams.get('section') === 'profile' ? 'profile' : 'settings'}
          />
        )
      } else if (pathname.startsWith('/officer/trends')) {
        officerNode = <OfficerAnalyticsHubPage key="trends" initialTab="trends" />
      } else if (pathname.startsWith('/officer/scorecards')) {
        officerNode = <OfficerAnalyticsHubPage key="scorecards" initialTab="scorecards" />
      } else if (pathname.startsWith('/officer/pivot')) {
        officerNode = <OfficerAnalyticsHubPage key="pivot" initialTab="pivot" />
      } else if (pathname.startsWith('/officer/performance')) {
        officerNode = <OfficerAnalyticsHubPage key="performance" initialTab="performance" />
      } else if (pathname.startsWith('/officer/workload')) {
        officerNode = <OfficerAnalyticsHubPage key="workload" initialTab="workload" />
      } else if (pathname.startsWith('/officer/audit')) {
        officerNode = <AuditComparisonPanel />
      } else if (pathname.startsWith('/officer/calendar')) {
        officerNode = <OfficerWorkloadCalendar />
      } else if (pathname.startsWith('/officer/priority') || pathname.startsWith('/officer/sla')) {
        officerNode = <OfficerPriorityQueuePage />
      } else if (pathname === '/officer') {
        if (officerTrackingRef && !officerView && !officerTab) {
          officerNode = (
            <OfficerWorkQueuePage
              key={`ref-${officerTrackingRef}`}
              initialTrackingRef={officerTrackingRef}
            />
          )
        } else {
          officerNode = <OfficerInboxPage />
        }
      }

      return <OfficerRouteGuard>{officerNode}</OfficerRouteGuard>
    }

    const legacyCitizenView = (searchParams.get('view') ?? '').trim().toLowerCase()
    const hasLegacyCitizenIntent =
      (pathname === '/' || pathname === '') &&
      (CITIZEN_LEGACY_VIEW_KEYS.has(legacyCitizenView) ||
        Boolean(searchParams.get('trackingRef') || searchParams.get('ref')))

    if (pathname.startsWith('/portal') || hasLegacyCitizenIntent) {
      return <CitizenPortal />
    }

    if (pathname === '/' || pathname === '' || pathname === '/home') {
      return <HaldenLandingPage />
    }

    return <NotFoundPage pathname={pathname} />
  }

  const isStaffSurface = pathname.startsWith('/admin') || pathname.startsWith('/officer')
  const portalSurface = isStaffSurface ? 'staff' : 'citizen'

  return (
    <AccessibilityProvider>
      <ThemeProvider defaultSurface={portalSurface}>
        <LocaleProvider>
          <AppErrorBoundary>
            <Suspense fallback={<RouteLoadingFallback />}>{renderPage()}</Suspense>
            {showCitizenCompanion && (
              <Suspense fallback={null}>
                <CitizenSupportCompanion
                  hideLauncherButton={pathname.startsWith('/portal/grievances/')}
                  onNavigateRoute={navigateSpa}
                  onStartTour={(tourId, lang) => {
                    void startApprovedTour(tourId, lang, {
                      isAuthenticated,
                      onNavigate: navigateSpa,
                    })
                  }}
                />
              </Suspense>
            )}
          </AppErrorBoundary>
        </LocaleProvider>
      </ThemeProvider>
    </AccessibilityProvider>
  )
}

interface BoundaryState {
  hasError: boolean
  errorMessage: string
}

class AppErrorBoundary extends Component<{ children: ReactNode }, BoundaryState> {
  state: BoundaryState = { hasError: false, errorMessage: '' }

  static getDerivedStateFromError(error: Error): BoundaryState {
    return {
      hasError: true,
      errorMessage: error.message || 'An unexpected rendering error occurred.',
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    if (import.meta.env.DEV) {
      console.error('LokSuno UI error boundary caught error:', error, info)
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <main className="flex min-h-screen items-center justify-center bg-[var(--ls-canvas)] px-4 py-12 text-[var(--ls-ink)]">
          <div
            role="alert"
            className="w-full max-w-md space-y-4 rounded-[var(--ls-radius-dialog)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6"
          >
            <h1 className="text-xl font-semibold text-[var(--ls-ink)]">
              Unable to load this screen
            </h1>
            <p className="text-sm text-[var(--ls-muted)]">
              {this.state.errorMessage}
            </p>
            <div className="flex flex-wrap gap-3 pt-1">
              <button
                type="button"
                onClick={() => window.location.reload()}
                className="rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-medium text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
              >
                Reload page
              </button>
              <a
                href="/"
                className="rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] px-4 py-2 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
              >
                Return Home
              </a>
            </div>
          </div>
        </main>
      )
    }
    return this.props.children
  }
}

const PublicLayout = lazy(() =>
  import('./layouts/PublicLayout').then((m) => ({ default: m.PublicLayout })),
)

function NotFoundPage({ pathname }: { pathname: string }) {
  return (
    <PublicLayout activePath={pathname}>
      <div className="mx-auto flex w-full max-w-lg flex-1 items-center justify-center px-4 py-16">
        <div className="w-full space-y-4 rounded-[var(--ls-radius-dialog)] border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-6 text-center">
          <p className="text-xs font-medium text-[var(--ls-brand)]">404 · Route Not Found</p>
          <h1 className="text-xl font-semibold text-[var(--ls-ink)]">Page not found</h1>
          <p className="text-sm text-[var(--ls-muted)]">
            The requested path{' '}
            <code className="rounded bg-[var(--ls-surface-subtle)] px-1.5 py-0.5 text-xs">
              {pathname}
            </code>{' '}
            does not exist in LokSuno.
          </p>
          <div className="flex justify-center gap-3 pt-2">
            <a
              href="/"
              className="rounded-[var(--ls-radius-control)] bg-[var(--ls-brand)] px-4 py-2 text-sm font-medium text-[var(--ls-on-brand)] hover:bg-[var(--ls-brand-hover)]"
            >
              Return Home
            </a>
            <a
              href="/services"
              className="rounded-[var(--ls-radius-control)] border border-[var(--ls-border-strong)] px-4 py-2 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-hover)]"
            >
              Browse Services
            </a>
          </div>
        </div>
      </div>
    </PublicLayout>
  )
}

export default App
