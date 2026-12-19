import React, { useCallback, useEffect, useMemo, useState } from 'react'
import {
  fetchStaffTriageDetail,
  retryEmployeeDispatch,
  submitRoutingReview,
  triggerGrievanceClassification,
} from '../api'
import type {
  DispatchStatus,
  StaffTriageDetailResponse,
  TriagePriorityLevel,
  ValidationOutcome,
} from '../types'

export interface TriageRoutingReviewCardProps {
  grievanceRefOrId: string
  onRoutingUpdated?: () => void
}

const VALIDATION_BADGES: Record<ValidationOutcome, string> = {
  VALIDATED: 'border-[#bbf7d0] bg-[#f0fdf4] text-[#166534]',
  INVALID_MAPPING: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
  AMBIGUOUS: 'border-[#fde68a] bg-[#fffbeb] text-[#92400e]',
  POLICY_RESTRICTED: 'border-[#fed7aa] bg-[#fff7ed] text-[#9a3412]',
  PROVIDER_FAILURE: 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]',
}

const DISPATCH_LABELS: Record<DispatchStatus, string> = {
  NOT_ELIGIBLE: 'Awaiting human review',
  DISPATCHED_TO_EMPLOYEE: 'Dispatched to AI employee',
  EMPLOYEE_MISSING: 'Department employee not configured',
  EMPLOYEE_UNPUBLISHED: 'Department employee unpublished',
  EMPLOYEE_PAUSED: 'Department employee paused',
  EMPLOYEE_SCOPE_MISMATCH: 'Jurisdiction outside employee scope',
  FAILED: 'Dispatch failed',
}

export const TriageRoutingReviewCard: React.FC<TriageRoutingReviewCardProps> = ({
  grievanceRefOrId,
  onRoutingUpdated,
}) => {
  const [detail, setDetail] = useState<StaffTriageDetailResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [statusNotice, setStatusNotice] = useState<string | null>(null)

  const [selectedCategoryId, setSelectedCategoryId] = useState<string>('')
  const [selectedJurisdictionId, setSelectedJurisdictionId] = useState<string>('')
  const [selectedPriority, setSelectedPriority] = useState<TriagePriorityLevel>('MEDIUM')
  const [reviewNote, setReviewNote] = useState<string>('')

  const syncFormFromDetail = useCallback((next: StaffTriageDetailResponse) => {
    const run = next.triage_run
    if (!run) {
      const cats = next.catalogue?.categories ?? []
      if (cats.length > 0) {
        setSelectedCategoryId((prev) => prev || cats[0].category_id)
      }
      return
    }
    setSelectedCategoryId(run.recommended_category_id || run.current_category_id)
    setSelectedJurisdictionId(run.recommended_jurisdiction_id || run.current_jurisdiction_id || '')
    setSelectedPriority(run.recommended_priority || 'MEDIUM')
  }, [])

  const loadDetail = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const response = await fetchStaffTriageDetail(grievanceRefOrId)
      setDetail(response)
      syncFormFromDetail(response)
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : 'Unable to load classification & routing record.',
      )
    } finally {
      setLoading(false)
    }
  }, [grievanceRefOrId, syncFormFromDetail])

  useEffect(() => {
    let active = true
    fetchStaffTriageDetail(grievanceRefOrId)
      .then((response) => {
        if (!active) return
        setDetail(response)
        setErrorMessage(null)
        syncFormFromDetail(response)
      })
      .catch((err) => {
        if (!active) return
        setErrorMessage(
          err instanceof Error ? err.message : 'Unable to load classification & routing record.',
        )
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [grievanceRefOrId, syncFormFromDetail])

  const selectedCategory = useMemo(
    () => detail?.catalogue?.categories?.find((c) => c.category_id === selectedCategoryId) ?? null,
    [detail, selectedCategoryId],
  )

  const handleReclassify = async () => {
    setBusyAction('classify')
    setErrorMessage(null)
    setStatusNotice(null)
    try {
      const next = await triggerGrievanceClassification(grievanceRefOrId, true)
      setDetail(next)
      syncFormFromDetail(next)
      setStatusNotice('Classifier completed a fresh run against the live database catalogue.')
      onRoutingUpdated?.()
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Classification run failed.')
    } finally {
      setBusyAction(null)
    }
  }

  const handleRetryDispatch = async () => {
    setBusyAction('retry')
    setErrorMessage(null)
    setStatusNotice(null)
    try {
      const next = await retryEmployeeDispatch(grievanceRefOrId)
      setDetail(next)
      syncFormFromDetail(next)
      setStatusNotice('Employee dispatch re-evaluated against current published configuration.')
      onRoutingUpdated?.()
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Retry dispatch failed.')
    } finally {
      setBusyAction(null)
    }
  }

  const handleRoutingSubmit = async (action: 'confirm' | 'correct') => {
    if (reviewNote.trim().length < 3) {
      setErrorMessage('Provide a short routing rationale note (at least 3 characters).')
      return
    }
    setBusyAction(action)
    setErrorMessage(null)
    setStatusNotice(null)
    try {
      const result = await submitRoutingReview(grievanceRefOrId, {
        action,
        category_id:
          action === 'correct'
            ? selectedCategoryId || undefined
            : detail?.triage_run?.recommended_category_id || selectedCategoryId || undefined,
        jurisdiction_id: selectedJurisdictionId || undefined,
        priority: selectedPriority,
        review_note: reviewNote.trim(),
        expected_version: detail?.triage_run?.grievance_version,
      })
      setReviewNote('')
      setStatusNotice(
        `Routing ${action === 'confirm' ? 'confirmed' : 'corrected'} to ${result.category_id} (${DISPATCH_LABELS[result.dispatch_status]}).`,
      )
      await loadDetail()
      onRoutingUpdated?.()
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : 'Failed to apply routing decision.')
    } finally {
      setBusyAction(null)
    }
  }

  const run = detail?.triage_run ?? null
  const workItem = detail?.work_item ?? null

  return (
    <section
      aria-label="AI Classification and Routing Review"
      className="lg:col-span-2 rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-sm space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--ls-border)] pb-3">
        <div>
          <p className="text-[11px] font-semibold tracking-wider text-[var(--ls-ink-muted)] uppercase">
            Phase 3 Triage &amp; Routing Policy
          </p>
          <h3 className="text-base font-semibold text-[var(--ls-ink)]">
            Database-Backed Classification &amp; Department Employee Dispatch
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={() => void handleReclassify()}
            className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-3 py-1.5 text-xs font-semibold text-[var(--ls-ink)] hover:bg-slate-100 disabled:opacity-50"
          >
            {busyAction === 'classify' ? 'Running Classifier...' : 'Re-run Classifier'}
          </button>
          <button
            type="button"
            disabled={busyAction !== null || !run}
            onClick={() => void handleRetryDispatch()}
            className="rounded-md border border-[#14213d] bg-white px-3 py-1.5 text-xs font-semibold text-[#14213d] hover:bg-slate-50 disabled:opacity-50"
          >
            {busyAction === 'retry' ? 'Retrying Dispatch...' : 'Retry Employee Dispatch'}
          </button>
        </div>
      </div>

      {errorMessage && (
        <div
          role="alert"
          className="rounded-md border border-[#fecaca] bg-[#fef2f2] px-3 py-2 text-xs text-[#991b1b]"
        >
          {errorMessage}
        </div>
      )}

      {statusNotice && (
        <div
          role="status"
          className="rounded-md border border-[#bbf7d0] bg-[#f0fdf4] px-3 py-2 text-xs text-[#166534]"
        >
          {statusNotice}
        </div>
      )}

      {loading && (
        <p className="text-xs text-[var(--ls-ink-muted)]">Loading triage run and live catalogue...</p>
      )}

      {!loading && !run && !errorMessage && (
        <div className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4 text-xs text-[var(--ls-ink-muted)]">
          No automated classification run is recorded yet for <strong>{grievanceRefOrId}</strong>.
          Use <strong>Re-run Classifier</strong> to evaluate it against the active database catalogue.
        </div>
      )}

      {!loading && run && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
            <div className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3">
              <div className="text-[11px] font-medium text-[var(--ls-ink-muted)]">Validation Outcome</div>
              <div className="mt-1">
                <span
                  className={`inline-block rounded border px-2 py-0.5 text-xs font-semibold ${VALIDATION_BADGES[run.validation_outcome]}`}
                >
                  {run.validation_outcome}
                </span>
              </div>
              <div className="mt-1.5 text-[11px] text-[var(--ls-ink-muted)] tabular-nums">
                Status: {run.classification_status}
              </div>
            </div>

            <div className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3">
              <div className="text-[11px] font-medium text-[var(--ls-ink-muted)]">Recommended Route</div>
              <div className="mt-1 text-sm font-semibold text-[var(--ls-ink)]">
                {run.recommended_category_id || 'Unassigned'}
              </div>
              <div className="mt-0.5 text-xs text-[var(--ls-ink-muted)]">
                Dept: {run.recommended_department_code || run.current_department_code || 'N/A'} | Jur:{' '}
                {run.recommended_jurisdiction_code || 'Unclear'}
              </div>
            </div>

            <div className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3">
              <div className="text-[11px] font-medium text-[var(--ls-ink-muted)]">Confidence &amp; Model</div>
              <div className="mt-1 text-sm font-semibold text-[var(--ls-ink)] tabular-nums">
                {run.confidence !== null ? `${Math.round(run.confidence * 100)}% (${run.confidence_band})` : 'No prediction'}
              </div>
              <div className="mt-0.5 text-[11px] text-[var(--ls-ink-muted)] truncate">
                {run.provider_name || 'none'} / {run.model_name || 'none'} ({run.catalogue_version})
              </div>
            </div>

            <div className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3">
              <div className="text-[11px] font-medium text-[var(--ls-ink-muted)]">Employee Dispatch</div>
              <div className="mt-1 text-xs font-semibold text-[var(--ls-ink)]">
                {DISPATCH_LABELS[run.dispatch_status]}
              </div>
              <div className="mt-0.5 text-[11px] text-[var(--ls-ink-muted)]">
                Human Review: {run.human_review_status}
                {workItem ? ` | Work item: ${workItem.status}` : ''}
              </div>
            </div>
          </div>

          <div className="rounded-md border border-[var(--ls-border)] bg-white p-3 space-y-2">
            <div className="text-xs font-semibold text-[var(--ls-ink)]">Model Rationale</div>
            <p className="text-xs leading-relaxed text-[var(--ls-ink)]">{run.rationale}</p>

            {run.validation_errors.length > 0 && (
              <div className="rounded border border-[#fecaca] bg-[#fef2f2] p-2.5 text-xs text-[#991b1b]">
                <div className="font-semibold">Policy Validation Errors</div>
                <ul className="mt-1 list-disc pl-4 space-y-0.5">
                  {run.validation_errors.map((errText, idx) => (
                    <li key={idx}>{errText}</li>
                  ))}
                </ul>
              </div>
            )}

            {run.review_reasons.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {run.review_reasons.map((reason) => (
                  <span
                    key={reason}
                    className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                  >
                    {reason}
                  </span>
                ))}
              </div>
            )}

            {workItem?.blocked_reason && (
              <div className="rounded border border-[#fed7aa] bg-[#fff7ed] p-2.5 text-xs text-[#9a3412]">
                <strong>Blocked Dispatch Reason:</strong> {workItem.blocked_reason}
              </div>
            )}
          </div>

          <div className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--ls-ink)]">
                Staff Routing Confirmation &amp; Correction
              </h4>
              <span className="text-[11px] text-[var(--ls-ink-muted)]">
                Updating category atomically enforces department &amp; sensitivity policy
              </span>
            </div>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <label className="block text-xs">
                <span className="font-medium text-[var(--ls-ink)]">Authoritative Category</span>
                <select
                  aria-label="Authoritative Category"
                  value={selectedCategoryId}
                  onChange={(e) => setSelectedCategoryId(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                >
                  {detail?.catalogue.categories.map((cat) => (
                    <option key={cat.category_id} value={cat.category_id}>
                      {cat.category_id} - {cat.subcategory} ({cat.source_department_id})
                    </option>
                  ))}
                </select>
                {selectedCategory && (
                  <span className="mt-1 block text-[11px] text-[var(--ls-ink-muted)]">
                    Dept: {selectedCategory.department_name} ({selectedCategory.sla_days}d SLA)
                  </span>
                )}
              </label>

              <label className="block text-xs">
                <span className="font-medium text-[var(--ls-ink)]">Jurisdiction</span>
                <select
                  aria-label="Jurisdiction"
                  value={selectedJurisdictionId}
                  onChange={(e) => setSelectedJurisdictionId(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                >
                  <option value="">Keep existing / unassigned</option>
                  {detail?.catalogue.jurisdictions.map((jur) => (
                    <option key={jur.id} value={jur.id}>
                      {jur.name} ({jur.jurisdiction_code})
                    </option>
                  ))}
                </select>
              </label>

              <label className="block text-xs">
                <span className="font-medium text-[var(--ls-ink)]">Priority Override</span>
                <select
                  aria-label="Priority Override"
                  value={selectedPriority}
                  onChange={(e) => setSelectedPriority(e.target.value as TriagePriorityLevel)}
                  className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
                >
                  <option value="CRITICAL">CRITICAL</option>
                  <option value="HIGH">HIGH</option>
                  <option value="MEDIUM">MEDIUM</option>
                  <option value="LOW">LOW</option>
                </select>
              </label>
            </div>

            <div className="flex flex-col gap-2 md:flex-row md:items-end">
              <label className="flex-1 text-xs">
                <span className="font-medium text-[var(--ls-ink)]">Staff Review Rationale Note</span>
                <input
                  type="text"
                  aria-label="Staff Review Rationale Note"
                  value={reviewNote}
                  onChange={(e) => setReviewNote(e.target.value)}
                  placeholder="Explain confirmation or department/category correction..."
                  className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs text-[var(--ls-ink)]"
                />
              </label>
              <div className="flex flex-wrap gap-2">
                {run.recommended_category_id && (
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={() => void handleRoutingSubmit('confirm')}
                    className="rounded-md bg-[#14213d] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#1d2e54] disabled:opacity-50"
                  >
                    {busyAction === 'confirm' ? 'Confirming...' : 'Confirm AI Recommendation'}
                  </button>
                )}
                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={() => void handleRoutingSubmit('correct')}
                  className="rounded-md border border-[#8b1e24] bg-white px-3 py-1.5 text-xs font-semibold text-[#8b1e24] hover:bg-[#fef2f2] disabled:opacity-50"
                >
                  {busyAction === 'correct' ? 'Applying Correction...' : 'Apply Staff Correction'}
                </button>
              </div>
            </div>
          </div>

          {detail && detail.execution_events.length > 0 && (
            <div className="rounded-md border border-[var(--ls-border)] bg-white p-3">
              <div className="text-xs font-semibold text-[var(--ls-ink)] mb-2">
                Classification &amp; Dispatch Execution Trace ({detail.execution_events.length})
              </div>
              <ol className="space-y-1.5 text-[11px] text-[var(--ls-ink-muted)]">
                {detail.execution_events.map((ev) => (
                  <li key={ev.seq_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-1 last:border-b-0">
                    <span>
                      <strong className="text-[var(--ls-ink)]">{ev.event_type}</strong> ({ev.actor_kind})
                    </span>
                    <span className="tabular-nums">{new Date(ev.occurred_at).toLocaleString()}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
      )}
    </section>
  )
}
