import React, { useCallback, useEffect, useId, useState } from 'react'
import {
  LifecycleEvidenceGallery,
  StagedUploadQueueList,
  type StagedLifecycleUploadRow,
} from '../../components/LifecycleEvidenceGallery'
import { validateClientLifecycleFile } from '../../utils/lifecycleEvidenceFiles'
import { useLocale } from '../../i18n/localeContextState'
import type { OfficerResolutionContextResponse } from '../../types/citizen'
import {
  commitStatusTransition,
  deleteStagedOfficerResolutionEvidence,
  ensurePendingResolutionAttempt,
  fetchAllowedTransitions,
  fetchOfficerResolutionContext,
  requestStaffLifecycleSignedUrl,
  stageOfficerResolutionEvidence,
} from './api'
import type { AllowedTransitionsResponse, TransitionResponse } from './types'

export interface StatusTransitionPanelProps {
  grievanceRefOrId: string
  onTransitioned?: (result: TransitionResponse) => void
  onConflictRefreshed?: () => void
}

export const StatusTransitionPanel: React.FC<StatusTransitionPanelProps> = ({
  grievanceRefOrId,
  onTransitioned,
  onConflictRefreshed,
}) => {
  const { t, formatDateTime } = useLocale()
  const nextStatusId = useId()
  const reasonId = useId()
  const noteId = useId()
  const fileInputId = useId()

  const [data, setData] = useState<AllowedTransitionsResponse | null>(null)
  const [resContext, setResContext] = useState<OfficerResolutionContextResponse | null>(null)
  const [selectedStatus, setSelectedStatus] = useState('')
  const [reasonCode, setReasonCode] = useState('')
  const [safeNote, setSafeNote] = useState('')
  const [loadedRef, setLoadedRef] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [reviewOpen, setReviewOpen] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [uploadQueue, setUploadQueue] = useState<StagedLifecycleUploadRow[]>([])
  const [activeAttemptId, setActiveAttemptId] = useState<string | null>(null)

  const loading = loadedRef !== grievanceRefOrId
  const isResolutionTarget =
    selectedStatus === 'RESOLUTION_PENDING_REVIEW' || selectedStatus === 'RESOLVED'

  const loadResolutionContextSafely = useCallback(async () => {
    try {
      const ctx = await fetchOfficerResolutionContext(grievanceRefOrId)
      setResContext(ctx)
      if (ctx.active_attempt?.id) {
        setActiveAttemptId(ctx.active_attempt.id)
      }
    } catch {
      // Compatible with minimal mocks or unmigrated test fixtures
    }
  }, [grievanceRefOrId])

  useEffect(() => {
    let cancelled = false
    fetchAllowedTransitions(grievanceRefOrId)
      .then((res) => {
        if (cancelled) return
        setData(res)
        setSelectedStatus(res.allowed_transitions[0]?.to_status ?? '')
        setResContext(null)
        setActiveAttemptId(null)
        setUploadQueue([])
        setReviewOpen(false)
        setErrorMsg(null)
        setLoadedRef(grievanceRefOrId)
      })
      .catch((err) => {
        if (!cancelled) {
          setErrorMsg(err instanceof Error ? err.message : t('statusTransitions.loadError'))
          setLoadedRef(grievanceRefOrId)
        }
      })
    return () => {
      cancelled = true
    }
  }, [grievanceRefOrId, t])

  useEffect(() => {
    if (!isResolutionTarget) return
    let cancelled = false
    void fetchOfficerResolutionContext(grievanceRefOrId)
      .then((ctx) => {
        if (cancelled) return
        setResContext(ctx)
        if (ctx.active_attempt?.id) {
          setActiveAttemptId(ctx.active_attempt.id)
        }
      })
      .catch(() => {
        // Compatible with minimal mocks or unmigrated test fixtures
      })
    return () => {
      cancelled = true
    }
  }, [grievanceRefOrId, isResolutionTarget])

  const allowedTransitions = data?.allowed_transitions ?? []
  const activeOption = allowedTransitions.find((opt) => opt.to_status === selectedStatus)

  const serverStagedItems = resContext?.active_attempt?.evidence ?? []
  const priorAttempts = (resContext?.attempts ?? []).filter((a) => a.review_outcome !== 'PENDING')
  const hasUploading = uploadQueue.some((row) => row.status === 'uploading')

  async function ensureAttemptIdForUpload(): Promise<string> {
    if (activeAttemptId) return activeAttemptId
    const attempt = await ensurePendingResolutionAttempt(grievanceRefOrId)
    setActiveAttemptId(attempt.id)
    return attempt.id
  }

  async function processFileUpload(localId: string, file: File) {
    setUploadError(null)
    try {
      const attemptId = await ensureAttemptIdForUpload()
      const staged = await stageOfficerResolutionEvidence(
        grievanceRefOrId,
        attemptId,
        file,
        (progress) => {
          setUploadQueue((prev) =>
            prev.map((row) => (row.localId === localId ? { ...row, progress } : row)),
          )
        },
      )
      setUploadQueue((prev) =>
        prev.map((row) =>
          row.localId === localId ? { ...row, status: 'staged', progress: 100, stagedItem: staged } : row,
        ),
      )
      await loadResolutionContextSafely()
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Resolution upload failed.'
      setUploadQueue((prev) =>
        prev.map((row) =>
          row.localId === localId ? { ...row, status: 'failed', error: message } : row,
        ),
      )
      setUploadError(message)
    }
  }

  function handleFilesSelected(event: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? [])
    event.target.value = ''
    if (files.length === 0) return

    const maxFiles = resContext?.capabilities?.max_resolution_files_per_attempt ?? 5
    const maxMb = resContext?.capabilities?.max_image_file_size_mb ?? 10
    const activeCount = serverStagedItems.length + uploadQueue.filter((r) => r.status !== 'failed').length

    if (activeCount + files.length > maxFiles) {
      setUploadError(`Maximum of ${maxFiles} evidence files allowed per resolution attempt.`)
      return
    }

    for (const file of files) {
      const err = validateClientLifecycleFile(file, {
        allowPdf: false,
        maxImageMb: maxMb,
        video: resContext?.capabilities?.video,
      })
      if (err) {
        setUploadError(err)
        continue
      }
      const localId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      const previewUrl =
        file.type.startsWith('image/') && typeof URL.createObjectURL === 'function'
          ? URL.createObjectURL(file)
          : null
      const entry: StagedLifecycleUploadRow = {
        localId,
        file,
        previewUrl,
        progress: 5,
        status: 'uploading',
      }
      setUploadQueue((prev) => [...prev, entry])
      void processFileUpload(localId, file)
    }
  }

  async function handleRemoveServerStaged(evidenceId: string) {
    const attemptId = activeAttemptId ?? resContext?.active_attempt?.id
    if (!attemptId) return
    setUploadError(null)
    try {
      await deleteStagedOfficerResolutionEvidence(grievanceRefOrId, attemptId, evidenceId)
      setUploadQueue((prev) => prev.filter((row) => row.stagedItem?.id !== evidenceId))
      await loadResolutionContextSafely()
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Unable to remove staged resolution evidence.')
    }
  }

  async function executeTransitionSubmit() {
    if (!data || !selectedStatus) return
    if (hasUploading) {
      setErrorMsg('Please wait for resolution evidence uploads to finish before submitting.')
      return
    }
    setSubmitting(true)
    setErrorMsg(null)
    setSuccessMsg(null)
    try {
      const stagedIds = serverStagedItems.map((item) => item.id)
      const attemptIdToSend =
        isResolutionTarget && (activeAttemptId || resContext?.active_attempt?.id)
          ? (activeAttemptId ?? resContext?.active_attempt?.id ?? undefined)
          : undefined

      const updated = await commitStatusTransition(grievanceRefOrId, {
        to_status: selectedStatus,
        reason_code: reasonCode.trim() || undefined,
        safe_note: safeNote.trim() || undefined,
        expected_version: data.version,
        resolution_attempt_id: attemptIdToSend,
        staged_evidence_ids: attemptIdToSend && stagedIds.length > 0 ? stagedIds : undefined,
      })
      setSuccessMsg(t('statusTransitions.successMessage', { status: updated.status_label }))
      setReasonCode('')
      setSafeNote('')
      setUploadQueue([])
      setActiveAttemptId(null)
      setReviewOpen(false)
      const refreshed = await fetchAllowedTransitions(grievanceRefOrId)
      setData(refreshed)
      setSelectedStatus(refreshed.allowed_transitions[0]?.to_status ?? '')
      if (isResolutionTarget) {
        await loadResolutionContextSafely()
      }
      onTransitioned?.(updated)
    } catch (err) {
      const status =
        err && typeof err === 'object' && 'status' in err ? Number((err as { status: unknown }).status) : 0
      if (status === 409) {
        try {
          const refreshed = await fetchAllowedTransitions(grievanceRefOrId)
          setData(refreshed)
          setSelectedStatus(refreshed.allowed_transitions[0]?.to_status ?? '')
          if (isResolutionTarget) {
            await loadResolutionContextSafely()
          }
          onConflictRefreshed?.()
        } catch {
          // Keep existing notice if refresh also fails
        }
        setReviewOpen(false)
        setErrorMsg(
          'Case state changed concurrently (409). Latest status, version, and staged files were preserved — review again before re-confirming.',
        )
      } else {
        setErrorMsg(err instanceof Error ? err.message : t('statusTransitions.submitError'))
      }
    } finally {
      setSubmitting(false)
    }
  }

  function handleFormSubmit(event: React.FormEvent) {
    event.preventDefault()
    if (!data || !selectedStatus) return
    if (isResolutionTarget && !reviewOpen) {
      setReviewOpen(true)
      setErrorMsg(null)
      return
    }
    void executeTransitionSubmit()
  }

  return (
    <section
      aria-labelledby="status-transition-heading"
      className="rounded-lg border border-[var(--ls-border)] bg-white p-4 shadow-sm"
    >
      <h2 id="status-transition-heading" className="text-lg font-semibold text-[var(--ls-ink)]">
        {t('statusTransitions.heading')}
      </h2>

      {loading ? <p className="mt-2 text-sm text-[var(--ls-muted)]">{t('statusTransitions.loading')}</p> : null}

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

      {data ? (
        <form onSubmit={handleFormSubmit} className="mt-3 space-y-3">
          <p className="text-sm text-[var(--ls-ink)]">
            {t('statusTransitions.currentStatusLabel')}:{' '}
            <strong>{data.current_label}</strong> (v{data.version})
          </p>

          {allowedTransitions.length === 0 ? (
            <p className="text-sm text-[var(--ls-muted)]">{t('statusTransitions.noTransitions')}</p>
          ) : (
            <>
              <div>
                <label htmlFor={nextStatusId} className="block text-sm font-medium text-[var(--ls-ink)]">
                  {t('statusTransitions.nextStatusLabel')}
                </label>
                <select
                  id={nextStatusId}
                  value={selectedStatus}
                  onChange={(event) => {
                    setSelectedStatus(event.target.value)
                    setReviewOpen(false)
                  }}
                  className="mt-1 w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-sm text-[var(--ls-ink)]"
                >
                  {allowedTransitions.map((opt) => (
                    <option key={opt.to_status} value={opt.to_status}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor={reasonId} className="block text-sm font-medium text-[var(--ls-ink)]">
                  {t('statusTransitions.reasonLabel')}
                  {activeOption?.requires_reason ? ' *' : ''}
                </label>
                <input
                  id={reasonId}
                  type="text"
                  required={Boolean(activeOption?.requires_reason)}
                  value={reasonCode}
                  onChange={(event) => setReasonCode(event.target.value)}
                  placeholder={t('statusTransitions.reasonPlaceholder')}
                  className="mt-1 w-full rounded-md border border-[var(--ls-border)] px-3 py-2 text-sm text-[var(--ls-ink)]"
                />
              </div>

              <div>
                <label htmlFor={noteId} className="block text-sm font-medium text-[var(--ls-ink)]">
                  {isResolutionTarget
                    ? 'Resolution explanation (shown to supervisor and citizen on approval)'
                    : t('statusTransitions.noteLabel')}
                </label>
                <textarea
                  id={noteId}
                  rows={2}
                  value={safeNote}
                  onChange={(event) => setSafeNote(event.target.value)}
                  className="mt-1 w-full rounded-md border border-[var(--ls-border)] px-3 py-2 text-sm text-[var(--ls-ink)]"
                />
              </div>

              {isResolutionTarget ? (
                <div className="space-y-3 rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-semibold text-[var(--ls-ink)]">
                        Supporting resolution photos (optional)
                      </p>
                      <p className="text-[11px] text-[var(--ls-muted)]">
                        Up to {resContext?.capabilities?.max_resolution_files_per_attempt ?? 5} images (JPEG, PNG, WebP · max{' '}
                        {resContext?.capabilities?.max_image_file_size_mb ?? 10} MB). Text-only resolution remains supported when photos do not apply.
                      </p>
                    </div>
                    <label
                      htmlFor={fileInputId}
                      className="cursor-pointer rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-50"
                    >
                      Attach Resolution Photo
                    </label>
                    <input
                      id={fileInputId}
                      type="file"
                      multiple
                      accept={
                        resContext?.capabilities?.video?.enabled
                          ? 'image/jpeg,image/png,image/webp,video/mp4,video/webm'
                          : 'image/jpeg,image/png,image/webp'
                      }
                      onChange={handleFilesSelected}
                      className="sr-only"
                    />
                  </div>

                  {resContext?.capabilities?.video && !resContext.capabilities.video.enabled ? (
                    <p className="text-[11px] text-[var(--ls-muted)]">
                      {resContext.capabilities.video.gated_reason}
                    </p>
                  ) : null}

                  {uploadError ? (
                    <div role="alert" className="rounded border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs text-red-900">
                      {uploadError}
                    </div>
                  ) : null}

                  <StagedUploadQueueList
                    rows={uploadQueue.filter((r) => r.status !== 'staged')}
                    onRetry={(localId) => {
                      const target = uploadQueue.find((r) => r.localId === localId)
                      if (!target) return
                      setUploadQueue((prev) =>
                        prev.map((row) =>
                          row.localId === localId
                            ? { ...row, status: 'uploading', progress: 5, error: undefined }
                            : row,
                        ),
                      )
                      void processFileUpload(localId, target.file)
                    }}
                    onRemoveLocal={(localId) =>
                      setUploadQueue((prev) => prev.filter((row) => row.localId !== localId))
                    }
                  />

                  <LifecycleEvidenceGallery
                    title={
                      serverStagedItems.length > 0
                        ? `Staged for current resolution attempt (${serverStagedItems.length})`
                        : undefined
                    }
                    items={serverStagedItems}
                    onRequestSignedUrl={(id) => requestStaffLifecycleSignedUrl(grievanceRefOrId, id)}
                    removeLabel="Remove Staged"
                    onRemoveStaged={handleRemoveServerStaged}
                  />
                </div>
              ) : null}

              {isResolutionTarget && reviewOpen ? (
                <div className="space-y-2 rounded-md border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)]/40 p-3 text-xs">
                  <p className="font-semibold text-[var(--ls-ink)]">
                    Review resolution submission ({activeOption?.label} · v{data.version})
                  </p>
                  <p className="text-[var(--ls-ink)]">
                    Explanation: {safeNote.trim() || 'No note entered'}
                  </p>
                  <p className="text-[var(--ls-muted)]">
                    Attached resolution photos: {serverStagedItems.length}
                  </p>
                  <div className="flex flex-wrap gap-2 pt-1">
                    <button
                      type="button"
                      disabled={submitting || hasUploading}
                      onClick={() => void executeTransitionSubmit()}
                      className="rounded-md bg-[var(--ls-brand-800)] px-3.5 py-1.5 font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-60"
                    >
                      {submitting ? t('statusTransitions.submitting') : 'Confirm & Submit Resolution'}
                    </button>
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => setReviewOpen(false)}
                      className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 font-medium text-[var(--ls-ink)]"
                    >
                      Edit Details
                    </button>
                  </div>
                </div>
              ) : (
                <button
                  type="submit"
                  disabled={submitting || hasUploading}
                  className="rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-60"
                >
                  {isResolutionTarget
                    ? 'Review Resolution Submission'
                    : submitting
                      ? t('statusTransitions.submitting')
                      : t('statusTransitions.submitAction')}
                </button>
              )}
            </>
          )}

          {priorAttempts.length > 0 ? (
            <details className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3 text-xs">
              <summary className="cursor-pointer font-semibold text-[var(--ls-ink)]">
                Prior resolution attempts ({priorAttempts.length})
              </summary>
              <div className="mt-2.5 space-y-3">
                {priorAttempts.map((att) => (
                  <div
                    key={att.id}
                    className="space-y-1.5 rounded border border-[var(--ls-border)] bg-white p-2.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-[var(--ls-ink)]">
                        Attempt #{att.attempt_number} · {att.review_outcome}
                      </span>
                      <span className="text-[11px] text-[var(--ls-muted)]">
                        {formatDateTime(att.finalized_at || att.created_at)}
                      </span>
                    </div>
                    {att.resolution_note ? (
                      <p className="text-[var(--ls-ink)]">{att.resolution_note}</p>
                    ) : null}
                    {att.review_note ? (
                      <p className="text-[11px] text-[var(--ls-muted)]">
                        Supervisor review: {att.review_note}
                      </p>
                    ) : null}
                    <LifecycleEvidenceGallery
                      items={att.evidence}
                      onRequestSignedUrl={(id) =>
                        requestStaffLifecycleSignedUrl(grievanceRefOrId, id)
                      }
                    />
                  </div>
                ))}
              </div>
            </details>
          ) : null}
        </form>
      ) : null}
    </section>
  )
}
