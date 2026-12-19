import React, { useCallback, useEffect, useId, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { CitizenLoginPage } from '../public/AuthPages'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { getOfficerNavItems } from './officerNav'
import { OfficerContentSkeleton, OfficerShellSkeleton } from './OfficerSkeleton'
import { translateCanonicalStatus, translatePriorityLevel } from '../../i18n/i18n'
import { useLocale } from '../../i18n/localeContextState'
import {
  processAuthCallbackAndRestoreSession,
  signOutAndRedirectToLogin,
  subscribeCitizenAuthState,
  type AuthActionError,
  type CitizenAuthSession,
} from '../../services/authService'
import { fetchOfficerWorkload, LokSunoApiError } from '../../services/loksunoApi'
import type { PriorityLevel } from '../../types/citizen'
import type {
  OfficerWorkloadFilters,
  OfficerWorkloadResponse,
  SlaStateFilter,
  WorkloadSortOption,
} from '../../types/officer'

const INITIAL_WORKLOAD_FILTERS: OfficerWorkloadFilters = {
  department_id: '',
  officer_key: '',
  priority: '',
  status: '',
  jurisdiction_id: '',
  sla_state: 'all',
  date_from: '',
  date_to: '',
  sort: 'highest_workload',
}

export interface OfficerWorkloadDashboardProps {
  activeNavPath?: string
  embedded?: boolean
}

export const OfficerWorkloadDashboardContent: React.FC<OfficerWorkloadDashboardProps> = ({
  activeNavPath = '/officer/insights',
  embedded = false,
}) => {
  const { t, tDynamic } = useLocale()
  const baseId = useId()

  const [authSession, setAuthSession] = useState<CitizenAuthSession | null>(null)
  const [authChecking, setAuthChecking] = useState<boolean>(true)
  const [, setAuthCallbackError] = useState<AuthActionError | null>(null)

  const [filters, setFilters] = useState<OfficerWorkloadFilters>(INITIAL_WORKLOAD_FILTERS)
  const [filtersOpen, setFiltersOpen] = useState<boolean>(false)
  const [data, setData] = useState<OfficerWorkloadResponse | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [accessDenied, setAccessDenied] = useState<boolean>(false)
  const [loadError, setLoadError] = useState<string | null>(null)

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
      if (!nextSession) {
        setData(null)
        setAccessDenied(false)
        setLoadError(null)
      }
    })

    return () => {
      active = false
      unsubscribe()
    }
  }, [])

  const loadWorkload = useCallback(async () => {
    setIsLoading(true)
    setLoadError(null)
    setAccessDenied(false)
    try {
      const response = await fetchOfficerWorkload(filters)
      setData(response)
    } catch (err) {
      if (err instanceof LokSunoApiError && err.status === 403) {
        setAccessDenied(true)
        setData(null)
      } else if (err instanceof LokSunoApiError && err.message) {
        setLoadError(err.message)
      } else {
        setLoadError(t('officerWorkload.loadError'))
      }
    } finally {
      setIsLoading(false)
    }
  }, [filters, t])

  useEffect(() => {
    if (!authSession?.isAuthenticated) return
    const timer = window.setTimeout(() => {
      void loadWorkload()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [authSession?.isAuthenticated, authSession?.userId, loadWorkload])

  const updateFilter = <K extends keyof OfficerWorkloadFilters>(
    key: K,
    value: OfficerWorkloadFilters[K],
  ) => {
    setFilters((prev) => ({
      ...prev,
      [key]: value,
    }))
  }

  if (authChecking) {
    return (
      <OfficerShellSkeleton label={t('officerWorkload.loading')} activePath="/officer/workload" />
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

  const showDirectoryNameSort =
    Boolean(data?.data_availability?.staff_directory_available) ||
    Boolean(data?.officer_workloads?.some((w) => w.directory_available))

  const summary = data?.department_summary

  const bodyContent = (
    <div className="space-y-6">
        {accessDenied ? (
          <section
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 p-6 shadow-xs"
          >
            <h2 className="text-base font-semibold text-red-900">
              {t('officerQueue.accessDeniedHeading')}
            </h2>
            <p className="mt-1.5 text-sm text-red-800">{t('officerQueue.accessDeniedBody')}</p>
          </section>
        ) : (
          <>
            <section className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                    {t('officerWorkload.heading')}
                  </h2>
                  <p className="mt-1 text-xs text-[var(--ls-muted)]">{t('officerWorkload.subheading')}</p>
                  {data ? (
                    <p className="mt-1 text-xs text-[var(--ls-muted)]">
                      {t('officerQueue.scopeSummary', {
                        departments: data.permitted_departments
                          .map((d) => d.department_name)
                          .join(', '),
                        roles: data.staff_roles.join(', '),
                      })}
                    </p>
                  ) : null}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    aria-expanded={filtersOpen}
                    onClick={() => setFiltersOpen((prev) => !prev)}
                    className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-semibold text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
                  >
                    {filtersOpen ? 'Hide filters' : 'Filters'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setFilters(INITIAL_WORKLOAD_FILTERS)}
                    className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
                  >
                    {t('officerQueue.resetFilters')}
                  </button>
                </div>
              </div>

              {filtersOpen ? (
                <div className="mt-4 grid grid-cols-1 gap-3 border-t border-[var(--ls-border)] pt-4 sm:grid-cols-2 lg:grid-cols-4">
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
                    onChange={(e) => updateFilter('department_id', e.target.value)}
                    className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                  >
                    <option value="">{t('officerQueue.allDepartments')}</option>
                    {(data?.filter_options.departments ?? []).map((dept) => (
                      <option key={`${dept.department_id}-${dept.role}`} value={dept.department_id}>
                        {dept.department_name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-officer`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerWorkload.officerFilterLabel')}
                  </label>
                  <select
                    id={`${baseId}-officer`}
                    value={filters.officer_key ?? ''}
                    onChange={(e) => updateFilter('officer_key', e.target.value)}
                    className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                  >
                    <option value="">{t('officerWorkload.allOfficers')}</option>
                    {(data?.officer_filter_options ?? []).map((opt) => (
                      <option key={opt.officer_key} value={opt.officer_key}>
                        {opt.display_label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-priority`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerQueue.priorityLabel')}
                  </label>
                  <select
                    id={`${baseId}-priority`}
                    value={filters.priority ?? ''}
                    onChange={(e) =>
                      updateFilter('priority', e.target.value as PriorityLevel | '')
                    }
                    className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                  >
                    <option value="">{t('officerQueue.allPriorities')}</option>
                    {(data?.filter_options.priorities ?? []).map((p) => (
                      <option key={p} value={p}>
                        {translatePriorityLevel(tDynamic, p)}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-status`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerQueue.statusLabel')}
                  </label>
                  <select
                    id={`${baseId}-status`}
                    value={filters.status ?? ''}
                    onChange={(e) => updateFilter('status', e.target.value)}
                    className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                  >
                    <option value="">{t('officerQueue.allStatuses')}</option>
                    {(data?.filter_options.statuses ?? []).map((st) => (
                      <option key={st} value={st}>
                        {translateCanonicalStatus(tDynamic, st, st)}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-jurisdiction`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerQueue.jurisdictionLabel')}
                  </label>
                  <select
                    id={`${baseId}-jurisdiction`}
                    value={filters.jurisdiction_id ?? ''}
                    onChange={(e) => updateFilter('jurisdiction_id', e.target.value)}
                    className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                  >
                    <option value="">{t('officerQueue.allJurisdictions')}</option>
                    {(data?.filter_options.jurisdictions ?? []).map((jur) => (
                      <option key={jur.id} value={jur.id}>
                        {jur.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-sla`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerWorkload.slaFilterLabel')}
                  </label>
                  <select
                    id={`${baseId}-sla`}
                    value={filters.sla_state ?? 'all'}
                    onChange={(e) => updateFilter('sla_state', e.target.value as SlaStateFilter)}
                    className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                  >
                    <option value="all">{t('officerWorkload.slaAll')}</option>
                    <option value="overdue">{t('officerWorkload.slaOverdue')}</option>
                    <option value="on_track">{t('officerWorkload.slaOnTrack')}</option>
                    <option value="no_sla">{t('officerWorkload.slaMissing')}</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-date-from`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerQueue.dateFromLabel')}
                  </label>
                  <input
                    id={`${baseId}-date-from`}
                    type="date"
                    value={filters.date_from ?? ''}
                    onChange={(e) => updateFilter('date_from', e.target.value)}
                    className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                  />
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-date-to`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerQueue.dateToLabel')}
                  </label>
                  <input
                    id={`${baseId}-date-to`}
                    type="date"
                    value={filters.date_to ?? ''}
                    onChange={(e) => updateFilter('date_to', e.target.value)}
                    className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                  />
                </div>

                <div>
                  <label
                    htmlFor={`${baseId}-sort`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerQueue.sortLabel')}
                  </label>
                  <select
                    id={`${baseId}-sort`}
                    value={filters.sort ?? 'highest_workload'}
                    onChange={(e) => updateFilter('sort', e.target.value as WorkloadSortOption)}
                    className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                  >
                    <option value="highest_workload">{t('officerWorkload.sortHighest')}</option>
                    <option value="lowest_workload">{t('officerWorkload.sortLowest')}</option>
                    <option value="most_critical">{t('officerWorkload.sortCritical')}</option>
                    <option value="most_overdue">{t('officerWorkload.sortOverdue')}</option>
                    {showDirectoryNameSort ? (
                      <option value="officer_label">{t('officerWorkload.sortOfficerLabel')}</option>
                    ) : null}
                  </select>
                </div>
                </div>
              ) : null}
            </section>

            {loadError ? (
              <div
                role="alert"
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-xs text-red-900"
              >
                <span>{loadError}</span>
                <button
                  type="button"
                  onClick={() => void loadWorkload()}
                  className="rounded-md border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-900"
                >
                  {t('common.retry')}
                </button>
              </div>
            ) : null}

            {isLoading ? (
              <OfficerContentSkeleton label={t('officerWorkload.loading')} />
            ) : null}

            {!isLoading && data ? (
              <>
                <div className="rounded-lg border border-[var(--ls-border)] bg-white p-4 text-xs text-[var(--ls-ink)] shadow-xs">
                  <p>{t('officerWorkload.fairnessNotice')}</p>
                  {!data.data_availability?.staff_directory_available ? (
                    <p className="mt-1 text-[var(--ls-muted)]">{data.data_availability?.note}</p>
                  ) : null}
                </div>

                {summary && summary.total_grievances === 0 ? (
                  <section className="rounded-lg border border-dashed border-[var(--ls-border)] bg-white p-8 text-center shadow-xs">
                    <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
                      {t('officerWorkload.emptyTitle')}
                    </h2>
                    <p className="mt-1 text-xs text-[var(--ls-muted)]">
                      {t('officerWorkload.emptyBody')}
                    </p>
                  </section>
                ) : summary ? (
                  <>
                    <section
                      aria-label={t('officerWorkload.heading')}
                      className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6"
                    >
                      {[
                        { label: t('officerWorkload.cardTotal'), value: summary.total_grievances },
                        {
                          label: t('officerWorkload.cardAssigned'),
                          value: summary.assigned_grievances,
                        },
                        {
                          label: t('officerWorkload.cardUnassigned'),
                          value: summary.unassigned_grievances,
                        },
                        {
                          label: t('officerWorkload.cardActive'),
                          value: summary.active_grievances,
                        },
                        {
                          label: t('officerWorkload.cardResolved'),
                          value: summary.resolved_grievances,
                        },
                        {
                          label: t('officerWorkload.cardOverdue'),
                          value: summary.overdue_grievances,
                        },
                      ].map((metric) => (
                        <div
                          key={metric.label}
                          className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-xs"
                        >
                          <span className="block text-xs text-[var(--ls-muted)]">{metric.label}</span>
                          <span className="mt-1 block font-mono text-xl font-semibold text-[var(--ls-ink)]">
                            {metric.value}
                          </span>
                        </div>
                      ))}
                    </section>

                    <section className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
                      <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
                        {t('officerWorkload.comparisonHeading')}
                      </h2>

                      {data.officer_workloads.length === 0 ? (
                        <div className="mt-4 rounded-lg border border-dashed border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-5 text-center">
                          <p className="text-sm font-medium text-[var(--ls-ink)]">
                            {t('officerWorkload.noOfficersTitle')}
                          </p>
                          <p className="mt-1 text-xs text-[var(--ls-muted)]">
                            {t('officerWorkload.noOfficersBody')}
                          </p>
                        </div>
                      ) : (
                        <div className="mt-4 overflow-x-auto">
                          <table className="w-full border-collapse text-left text-xs">
                            <thead>
                              <tr className="border-b border-[var(--ls-border)] text-[var(--ls-muted)]">
                                <th className="py-2 pr-3 font-medium">
                                  {t('officerWorkload.colOfficer')}
                                </th>
                                <th className="py-2 px-3 font-medium">
                                  {t('officerWorkload.colShare')}
                                </th>
                                <th className="py-2 px-2 text-right font-medium">
                                  {t('officerWorkload.colTotal')}
                                </th>
                                <th className="py-2 px-2 text-right font-medium">
                                  {t('officerWorkload.colActive')}
                                </th>
                                <th className="py-2 px-2 text-right font-medium">
                                  {t('officerWorkload.colCritical')}
                                </th>
                                <th className="py-2 px-2 text-right font-medium">
                                  {t('officerWorkload.colHigh')}
                                </th>
                                <th className="py-2 px-2 text-right font-medium">
                                  {t('officerWorkload.colMedium')}
                                </th>
                                <th className="py-2 px-2 text-right font-medium">
                                  {t('officerWorkload.colLow')}
                                </th>
                                <th className="py-2 pl-2 text-right font-medium">
                                  {t('officerWorkload.colOverdue')}
                                </th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-[var(--ls-border)]">
                              {data.officer_workloads.map((row) => (
                                <tr key={row.officer_key} className="text-[var(--ls-ink)]">
                                  <td className="py-3 pr-3 font-medium">{row.display_label}</td>
                                  <td className="min-w-[160px] py-3 px-3">
                                    <div className="flex items-center gap-2">
                                      <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                                        <div
                                          className="h-full rounded-full bg-[var(--ls-brand-800)]"
                                          style={{
                                            width: `${Math.min(100, Math.max(0, row.share_of_total_percent))}%`,
                                          }}
                                        />
                                      </div>
                                      <span className="w-11 text-right font-mono text-[11px] text-[var(--ls-muted)]">
                                        {t('officerWorkload.sharePercent', {
                                          percent: row.share_of_total_percent,
                                        })}
                                      </span>
                                    </div>
                                  </td>
                                  <td className="py-3 px-2 text-right font-mono font-semibold">
                                    {row.assigned_total}
                                  </td>
                                  <td className="py-3 px-2 text-right font-mono">
                                    {row.active_assigned}
                                  </td>
                                  <td className="py-3 px-2 text-right font-mono">
                                    {row.critical_count}
                                  </td>
                                  <td className="py-3 px-2 text-right font-mono">
                                    {row.high_count}
                                  </td>
                                  <td className="py-3 px-2 text-right font-mono">
                                    {row.medium_count}
                                  </td>
                                  <td className="py-3 px-2 text-right font-mono">
                                    {row.low_count}
                                  </td>
                                  <td className="py-3 pl-2 text-right font-mono">
                                    {row.overdue_count}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </section>

                    <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
                      <section className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
                        <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
                          {t('officerWorkload.unassignedHeading')}
                        </h2>
                        <p className="mt-2 font-mono text-2xl font-semibold text-[var(--ls-ink)]">
                          {data.unassigned_workload.total_unassigned}
                        </p>
                        <div className="mt-2 space-y-1 text-xs text-[var(--ls-muted)]">
                          <p>
                            {t('officerWorkload.unassignedActiveCount', {
                              count: data.unassigned_workload.active_unassigned,
                            })}
                          </p>
                          <p>
                            {t('officerWorkload.unassignedResolvedCount', {
                              count: data.unassigned_workload.resolved_unassigned,
                            })}
                          </p>
                        </div>
                      </section>

                      <section className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
                        <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
                          {t('officerWorkload.priorityHeading')}
                        </h2>
                        <dl className="mt-3 space-y-2 text-xs">
                          {(
                            [
                              ['CRITICAL', data.priority_breakdown.critical],
                              ['HIGH', data.priority_breakdown.high],
                              ['MEDIUM', data.priority_breakdown.medium],
                              ['LOW', data.priority_breakdown.low],
                            ] as const
                          ).map(([tier, val]) => (
                            <div key={tier} className="flex items-center justify-between">
                              <dt className="text-[var(--ls-muted)]">
                                {translatePriorityLevel(tDynamic, tier)}
                              </dt>
                              <dd className="font-mono font-semibold text-[var(--ls-ink)]">{val}</dd>
                            </div>
                          ))}
                        </dl>
                      </section>

                      <section className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
                        <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
                          {t('officerWorkload.statusHeading')}
                        </h2>
                        <dl className="mt-3 space-y-2 text-xs">
                          {Object.entries(data.status_breakdown).map(([statusKey, count]) => (
                            <div key={statusKey} className="flex items-center justify-between">
                              <dt className="text-[var(--ls-muted)]">
                                {translateCanonicalStatus(tDynamic, statusKey, statusKey)}
                              </dt>
                              <dd className="font-mono font-semibold text-[var(--ls-ink)]">{count}</dd>
                            </div>
                          ))}
                        </dl>
                      </section>
                    </div>
                  </>
                ) : null}
              </>
            ) : null}
          </>
        )}
      </div>
  )

  if (embedded) {
    return bodyContent
  }

  return (
    <WorkspaceShell
      workspaceLabel="OFFICER WORKSPACE"
      breadcrumb="LOKSUNO / OFFICER"
      title={t('officerWorkload.heading')}
      navItems={getOfficerNavItems(activeNavPath)}
      userLabel={authSession.email}
      onSignOut={() => void signOutAndRedirectToLogin()}
      helpHref="/help"
    >
      {bodyContent}
    </WorkspaceShell>
  )
}

export function OfficerWorkloadDashboard({
  activeNavPath,
  embedded = false,
}: OfficerWorkloadDashboardProps = {}) {
  return (
    <AccessibilityProvider>
      <LocaleProvider>
        <OfficerWorkloadDashboardContent activeNavPath={activeNavPath} embedded={embedded} />
      </LocaleProvider>
    </AccessibilityProvider>
  )
}
