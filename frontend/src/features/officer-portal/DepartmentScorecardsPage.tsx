import React, { useCallback, useEffect, useId, useState } from 'react'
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
import { fetchDepartmentScorecards, LokSunoApiError } from '../../services/loksunoApi'
import type { DepartmentScorecardsResponse, ScorecardFilters } from '../../types/officer'

const INITIAL_FILTERS: ScorecardFilters = {
  department_id: '',
  jurisdiction_id: '',
  category: '',
  date_from: '',
  date_to: '',
}

export interface DepartmentScorecardsSectionProps {
  authReady?: boolean
  userId?: string | null
}

export const DepartmentScorecardsSection: React.FC<DepartmentScorecardsSectionProps> = ({
  authReady = true,
  userId = null,
}) => {
  const { t } = useLocale()
  const baseId = useId()

  const [filters, setFilters] = useState<ScorecardFilters>(INITIAL_FILTERS)
  const [data, setData] = useState<DepartmentScorecardsResponse | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [accessDenied, setAccessDenied] = useState<boolean>(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const loadScorecards = useCallback(async () => {
    setIsLoading(true)
    setLoadError(null)
    setAccessDenied(false)
    try {
      const res = await fetchDepartmentScorecards(filters)
      setData(res)
    } catch (err) {
      if (err instanceof LokSunoApiError && err.status === 403) {
        setAccessDenied(true)
        setData(null)
      } else if (err instanceof LokSunoApiError && err.message) {
        setLoadError(err.message)
      } else {
        setLoadError(t('officerScorecards.loadError'))
      }
    } finally {
      setIsLoading(false)
    }
  }, [filters, t])

  useEffect(() => {
    if (!authReady) return
    const timer = window.setTimeout(() => {
      void loadScorecards()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [authReady, userId, loadScorecards])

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
              <h1 className="text-lg font-semibold text-[var(--ls-ink)]">
                {t('officerScorecards.heading')}
              </h1>
              <p className="mt-1 text-xs text-[var(--ls-muted)]">{t('officerScorecards.subheading')}</p>
              <p className="mt-2 text-xs text-[var(--ls-muted)]">
                {t('officerScorecards.noCompositeNote')}
              </p>
            </section>

            {/* Filters */}
            <section
              aria-label={t('officerScorecards.filtersHeading')}
              className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-xs"
            >
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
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
                <div className="flex items-end">
                  <button
                    type="button"
                    onClick={() => setFilters(INITIAL_FILTERS)}
                    className="w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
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
                  onClick={() => void loadScorecards()}
                  className="rounded-md border border-red-300 bg-white px-3 py-1 text-xs font-medium text-red-800"
                >
                  {t('officerPerformance.retry')}
                </button>
              </section>
            ) : null}

            {isLoading && !data ? (
              <OfficerContentSkeleton label={t('officerScorecards.loading')} />
            ) : data ? (
              data.is_empty ? (
                <section className="rounded-lg border border-[var(--ls-border)] bg-white p-8 text-center shadow-xs">
                  <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                    {t('officerScorecards.emptyHeading')}
                  </h2>
                  <p className="mt-1 text-sm text-[var(--ls-muted)]">{t('officerScorecards.emptyBody')}</p>
                </section>
              ) : (
                <div className="space-y-6">
                  {data.scorecards.map((card) => (
                    <section
                      key={card.department_id}
                      aria-label={card.department_name}
                      className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ls-border)] pb-3">
                        <div>
                          <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                            {card.department_name}
                          </h2>
                          <p className="text-xs text-[var(--ls-muted)]">
                            {card.department_code} ·{' '}
                            {card.reporting_period_from || card.reporting_period_to
                              ? `${card.reporting_period_from ?? '…'} – ${card.reporting_period_to ?? '…'}`
                              : t('officerScorecards.allTimePeriod')}
                          </p>
                        </div>
                        <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-[var(--ls-brand-800)]">
                          {card.data_provenance}
                        </span>
                      </div>

                      <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                        {card.metrics.map((m) => (
                          <div
                            key={m.metric_id}
                            className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4 text-xs"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <span className="font-semibold text-[var(--ls-ink)]">{m.label}</span>
                              {m.availability === 'unavailable' ? (
                                <span className="rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-900">
                                  {t('officerPerformance.unavailableBadge')}
                                </span>
                              ) : (
                                <span className="text-base font-semibold tabular-nums text-[var(--ls-ink)]">
                                  {m.value}
                                  {m.unit}
                                </span>
                              )}
                            </div>
                            <p className="mt-1 text-[var(--ls-ink)]">{m.definition}</p>
                            <p className="mt-1 text-[11px] text-[var(--ls-muted)]">
                              {t('officerScorecards.numeratorLabel')}: {m.numerator} ·{' '}
                              {t('officerScorecards.denominatorLabel')}: {m.denominator}
                            </p>
                            {m.unavailable_reason ? (
                              <p className="mt-1 text-[11px] text-amber-900">
                                {m.unavailable_reason}
                              </p>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    </section>
                  ))}
                </div>
              )
            ) : null}
          </>
        )}
      </div>
  )
}

export const DepartmentScorecardsPageContent: React.FC = () => {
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
    return (
      <OfficerShellSkeleton
        label={t('officerScorecards.loading')}
        activePath="/officer/analytics"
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
      workspaceLabel="OFFICER WORKSPACE"
      breadcrumb="LOKSUNO / OFFICER"
      title={t('officerScorecards.navTab')}
      subtitle={t('officerScorecards.portalSubtitle')}
      navItems={getOfficerNavItems('/officer/analytics')}
      userLabel={authSession.email}
      onSignOut={() => void signOutAndRedirectToLogin()}
      helpHref="/help"
    >
      <DepartmentScorecardsSection
        authReady={authSession.isAuthenticated}
        userId={authSession.userId}
      />
    </WorkspaceShell>
  )
}

export const DepartmentScorecardsPage: React.FC = () => (
  <AccessibilityProvider>
    <LocaleProvider>
      <DepartmentScorecardsPageContent />
    </LocaleProvider>
  </AccessibilityProvider>
)

export default DepartmentScorecardsPage
