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
import { fetchGrievanceAuditComparison, LokSunoApiError } from '../../services/loksunoApi'
import type { AuditComparisonFilters, AuditComparisonResponse } from '../../types/officer'
import { AuditEventFilters } from './AuditEventFilters'
import { AuditEventList } from './AuditEventList'

const PAGE_SIZE = 20

const INITIAL_FILTERS: AuditComparisonFilters = {
  event_type: '',
  actor_type: '',
  field_name: '',
  date_from: '',
  date_to: '',
  limit: PAGE_SIZE,
  offset: 0,
}

export interface AuditComparisonPanelProps {
  initialRefOrId?: string
  embedded?: boolean
  authReady?: boolean
  userId?: string | null
}

export const AuditComparisonSection: React.FC<AuditComparisonPanelProps> = ({
  initialRefOrId = '',
  embedded = false,
  authReady = true,
  userId = null,
}) => {
  const { t } = useLocale()
  const baseId = useId()

  const [refDraft, setRefDraft] = useState<string>(() => {
    if (initialRefOrId) return initialRefOrId
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search)
      return params.get('ref') ?? params.get('trackingRef') ?? ''
    }
    return ''
  })
  const [activeRef, setActiveRef] = useState<string>(() => {
    if (initialRefOrId) return initialRefOrId
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search)
      return params.get('ref') ?? params.get('trackingRef') ?? ''
    }
    return ''
  })

  const [filters, setFilters] = useState<AuditComparisonFilters>(INITIAL_FILTERS)
  const [data, setData] = useState<AuditComparisonResponse | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [accessDenied, setAccessDenied] = useState<boolean>(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const effectiveRef = embedded && initialRefOrId ? initialRefOrId : activeRef
  const effectiveData = authReady ? data : null
  const effectiveAccessDenied = authReady ? accessDenied : false
  const effectiveLoadError = authReady ? loadError : null

  const loadAudit = useCallback(async () => {
    if (!effectiveRef.trim()) return
    setIsLoading(true)
    setLoadError(null)
    setAccessDenied(false)
    try {
      const response = await fetchGrievanceAuditComparison(effectiveRef.trim(), filters)
      setData(response)
    } catch (err) {
      if (err instanceof LokSunoApiError && err.status === 403) {
        setAccessDenied(true)
        setData(null)
      } else if (err instanceof LokSunoApiError && err.message) {
        setLoadError(err.message)
      } else {
        setLoadError(t('officerAudit.loadError'))
      }
    } finally {
      setIsLoading(false)
    }
  }, [effectiveRef, filters, t])

  useEffect(() => {
    if (!authReady || !effectiveRef.trim()) return
    const timer = window.setTimeout(() => {
      void loadAudit()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [authReady, userId, effectiveRef, loadAudit])

  const handleSubmitRef = (e: React.FormEvent) => {
    e.preventDefault()
    setFilters((prev) => ({ ...prev, offset: 0 }))
    setActiveRef(refDraft.trim())
  }

  const handleChangeFilter = <K extends keyof AuditComparisonFilters>(
    key: K,
    value: AuditComparisonFilters[K],
  ) => {
    setFilters((prev) => ({ ...prev, [key]: value, offset: 0 }))
  }

  const handleResetFilters = () => {
    setFilters(INITIAL_FILTERS)
  }

  const offset = filters.offset ?? 0

  return (
    <div className="space-y-5">
      {effectiveAccessDenied ? (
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
          {!embedded && (
            <section className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
              <h1 className="text-lg font-semibold text-[var(--ls-ink)]">{t('officerAudit.heading')}</h1>
              <p className="mt-1 text-xs text-[var(--ls-muted)]">{t('officerAudit.subheading')}</p>

              <form onSubmit={handleSubmitRef} className="mt-4 flex flex-wrap items-end gap-3">
                <div className="min-w-64 flex-1">
                  <label
                    htmlFor={`${baseId}-ref`}
                    className="block text-xs font-medium text-[var(--ls-ink)]"
                  >
                    {t('officerAudit.grievanceRefLabel')}
                  </label>
                  <input
                    id={`${baseId}-ref`}
                    type="text"
                    value={refDraft}
                    onChange={(e) => setRefDraft(e.target.value)}
                    placeholder={t('officerAudit.grievanceRefPlaceholder')}
                    className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-sm text-[var(--ls-ink)]"
                  />
                </div>
                <button
                  type="submit"
                  className="rounded-md bg-[var(--ls-brand-800)] px-4 py-1.5 text-sm font-medium text-white hover:bg-[var(--ls-brand-700)] focus:outline-none focus:ring-2 focus:ring-slate-500"
                >
                  {t('officerAudit.inspectButton')}
                </button>
              </form>
            </section>
          )}

          {!effectiveRef.trim() ? (
            <section className="rounded-lg border border-[var(--ls-border)] bg-white p-8 text-center shadow-xs">
              <p className="text-sm text-[var(--ls-muted)]">{t('officerAudit.enterRefPrompt')}</p>
            </section>
          ) : (
            <>
              <AuditEventFilters
                filters={filters}
                availableEventTypes={effectiveData?.available_event_types ?? []}
                allowedFields={effectiveData?.allowed_fields ?? {}}
                onChangeFilter={handleChangeFilter}
                onReset={handleResetFilters}
              />

              {effectiveLoadError ? (
                <section
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800"
                >
                  <span>{effectiveLoadError}</span>
                  <button
                    type="button"
                    onClick={() => void loadAudit()}
                    className="rounded-md border border-red-300 bg-white px-3 py-1 text-xs font-medium text-red-800 hover:bg-red-100"
                  >
                    {t('officerPerformance.retry')}
                  </button>
                </section>
              ) : null}

              {isLoading && !effectiveData ? (
                <OfficerContentSkeleton label={t('officerAudit.loading')} />
              ) : effectiveData ? (
                effectiveData.provider_status === 'unavailable' ? (
                  <section
                    role="status"
                    className="rounded-lg border border-amber-200 bg-amber-50 p-6 shadow-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className="text-sm font-semibold text-amber-950">
                        {t('officerAudit.providerUnavailableHeading')}
                      </h2>
                      <span className="rounded-full border border-amber-300 bg-white px-2.5 py-0.5 text-xs font-medium text-amber-900">
                        {t('officerPerformance.unavailableBadge')}
                      </span>
                    </div>
                    <p className="mt-2 text-xs text-amber-900">
                      {effectiveData.unavailable_reason ?? t('officerAudit.providerUnavailableFallback')}
                    </p>
                  </section>
                ) : effectiveData.is_empty ? (
                  <section className="rounded-lg border border-[var(--ls-border)] bg-white p-8 text-center shadow-xs">
                    <h2 className="text-base font-semibold text-[var(--ls-ink)]">
                      {t('officerAudit.emptyHeading')}
                    </h2>
                    <p className="mt-1 text-sm text-[var(--ls-muted)]">{t('officerAudit.emptyBody')}</p>
                  </section>
                ) : (
                  <>
                    <AuditEventList events={effectiveData.events} />

                    <div className="flex items-center justify-between rounded-lg border border-[var(--ls-border)] bg-white px-4 py-3 text-xs text-[var(--ls-muted)]">
                      <span>
                        {offset + 1}–{offset + effectiveData.events.length} / {effectiveData.pagination.total}
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={offset === 0}
                          onClick={() =>
                            setFilters((prev) => ({
                              ...prev,
                              offset: Math.max(0, (prev.offset ?? 0) - PAGE_SIZE),
                            }))
                          }
                          className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 font-medium text-[var(--ls-ink)] disabled:opacity-40"
                        >
                          {t('officerQueue.prevPage')}
                        </button>
                        <button
                          type="button"
                          disabled={!effectiveData.pagination.has_more}
                          onClick={() =>
                            setFilters((prev) => ({
                              ...prev,
                              offset: (prev.offset ?? 0) + PAGE_SIZE,
                            }))
                          }
                          className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 font-medium text-[var(--ls-ink)] disabled:opacity-40"
                        >
                          {t('officerQueue.nextPage')}
                        </button>
                      </div>
                    </div>
                  </>
                )
              ) : null}
            </>
          )}
        </>
      )}
    </div>
  )
}

export const AuditComparisonPanelContent: React.FC<AuditComparisonPanelProps> = ({
  initialRefOrId = '',
}) => {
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
    return <OfficerShellSkeleton label={t('officerAudit.loading')} activePath="/officer/audit" />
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
      title={t('officerAudit.navTab')}
      subtitle={t('officerAudit.portalSubtitle')}
      navItems={getOfficerNavItems('/officer/audit')}
      userLabel={authSession.email}
      onSignOut={() => void signOutAndRedirectToLogin()}
      helpHref="/help"
    >
      <AuditComparisonSection
        initialRefOrId={initialRefOrId}
        authReady={authSession.isAuthenticated}
        userId={authSession.userId}
      />
    </WorkspaceShell>
  )
}

export const AuditComparisonPanel: React.FC<AuditComparisonPanelProps> = (props) => (
  <AccessibilityProvider>
    <LocaleProvider>
      <AuditComparisonPanelContent {...props} />
    </LocaleProvider>
  </AccessibilityProvider>
)

export default AuditComparisonPanel
