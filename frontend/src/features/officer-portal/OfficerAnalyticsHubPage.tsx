import React, { useContext, useEffect, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { TemporalGeoViewPanel } from '../../components/TemporalGeoViewPanel'
import { ContextualSelector, Toolbar, type ContextualOption } from '../../components/ui'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { useLocale } from '../../i18n/localeContextState'
import { mapOfficerAnalyticsTab } from '../../routes/routeRegistry'
import {
  processAuthCallbackAndRestoreSession,
  signOutAndRedirectToLogin,
  subscribeCitizenAuthState,
  type CitizenAuthSession,
} from '../../services/authService'
import { StaffScopeContext } from '../../services/staffScopeContext'
import { CitizenLoginPage } from '../public/AuthPages'
import { DepartmentPerformanceSection } from './DepartmentPerformanceDashboard'
import { DepartmentScorecardsSection } from './DepartmentScorecardsPage'
import { OfficerPivotSection } from './OfficerPivotReportPage'
import { OfficerShellSkeleton } from './OfficerSkeleton'
import { OfficerTrendsSection } from './OfficerTrendsPage'
import { OfficerWorkloadDashboard } from './OfficerWorkloadDashboard'
import { getOfficerNavItems } from './officerNav'

export type AnalyticsTab = 'performance' | 'scorecards' | 'trends' | 'workload' | 'pivot' | 'map'

const INSIGHTS_VIEWS: ContextualOption[] = [
  { value: 'performance', label: 'Performance' },
  { value: 'scorecards', label: 'Scorecards' },
  { value: 'trends', label: 'Trends' },
  { value: 'workload', label: 'Workload' },
  { value: 'pivot', label: 'Explore (Pivot)' },
  { value: 'map', label: 'Geography' },
]

export interface OfficerAnalyticsHubPageProps {
  initialTab?: AnalyticsTab
}

export const OfficerAnalyticsHubContent: React.FC<OfficerAnalyticsHubPageProps> = ({
  initialTab = 'performance',
}) => {
  const { t } = useLocale()
  const staffScope = useContext(StaffScopeContext)
  const isSupervisor = Boolean(staffScope?.isSupervisor)
  const [authSession, setAuthSession] = useState<CitizenAuthSession | null>(null)
  const [authChecking, setAuthChecking] = useState<boolean>(true)
  const [activeTab, setActiveTab] = useState<AnalyticsTab>(() => {
    if (typeof window === 'undefined') return initialTab
    const params = new URLSearchParams(window.location.search)
    const tabParam = params.get('view') ?? params.get('tab')
    return tabParam ? mapOfficerAnalyticsTab(tabParam) : initialTab
  })

  useEffect(() => {
    let active = true
    void processAuthCallbackAndRestoreSession().then((res) => {
      if (!active) return
      setAuthSession(res.session)
      setAuthChecking(false)
    })

    const unsubscribe = subscribeCitizenAuthState((nextSession) => {
      if (!active) return
      setAuthSession(nextSession)
    })

    return () => {
      active = false
      unsubscribe()
    }
  }, [])

  if (authChecking) {
    return (
      <OfficerShellSkeleton
        label={t('officerPerformance.loading')}
        activePath="/officer/insights"
      />
    )
  }

  if (!authSession?.isAuthenticated) {
    return (
      <div className="min-h-screen bg-[var(--ls-surface-paper)]">
        <div className="mx-auto max-w-md px-4 pt-6 text-center text-xs text-[var(--ls-muted)]">
          {t('officerQueue.authNotice')}
        </div>
        <CitizenLoginPage initialMode="officer" />
      </div>
    )
  }

  return (
    <WorkspaceShell
      workspaceLabel={isSupervisor ? 'OFFICER & SUPERVISOR WORKSPACE' : 'OFFICER WORKSPACE'}
      breadcrumb="LOKSUNO / OFFICER / INSIGHTS"
      title="Insights"
      subtitle="Department performance, SLA scorecards, intake trends, staff workload distribution, pivot drilldowns, and geographic clusters."
      navItems={getOfficerNavItems('/officer/insights', { isSupervisor })}
      userLabel={authSession.email}
      onSignOut={() => void signOutAndRedirectToLogin()}
      helpHref="/help"
    >
      <div className="space-y-4">
        <Toolbar
          leading={
            <ContextualSelector
              label="Insights report view"
              value={activeTab}
              options={INSIGHTS_VIEWS}
              onChange={(next) => setActiveTab(next as AnalyticsTab)}
            />
          }
        />

        {activeTab === 'performance' && (
          <DepartmentPerformanceSection
            authReady={authSession.isAuthenticated}
            userId={authSession.userId}
          />
        )}
        {activeTab === 'scorecards' && (
          <DepartmentScorecardsSection
            authReady={authSession.isAuthenticated}
            userId={authSession.userId}
          />
        )}
        {activeTab === 'trends' && (
          <OfficerTrendsSection
            authReady={authSession.isAuthenticated}
            userId={authSession.userId}
          />
        )}
        {activeTab === 'workload' && (
          <OfficerWorkloadDashboard embedded activeNavPath="/officer/insights" />
        )}
        {activeTab === 'pivot' && (
          <OfficerPivotSection
            authReady={authSession.isAuthenticated}
            userId={authSession.userId}
          />
        )}
        {activeTab === 'map' && (
          <div className="rounded-lg border border-[var(--ls-divider)] bg-[var(--ls-surface)] p-4">
            <TemporalGeoViewPanel />
          </div>
        )}
      </div>
    </WorkspaceShell>
  )
}

export const OfficerAnalyticsHubPage: React.FC<OfficerAnalyticsHubPageProps> = ({
  initialTab,
}) => (
  <AccessibilityProvider>
    <LocaleProvider>
      <OfficerAnalyticsHubContent initialTab={initialTab} />
    </LocaleProvider>
  </AccessibilityProvider>
)

export default OfficerAnalyticsHubPage
