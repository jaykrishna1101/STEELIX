import React, { useEffect, useId, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import { LokSunoApiError } from '../../services/loksunoApi'
import { fetchOfficerAssignedCases, fetchOfficerContext } from './api'
import type { OfficerCaseSummary, OfficerContextResponse } from './types'

export interface OfficerDashboardShellProps {
  onSelectCase?: (item: OfficerCaseSummary) => void
  children?: React.ReactNode
}

export const OfficerDashboardShell: React.FC<OfficerDashboardShellProps> = ({
  onSelectCase,
  children,
}) => {
  const { t, tDynamic, formatDateTime } = useLocale()
  const searchInputId = useId()
  const statusSelectId = useId()
  const [context, setContext] = useState<OfficerContextResponse | null>(null)
  const [cases, setCases] = useState<OfficerCaseSummary[]>([])
  const [statusFilter, setStatusFilter] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [forbidden, setForbidden] = useState(false)

  useEffect(() => {
    let cancelled = false
    Promise.all([
      fetchOfficerContext(),
      fetchOfficerAssignedCases({
        status: statusFilter || undefined,
        q: searchQuery || undefined,
      }),
    ])
      .then(([me, list]) => {
        if (cancelled) return
        setContext(me)
        setCases(list.items)
        setErrorMsg(null)
        setForbidden(false)
      })
      .catch((err) => {
        if (cancelled) return
        if (err instanceof LokSunoApiError && err.status === 403) {
          setForbidden(true)
          setErrorMsg(t('officerDashboard.forbiddenMessage'))
        } else {
          setForbidden(false)
          setErrorMsg(err instanceof Error ? err.message : t('officerDashboard.loadError'))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [searchQuery, statusFilter, t])

  return (
    <section
      aria-labelledby="officer-dashboard-heading"
      className="mx-auto max-w-6xl space-y-6 p-4 md:p-6"
    >
      <header className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-[var(--ls-brand-800)]">
              {t('officerDashboard.workspaceEyebrow')}
            </p>
            <h1 id="officer-dashboard-heading" className="text-2xl font-bold text-[var(--ls-ink)]">
              {t('officerDashboard.title')}
            </h1>
            {context ? (
              <p className="mt-1 text-sm text-[var(--ls-ink)]">
                {context.display_name || context.email || context.user_id} —{' '}
                {tDynamic(`officerDashboard.role.${context.primary_role}`)}
              </p>
            ) : null}
          </div>

          {context ? (
            <dl className="flex flex-wrap gap-4" aria-label={t('officerDashboard.metricsLabel')}>
              <div className="rounded-md bg-[var(--ls-surface-paper)] px-4 py-2 text-right">
                <dt className="text-xs text-[var(--ls-muted)]">{t('officerDashboard.openAssignedCount')}</dt>
                <dd className="text-xl font-bold text-[var(--ls-ink)]">{context.assigned_open_count}</dd>
              </div>
              <div className="rounded-md bg-amber-50 px-4 py-2 text-right">
                <dt className="text-xs text-amber-800">
                  {t('officerDashboard.overdueAssignedCount')}
                </dt>
                <dd className="text-xl font-bold text-amber-900">
                  {context.assigned_overdue_count}
                </dd>
              </div>
              <div className="rounded-md bg-indigo-50 px-4 py-2 text-right">
                <dt className="text-xs text-indigo-800">
                  {t('officerDashboard.duplicateCoordinateCount')}
                </dt>
                <dd className="text-xl font-bold text-indigo-900">
                  {context.duplicate_coordinate_count ?? 0}
                </dd>
              </div>
            </dl>
          ) : null}
        </div>

        {context && context.assignments.length > 0 ? (
          <ul
            aria-label={t('officerDashboard.scopeListLabel')}
            className="mt-4 flex flex-wrap gap-2"
          >
            {context.assignments.map((scope) => (
              <li
                key={scope.assignment_id}
                className="rounded-full border border-[var(--ls-border)] bg-slate-100 px-3 py-1 text-xs font-medium text-[var(--ls-ink)]"
              >
                {scope.department_name || t('officerDashboard.allDepartments')}
                {scope.jurisdiction_name ? ` • ${scope.jurisdiction_name}` : ''}
              </li>
            ))}
          </ul>
        ) : null}
      </header>

      {forbidden ? (
        <div
          role="alert"
          className="rounded-lg border border-red-300 bg-red-50 p-4 text-sm text-red-900"
        >
          <p className="font-semibold">{t('officerDashboard.forbiddenTitle')}</p>
          <p className="mt-1">{errorMsg}</p>
        </div>
      ) : null}

      {errorMsg && !forbidden ? (
        <div
          role="alert"
          className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950"
        >
          {errorMsg}
        </div>
      ) : null}

      <div className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-sm">
        <div className="mb-4 flex flex-wrap items-end gap-4">
          <div className="min-w-[220px] flex-1">
            <label htmlFor={searchInputId} className="block text-sm font-medium text-[var(--ls-ink)]">
              {t('officerDashboard.searchLabel')}
            </label>
            <input
              id={searchInputId}
              type="search"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder={t('officerDashboard.searchPlaceholder')}
              className="mt-1 w-full rounded-md border border-[var(--ls-border)] px-3 py-2 text-sm text-[var(--ls-ink)]"
            />
          </div>

          <div className="min-w-[180px]">
            <label htmlFor={statusSelectId} className="block text-sm font-medium text-[var(--ls-ink)]">
              {t('officerDashboard.statusFilterLabel')}
            </label>
            <select
              id={statusSelectId}
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
              className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)]"
            >
              <option value="">{t('officerDashboard.allStatuses')}</option>
              <option value="ASSIGNED">{t('status.ASSIGNED')}</option>
              <option value="IN_PROGRESS">{t('status.IN_PROGRESS')}</option>
              <option value="NEEDS_CLARIFICATION">{t('status.NEEDS_CLARIFICATION')}</option>
              <option value="RESOLUTION_PENDING_REVIEW">
                {t('status.RESOLUTION_PENDING_REVIEW')}
              </option>
            </select>
          </div>
        </div>

        {loading ? (
          <p className="text-sm text-[var(--ls-muted)]">{t('officerDashboard.loadingCases')}</p>
        ) : cases.length === 0 ? (
          <p className="text-sm text-[var(--ls-muted)]">{t('officerDashboard.emptyCases')}</p>
        ) : (
          <ul className="divide-y divide-[var(--ls-border)]" aria-label={t('officerDashboard.casesListLabel')}>
            {cases.map((item) => (
              <li key={item.id} className="py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-xs font-semibold text-[var(--ls-brand-800)]">{item.tracking_ref}</p>
                    <h2 className="text-base font-semibold text-[var(--ls-ink)]">{item.title}</h2>
                    <p className="text-xs text-[var(--ls-muted)]">
                      {item.category_name} • {item.taluka_name || item.locality}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="rounded bg-slate-100 px-2.5 py-1 text-xs font-medium text-[var(--ls-ink)]">
                      {item.status_label}
                    </span>
                    {item.sla_due_at ? (
                      <span className="text-xs text-[var(--ls-muted)]">
                        {t('officerDashboard.dueAtPrefix')} {formatDateTime(item.sla_due_at)}
                      </span>
                    ) : null}
                    {onSelectCase ? (
                      <button
                        type="button"
                        onClick={() => onSelectCase(item)}
                        className="rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)]"
                      >
                        {t('officerDashboard.openCaseAction')}
                      </button>
                    ) : null}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      {children}
    </section>
  )
}
