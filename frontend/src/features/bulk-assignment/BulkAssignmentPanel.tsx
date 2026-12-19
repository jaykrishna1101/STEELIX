import React, { useId, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import { executeBulkAssignment, previewBulkAssignment } from './api'
import type { BulkExecuteResponse, BulkPreviewResponse } from './types'

export interface BulkQueueCandidate {
  id: string
  trackingRef: string
  title: string
}

export interface BulkOfficerOption {
  userId: string
  label: string
}

export interface BulkAssignmentPanelProps {
  candidates: BulkQueueCandidate[]
  officers: BulkOfficerOption[]
  onCompleted?: (result: BulkExecuteResponse) => void
}

export const BulkAssignmentPanel: React.FC<BulkAssignmentPanelProps> = ({
  candidates,
  officers,
  onCompleted,
}) => {
  const { t } = useLocale()
  const officerFieldId = useId()
  const reasonFieldId = useId()
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [officerId, setOfficerId] = useState(officers[0]?.userId ?? '')
  const [reason, setReason] = useState('')
  const [preview, setPreview] = useState<BulkPreviewResponse | null>(null)
  const [result, setResult] = useState<BulkExecuteResponse | null>(null)
  const [busy, setBusy] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  function toggleSelection(id: string) {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]))
    setPreview(null)
  }

  async function handlePreview() {
    if (selectedIds.length === 0 || !officerId || reason.trim().length < 3) {
      setErrorMsg(t('bulkAssignment.validationError'))
      return
    }
    setBusy(true)
    setErrorMsg(null)
    setResult(null)
    try {
      const res = await previewBulkAssignment({
        grievance_ids: selectedIds,
        assigned_officer_id: officerId,
        assignment_reason: reason.trim(),
      })
      setPreview(res)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('bulkAssignment.previewError'))
    } finally {
      setBusy(false)
    }
  }

  async function handleExecute() {
    if (selectedIds.length === 0 || !officerId || reason.trim().length < 3) return
    setBusy(true)
    setErrorMsg(null)
    try {
      const res = await executeBulkAssignment({
        grievance_ids: selectedIds,
        assigned_officer_id: officerId,
        assignment_reason: reason.trim(),
      })
      setResult(res)
      setPreview(null)
      onCompleted?.(res)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('bulkAssignment.executeError'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section
      aria-labelledby="bulk-assign-heading"
      className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-sm"
    >
      <h2 id="bulk-assign-heading" className="text-lg font-semibold text-[var(--ls-ink)]">
        {t('bulkAssignment.heading')}
      </h2>

      {errorMsg ? (
        <div role="alert" className="mt-3 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-900">
          {errorMsg}
        </div>
      ) : null}

      <fieldset className="mt-3 space-y-2">
        <legend className="text-sm font-medium text-[var(--ls-ink)]">
          {t('bulkAssignment.selectCasesLegend')}
        </legend>
        {candidates.map((item) => (
          <label
            key={item.id}
            className="flex items-center gap-2 rounded border border-[var(--ls-border)] px-3 py-2 text-sm text-[var(--ls-ink)]"
          >
            <input
              type="checkbox"
              checked={selectedIds.includes(item.id)}
              onChange={() => toggleSelection(item.id)}
            />
            <span className="font-semibold text-[var(--ls-brand-800)]">{item.trackingRef}</span>
            <span>{item.title}</span>
          </label>
        ))}
      </fieldset>

      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={officerFieldId} className="block text-sm font-medium text-[var(--ls-ink)]">
            {t('bulkAssignment.targetOfficerLabel')}
          </label>
          <select
            id={officerFieldId}
            value={officerId}
            onChange={(event) => setOfficerId(event.target.value)}
            className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)]"
          >
            {officers.map((off) => (
              <option key={off.userId} value={off.userId}>
                {off.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor={reasonFieldId} className="block text-sm font-medium text-[var(--ls-ink)]">
            {t('bulkAssignment.reasonLabel')}
          </label>
          <input
            id={reasonFieldId}
            type="text"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            placeholder={t('bulkAssignment.reasonPlaceholder')}
            className="mt-1 w-full rounded-md border border-[var(--ls-border)] px-3 py-2 text-sm text-[var(--ls-ink)]"
          />
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-3">
        <button
          type="button"
          disabled={busy}
          onClick={() => void handlePreview()}
          className="rounded-md border border-[var(--ls-border)] bg-slate-100 px-4 py-2 text-sm font-semibold text-[var(--ls-ink)] hover:bg-slate-200 disabled:opacity-60"
        >
          {t('bulkAssignment.previewAction')}
        </button>
        <button
          type="button"
          disabled={busy || !preview || preview.eligible_count === 0}
          onClick={() => void handleExecute()}
          className="rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-60"
        >
          {t('bulkAssignment.executeAction')}
        </button>
      </div>

      {preview ? (
        <div role="status" className="mt-4 rounded border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)] p-3 text-sm text-[var(--ls-ink)]">
          {t('bulkAssignment.previewSummary', {
            eligible: String(preview.eligible_count),
            ineligible: String(preview.ineligible_count),
          })}
        </div>
      ) : null}

      {result ? (
        <div
          role="status"
          className="mt-4 rounded border border-emerald-300 bg-emerald-50 p-3 text-sm text-emerald-950"
        >
          {t('bulkAssignment.executeSummary', {
            assigned: String(result.assigned_count),
            skipped: String(result.skipped_count),
            failed: String(result.failed_count),
          })}
        </div>
      ) : null}
    </section>
  )
}
