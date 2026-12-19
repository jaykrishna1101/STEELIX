import React, { useCallback, useEffect, useState } from 'react'
import { AccessibilityProvider } from '../../accessibility/AccessibilityContext'
import { CitizenLoginPage } from '../public/AuthPages'
import { WorkspaceShell } from '../../components/WorkspaceShell'
import { useAutoRefresh } from '../../hooks/useAutoRefresh'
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
  decideOfficerCorrectionRequest,
  fetchOfficerCorrectionRequests,
  LokSunoApiError,
} from '../../services/loksunoApi'
import type { OfficerCorrectionQueueResponse } from '../../types/citizen'

export interface OfficerCorrectionQueueSectionProps {
  authReady?: boolean
  userId?: string | null
}

export const OfficerCorrectionQueueSection: React.FC<OfficerCorrectionQueueSectionProps> = ({
  authReady = true,
  userId = null,
}) => {
  const { t, formatDateTime } = useLocale()

  const [data, setData] = useState<OfficerCorrectionQueueResponse | null>(null)
  const [decisionReasons, setDecisionReasons] = useState<Record<string, string>>({})
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [accessDenied, setAccessDenied] = useState<boolean>(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [actionFeedback, setActionFeedback] = useState<string | null>(null)

  const loadQueue = useCallback(
    async (silent = false) => {
      if (!silent) {
        setIsLoading(true)
        setLoadError(null)
        setAccessDenied(false)
      }
      try {
        const res = await fetchOfficerCorrectionRequests()
        setData(res)
      } catch (err) {
        if (!silent) {
          if (err instanceof LokSunoApiError && err.status === 403) {
            setAccessDenied(true)
            setData(null)
          } else if (err instanceof LokSunoApiError && err.message) {
            setLoadError(err.message)
          } else {
            setLoadError(t('corrections.officerLoadError'))
          }
        }
      } finally {
        if (!silent) {
          setIsLoading(false)
        }
      }
    },
    [t],
  )

  useEffect(() => {
    if (!authReady) return
    const timer = window.setTimeout(() => {
      void loadQueue()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [authReady, userId, loadQueue])

  useAutoRefresh(
    () => loadQueue(true),
    Boolean(authReady && !accessDenied),
    10000,
  )

  const handleDecision = async (requestId: string, approve: boolean) => {
    const reason = (decisionReasons[requestId] ?? '').trim()
    if (reason.length < 5) {
      setActionFeedback(t('corrections.decisionRequired'))
      return
    }
    setActionFeedback(null)
    try {
      await decideOfficerCorrectionRequest(requestId, approve, reason)
      setActionFeedback(
        approve ? t('corrections.approveSuccess') : t('corrections.rejectSuccess'),
      )
      await loadQueue()
    } catch (err) {
      if (err instanceof LokSunoApiError && err.message) {
        setActionFeedback(err.message)
      }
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
            <h1 className="text-lg font-semibold text-[var(--ls-ink)]">
              {t('corrections.officerHeading')}
            </h1>
            <p className="mt-1 text-xs text-[var(--ls-muted)]">{t('corrections.officerSubheading')}</p>
            {data && !data.p1_audit_writer_available ? (
              <p className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-950">
                {data.p1_unavailable_reason ?? t('corrections.p1PendingNotice')}
              </p>
            ) : null}
          </section>

          {actionFeedback ? (
            <p
              role="status"
              className="rounded-lg border border-[var(--ls-border)] bg-white px-4 py-3 text-xs text-[var(--ls-ink)]"
            >
              {actionFeedback}
            </p>
          ) : null}

          {loadError ? (
            <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-xs text-red-800">
              {loadError}
            </p>
          ) : null}

          {isLoading && !data ? (
            <OfficerContentSkeleton label={t('corrections.loading')} />
          ) : data ? (
            data.requests.length === 0 ? (
              <section className="rounded-lg border border-[var(--ls-border)] bg-white p-8 text-center shadow-xs">
                <p className="text-sm text-[var(--ls-muted)]">{t('corrections.emptyQueue')}</p>
              </section>
            ) : (
              <ul className="space-y-4">
                {data.requests.map((req) => (
                  <li
                    key={req.id}
                    className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs">
                        <span className="font-semibold tabular-nums text-[var(--ls-ink)]">
                          {req.tracking_ref}
                        </span>
                        <span className="rounded border border-[var(--ls-border)] bg-slate-100 px-2 py-0.5 font-medium text-[var(--ls-ink)]">
                          {t(`corrections.statuses.${req.status}`)}
                        </span>
                      </div>
                      <span className="text-xs tabular-nums text-[var(--ls-muted)]">
                        {formatDateTime(req.created_at)}
                      </span>
                    </div>

                    <p className="mt-2 text-xs text-[var(--ls-ink)]">{req.correction_reason}</p>

                    <div className="mt-3 space-y-1.5 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3 text-xs">
                      {req.changes.map((c) => (
                        <div key={c.field_name} className="flex flex-wrap gap-2">
                          <span className="font-semibold text-[var(--ls-ink)]">{c.field_label}:</span>
                          <span className="text-[var(--ls-muted)]">
                            {c.previous_value ?? '—'} →{' '}
                            <strong className="text-[var(--ls-ink)]">
                              {c.requested_value ?? '—'}
                            </strong>
                          </span>
                        </div>
                      ))}
                    </div>

                    {req.status === 'PENDING' ? (
                      <div className="mt-4 flex flex-wrap items-end gap-2">
                        <div className="min-w-56 flex-1">
                          <label
                            htmlFor={`decision-${req.id}`}
                            className="block text-xs font-medium text-[var(--ls-ink)]"
                          >
                            {t('corrections.decisionLabel')}
                          </label>
                          <input
                            id={`decision-${req.id}`}
                            type="text"
                            value={decisionReasons[req.id] ?? ''}
                            onChange={(e) =>
                              setDecisionReasons((prev) => ({
                                ...prev,
                                [req.id]: e.target.value,
                              }))
                            }
                            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                          />
                        </div>
                        <button
                          type="button"
                          disabled={!data.p1_audit_writer_available}
                          onClick={() => void handleDecision(req.id, true)}
                          className="rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-40"
                        >
                          {t('corrections.approveButton')}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDecision(req.id, false)}
                          className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
                        >
                          {t('corrections.rejectButton')}
                        </button>
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            )
          ) : null}
        </>
      )}
    </div>
  )
}

export const OfficerCorrectionQueuePageContent: React.FC = () => {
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
      <OfficerShellSkeleton label={t('corrections.loading')} activePath="/officer/escalations" />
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
      title={t('corrections.navTab')}
      subtitle={t('corrections.officerSubtitle')}
      navItems={getOfficerNavItems('/officer/escalations')}
      userLabel={authSession.email}
      onSignOut={() => void signOutAndRedirectToLogin()}
      helpHref="/help"
    >
      <OfficerCorrectionQueueSection
        authReady={authSession.isAuthenticated}
        userId={authSession.userId}
      />
    </WorkspaceShell>
  )
}

export const OfficerCorrectionQueuePage: React.FC = () => (
  <AccessibilityProvider>
    <LocaleProvider>
      <OfficerCorrectionQueuePageContent />
    </LocaleProvider>
  </AccessibilityProvider>
)

export default OfficerCorrectionQueuePage
