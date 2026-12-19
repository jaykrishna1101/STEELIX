import React, { useEffect, useId, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import { evaluateEscalations, fetchEscalations } from './api'
import type { EscalationListResponse } from './types'

export const SlaEscalationPanel: React.FC = () => {
  const { t, tDynamic } = useLocale()
  const tierSelectId = useId()
  const [data, setData] = useState<EscalationListResponse | null>(null)
  const [tierFilter, setTierFilter] = useState('')
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [statusMsg, setStatusMsg] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetchEscalations(tierFilter || undefined)
      .then((res) => {
        if (!cancelled) {
          setData(res)
          setErrorMsg(null)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setErrorMsg(err instanceof Error ? err.message : t('slaEscalation.loadError'))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [tierFilter, t])

  async function handleRunCheck() {
    setRunning(true)
    setErrorMsg(null)
    setStatusMsg(null)
    try {
      const res = await evaluateEscalations()
      setStatusMsg(
        t('slaEscalation.evaluateSummary', {
          created: String(res.newly_escalated_count),
          skipped: String(res.duplicate_skipped_count),
        }),
      )
      const refreshed = await fetchEscalations(tierFilter || undefined)
      setData(refreshed)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('slaEscalation.evaluateError'))
    } finally {
      setRunning(false)
    }
  }

  return (
    <section
      aria-labelledby="sla-escalation-heading"
      className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="sla-escalation-heading" className="text-lg font-semibold text-[var(--ls-ink)]">
          {t('slaEscalation.heading')}
        </h2>
        <button
          type="button"
          disabled={running}
          onClick={() => void handleRunCheck()}
          className="rounded-md bg-amber-700 px-3 py-1.5 text-sm font-semibold text-white hover:bg-amber-800 disabled:opacity-60"
        >
          {running ? t('slaEscalation.evaluating') : t('slaEscalation.evaluateAction')}
        </button>
      </div>

      <div className="mt-3 max-w-xs">
        <label htmlFor={tierSelectId} className="block text-sm font-medium text-[var(--ls-ink)]">
          {t('slaEscalation.tierFilterLabel')}
        </label>
        <select
          id={tierSelectId}
          value={tierFilter}
          onChange={(event) => setTierFilter(event.target.value)}
          className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)]"
        >
          <option value="">{t('slaEscalation.allTiers')}</option>
          <option value="L2_CRITICAL_ACK">{t('slaEscalation.tiers.L2_CRITICAL_ACK')}</option>
          <option value="L2_OVERDUE">{t('slaEscalation.tiers.L2_OVERDUE')}</option>
          <option value="L1_WARNING">{t('slaEscalation.tiers.L1_WARNING')}</option>
        </select>
      </div>

      {data?.evaluation_mode === 'computed_migration_pending' ? (
        <p className="mt-3 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">
          {t('slaEscalation.migrationNotice')}
        </p>
      ) : null}

      {errorMsg ? (
        <div role="alert" className="mt-3 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-900">
          {errorMsg}
        </div>
      ) : null}

      {statusMsg ? (
        <div
          role="status"
          className="mt-3 rounded border border-emerald-300 bg-emerald-50 p-3 text-sm text-emerald-950"
        >
          {statusMsg}
        </div>
      ) : null}

      <div className="mt-4">
        {loading ? (
          <p className="text-sm text-[var(--ls-muted)]">{t('slaEscalation.loading')}</p>
        ) : data && data.items.length > 0 ? (
          <ul className="space-y-2" aria-label={t('slaEscalation.listLabel')}>
            {data.items.map((item) => (
              <li
                key={item.grievance_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--ls-border)] p-3 text-sm"
              >
                <div>
                  <p className="text-xs font-semibold text-[var(--ls-brand-800)]">{item.tracking_ref}</p>
                  <p className="font-semibold text-[var(--ls-ink)]">{item.title}</p>
                </div>
                <div className="text-right">
                  <span className="rounded bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-950">
                    {tDynamic(`slaEscalation.tiers.${item.escalation_tier}`)}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-[var(--ls-muted)]">{t('slaEscalation.empty')}</p>
        )}
      </div>
    </section>
  )
}
