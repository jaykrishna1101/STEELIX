import React, { useEffect, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import { fetchGrievanceSlaBreakdown } from './api'
import type { SlaBreakdownResponse } from './types'

export interface SlaBreakdownCardProps {
  grievanceRefOrId: string
}

export const SlaBreakdownCard: React.FC<SlaBreakdownCardProps> = ({ grievanceRefOrId }) => {
  const { t, tDynamic, formatDateTime } = useLocale()
  const [data, setData] = useState<SlaBreakdownResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetchGrievanceSlaBreakdown(grievanceRefOrId)
      .then((res) => {
        if (!cancelled) {
          setData(res)
          setErrorMsg(null)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setErrorMsg(err instanceof Error ? err.message : t('slaMonitoring.loadError'))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [grievanceRefOrId, t])

  return (
    <section
      aria-labelledby="sla-breakdown-heading"
      className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-sm"
    >
      <h2 id="sla-breakdown-heading" className="text-lg font-semibold text-[var(--ls-ink)]">
        {t('slaMonitoring.heading')}
      </h2>

      {loading ? <p className="mt-2 text-sm text-[var(--ls-muted)]">{t('slaMonitoring.loading')}</p> : null}

      {errorMsg ? (
        <div role="alert" className="mt-3 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-900">
          {errorMsg}
        </div>
      ) : null}

      {data ? (
        <dl className="mt-3 grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
          <div className="min-w-0">
            <dt className="text-xs font-medium text-[var(--ls-muted)]">{t('slaMonitoring.healthLabel')}</dt>
            <dd className="min-w-0 break-words font-semibold text-[var(--ls-ink)]">
              {tDynamic(`slaMonitoring.health.${data.sla_health}`)}
            </dd>
          </div>
          <div className="min-w-0">
            <dt className="text-xs font-medium text-[var(--ls-muted)]">{t('slaMonitoring.dueAtLabel')}</dt>
            <dd className="min-w-0 break-words font-medium text-[var(--ls-ink)]">{formatDateTime(data.sla_due_at)}</dd>
          </div>
          <div className="min-w-0">
            <dt className="text-xs font-medium text-[var(--ls-muted)]">
              {t('slaMonitoring.calendarLabel')}
            </dt>
            <dd className="min-w-0 break-words text-[var(--ls-ink)]">
              {data.calendar_version} ({data.is_24x7_exempt ? t('slaMonitoring.mode24x7') : t('slaMonitoring.modeBusinessDays')})
            </dd>
          </div>
          <div className="min-w-0">
            <dt className="text-xs font-medium text-[var(--ls-muted)]">
              {t('slaMonitoring.skippedDaysLabel')}
            </dt>
            <dd className="min-w-0 break-words text-[var(--ls-ink)]">{data.non_working_days_skipped}</dd>
          </div>
          {data.critical_ack_due_at ? (
            <div className="min-w-0 sm:col-span-2">
              <dt className="text-xs font-medium text-red-700">
                {t('slaMonitoring.criticalAckLabel')}
              </dt>
              <dd className="min-w-0 break-words font-semibold text-red-900">
                {formatDateTime(data.critical_ack_due_at)}
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}
    </section>
  )
}
