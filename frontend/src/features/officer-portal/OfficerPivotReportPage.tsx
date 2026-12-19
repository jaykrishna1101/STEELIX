import React, { useCallback, useEffect, useState } from 'react'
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
import {
  fetchOfficerPivotDrilldown,
  fetchOfficerPivotReport,
  LokSunoApiError,
} from '../../services/loksunoApi'
import type {
  PivotCell,
  PivotDrilldownResponse,
  PivotFilters,
  PivotReportResponse,
} from '../../types/officer'
import { PivotBuilderControls } from './PivotBuilderControls'
import { PivotDrilldownPanel } from './PivotDrilldownPanel'
import { PivotMatrixTable } from './PivotMatrixTable'

const INITIAL_FILTERS: PivotFilters = {
  row_dimension: 'department',
  col_dimension: 'priority',
  measure: 'total_intake',
  aggregation: 'count',
  data_source: 'LIVE_OPERATIONAL',
  department_id: '',
  jurisdiction_id: '',
  category: '',
  priority: '',
  status: '',
  date_from: '',
  date_to: '',
}

export interface OfficerPivotSectionProps {
  authReady?: boolean
  userId?: string | null
}

export const OfficerPivotSection: React.FC<OfficerPivotSectionProps> = ({
  authReady = true,
  userId = null,
}) => {
  const { t } = useLocale()

  const [filters, setFilters] = useState<PivotFilters>(INITIAL_FILTERS)
  const [report, setReport] = useState<PivotReportResponse | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [accessDenied, setAccessDenied] = useState<boolean>(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [activeDrill, setActiveDrill] = useState<{
    cell: PivotCell
    rowLabel: string
    colLabel: string
  } | null>(null)
  const [drillData, setDrillData] = useState<PivotDrilldownResponse | null>(null)
  const [drillLoading, setDrillLoading] = useState<boolean>(false)
  const [drillError, setDrillError] = useState<string | null>(null)

  const loadPivot = useCallback(async () => {
    setIsLoading(true)
    setLoadError(null)
    setAccessDenied(false)
    try {
      const res = await fetchOfficerPivotReport(filters)
      setReport(res)
    } catch (err) {
      if (err instanceof LokSunoApiError && err.status === 403) {
        setAccessDenied(true)
        setReport(null)
      } else if (err instanceof LokSunoApiError && err.message) {
        setLoadError(err.message)
      } else {
        setLoadError(t('officerPivot.loadError'))
      }
    } finally {
      setIsLoading(false)
    }
  }, [filters, t])

  useEffect(() => {
    if (!authReady) return
    const timer = window.setTimeout(() => {
      void loadPivot()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [authReady, userId, loadPivot])

  const handleChangeFilter = <K extends keyof PivotFilters>(key: K, value: PivotFilters[K]) => {
    setActiveDrill(null)
    setDrillData(null)
    setDrillError(null)
    setFilters((prev) => ({ ...prev, [key]: value }))
  }

  const handleReset = () => {
    setActiveDrill(null)
    setDrillData(null)
    setDrillError(null)
    setFilters(INITIAL_FILTERS)
  }

  const loadDrilldownPage = async (
    cell: PivotCell,
    rowLabel: string,
    colLabel: string,
    offset: number,
  ) => {
    if (!report) return
    setActiveDrill({ cell, rowLabel, colLabel })
    setDrillLoading(true)
    setDrillError(null)
    try {
      const res = await fetchOfficerPivotDrilldown({
        row_dimension: report.row_dimension,
        row_key: cell.row_key,
        col_dimension: report.col_dimension,
        col_key: cell.col_key,
        measure: report.measure,
        filters,
        limit: 20,
        offset,
      })
      setDrillData(res)
    } catch (err) {
      if (err instanceof LokSunoApiError && err.message) {
        setDrillError(err.message)
      } else {
        setDrillError(t('officerPivot.drilldownError'))
      }
    } finally {
      setDrillLoading(false)
    }
  }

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
              <h1 className="text-lg font-semibold text-[var(--ls-ink)]">{t('officerPivot.heading')}</h1>
              <p className="mt-1 text-xs text-[var(--ls-muted)]">{t('officerPivot.subheading')}</p>
            </section>

            <PivotBuilderControls
              filters={filters}
              filterOptions={report?.filter_options}
              validMeasureAggregations={report?.valid_measure_aggregations ?? {}}
              onChangeFilter={handleChangeFilter}
              onReset={handleReset}
            />

            {loadError ? (
              <section
                role="alert"
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800"
              >
                <span>{loadError}</span>
                <button
                  type="button"
                  onClick={() => void loadPivot()}
                  className="rounded-md border border-red-300 bg-white px-3 py-1 text-xs font-medium text-red-800"
                >
                  {t('officerPerformance.retry')}
                </button>
              </section>
            ) : null}

            {isLoading && !report ? (
              <OfficerContentSkeleton label={t('officerPivot.loading')} />
            ) : report ? (
              !report.measure_available ? (
                <section
                  role="status"
                  className="rounded-lg border border-amber-200 bg-amber-50 p-5 text-xs text-amber-950"
                >
                  {report.unavailable_reason}
                </section>
              ) : report.is_empty ? (
                <section className="rounded-lg border border-[var(--ls-border)] bg-white p-8 text-center shadow-xs">
                  <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                    {t('officerPivot.emptyHeading')}
                  </h2>
                  <p className="mt-1 text-sm text-[var(--ls-muted)]">{t('officerPivot.emptyBody')}</p>
                </section>
              ) : (
                <PivotMatrixTable
                  report={report}
                  onDrilldownCell={(cell, rLbl, cLbl) => void loadDrilldownPage(cell, rLbl, cLbl, 0)}
                />
              )
            ) : null}

            {activeDrill ? (
              <PivotDrilldownPanel
                rowLabel={activeDrill.rowLabel}
                colLabel={activeDrill.colLabel}
                data={drillData}
                isLoading={drillLoading}
                errorMessage={drillError}
                onClose={() => {
                  setActiveDrill(null)
                  setDrillData(null)
                }}
                onPageChange={(nextOffset) =>
                  void loadDrilldownPage(
                    activeDrill.cell,
                    activeDrill.rowLabel,
                    activeDrill.colLabel,
                    nextOffset,
                  )
                }
              />
            ) : null}
          </>
        )}
      </div>
  )
}

export const OfficerPivotReportPageContent: React.FC = () => {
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
    return <OfficerShellSkeleton label={t('officerPivot.loading')} activePath="/officer/analytics" />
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
      title={t('officerPivot.navTab')}
      subtitle={t('officerPivot.portalSubtitle')}
      navItems={getOfficerNavItems('/officer/analytics')}
      userLabel={authSession.email}
      onSignOut={() => void signOutAndRedirectToLogin()}
      helpHref="/help"
    >
      <OfficerPivotSection authReady={authSession.isAuthenticated} userId={authSession.userId} />
    </WorkspaceShell>
  )
}

export const OfficerPivotReportPage: React.FC = () => (
  <AccessibilityProvider>
    <LocaleProvider>
      <OfficerPivotReportPageContent />
    </LocaleProvider>
  </AccessibilityProvider>
)

export default OfficerPivotReportPage
