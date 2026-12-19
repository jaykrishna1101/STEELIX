import React, { useCallback, useEffect, useId, useMemo, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { CitizenLoginPage } from '../public/AuthPages'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { getOfficerNavItems } from './officerNav'
import { OfficerContentSkeleton, OfficerShellSkeleton } from './OfficerSkeleton'
import { useLocale } from '../../i18n/localeContextState'
import {
  processAuthCallbackAndRestoreSession,
  signOutAndRedirectToLogin,
  subscribeCitizenAuthState,
  type AuthActionError,
  type CitizenAuthSession,
} from '../../services/authService'
import { fetchOfficerTrends, LokSunoApiError } from '../../services/loksunoApi'
import type { PriorityLevel } from '../../types/citizen'
import type {
  HistoricalTrendsResponse,
  PivotDataSource,
  TrendGrain,
  TrendsFilters,
} from '../../types/officer'

const INITIAL_FILTERS: TrendsFilters = {
  grain: 'month',
  data_source: 'LIVE_OPERATIONAL',
  department_id: '',
  jurisdiction_id: '',
  category: '',
  priority: '',
  status: '',
  date_from: '',
  date_to: '',
}

export interface OfficerTrendsSectionProps {
  authReady?: boolean
  userId?: string | null
}

export const OfficerTrendsSection: React.FC<OfficerTrendsSectionProps> = ({
  authReady = true,
  userId = null,
}) => {
  const { t } = useLocale()
  const baseId = useId()

  const [filters, setFilters] = useState<TrendsFilters>(INITIAL_FILTERS)
  const [data, setData] = useState<HistoricalTrendsResponse | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [accessDenied, setAccessDenied] = useState<boolean>(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const loadTrends = useCallback(async () => {
    setIsLoading(true)
    setLoadError(null)
    setAccessDenied(false)
    try {
      const res = await fetchOfficerTrends(filters)
      setData(res)
    } catch (err) {
      if (err instanceof LokSunoApiError && err.status === 403) {
        setAccessDenied(true)
        setData(null)
      } else if (err instanceof LokSunoApiError && err.message) {
        setLoadError(err.message)
      } else {
        setLoadError(t('officerTrends.loadError'))
      }
    } finally {
      setIsLoading(false)
    }
  }, [filters, t])

  useEffect(() => {
    if (!authReady) return
    const timer = window.setTimeout(() => {
      void loadTrends()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [authReady, userId, loadTrends])

  const series = data?.series
  const maxIntake = useMemo(() => {
    if (!series || !series.length) return 1
    return Math.max(1, ...series.map((b) => b.intake_count))
  }, [series])

  const uniqueDepartments = Array.from(
    new Map(
      (data?.filter_options.departments ?? []).map((dept) => [dept.department_id, dept]),
    ).values(),
  )

  return (
    <div className="space-y-6">
      {accessDenied ? (
        <section
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 p-6 shadow-xs"
        >
          <h1 className="text-base font-semibold text-red-900">
            {t('officerQueue.accessDeniedHeading')}
          </h1>
          <p className="mt-1.5 text-sm text-red-800">{t('officerQueue.accessDeniedBody')}</p>
        </section>
      ) : (
        <>
            <section className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h1 className="text-lg font-semibold text-[var(--ls-ink)]">
                    {t('officerTrends.heading')}
                  </h1>
                  <p className="mt-1 text-xs text-[var(--ls-muted)]">{t('officerTrends.subheading')}</p>
                </div>
                <span className="rounded-full border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-2.5 py-0.5 text-xs font-medium text-[var(--ls-ink)]">
                  {data?.data_source ?? filters.data_source}
                </span>
              </div>
            </section>

            {/* Controls */}
            <section
              aria-label={t('officerTrends.filtersHeading')}
              className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-xs"
            >
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <label
                    htmlFor={`${baseId}-grain`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerTrends.grainLabel')}
                  </label>
                  <select
                    id={`${baseId}-grain`}
                    value={filters.grain ?? 'month'}
                    onChange={(e) =>
                      setFilters((p) => ({ ...p, grain: e.target.value as TrendGrain }))
                    }
                    className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
                  >
                    <option value="day">{t('officerTrends.grains.day')}</option>
                    <option value="week">{t('officerTrends.grains.week')}</option>
                    <option value="month">{t('officerTrends.grains.month')}</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-source`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerPivot.dataSourceLabel')}
                  </label>
                  <select
                    id={`${baseId}-source`}
                    value={filters.data_source ?? 'LIVE_OPERATIONAL'}
                    onChange={(e) =>
                      setFilters((p) => ({
                        ...p,
                        data_source: e.target.value as PivotDataSource,
                      }))
                    }
                    className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
                  >
                    <option value="LIVE_OPERATIONAL">
                      {t('officerPivot.sources.LIVE_OPERATIONAL')}
                    </option>
                    <option value="SYNTHETIC_DEMO">
                      {t('officerPivot.sources.SYNTHETIC_DEMO')}
                    </option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-dept`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerQueue.departmentLabel')}
                  </label>
                  <select
                    id={`${baseId}-dept`}
                    value={filters.department_id ?? ''}
                    onChange={(e) => setFilters((p) => ({ ...p, department_id: e.target.value }))}
                    className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
                  >
                    <option value="">{t('officerQueue.allDepartments')}</option>
                    {uniqueDepartments.map((d) => (
                      <option key={d.department_id} value={d.department_id}>
                        {d.department_name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-prio`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerQueue.priorityLabel')}
                  </label>
                  <select
                    id={`${baseId}-prio`}
                    value={filters.priority ?? ''}
                    onChange={(e) =>
                      setFilters((p) => ({ ...p, priority: e.target.value as PriorityLevel | '' }))
                    }
                    className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
                  >
                    <option value="">{t('officerQueue.allPriorities')}</option>
                    {(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'] as PriorityLevel[]).map((pr) => (
                      <option key={pr} value={pr}>
                        {pr}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-from`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerQueue.dateFromLabel')}
                  </label>
                  <input
                    id={`${baseId}-from`}
                    type="date"
                    value={filters.date_from ?? ''}
                    onChange={(e) => setFilters((p) => ({ ...p, date_from: e.target.value }))}
                    className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
                  />
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-to`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerQueue.dateToLabel')}
                  </label>
                  <input
                    id={`${baseId}-to`}
                    type="date"
                    value={filters.date_to ?? ''}
                    onChange={(e) => setFilters((p) => ({ ...p, date_to: e.target.value }))}
                    className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
                  />
                </div>

                <div className="flex items-end sm:col-span-2">
                  <button
                    type="button"
                    onClick={() => setFilters(INITIAL_FILTERS)}
                    className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
                  >
                    {t('officerQueue.resetFilters')}
                  </button>
                </div>
              </div>
            </section>

            {loadError ? (
              <section
                role="alert"
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800"
              >
                <span>{loadError}</span>
                <button
                  type="button"
                  onClick={() => void loadTrends()}
                  className="rounded-md border border-red-300 bg-white px-3 py-1 text-xs font-medium text-red-800"
                >
                  {t('officerPerformance.retry')}
                </button>
              </section>
            ) : null}

            {isLoading && !data ? (
              <OfficerContentSkeleton label={t('officerTrends.loading')} />
            ) : data ? (
              <>
                <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-950">
                  {data.unavailable_metrics[0]?.reason ??
                    t('officerPerformance.slaUnavailableFallback')}
                </div>

                {data.is_empty ? (
                  <section className="rounded-lg border border-[var(--ls-border)] bg-white p-8 text-center shadow-xs">
                    <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                      {t('officerTrends.emptyHeading')}
                    </h2>
                    <p className="mt-1 text-sm text-[var(--ls-muted)]">{t('officerTrends.emptyBody')}</p>
                  </section>
                ) : (
                  <>
                    <section
                      aria-label={t('officerTrends.seriesHeading')}
                      className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs"
                    >
                      <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                        {t('officerTrends.seriesHeading')}
                      </h2>
                      <div className="mt-4 space-y-3">
                        {data.series.map((b) => (
                          <div key={b.period_label} className="space-y-1">
                            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                              <span className="font-medium tabular-nums text-[var(--ls-ink)]">
                                {b.period_label}
                              </span>
                              <span className="tabular-nums text-[var(--ls-muted)]">
                                {t('officerTrends.intakeShort')}: {b.intake_count} ·{' '}
                                {t('officerTrends.resolvedShort')}: {b.resolved_or_closed_count} (
                                {b.resolved_only_count}/{b.closed_count}) ·{' '}
                                {t('officerTrends.backlogShort')}: {b.active_backlog_cohort} ·{' '}
                                {b.resolution_rate_pct !== null ? `${b.resolution_rate_pct}%` : '—'}
                              </span>
                            </div>
                            <div className="h-2.5 w-full overflow-hidden rounded bg-slate-100">
                              <div
                                className="h-2.5 rounded bg-slate-800"
                                style={{
                                  width: `${Math.round((b.intake_count / maxIntake) * 100)}%`,
                                }}
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                    </section>

                    {data.category_breakdown.length > 0 ? (
                      <section className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
                        <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                          {t('officerTrends.categoryHeading')}
                        </h2>
                        <ul className="mt-3 space-y-2 text-xs">
                          {data.category_breakdown.map((cat) => (
                            <li
                              key={cat.category_id}
                              className="flex items-center justify-between border-b border-[var(--ls-border)] pb-1.5"
                            >
                              <span className="text-[var(--ls-ink)]">{cat.category_name}</span>
                              {cat.suppressed ? (
                                <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-[var(--ls-muted)]">
                                  {t('officerPerformance.suppressedCell')}
                                </span>
                              ) : (
                                <span className="font-semibold tabular-nums text-[var(--ls-ink)]">
                                  {cat.intake_count}
                                </span>
                              )}
                            </li>
                          ))}
                        </ul>
                      </section>
                    ) : null}
                  </>
                )}
              </>
            ) : null}
          </>
        )}
      </div>
  )
}

export const OfficerTrendsPageContent: React.FC = () => {
  const { t } = useLocale()
  const [authSession, setAuthSession] = useState<CitizenAuthSession | null>(null)
  const [authChecking, setAuthChecking] = useState<boolean>(true)
  const [, setAuthCallbackError] = useState<AuthActionError | null>(null)

  useEffect(() => {
    let active = true
    void processAuthCallbackAndRestoreSession().then((res) => {
      if (!active) return
      setAuthSession(res.session)
      if (res.callbackOutcome === 'error' && res.error) {
        setAuthCallbackError(res.error)
      }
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
    return <OfficerShellSkeleton label={t('officerTrends.loading')} activePath="/officer/analytics" />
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
      workspaceLabel="OFFICER WORKSPACE"
      breadcrumb="LOKSUNO / OFFICER"
      title={t('officerTrends.navTab')}
      subtitle={t('officerTrends.portalSubtitle')}
      navItems={getOfficerNavItems('/officer/analytics')}
      userLabel={authSession.email}
      onSignOut={() => void signOutAndRedirectToLogin()}
      helpHref="/help"
    >
      <OfficerTrendsSection
        authReady={authSession.isAuthenticated}
        userId={authSession.userId}
      />
    </WorkspaceShell>
  )
}

export const OfficerTrendsPage: React.FC = () => (
  <AccessibilityProvider>
    <LocaleProvider>
      <OfficerTrendsPageContent />
    </LocaleProvider>
  </AccessibilityProvider>
)

export default OfficerTrendsPage
