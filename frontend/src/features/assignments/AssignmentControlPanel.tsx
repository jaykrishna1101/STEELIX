import React, { useEffect, useId, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import { assignGrievanceToOfficer, fetchDepartmentStaff } from './api'
import type { AssignGrievanceResponse, DepartmentStaffDirectoryResponse } from './types'

export interface AssignmentControlPanelProps {
  grievanceRefOrId: string
  departmentId: string
  jurisdictionId?: string | null
  currentAssigneeId?: string | null
  onAssigned?: (result: AssignGrievanceResponse) => void
}

export const AssignmentControlPanel: React.FC<AssignmentControlPanelProps> = ({
  grievanceRefOrId,
  departmentId,
  jurisdictionId = null,
  currentAssigneeId = null,
  onAssigned,
}) => {
  const { t } = useLocale()
  const officerSelectId = useId()
  const reasonId = useId()
  const [directory, setDirectory] = useState<DepartmentStaffDirectoryResponse | null>(null)
  const [selectedOfficerId, setSelectedOfficerId] = useState(currentAssigneeId ?? '')
  const [reason, setReason] = useState('')
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetchDepartmentStaff(departmentId, jurisdictionId)
      .then((res) => {
        if (cancelled) return
        setDirectory(res)
        setSelectedOfficerId((prev) => prev || currentAssigneeId || res.staff?.[0]?.user_id || '')
        setErrorMsg(null)
      })
      .catch((err) => {
        if (!cancelled) {
          setErrorMsg(err instanceof Error ? err.message : t('assignments.loadError'))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [currentAssigneeId, departmentId, jurisdictionId, t])

  async function handleAssign(event: React.FormEvent) {
    event.preventDefault()
    if (!selectedOfficerId) return
    setSubmitting(true)
    setErrorMsg(null)
    setSuccessMsg(null)
    try {
      const res = await assignGrievanceToOfficer(grievanceRefOrId, {
        assigned_officer_id: selectedOfficerId,
        assignment_reason: reason.trim() || undefined,
        jurisdiction_id: jurisdictionId,
      })
      setSuccessMsg(t('assignments.successMessage', { ref: res.tracking_ref }))
      setReason('')
      onAssigned?.(res)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('assignments.submitError'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section
      aria-labelledby="assignment-control-heading"
      className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-sm"
    >
      <h2 id="assignment-control-heading" className="text-lg font-semibold text-[var(--ls-ink)]">
        {t('assignments.heading')}
      </h2>

      {loading ? <p className="mt-2 text-sm text-[var(--ls-muted)]">{t('assignments.loading')}</p> : null}

      {directory?.directory_mode === 'self_only_migration_pending' ? (
        <p className="mt-2 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">
          {t('assignments.migrationNotice')}
        </p>
      ) : null}

      {errorMsg ? (
        <div role="alert" className="mt-3 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-900">
          {errorMsg}
        </div>
      ) : null}

      {successMsg ? (
        <div
          role="status"
          className="mt-3 rounded border border-emerald-300 bg-emerald-50 p-3 text-sm text-emerald-950"
        >
          {successMsg}
        </div>
      ) : null}

      {directory ? (
        <form onSubmit={handleAssign} className="mt-3 space-y-3">
          <div>
            <label htmlFor={officerSelectId} className="block text-sm font-medium text-[var(--ls-ink)]">
              {t('assignments.officerLabel')}
            </label>
            <select
              id={officerSelectId}
              value={selectedOfficerId}
              onChange={(event) => setSelectedOfficerId(event.target.value)}
              className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)]"
            >
              {(directory.staff ?? []).map((member) => (
                <option key={member.user_id} value={member.user_id}>
                  {member.display_name} ({member.role})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor={reasonId} className="block text-sm font-medium text-[var(--ls-ink)]">
              {t('assignments.reasonLabel')}
            </label>
            <input
              id={reasonId}
              type="text"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder={t('assignments.reasonPlaceholder')}
              className="mt-1 w-full rounded-md border border-[var(--ls-border)] px-3 py-2 text-sm text-[var(--ls-ink)]"
            />
          </div>

          <button
            type="submit"
            disabled={submitting || !selectedOfficerId}
            className="rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-60"
          >
            {submitting ? t('assignments.submitting') : t('assignments.submitAction')}
          </button>
        </form>
      ) : null}
    </section>
  )
}
