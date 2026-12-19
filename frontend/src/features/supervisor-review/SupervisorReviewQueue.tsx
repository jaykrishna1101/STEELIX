import React, { useEffect, useId, useRef, useState } from 'react'
import { LifecycleEvidenceGallery } from '../../components/LifecycleEvidenceGallery'
import { useLocale } from '../../i18n/localeContextState'
import { LokSunoApiError } from '../../services/loksunoApi'
import type {
  GrievanceAttachmentItem,
  OfficerResolutionContextResponse,
} from '../../types/citizen'
import { featureAuthFetch } from '../sharedAuthFetch'
import {
  fetchOfficerResolutionContext,
  requestStaffComplaintAttachmentSignedUrl,
  requestStaffLifecycleSignedUrl,
} from '../status-transitions/api'

interface SupervisorReviewCaseDetail {
  title: string
  description: string
  category_name?: string | null
  department_name?: string | null
  taluka_name?: string | null
  version?: number
}
import { fetchSupervisorReviewQueue, submitSupervisorDecision } from './api'
import type {
  ReviewQueueFilterMode,
  SupervisorDecisionKind,
  SupervisorReviewQueueItem,
} from './types'

export const SupervisorReviewQueue: React.FC = () => {
  const { t, formatDateTime } = useLocale()
  const filterSelectId = useId()
  const noteInputId = useId()
  const [filterMode, setFilterMode] = useState<ReviewQueueFilterMode>('pending_review')
  const [items, setItems] = useState<SupervisorReviewQueueItem[]>([])
  const [selectedRef, setSelectedRef] = useState<string | null>(null)
  const [selectedVersion, setSelectedVersion] = useState<number | undefined>(undefined)
  const [reviewDetail, setReviewDetail] = useState<SupervisorReviewCaseDetail | null>(null)
  const [complaintAtts, setComplaintAtts] = useState<GrievanceAttachmentItem[]>([])
  const [resolutionCtx, setResolutionCtx] = useState<OfficerResolutionContextResponse | null>(null)
  const [contextLoading, setContextLoading] = useState(false)
  const [complaintPreviewMap, setComplaintPreviewMap] = useState<Record<string, string>>({})
  const [decisionNote, setDecisionNote] = useState('')
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [statusMsg, setStatusMsg] = useState<string | null>(null)
  const caseSelectSeqRef = useRef(0)

  useEffect(() => {
    let cancelled = false
    fetchSupervisorReviewQueue(filterMode)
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
          setErrorMsg(err instanceof Error ? err.message : t('supervisorReview.loadError'))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [filterMode, t])

  async function loadReviewCaseContext(ref: string, clearPrevious = true) {
    const seq = ++caseSelectSeqRef.current
    setContextLoading(true)
    setComplaintPreviewMap({})
    if (clearPrevious) {
      setReviewDetail(null)
      setComplaintAtts([])
      setResolutionCtx(null)
    }
    const [detailRes, attsRes, resCtxRes] = await Promise.allSettled([
      featureAuthFetch(`/officer/grievances/${encodeURIComponent(ref)}`).then(async (r) =>
        r.ok ? ((await r.json()) as SupervisorReviewCaseDetail) : null,
      ),
      featureAuthFetch(`/officer/grievances/${encodeURIComponent(ref)}/attachments`).then(
        async (r) => (r.ok ? ((await r.json()) as GrievanceAttachmentItem[]) : []),
      ),
      fetchOfficerResolutionContext(ref),
    ])
    if (seq !== caseSelectSeqRef.current) return
    setReviewDetail(detailRes.status === 'fulfilled' ? detailRes.value : null)
    setComplaintAtts(attsRes.status === 'fulfilled' && Array.isArray(attsRes.value) ? attsRes.value : [])
    setResolutionCtx(resCtxRes.status === 'fulfilled' ? resCtxRes.value : null)
    if (detailRes.status === 'fulfilled' && typeof detailRes.value?.version === 'number') {
      setSelectedVersion(detailRes.value.version)
    }
    setContextLoading(false)
  }

  async function handleInspectComplaintAttachment(attachmentId: string) {
    if (!selectedRef) return
    if (complaintPreviewMap[attachmentId]) {
      setComplaintPreviewMap((prev) => {
        const next = { ...prev }
        delete next[attachmentId]
        return next
      })
      return
    }
    try {
      const signed = await requestStaffComplaintAttachmentSignedUrl(selectedRef, attachmentId)
      setComplaintPreviewMap((prev) => ({ ...prev, [attachmentId]: signed.signed_url }))
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to preview complaint attachment.')
    }
  }

  async function handleDecision(decision: SupervisorDecisionKind) {
    if (!selectedRef || decisionNote.trim().length < 5) {
      setErrorMsg(t('supervisorReview.noteRequiredError'))
      return
    }
    setSubmitting(true)
    setErrorMsg(null)
    setStatusMsg(null)
    try {
      const result = await submitSupervisorDecision(selectedRef, {
        decision,
        decision_note: decisionNote.trim(),
        expected_version: selectedVersion,
      })
      setStatusMsg(
        t('supervisorReview.decisionSuccess', {
          ref: result.tracking_ref,
          status: result.status_label,
        }),
      )
      setSelectedRef(null)
      setReviewDetail(null)
      setResolutionCtx(null)
      setComplaintAtts([])
      setDecisionNote('')
      const refreshed = await fetchSupervisorReviewQueue(filterMode)
      setItems(refreshed.items)
    } catch (err) {
      const code =
        err && typeof err === 'object' && 'status' in err ? Number((err as { status: unknown }).status) : 0
      if (code === 409 && selectedRef) {
        await loadReviewCaseContext(selectedRef, false)
        setErrorMsg(
          'Case state changed concurrently (409). Latest grievance details and evidence reloaded — please review and reconfirm decision.',
        )
      } else {
        setErrorMsg(err instanceof Error ? err.message : t('supervisorReview.decisionError'))
      }
    } finally {
      setSubmitting(false)
    }
  }

  const latestSubmittedAttempt =
    (resolutionCtx?.attempts ?? []).find(
      (a) => a.review_outcome === 'SUBMITTED' || a.review_outcome === 'APPROVED',
    ) ??
    resolutionCtx?.attempts?.[0] ??
    null
  const priorAttempts = (resolutionCtx?.attempts ?? []).filter(
    (a) => a.id !== latestSubmittedAttempt?.id,
  )

  return (
    <section
      aria-labelledby="supervisor-review-heading"
      className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-sm"
    >
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-[var(--ls-brand-800)]">
            {t('supervisorReview.eyebrow')}
          </p>
          <h2 id="supervisor-review-heading" className="text-lg font-semibold text-[var(--ls-ink)]">
            {t('supervisorReview.heading')}
          </h2>
        </div>

        <div className="min-w-[200px]">
          <label htmlFor={filterSelectId} className="block text-sm font-medium text-[var(--ls-ink)]">
            {t('supervisorReview.filterLabel')}
          </label>
          <select
            id={filterSelectId}
            value={filterMode}
            onChange={(event) => setFilterMode(event.target.value as ReviewQueueFilterMode)}
            className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)]"
          >
            <option value="pending_review">{t('supervisorReview.filters.pending_review')}</option>
            <option value="reopened">{t('supervisorReview.filters.reopened')}</option>
            <option value="escalated">{t('supervisorReview.filters.escalated')}</option>
            <option value="all">{t('supervisorReview.filters.all')}</option>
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
          <p className="text-sm text-[var(--ls-muted)]">{t('supervisorReview.loading')}</p>
        ) : items.length === 0 ? (
          <p className="text-sm text-[var(--ls-muted)]">{t('supervisorReview.empty')}</p>
        ) : (
          <ul className="space-y-3" aria-label={t('supervisorReview.queueListLabel')}>
            {items.map((item) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded border border-[var(--ls-border)] p-3"
              >
                <div>
                  <p className="text-xs font-semibold text-[var(--ls-brand-800)]">{item.tracking_ref}</p>
                  <p className="font-semibold text-[var(--ls-ink)]">{item.title}</p>
                  <p className="text-xs text-[var(--ls-muted)]">
                    {item.status_label} • {formatDateTime(item.updated_at)}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedRef(item.tracking_ref)
                    setSelectedVersion(item.version)
                    setErrorMsg(null)
                    void loadReviewCaseContext(item.tracking_ref, true)
                  }}
                  className="rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)]"
                >
                  {t('supervisorReview.reviewCaseAction')}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {selectedRef ? (
        <div className="mt-5 space-y-4 rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-[var(--ls-ink)]">
              {t('supervisorReview.decisionPanelTitle', { ref: selectedRef })}
            </h3>
            {selectedVersion ? (
              <span className="text-xs text-[var(--ls-muted)]">Version v{selectedVersion}</span>
            ) : null}
          </div>

          {contextLoading ? (
            <p className="text-xs text-[var(--ls-muted)]">
              Loading original grievance details and resolution evidence...
            </p>
          ) : null}

          {reviewDetail ? (
            <div className="space-y-2 rounded border border-[var(--ls-border)] bg-white p-3 text-xs">
              <p className="font-semibold text-[var(--ls-ink)]">Original grievance summary</p>
              <p translate="no" className="notranslate text-sm font-medium text-[var(--ls-ink)]">
                {reviewDetail.title}
              </p>
              <p translate="no" className="notranslate whitespace-pre-wrap text-[var(--ls-ink)]">
                {reviewDetail.description}
              </p>
              <p className="text-[11px] text-[var(--ls-muted)]">
                {reviewDetail.category_name} · {reviewDetail.department_name || 'Department'} ·{' '}
                {reviewDetail.taluka_name || 'Taluka'}
              </p>
              {complaintAtts.length > 0 ? (
                <div className="space-y-1.5 border-t border-[var(--ls-border)] pt-2">
                  <p className="font-medium text-[var(--ls-ink)]">
                    Original complaint attachments ({complaintAtts.length})
                  </p>
                  <ul className="space-y-1.5">
                    {complaintAtts.map((att) => (
                      <li key={att.id} className="space-y-1.5 rounded bg-[var(--ls-surface-paper)] p-2">
                        <div className="flex items-center justify-between gap-2">
                          <span translate="no" className="notranslate truncate text-[var(--ls-ink)]">
                            {att.original_filename} ({att.verified_mime_type})
                          </span>
                          <button
                            type="button"
                            onClick={() => void handleInspectComplaintAttachment(att.id)}
                            className="rounded border border-[var(--ls-border)] bg-white px-2 py-0.5 text-[11px] font-medium text-[var(--ls-ink)]"
                          >
                            {complaintPreviewMap[att.id] ? 'Hide' : 'View'}
                          </button>
                        </div>
                        {complaintPreviewMap[att.id] ? (
                          <img
                            src={complaintPreviewMap[att.id]}
                            alt={att.original_filename}
                            className="max-h-48 rounded border border-[var(--ls-border)] object-contain"
                          />
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          ) : null}

          {latestSubmittedAttempt ? (
            <div className="space-y-2 rounded border border-[var(--ls-border)] bg-white p-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold text-[var(--ls-ink)]">
                  Officer resolution attempt #{latestSubmittedAttempt.attempt_number} ·{' '}
                  {latestSubmittedAttempt.review_outcome}
                </p>
                <span className="text-[11px] text-[var(--ls-muted)]">
                  {formatDateTime(latestSubmittedAttempt.finalized_at || latestSubmittedAttempt.created_at)}
                </span>
              </div>
              <p translate="no" className="notranslate whitespace-pre-wrap text-sm text-[var(--ls-ink)]">
                {latestSubmittedAttempt.resolution_note || 'No officer explanation provided.'}
              </p>
              <LifecycleEvidenceGallery
                title="Submitted resolution evidence"
                items={latestSubmittedAttempt.evidence}
                emptyText="No photos attached to this resolution attempt (text-only resolution)."
                onRequestSignedUrl={(evId) => requestStaffLifecycleSignedUrl(selectedRef, evId)}
              />
            </div>
          ) : null}

          {priorAttempts.length > 0 ? (
            <details className="rounded border border-[var(--ls-border)] bg-white p-3 text-xs">
              <summary className="cursor-pointer font-semibold text-[var(--ls-ink)]">
                Prior resolution attempts ({priorAttempts.length})
              </summary>
              <div className="mt-2 space-y-2">
                {priorAttempts.map((att) => (
                  <div key={att.id} className="space-y-1 rounded bg-[var(--ls-surface-paper)] p-2">
                    <p className="font-semibold">
                      Attempt #{att.attempt_number} · {att.review_outcome}
                    </p>
                    {att.resolution_note ? <p>{att.resolution_note}</p> : null}
                    {att.review_note ? (
                      <p className="text-[11px] text-[var(--ls-muted)]">Review: {att.review_note}</p>
                    ) : null}
                    <LifecycleEvidenceGallery
                      items={att.evidence}
                      onRequestSignedUrl={(evId) => requestStaffLifecycleSignedUrl(selectedRef, evId)}
                    />
                  </div>
                ))}
              </div>
            </details>
          ) : null}

          {(resolutionCtx?.dispute_evidence?.length ?? 0) > 0 && resolutionCtx ? (
            <div className="rounded border border-amber-200 bg-white p-3 text-xs">
              <LifecycleEvidenceGallery
                title="Citizen dispute counter-evidence"
                items={resolutionCtx.dispute_evidence}
                onRequestSignedUrl={(evId) => requestStaffLifecycleSignedUrl(selectedRef, evId)}
              />
            </div>
          ) : null}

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
              onClick={() => void handleDecision('APPROVE_RESOLUTION')}
              className="rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-60"
            >
              {t('supervisorReview.approveAction')}
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleDecision('RETURN_TO_OFFICER')}
              className="rounded-md bg-amber-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-800 disabled:opacity-60"
            >
              {t('supervisorReview.returnAction')}
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleDecision('CLOSE_CASE')}
              className="rounded-md bg-slate-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-900 disabled:opacity-60"
            >
              {t('supervisorReview.closeAction')}
            </button>
          </div>
        </div>
      ) : null}
    </section>
  )
}
