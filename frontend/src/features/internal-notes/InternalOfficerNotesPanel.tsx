import React, { useEffect, useId, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import { createInternalNote, fetchInternalNotes } from './api'
import type { InternalNoteType, InternalNotesListResponse } from './types'

export interface InternalOfficerNotesPanelProps {
  grievanceRefOrId: string
}

export const InternalOfficerNotesPanel: React.FC<InternalOfficerNotesPanelProps> = ({
  grievanceRefOrId,
}) => {
  const { t, tDynamic, formatDateTime } = useLocale()
  const typeSelectId = useId()
  const noteInputId = useId()
  const [data, setData] = useState<InternalNotesListResponse | null>(null)
  const [noteType, setNoteType] = useState<InternalNoteType>('INVESTIGATION')
  const [noteBody, setNoteBody] = useState('')
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetchInternalNotes(grievanceRefOrId)
      .then((res) => {
        if (!cancelled) {
          setData(res)
          setErrorMsg(null)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setErrorMsg(err instanceof Error ? err.message : t('internalNotes.loadError'))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [grievanceRefOrId, t])

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault()
    if (noteBody.trim().length < 2) return
    setSubmitting(true)
    setErrorMsg(null)
    setSuccessMsg(null)
    try {
      const created = await createInternalNote(grievanceRefOrId, {
        note_type: noteType,
        note_body: noteBody.trim(),
      })
      setData((prev) =>
        prev
          ? { ...prev, items: [created, ...prev.items] }
          : {
              grievance_id: created.grievance_id,
              tracking_ref: grievanceRefOrId,
              storage_mode: 'database',
              items: [created],
            },
      )
      setNoteBody('')
      setSuccessMsg(t('internalNotes.savedMessage'))
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('internalNotes.submitError'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section
      aria-labelledby="internal-notes-heading"
      className="rounded-lg border border-amber-300 bg-amber-50/40 p-4 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="internal-notes-heading" className="text-lg font-semibold text-[var(--ls-ink)]">
          {t('internalNotes.heading')}
        </h2>
        <span className="rounded-full bg-amber-200 px-3 py-0.5 text-xs font-semibold text-amber-950">
          {t('internalNotes.staffOnlyBadge')}
        </span>
      </div>

      {data?.storage_mode === 'migration_pending' ? (
        <p className="mt-2 rounded border border-amber-300 bg-white p-2 text-xs text-amber-950">
          {t('internalNotes.migrationNotice')}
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

      <form onSubmit={handleSubmit} className="mt-3 space-y-3">
        <div>
          <label htmlFor={typeSelectId} className="block text-sm font-medium text-[var(--ls-ink)]">
            {t('internalNotes.noteTypeLabel')}
          </label>
          <select
            id={typeSelectId}
            value={noteType}
            onChange={(event) => setNoteType(event.target.value as InternalNoteType)}
            className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)]"
          >
            <option value="INVESTIGATION">{t('internalNotes.types.INVESTIGATION')}</option>
            <option value="SUPERVISOR_GUIDANCE">
              {t('internalNotes.types.SUPERVISOR_GUIDANCE')}
            </option>
            <option value="ESCALATION">{t('internalNotes.types.ESCALATION')}</option>
            <option value="HANDOFF">{t('internalNotes.types.HANDOFF')}</option>
          </select>
        </div>

        <div>
          <label htmlFor={noteInputId} className="block text-sm font-medium text-[var(--ls-ink)]">
            {t('internalNotes.noteBodyLabel')}
          </label>
          <textarea
            id={noteInputId}
            rows={3}
            required
            minLength={2}
            value={noteBody}
            onChange={(event) => setNoteBody(event.target.value)}
            placeholder={t('internalNotes.noteBodyPlaceholder')}
            className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)]"
          />
        </div>

        <button
          type="submit"
          disabled={submitting || noteBody.trim().length < 2}
          className="rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-60"
        >
          {submitting ? t('internalNotes.submitting') : t('internalNotes.submitAction')}
        </button>
      </form>

      <div className="mt-4 space-y-2">
        {loading ? (
          <p className="text-xs text-[var(--ls-muted)]">{t('internalNotes.loading')}</p>
        ) : data && data.items.length > 0 ? (
          <ul className="space-y-2" aria-label={t('internalNotes.listLabel')}>
            {data.items.map((item) => (
              <li
                key={item.id}
                className="rounded border border-[var(--ls-border)] bg-white p-3 text-sm text-[var(--ls-ink)]"
              >
                <div className="flex items-center justify-between text-xs text-[var(--ls-muted)]">
                  <span className="font-semibold text-[var(--ls-ink)]">
                    {tDynamic(`internalNotes.types.${item.note_type}`)}
                  </span>
                  <span>{formatDateTime(item.created_at)}</span>
                </div>
                <p className="mt-1 whitespace-pre-wrap">{item.note_body}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-[var(--ls-muted)]">{t('internalNotes.empty')}</p>
        )}
      </div>
    </section>
  )
}
