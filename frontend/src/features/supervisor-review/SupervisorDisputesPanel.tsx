import React, { useEffect, useId, useState } from 'react'
import { LifecycleEvidenceGallery } from '../../components/LifecycleEvidenceGallery'
import { useLocale } from '../../i18n/localeContextState'
import { LokSunoApiError } from '../../services/loksunoApi'
import { requestStaffLifecycleSignedUrl } from '../status-transitions/api'
import { fetchSupervisorDisputes, submitSupervisorDisputeDecision } from './api'
import type {
  DisputeQueueFilterMode,
  SupervisorDisputeDecisionKind,
  SupervisorDisputeQueueItem,
} from './types'

export const SupervisorDisputesPanel: React.FC = () => {
  const { t, formatDateTime } = useLocale()
  const filterSelectId = useId()
  const noteInputId = useId()
  const [filterMode, setFilterMode] = useState<DisputeQueueFilterMode>('pending')
  const [items, setItems] = useState<SupervisorDisputeQueueItem[]>([])
  const [selectedDispute, setSelectedDispute] = useState<SupervisorDisputeQueueItem | null>(null)
  const [decisionNote, setDecisionNote] = useState('')
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [statusMsg, setStatusMsg] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetchSupervisorDisputes(filterMode)
      .then((res) => {
        if (cancelled) return
        setItems(res.items)
        setErrorMsg(null)
      })
      .catch((err) => {
        if (cancelled) return
        if (err instanceof LokSunoApiError && err.status === 403) {
          setErrorMsg(t('supervisorReview.forbiddenMessage'))
        } else {
          setErrorMsg(err instanceof Error ? err.message : t('supervisorReview.disputes.loadError'))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [filterMode, t])

  async function handleDisputeDecision(decision: SupervisorDisputeDecisionKind) {
    if (!selectedDispute || decisionNote.trim().length < 5) {
      setErrorMsg(t('supervisorReview.noteRequiredError'))
      return
    }
    setSubmitting(true)
    setErrorMsg(null)
    setStatusMsg(null)
    try {
      const result = await submitSupervisorDisputeDecision(selectedDispute.dispute_id, {
        decision,
        decision_note: decisionNote.trim(),
      })
      setStatusMsg(
        t('supervisorReview.disputes.decisionSuccess', {
          ref: result.tracking_ref,
          status: result.status_label,
        }),
      )
      setSelectedDispute(null)
      setDecisionNote('')
      const refreshed = await fetchSupervisorDisputes(filterMode)
      setItems(refreshed.items)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('supervisorReview.disputes.decisionError'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section
      aria-labelledby="supervisor-disputes-heading"
      className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-sm"
    >
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
            {t('supervisorReview.disputes.eyebrow')}
          </p>
          <h2 id="supervisor-disputes-heading" className="text-lg font-semibold text-[var(--ls-ink)]">
            {t('supervisorReview.disputes.heading')}
          </h2>
        </div>

        <div className="min-w-[200px]">
          <label htmlFor={filterSelectId} className="block text-sm font-medium text-[var(--ls-ink)]">
            {t('supervisorReview.disputes.filterLabel')}
          </label>
          <select
            id={filterSelectId}
            value={filterMode}
            onChange={(event) => {
              setLoading(true)
              setFilterMode(event.target.value as DisputeQueueFilterMode)
            }}
            className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)]"
          >
            <option value="pending">{t('supervisorReview.disputes.filters.pending')}</option>
            <option value="reviewed">{t('supervisorReview.disputes.filters.reviewed')}</option>
            <option value="all">{t('supervisorReview.disputes.filters.all')}</option>
          </select>
        </div>
      </div>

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
          <p className="text-sm text-[var(--ls-muted)]">{t('supervisorReview.disputes.loading')}</p>
        ) : items.length === 0 ? (
          <p className="text-sm text-[var(--ls-muted)]">{t('supervisorReview.disputes.empty')}</p>
        ) : (
          <ul className="space-y-3" aria-label={t('supervisorReview.disputes.listLabel')}>
            {items.map((item) => {
              const disputeEvCount = item.dispute_evidence?.length ?? 0
              const resEvCount = item.resolution_evidence?.length ?? 0
              return (
                <li
                  key={item.dispute_id}
                  className="flex flex-wrap items-start justify-between gap-3 rounded border border-[var(--ls-border)] p-3"
                >
                  <div className="space-y-1">
                    <p className="text-xs font-semibold text-slate-700">
                      {item.tracking_ref} • {item.dispute_reason}
                    </p>
                    <p className="font-semibold text-[var(--ls-ink)]">{item.title}</p>
                    {item.supporting_explanation ? (
                      <p className="text-xs text-[var(--ls-ink)]">{item.supporting_explanation}</p>
                    ) : null}
                    <p className="text-xs text-[var(--ls-muted)]">
                      {item.review_status} • {formatDateTime(item.created_at)}
                      {disputeEvCount > 0 || resEvCount > 0
                        ? ` · ${disputeEvCount} dispute proof • ${resEvCount} resolution proof`
                        : ''}
                    </p>
                  </div>
                  {item.review_status === 'PENDING' || item.review_status === 'UNDER_REVIEW' ? (
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedDispute(item)
                        setErrorMsg(null)
                        setStatusMsg(null)
                      }}
                      className="rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)]"
                    >
                      {t('supervisorReview.disputes.reviewAction')}
                    </button>
                  ) : null}
                </li>
              )
            })}
          </ul>
        )}
      </div>

      {selectedDispute ? (
        <div className="mt-5 space-y-4 rounded border border-slate-300 bg-slate-50 p-4">
          <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
            {t('supervisorReview.disputes.decisionPanelTitle', {
              ref: selectedDispute.tracking_ref,
            })}
          </h3>

          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            <div className="rounded border border-[var(--ls-border)] bg-white p-3 text-xs">
              <LifecycleEvidenceGallery
                title="Original Officer Resolution Evidence"
                items={selectedDispute.resolution_evidence ?? []}
                emptyText="No resolution photos attached to this case."
                onRequestSignedUrl={(evId) =>
                  requestStaffLifecycleSignedUrl(selectedDispute.tracking_ref, evId)
                }
              />
            </div>
            <div className="rounded border border-amber-200 bg-white p-3 text-xs">
              <LifecycleEvidenceGallery
                title="Citizen Dispute Counter-Evidence"
                items={selectedDispute.dispute_evidence ?? []}
                emptyText="Citizen did not attach counter-evidence files."
                onRequestSignedUrl={(evId) =>
                  requestStaffLifecycleSignedUrl(selectedDispute.tracking_ref, evId)
                }
              />
            </div>
          </div>

          <div>
            <label htmlFor={noteInputId} className="block text-sm font-medium text-[var(--ls-ink)]">
              {t('supervisorReview.decisionNoteLabel')} *
            </label>
            <textarea
              id={noteInputId}
              rows={2}
              value={decisionNote}
              onChange={(event) => setDecisionNote(event.target.value)}
              placeholder={t('supervisorReview.decisionNotePlaceholder')}
              className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)]"
            />
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleDisputeDecision('ACCEPT_REOPEN')}
              className="rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-60"
            >
              {t('supervisorReview.disputes.acceptReopenAction')}
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleDisputeDecision('REJECT')}
              className="rounded-md bg-slate-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-900 disabled:opacity-60"
            >
              {t('supervisorReview.disputes.rejectAction')}
            </button>
          </div>
        </div>
      ) : null}
    </section>
  )
}
