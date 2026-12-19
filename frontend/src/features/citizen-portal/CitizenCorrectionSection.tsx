import React, { useCallback, useEffect, useId, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import {
  cancelCitizenCorrectionRequest,
  fetchCitizenCorrectionHistory,
  LokSunoApiError,
  submitCitizenCorrectionRequest,
} from '../../services/loksunoApi'
import type { CitizenCorrectionHistoryResponse } from '../../types/citizen'

export interface CitizenCorrectionSectionProps {
  trackingRef: string
  canonicalStatus: string
}

const ELIGIBLE_FIELDS = ['title', 'public_summary', 'broad_taluka', 'broad_locality'] as const

export const CitizenCorrectionSection: React.FC<CitizenCorrectionSectionProps> = ({
  trackingRef,
  canonicalStatus,
}) => {
  const { t, formatDateTime } = useLocale()
  const baseId = useId()

  const [history, setHistory] = useState<CitizenCorrectionHistoryResponse | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [showForm, setShowForm] = useState<boolean>(false)
  const [fieldName, setFieldName] = useState<string>('broad_locality')
  const [proposedValue, setProposedValue] = useState<string>('')
  const [correctionReason, setCorrectionReason] = useState<string>('')
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState<boolean>(false)
  const [actionMessage, setActionMessage] = useState<string | null>(null)

  const loadHistory = useCallback(async () => {
    setIsLoading(true)
    setLoadError(null)
    try {
      const res = await fetchCitizenCorrectionHistory(trackingRef)
      setHistory(res)
    } catch (err) {
      if (err instanceof LokSunoApiError && err.message) {
        setLoadError(err.message)
      } else {
        setLoadError(t('corrections.loadError'))
      }
    } finally {
      setIsLoading(false)
    }
  }, [trackingRef, t])

  useEffect(() => {
    let active = true
    const timer = window.setTimeout(() => {
      if (!active) return
      void loadHistory()
    }, 0)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [loadHistory])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setFormError(null)
    setActionMessage(null)

    if (proposedValue.trim().length < 2) {
      setFormError(t('corrections.valueRequired'))
      return
    }
    if (correctionReason.trim().length < 5) {
      setFormError(t('corrections.reasonRequired'))
      return
    }

    setSubmitting(true)
    try {
      await submitCitizenCorrectionRequest(trackingRef, {
        requested_changes: { [fieldName]: proposedValue.trim() },
        correction_reason: correctionReason.trim(),
        expected_version: history?.current_version,
      })
      setShowForm(false)
      setProposedValue('')
      setCorrectionReason('')
      setActionMessage(t('corrections.submitSuccess'))
      await loadHistory()
    } catch (err) {
      if (err instanceof LokSunoApiError && err.message) {
        setFormError(err.message)
      } else {
        setFormError(t('corrections.submitError'))
      }
    } finally {
      setSubmitting(false)
    }
  }

  const handleCancel = async (requestId: string) => {
    setActionMessage(null)
    try {
      await cancelCitizenCorrectionRequest(trackingRef, requestId)
      setActionMessage(t('corrections.cancelSuccess'))
      await loadHistory()
    } catch (err) {
      if (err instanceof LokSunoApiError && err.message) {
        setFormError(err.message)
      }
    }
  }

  const hasPending = Boolean(history?.requests?.some((r) => r.status === 'PENDING'))
  const canRequest = canonicalStatus !== 'DRAFT' && canonicalStatus !== 'CLOSED' && !hasPending

  return (
    <section
      aria-label={t('corrections.sectionHeading')}
      className="space-y-4 rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">
            {t('corrections.sectionHeading')}
          </h2>
          <p className="mt-0.5 text-xs text-[var(--ls-muted)]">{t('corrections.sectionSubheading')}</p>
        </div>

        {canRequest ? (
          <button
            type="button"
            onClick={() => setShowForm((prev) => !prev)}
            className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
          >
            {showForm ? t('corrections.closeForm') : t('corrections.requestCorrectionButton')}
          </button>
        ) : null}
      </div>

      {actionMessage ? (
        <p
          role="status"
          className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900"
        >
          {actionMessage}
        </p>
      ) : null}

      {history && !history.p1_audit_writer_available ? (
        <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-950">
          {history.p1_unavailable_reason ?? t('corrections.p1PendingNotice')}
        </p>
      ) : null}

      {showForm ? (
        <form
          onSubmit={(e) => void handleSubmit(e)}
          className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4"
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor={`${baseId}-field`}
                className="block text-xs font-medium text-[var(--ls-ink)]"
              >
                {t('corrections.fieldLabel')}
              </label>
              <select
                id={`${baseId}-field`}
                value={fieldName}
                onChange={(e) => setFieldName(e.target.value)}
                className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
              >
                {ELIGIBLE_FIELDS.map((f) => (
                  <option key={f} value={f}>
                    {t(`corrections.fields.${f}`)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor={`${baseId}-value`}
                className="block text-xs font-medium text-[var(--ls-ink)]"
              >
                {t('corrections.proposedValueLabel')}
              </label>
              <input
                id={`${baseId}-value`}
                type="text"
                value={proposedValue}
                onChange={(e) => setProposedValue(e.target.value)}
                className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
              />
            </div>
          </div>

          <div>
            <label
              htmlFor={`${baseId}-reason`}
              className="block text-xs font-medium text-[var(--ls-ink)]"
            >
              {t('corrections.reasonLabel')}
            </label>
            <textarea
              id={`${baseId}-reason`}
              rows={2}
              value={correctionReason}
              onChange={(e) => setCorrectionReason(e.target.value)}
              className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
            />
          </div>

          {formError ? (
            <p role="alert" className="text-xs text-red-800">
              {formError}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={submitting}
            className="rounded-md bg-[var(--ls-brand-800)] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-60"
          >
            {submitting ? t('corrections.submitting') : t('corrections.submitButton')}
          </button>
        </form>
      ) : null}

      {isLoading && !history ? (
        <p role="status" className="text-xs text-[var(--ls-muted)]">
          {t('corrections.loading')}
        </p>
      ) : loadError ? (
        <p className="text-xs text-[var(--ls-muted)]">{loadError}</p>
      ) : history && history.original_submission && history.current_values ? (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3 text-xs">
              <p className="font-semibold text-[var(--ls-ink)]">{t('corrections.originalTitle')}</p>
              <p className="mt-1 text-[var(--ls-ink)]">{history.original_submission.original_title}</p>
              <p className="mt-1 text-[var(--ls-muted)]">
                {history.original_submission.original_broad_locality || '—'}
              </p>
              <p className="mt-1 text-[11px] text-[var(--ls-muted)]">
                {formatDateTime(history.original_submission.original_submitted_at)}
              </p>
            </div>
            <div className="rounded-lg border border-[var(--ls-border)] bg-white p-3 text-xs">
              <p className="font-semibold text-[var(--ls-ink)]">{t('corrections.currentTitle')}</p>
              <p className="mt-1 text-[var(--ls-ink)]">{history.current_values.title}</p>
              <p className="mt-1 text-[var(--ls-muted)]">
                {history.current_values.broad_locality || '—'}
              </p>
            </div>
          </div>

          {(history.requests ?? []).length === 0 ? (
            <p className="text-xs text-[var(--ls-muted)]">{t('corrections.emptyHistory')}</p>
          ) : (
            <ul className="space-y-2.5">
              {(history.requests ?? []).map((req) => (
                <li key={req.id} className="rounded-lg border border-[var(--ls-border)] p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="rounded border border-[var(--ls-border)] bg-slate-100 px-2 py-0.5 font-medium text-[var(--ls-ink)]">
                      {t(`corrections.statuses.${req.status}`)}
                    </span>
                    <span className="tabular-nums text-[var(--ls-muted)]">
                      {formatDateTime(req.created_at)}
                    </span>
                  </div>
                  <p className="mt-1.5 text-[var(--ls-ink)]">{req.correction_reason}</p>
                  {req.changes.map((c) => (
                    <p key={c.field_name} className="mt-1 text-[var(--ls-muted)]">
                      <span className="font-medium">{c.field_label}:</span>{' '}
                      {c.previous_value ?? '—'} → {c.requested_value ?? '—'}
                    </p>
                  ))}
                  {req.decision_reason ? (
                    <p className="mt-1 text-[var(--ls-ink)]">
                      <span className="font-medium">{t('corrections.decisionLabel')}:</span>{' '}
                      {req.decision_reason}
                    </p>
                  ) : null}
                  {req.status === 'PENDING' ? (
                    <button
                      type="button"
                      onClick={() => void handleCancel(req.id)}
                      className="mt-2 rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 text-[11px] font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
                    >
                      {t('corrections.cancelButton')}
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </>
      ) : null}
    </section>
  )
}
