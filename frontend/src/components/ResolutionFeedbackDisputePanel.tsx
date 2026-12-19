import React, { useCallback, useEffect, useId, useRef, useState } from 'react'
import { useLocale } from '../i18n/localeContextState'
import {
  deleteStagedCitizenDisputeEvidence,
  fetchResolutionFeedbackOverview,
  LokSunoApiError,
  requestCitizenLifecycleSignedUrl,
  stageCitizenDisputeEvidence,
  submitResolutionDispute,
  submitResolutionFeedback,
} from '../services/loksunoApi'
import type {
  DisputeReviewStatus,
  LifecycleEvidenceItem,
  ResolutionFeedbackOverviewResponse,
} from '../types/citizen'
import {
  LifecycleEvidenceGallery,
  StagedUploadQueueList,
  type StagedLifecycleUploadRow,
} from './LifecycleEvidenceGallery'
import { validateClientLifecycleFile } from '../utils/lifecycleEvidenceFiles'

const MAX_FEEDBACK_LENGTH = 2000
const MIN_DISPUTE_REASON_LENGTH = 3
const MAX_DISPUTE_REASON_LENGTH = 500
const RATING_VALUES = [1, 2, 3, 4, 5] as const

export interface ResolutionFeedbackDisputePanelProps {
  grievanceRefOrId: string
  initialOverview?: ResolutionFeedbackOverviewResponse | null
  initialStagedDisputeEvidence?: LifecycleEvidenceItem[]
  targetResolutionAttemptId?: string | null
  onOverviewChange?: (overview: ResolutionFeedbackOverviewResponse | null) => void
}

function disputeStatusBadgeClasses(status: DisputeReviewStatus): string {
  if (status === 'ACCEPTED_REOPENED') {
    return 'border-emerald-200 bg-emerald-50 text-emerald-900'
  }
  if (status === 'REJECTED') {
    return 'border-red-200 bg-red-50 text-red-900'
  }
  if (status === 'UNDER_REVIEW') {
    return 'border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)] text-[var(--ls-brand-900)]'
  }
  return 'border-amber-200 bg-amber-50 text-amber-900'
}

export const ResolutionFeedbackDisputePanel: React.FC<ResolutionFeedbackDisputePanelProps> = ({
  grievanceRefOrId,
  initialOverview = null,
  initialStagedDisputeEvidence = [],
  targetResolutionAttemptId = null,
  onOverviewChange,
}) => {
  const { t, formatDateTime } = useLocale()
  const baseId = useId()

  const [overview, setOverview] = useState<ResolutionFeedbackOverviewResponse | null>(
    () => initialOverview,
  )
  const [isLoading, setIsLoading] = useState<boolean>(() => initialOverview === null)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [rating, setRating] = useState<number>(0)
  const [resolutionConfirmed, setResolutionConfirmed] = useState<boolean | null>(null)
  const [comment, setComment] = useState<string>('')
  const [feedbackError, setFeedbackError] = useState<string | null>(null)
  const [feedbackSuccess, setFeedbackSuccess] = useState<string | null>(null)
  const [isSubmittingFeedback, setIsSubmittingFeedback] = useState<boolean>(false)

  const [isDisputeOpen, setIsDisputeOpen] = useState<boolean>(false)
  const [disputeReason, setDisputeReason] = useState<string>('')
  const [supportingExplanation, setSupportingExplanation] = useState<string>('')
  const [stagedDisputeOverride, setStagedDisputeOverride] = useState<LifecycleEvidenceItem[] | null>(
    null,
  )
  const [disputeUploadQueue, setDisputeUploadQueue] = useState<StagedLifecycleUploadRow[]>([])
  const [disputeUploadError, setDisputeUploadError] = useState<string | null>(null)
  const [disputeError, setDisputeError] = useState<string | null>(null)
  const [disputeSuccess, setDisputeSuccess] = useState<string | null>(null)
  const [isSubmittingDispute, setIsSubmittingDispute] = useState<boolean>(false)

  const stagedDisputeEvidence = stagedDisputeOverride ?? initialStagedDisputeEvidence

  const onOverviewChangeRef = useRef(onOverviewChange)
  useEffect(() => {
    onOverviewChangeRef.current = onOverviewChange
  }, [onOverviewChange])

  const loadOverview = useCallback(async () => {
    setIsLoading(true)
    setLoadError(null)
    try {
      const data = await fetchResolutionFeedbackOverview(grievanceRefOrId)
      setOverview(data)
      onOverviewChangeRef.current?.(data)
    } catch (err) {
      if (err instanceof LokSunoApiError && err.message) {
        setLoadError(err.message)
      } else {
        setLoadError(t('resolutionFeedback.loadError'))
      }
    } finally {
      setIsLoading(false)
    }
  }, [grievanceRefOrId, t])

  useEffect(() => {
    if (initialOverview) {
      return
    }
    const timer = window.setTimeout(() => {
      void loadOverview()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [initialOverview, loadOverview])

  const handleFeedbackSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (rating < 1 || rating > 5) {
      setFeedbackError(t('resolutionFeedback.ratingRequiredError'))
      return
    }
    const trimmedComment = comment.trim()
    if (!trimmedComment) {
      setFeedbackError(t('resolutionFeedback.commentRequiredError'))
      return
    }
    if (trimmedComment.length > MAX_FEEDBACK_LENGTH) {
      setFeedbackError(
        t('resolutionFeedback.commentMaxLengthError', { max: MAX_FEEDBACK_LENGTH }),
      )
      return
    }
    if (resolutionConfirmed === null) {
      setFeedbackError(t('resolutionFeedback.outcomeRequiredError'))
      return
    }

    setFeedbackError(null)
    setFeedbackSuccess(null)
    setIsSubmittingFeedback(true)
    try {
      const created = await submitResolutionFeedback(grievanceRefOrId, {
        rating,
        resolution_confirmed: resolutionConfirmed,
        feedback_comment: trimmedComment,
      })
      const nextOverview = overview
        ? {
            ...overview,
            eligible_for_feedback: false,
            feedback: created,
          }
        : overview
      setOverview(nextOverview)
      onOverviewChange?.(nextOverview)
      setComment('')
      setFeedbackSuccess(t('resolutionFeedback.submittedSuccess'))
    } catch (err) {
      if (err instanceof LokSunoApiError && err.message) {
        setFeedbackError(err.message)
      } else {
        setFeedbackError(t('resolutionFeedback.feedbackSubmitError'))
      }
    } finally {
      setIsSubmittingFeedback(false)
    }
  }

  const uploadDisputeFile = async (localId: string, file: File) => {
    setDisputeUploadError(null)
    try {
      const staged = await stageCitizenDisputeEvidence(grievanceRefOrId, file, (progress) => {
        setDisputeUploadQueue((prev) =>
          prev.map((row) => (row.localId === localId ? { ...row, progress } : row)),
        )
      })
      setDisputeUploadQueue((prev) =>
        prev.map((row) =>
          row.localId === localId ? { ...row, status: 'staged', progress: 100, stagedItem: staged } : row,
        ),
      )
      setStagedDisputeOverride((prev) => {
        const current = prev ?? initialStagedDisputeEvidence
        return [...current.filter((p) => p.id !== staged.id), staged]
      })
    } catch (err) {
      const msg = err instanceof Error ? err.message : t('resolutionFeedback.disputeSubmitError')
      setDisputeUploadQueue((prev) =>
        prev.map((row) => (row.localId === localId ? { ...row, status: 'failed', error: msg } : row)),
      )
      setDisputeUploadError(msg)
    }
  }

  const handleDisputeFilesSelected = (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files ?? [])
    event.target.value = ''
    if (files.length === 0) return

    const activeCount =
      stagedDisputeEvidence.length +
      disputeUploadQueue.filter((row) => row.status === 'uploading').length
    if (activeCount + files.length > 3) {
      setDisputeUploadError(t('resolutionFeedback.evidenceSectionHint'))
      return
    }

    for (const file of files) {
      const err = validateClientLifecycleFile(file, { allowPdf: true, maxImageMb: 10 })
      if (err) {
        setDisputeUploadError(err)
        continue
      }
      const localId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      const previewUrl =
        file.type.startsWith('image/') && typeof URL.createObjectURL === 'function'
          ? URL.createObjectURL(file)
          : null
      setDisputeUploadQueue((prev) => [
        ...prev,
        { localId, file, previewUrl, progress: 5, status: 'uploading' },
      ])
      void uploadDisputeFile(localId, file)
    }
  }

  const handleRemoveStagedDispute = async (evidenceId: string) => {
    setDisputeUploadError(null)
    try {
      await deleteStagedCitizenDisputeEvidence(grievanceRefOrId, evidenceId)
      setStagedDisputeOverride((prev) => {
        const current = prev ?? initialStagedDisputeEvidence
        return current.filter((item) => item.id !== evidenceId)
      })
      setDisputeUploadQueue((prev) => prev.filter((row) => row.stagedItem?.id !== evidenceId))
    } catch (err) {
      setDisputeUploadError(
        err instanceof Error ? err.message : t('resolutionFeedback.disputeSubmitError'),
      )
    }
  }

  const handleDisputeSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (disputeUploadQueue.some((row) => row.status === 'uploading')) {
      return
    }
    const trimmedReason = disputeReason.trim()
    if (trimmedReason.length < MIN_DISPUTE_REASON_LENGTH) {
      setDisputeError(
        t('resolutionFeedback.disputeReasonRequiredError', {
          min: MIN_DISPUTE_REASON_LENGTH,
        }),
      )
      return
    }
    if (trimmedReason.length > MAX_DISPUTE_REASON_LENGTH) {
      setDisputeError(
        t('resolutionFeedback.disputeReasonMaxLengthError', {
          max: MAX_DISPUTE_REASON_LENGTH,
        }),
      )
      return
    }

    setDisputeError(null)
    setDisputeSuccess(null)
    setIsSubmittingDispute(true)
    try {
      const trimmedExplanation = supportingExplanation.trim()
      const created = await submitResolutionDispute(grievanceRefOrId, {
        dispute_reason: trimmedReason,
        supporting_explanation: trimmedExplanation || null,
        resolution_attempt_id: targetResolutionAttemptId || undefined,
        evidence_ids:
          stagedDisputeEvidence.length > 0
            ? stagedDisputeEvidence.map((item) => item.id)
            : undefined,
      })
      const nextOverview = overview
        ? {
            ...overview,
            eligible_for_dispute: false,
            has_active_dispute: true,
            disputes: [created, ...overview.disputes],
          }
        : overview
      setOverview(nextOverview)
      onOverviewChange?.(nextOverview)
      setDisputeReason('')
      setSupportingExplanation('')
      setStagedDisputeOverride([])
      setDisputeUploadQueue([])
      setIsDisputeOpen(false)
      setDisputeSuccess(t('resolutionFeedback.disputeSubmittedSuccess'))
    } catch (err) {
      if (err instanceof LokSunoApiError && err.message) {
        setDisputeError(err.message)
      } else {
        setDisputeError(t('resolutionFeedback.disputeSubmitError'))
      }
    } finally {
      setIsSubmittingDispute(false)
    }
  }

  return (
    <section
      aria-labelledby={`${baseId}-heading`}
      className="rounded-xl border border-[var(--ls-border)] bg-white p-6"
    >
      <div className="border-b border-[var(--ls-divider)] pb-4">
        <h2 id={`${baseId}-heading`} className="text-sm font-semibold text-[var(--ls-ink)]">
          {t('resolutionFeedback.heading')}
        </h2>
        <p className="mt-1 text-xs text-[var(--ls-muted)]">{t('resolutionFeedback.subheading')}</p>
        <p className="mt-1 text-[11px] text-[var(--ls-muted)]">
          Satisfaction feedback captures your rating separately. Filing a formal dispute submits a
          review request to a supervisor without immediately modifying official grievance status.
        </p>
      </div>

      {isLoading ? (
        <div
          role="status"
          aria-live="polite"
          className="mt-4 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4 text-xs text-[var(--ls-muted)]"
        >
          {t('resolutionFeedback.loading')}
        </div>
      ) : null}

      {loadError ? (
        <div
          role="alert"
          className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-xs text-red-900"
        >
          <span>{loadError}</span>
          <button
            type="button"
            onClick={() => void loadOverview()}
            className="rounded-md border border-red-300 bg-white px-3 py-1.5 text-xs font-medium text-red-900"
          >
            {t('common.retry')}
          </button>
        </div>
      ) : null}

      {feedbackSuccess ? (
        <div
          role="status"
          aria-live="polite"
          className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs font-medium text-emerald-900"
        >
          {feedbackSuccess}
        </div>
      ) : null}

      {disputeSuccess ? (
        <div
          role="status"
          aria-live="polite"
          className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs font-medium text-amber-900"
        >
          {disputeSuccess}
        </div>
      ) : null}

      {overview &&
      !overview.eligible_for_feedback &&
      !overview.eligible_for_dispute &&
      !overview.feedback &&
      overview.disputes.length === 0 ? (
        <p className="mt-4 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4 text-xs text-[var(--ls-ink)]">
          {t('resolutionFeedback.ineligibleNotice')}
        </p>
      ) : null}

      {overview?.feedback ? (
        <div className="mt-4 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-semibold text-[var(--ls-ink)]">
              {t('resolutionFeedback.submittedCardHeading')}
            </h3>
            <span className="font-mono text-xs text-[var(--ls-muted)]">
              {t('resolutionFeedback.submittedAt', {
                date: formatDateTime(overview.feedback.created_at),
              })}
            </span>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center rounded border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)] px-2 py-0.5 text-xs font-semibold text-[var(--ls-brand-900)]">
              {t('resolutionFeedback.submittedRatingValue', {
                rating: overview.feedback.rating,
              })}
            </span>
            <span
              className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium ${
                overview.feedback.resolution_confirmed
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                  : 'border-amber-200 bg-amber-50 text-amber-900'
              }`}
            >
              {overview.feedback.resolution_confirmed
                ? t('resolutionFeedback.outcomeResolved')
                : t('resolutionFeedback.outcomeUnresolved')}
            </span>
          </div>
          <p
            translate="no"
            className="notranslate mt-2 whitespace-pre-wrap text-sm text-[var(--ls-ink)]"
          >
            {overview.feedback.feedback_comment}
          </p>
        </div>
      ) : null}

      {overview?.eligible_for_feedback ? (
        <form
          onSubmit={(e) => void handleFeedbackSubmit(e)}
          className="mt-4 space-y-4 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/50 p-4"
          noValidate
        >
          <fieldset>
            <legend className="text-xs font-semibold text-[var(--ls-ink)]">
              {t('resolutionFeedback.ratingGroupLabel')}
            </legend>
            <div role="radiogroup" aria-label={t('resolutionFeedback.ratingGroupLabel')} className="mt-2 flex flex-wrap gap-2">
              {RATING_VALUES.map((score) => {
                const selected = rating === score
                return (
                  <button
                    key={score}
                    type="button"
                    role="radio"
                    aria-checked={selected}
                    aria-label={t('resolutionFeedback.starLabel', { rating: score })}
                    onClick={() => {
                      setRating(score)
                      if (feedbackError) setFeedbackError(null)
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
                      selected
                        ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] text-white'
                        : 'border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]'
                    }`}
                  >
                    <svg
                      aria-hidden="true"
                      viewBox="0 0 20 20"
                      fill={rating >= score ? 'currentColor' : 'none'}
                      stroke="currentColor"
                      strokeWidth="1.5"
                      className="h-3.5 w-3.5"
                    >
                      <path d="M9.049 2.927c.3-.921 1.603-.921 1.902 0l1.286 3.96a1 1 0 00.95.69h4.162c.969 0 1.371 1.24.588 1.81l-3.367 2.447a1 1 0 00-.364 1.118l1.286 3.96c.3.921-.755 1.688-1.54 1.118l-3.367-2.447a1 1 0 00-1.175 0l-3.367 2.447c-.784.57-1.838-.197-1.539-1.118l1.286-3.96a1 1 0 00-.364-1.118L2.063 9.387c-.783-.57-.38-1.81.588-1.81h4.162a1 1 0 00.95-.69l1.286-3.96z" />
                    </svg>
                    <span>{score}</span>
                  </button>
                )
              })}
            </div>
          </fieldset>

          <fieldset>
            <legend className="text-xs font-semibold text-[var(--ls-ink)]">
              {t('resolutionFeedback.outcomeGroupLabel')}
            </legend>
            <div className="mt-2 flex flex-wrap gap-3">
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-[var(--ls-ink)]">
                <input
                  type="radio"
                  name={`${baseId}-outcome`}
                  checked={resolutionConfirmed === true}
                  onChange={() => {
                    setResolutionConfirmed(true)
                    if (feedbackError) setFeedbackError(null)
                  }}
                  className="h-4 w-4 accent-[var(--ls-brand-800)]"
                />
                <span>{t('resolutionFeedback.outcomeResolved')}</span>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-[var(--ls-ink)]">
                <input
                  type="radio"
                  name={`${baseId}-outcome`}
                  checked={resolutionConfirmed === false}
                  onChange={() => {
                    setResolutionConfirmed(false)
                    if (feedbackError) setFeedbackError(null)
                  }}
                  className="h-4 w-4 accent-[var(--ls-brand-800)]"
                />
                <span>{t('resolutionFeedback.outcomeUnresolved')}</span>
              </label>
            </div>
          </fieldset>

          <div>
            <label htmlFor={`${baseId}-comment`} className="text-xs font-semibold text-[var(--ls-ink)]">
              {t('resolutionFeedback.commentLabel')}
            </label>
            <textarea
              id={`${baseId}-comment`}
              rows={3}
              value={comment}
              onChange={(e) => {
                setComment(e.target.value)
                if (feedbackError) setFeedbackError(null)
              }}
              placeholder={t('resolutionFeedback.commentPlaceholder')}
              aria-invalid={feedbackError ? 'true' : 'false'}
              className="mt-1.5 w-full rounded-lg border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)] placeholder:text-slate-400 focus:border-[var(--ls-brand-800)] focus:outline-none"
            />
          </div>

          {feedbackError ? (
            <p role="alert" className="text-xs font-medium text-red-900">
              {feedbackError}
            </p>
          ) : null}

          <div className="flex flex-wrap items-center justify-end gap-3">
            <button
              type="submit"
              disabled={isSubmittingFeedback}
              aria-busy={isSubmittingFeedback ? 'true' : 'false'}
              className="rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-60"
            >
              {isSubmittingFeedback
                ? t('resolutionFeedback.submittingFeedback')
                : t('resolutionFeedback.submitFeedbackButton')}
            </button>
          </div>
        </form>
      ) : null}

      {overview?.eligible_for_dispute ? (
        <div className="mt-5 border-t border-[var(--ls-border)] pt-4">
          <button
            type="button"
            aria-expanded={isDisputeOpen}
            onClick={() => {
              setIsDisputeOpen((prev) => !prev)
              setDisputeError(null)
            }}
            className="rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-2 text-xs font-semibold text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
          >
            {isDisputeOpen
              ? t('resolutionFeedback.cancelDisputeToggle')
              : t('resolutionFeedback.openDisputeToggle')}
          </button>

          {isDisputeOpen ? (
            <form
              onSubmit={(e) => void handleDisputeSubmit(e)}
              className="mt-4 space-y-3 rounded-lg border border-amber-200 bg-amber-50/40 p-4"
              noValidate
            >
              <h3 className="text-xs font-semibold text-[var(--ls-ink)]">
                {t('resolutionFeedback.disputeHeading')}
              </h3>
              <p className="text-xs text-[var(--ls-ink)]">
                {t('resolutionFeedback.disputePendingNotice')}
              </p>

              <div>
                <label
                  htmlFor={`${baseId}-dispute-reason`}
                  className="text-xs font-semibold text-[var(--ls-ink)]"
                >
                  {t('resolutionFeedback.disputeReasonLabel')}
                </label>
                <input
                  id={`${baseId}-dispute-reason`}
                  type="text"
                  value={disputeReason}
                  onChange={(e) => {
                    setDisputeReason(e.target.value)
                    if (disputeError) setDisputeError(null)
                  }}
                  placeholder={t('resolutionFeedback.disputeReasonPlaceholder')}
                  aria-invalid={disputeError ? 'true' : 'false'}
                  className="mt-1.5 w-full rounded-lg border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)] placeholder:text-slate-400 focus:border-[var(--ls-brand-800)] focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor={`${baseId}-dispute-explanation`}
                  className="text-xs font-semibold text-[var(--ls-ink)]"
                >
                  {t('resolutionFeedback.disputeExplanationLabel')}
                </label>
                <textarea
                  id={`${baseId}-dispute-explanation`}
                  rows={2}
                  value={supportingExplanation}
                  onChange={(e) => setSupportingExplanation(e.target.value)}
                  placeholder={t('resolutionFeedback.disputeExplanationPlaceholder')}
                  className="mt-1.5 w-full rounded-lg border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)] placeholder:text-slate-400 focus:border-[var(--ls-brand-800)] focus:outline-none"
                />
              </div>

              <div className="space-y-2.5 rounded-lg border border-amber-200 bg-white p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-xs font-semibold text-[var(--ls-ink)]">
                      {t('resolutionFeedback.evidenceSectionLabel')}
                    </p>
                    <p className="text-[11px] text-[var(--ls-muted)]">
                      {t('resolutionFeedback.evidenceSectionHint')}
                    </p>
                  </div>
                  <label
                    htmlFor={`${baseId}-dispute-files`}
                    className="cursor-pointer rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100"
                  >
                    {t('resolutionFeedback.evidenceAttachAction')}
                  </label>
                  <input
                    id={`${baseId}-dispute-files`}
                    type="file"
                    multiple
                    accept="image/jpeg,image/png,image/webp,application/pdf"
                    onChange={handleDisputeFilesSelected}
                    className="sr-only"
                  />
                </div>
                {disputeUploadError ? (
                  <p role="alert" className="text-xs font-medium text-red-900">
                    {disputeUploadError}
                  </p>
                ) : null}
                <StagedUploadQueueList
                  rows={disputeUploadQueue.filter((row) => row.status !== 'staged')}
                  onRetry={(localId) => {
                    const target = disputeUploadQueue.find((row) => row.localId === localId)
                    if (!target) return
                    setDisputeUploadQueue((prev) =>
                      prev.map((row) =>
                        row.localId === localId
                          ? { ...row, status: 'uploading', progress: 5, error: undefined }
                          : row,
                      ),
                    )
                    void uploadDisputeFile(localId, target.file)
                  }}
                  onRemoveLocal={(localId) =>
                    setDisputeUploadQueue((prev) => prev.filter((row) => row.localId !== localId))
                  }
                />
                <LifecycleEvidenceGallery
                  items={stagedDisputeEvidence}
                  onRequestSignedUrl={(id) => requestCitizenLifecycleSignedUrl(grievanceRefOrId, id)}
                  onRemoveStaged={handleRemoveStagedDispute}
                />
              </div>

              {disputeError ? (
                <p role="alert" className="text-xs font-medium text-red-900">
                  {disputeError}
                </p>
              ) : null}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={isSubmittingDispute}
                  aria-busy={isSubmittingDispute ? 'true' : 'false'}
                  className="rounded-md border border-amber-700 bg-amber-700 px-4 py-2 text-xs font-semibold text-white hover:bg-amber-800 disabled:opacity-60"
                >
                  {isSubmittingDispute
                    ? t('resolutionFeedback.submittingDispute')
                    : t('resolutionFeedback.submitDisputeButton')}
                </button>
              </div>
            </form>
          ) : null}
        </div>
      ) : null}

      {overview && overview.disputes.length > 0 ? (
        <div className="mt-5 border-t border-[var(--ls-border)] pt-4">
          <h3 className="text-xs font-semibold text-[var(--ls-ink)]">
            {t('resolutionFeedback.disputeHistoryHeading')}
          </h3>
          <ul className="mt-3 space-y-3">
            {overview.disputes.map((item) => (
              <li
                key={item.id}
                className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold ${disputeStatusBadgeClasses(item.review_status)}`}
                    >
                      {t(`resolutionFeedback.disputeStatus.${item.review_status}`)}
                    </span>
                    {item.review_status === 'PENDING' &&
                    overview.o3_integration_status === 'PENDING_O3_ENGINE' ? (
                      <span className="rounded bg-white px-2 py-0.5 text-[11px] font-medium text-[var(--ls-muted)] ring-1 ring-slate-200">
                        {t('resolutionFeedback.o3PendingTag')}
                      </span>
                    ) : null}
                  </div>
                  <time
                    dateTime={item.created_at}
                    className="font-mono text-xs text-[var(--ls-muted)]"
                  >
                    {t('resolutionFeedback.disputeSubmittedAt', {
                      date: formatDateTime(item.created_at),
                    })}
                  </time>
                </div>

                <p translate="no" className="notranslate mt-2 text-sm font-medium text-[var(--ls-ink)]">
                  {item.dispute_reason}
                </p>
                {item.supporting_explanation ? (
                  <p
                    translate="no"
                    className="notranslate mt-1 whitespace-pre-wrap text-xs text-[var(--ls-ink)]"
                  >
                    {item.supporting_explanation}
                  </p>
                ) : null}
                {item.review_decision_note ? (
                  <p
                    translate="no"
                    className="notranslate mt-2 border-t border-[var(--ls-border)] pt-2 text-xs text-[var(--ls-ink)]"
                  >
                    {item.review_decision_note}
                  </p>
                ) : null}
                {item.evidence_items && item.evidence_items.length > 0 ? (
                  <div className="mt-3 border-t border-[var(--ls-border)] pt-2.5">
                    <LifecycleEvidenceGallery
                      title={t('resolutionFeedback.disputeCounterEvidenceHeading')}
                      items={item.evidence_items}
                      onRequestSignedUrl={(evId) =>
                        requestCitizenLifecycleSignedUrl(grievanceRefOrId, evId)
                      }
                    />
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  )
}
