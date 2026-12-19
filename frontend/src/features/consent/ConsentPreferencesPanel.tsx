import React, { useCallback, useEffect, useId, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import { LokSunoApiError } from '../../services/loksunoApi'
import { fetchMyConsents, grantMyConsent, revokeMyConsent } from './consentApi'
import type { ConsentListResponse, ConsentPurpose, ConsentRecord } from './consentTypes'

interface ConsentPreferencesPanelProps {
  loadConsentsFn?: () => Promise<ConsentListResponse>
  grantConsentFn?: (payload: {
    purpose: ConsentPurpose
    consent_version: string
    context_note?: string
  }) => Promise<ConsentRecord>
  revokeConsentFn?: (consentId: string, reason?: string) => Promise<ConsentRecord>
}

export const ConsentPreferencesPanel: React.FC<ConsentPreferencesPanelProps> = ({
  loadConsentsFn = fetchMyConsents,
  grantConsentFn = grantMyConsent,
  revokeConsentFn = revokeMyConsent,
}) => {
  const { t, tDynamic, formatDateTime } = useLocale()
  const headingId = useId()
  const [data, setData] = useState<ConsentListResponse | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [busyPurpose, setBusyPurpose] = useState<ConsentPurpose | null>(null)
  const [announcement, setAnnouncement] = useState('')

  const refresh = useCallback(async () => {
    setIsLoading(true)
    setErrorMessage(null)
    try {
      const res = await loadConsentsFn()
      setData(res)
    } catch (err) {
      setErrorMessage(
        err instanceof LokSunoApiError ? err.message : t('consent.loadError'),
      )
    } finally {
      setIsLoading(false)
    }
  }, [loadConsentsFn, t])

  useEffect(() => {
    let active = true
    void loadConsentsFn()
      .then((res) => {
        if (!active) return
        setData(res)
        setIsLoading(false)
      })
      .catch((err: unknown) => {
        if (!active) return
        setErrorMessage(
          err instanceof LokSunoApiError ? err.message : t('consent.loadError'),
        )
        setIsLoading(false)
      })
    return () => {
      active = false
    }
  }, [loadConsentsFn, t])

  const latestRecordForPurpose = (purpose: ConsentPurpose): ConsentRecord | null => {
    if (!data) return null
    return data.records.find((r) => r.purpose === purpose) ?? null
  }

  const handleGrant = async (purpose: ConsentPurpose, version: string) => {
    setBusyPurpose(purpose)
    setErrorMessage(null)
    try {
      await grantConsentFn({
        purpose,
        consent_version: version,
        context_note: 'Citizen profile consent preference',
      })
      setAnnouncement(t('consent.grantedAnnouncement'))
      await refresh()
    } catch (err) {
      setErrorMessage(
        err instanceof LokSunoApiError ? err.message : t('consent.actionError'),
      )
    } finally {
      setBusyPurpose(null)
    }
  }

  const handleRevoke = async (purpose: ConsentPurpose, consentId: string) => {
    setBusyPurpose(purpose)
    setErrorMessage(null)
    try {
      await revokeConsentFn(consentId, 'Revoked by citizen from profile preferences')
      setAnnouncement(t('consent.revokedAnnouncement'))
      await refresh()
    } catch (err) {
      setErrorMessage(
        err instanceof LokSunoApiError ? err.message : t('consent.actionError'),
      )
    } finally {
      setBusyPurpose(null)
    }
  }

  return (
    <section
      aria-labelledby={headingId}
      className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs sm:p-8"
    >
      <p role="status" aria-live="polite" className="sr-only">
        {announcement}
      </p>

      <div className="border-b border-[var(--ls-border)] pb-4">
        <h2 id={headingId} className="text-lg font-semibold text-[var(--ls-ink)]">
          {t('consent.sectionTitle')}
        </h2>
        <p className="mt-1 text-sm text-[var(--ls-muted)]">{t('consent.sectionSubtitle')}</p>
      </div>

      {data?.persistence_mode === 'migration_pending' ? (
        <p className="mt-4 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-950">
          {t('consent.migrationPendingNotice')}
        </p>
      ) : null}

      {errorMessage ? (
        <div
          role="alert"
          className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900"
        >
          <span>{errorMessage}</span>
          <button
            type="button"
            onClick={() => void refresh()}
            className="rounded border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-900"
          >
            {t('common.retry')}
          </button>
        </div>
      ) : null}

      {isLoading ? (
        <div role="status" aria-live="polite" aria-label={t('consent.loading')} className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-2 animate-pulse">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-32 rounded-lg border border-[#e5e5e5] bg-[#f5f5f5] p-4 space-y-3">
              <div className="h-4 w-48 rounded bg-[#e5e5e5]" />
              <div className="h-3 w-full rounded bg-[#e5e5e5]" />
              <div className="h-8 w-28 rounded bg-[#14213d]/15" />
            </div>
          ))}
          <span className="sr-only">{t('consent.loading')}</span>
        </div>
      ) : data ? (
        <ul className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-2">
          {data.purposes.map((item) => {
            const latest = latestRecordForPurpose(item.purpose)
            const isGranted = latest?.status === 'GRANTED'
            const isRevoked = latest?.status === 'REVOKED'
            const isBusy = busyPurpose === item.purpose
            const disabledForMigration = data.persistence_mode === 'migration_pending'

            return (
              <li
                key={item.purpose}
                className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/60 p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
                        {tDynamic(`consent.purposes.${item.purpose}.title`, undefined, item.title)}
                      </h3>
                      <span
                        translate="no"
                        className="notranslate rounded border border-[var(--ls-border)] bg-white px-2 py-0.5 font-mono text-xs text-[var(--ls-ink)]"
                      >
                        {item.active_version}
                      </span>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                          isGranted
                            ? 'bg-emerald-100 text-emerald-900'
                            : isRevoked
                              ? 'bg-amber-100 text-amber-950'
                              : 'bg-slate-200 text-[var(--ls-ink)]'
                        }`}
                      >
                        {isGranted
                          ? t('consent.statusGranted')
                          : isRevoked
                            ? t('consent.statusRevoked')
                            : t('consent.statusNotGranted')}
                      </span>
                    </div>

                    <p className="text-xs leading-relaxed text-[var(--ls-muted)]">
                      {tDynamic(
                        `consent.purposes.${item.purpose}.description`,
                        undefined,
                        item.description,
                      )}
                    </p>

                    {latest ? (
                      <p className="text-xs text-[var(--ls-muted)]">
                        {latest.status === 'GRANTED'
                          ? t('consent.grantedAt', {
                              time: formatDateTime(latest.granted_at),
                              version: latest.consent_version,
                            })
                          : t('consent.revokedAt', {
                              time: formatDateTime(latest.revoked_at ?? latest.granted_at),
                              version: latest.consent_version,
                            })}
                      </p>
                    ) : null}
                  </div>

                  <div className="flex items-center gap-2">
                    {!isGranted ? (
                      <button
                        type="button"
                        disabled={isBusy || disabledForMigration}
                        aria-busy={isBusy}
                        onClick={() => void handleGrant(item.purpose, item.active_version)}
                        className="rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-medium text-white hover:bg-[var(--ls-brand-700)] disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {t('consent.grantButton')}
                      </button>
                    ) : item.revocable && latest ? (
                      <button
                        type="button"
                        disabled={isBusy || disabledForMigration}
                        aria-busy={isBusy}
                        onClick={() => void handleRevoke(item.purpose, latest.id)}
                        className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {t('consent.revokeButton')}
                      </button>
                    ) : (
                      <span className="text-xs text-[var(--ls-muted)]">
                        {t('consent.requiredForSubmission')}
                      </span>
                    )}
                  </div>
                </div>
              </li>
            )
          })}
        </ul>
      ) : null}
    </section>
  )
}
