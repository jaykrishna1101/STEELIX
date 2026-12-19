import React, { useId, useRef, useState } from 'react'
import {
  EVIDENCE_INPUT_ACCEPT,
  formatEvidenceBytes,
  MAX_EVIDENCE_FILES_PER_GRIEVANCE,
  validateClientEvidenceFile,
} from '../features/evidence/evidence-utils'
import { useLocale } from '../i18n/localeContextState'
import {
  deleteGrievanceEvidence,
  LokSunoApiError,
  requestEvidenceSignedUrl,
  uploadGrievanceEvidence,
} from '../services/loksunoApi'
import type { GrievanceAttachmentItem } from '../types/citizen'

export interface StagedEvidenceItem {
  localId: string
  file: File
  status: 'queued' | 'uploading' | 'uploaded' | 'failed'
  progress: number
  errorMessage?: string
}

interface BaseProps {
  disabled?: boolean
}

interface StagingModeProps extends BaseProps {
  mode: 'staging'
  stagedItems: StagedEvidenceItem[]
  onAddFiles: (files: File[]) => void
  onRemoveStaged: (localId: string) => void
  validationMessage: string | null
}

interface DetailModeProps extends BaseProps {
  mode: 'detail'
  grievanceId: string
  attachments: GrievanceAttachmentItem[]
  initialUploadWarning?: string | null
  onAttachmentsChanged: (next: GrievanceAttachmentItem[]) => void
}

type EvidenceAttachmentSectionProps = StagingModeProps | DetailModeProps

export const EvidenceAttachmentSection: React.FC<EvidenceAttachmentSectionProps> = (props) => {
  const { t, formatDateTime } = useLocale()
  const inputId = useId()
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const [detailQueue, setDetailQueue] = useState<StagedEvidenceItem[]>([])
  const [detailError, setDetailError] = useState<string | null>(null)
  const [isUploadingDetail, setIsUploadingDetail] = useState(false)
  const [openingId, setOpeningId] = useState<string | null>(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  const openFilePicker = () => {
    fileInputRef.current?.click()
  }

  const handleDetailFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    if (props.mode !== 'detail') return
    const selected = Array.from(event.target.files ?? [])
    event.target.value = ''
    if (selected.length === 0) return

    setDetailError(null)
    const remainingSlots = Math.max(
      0,
      MAX_EVIDENCE_FILES_PER_GRIEVANCE - props.attachments.length - detailQueue.length,
    )
    if (remainingSlots <= 0) {
      setDetailError(
        t('evidence.errors.maxFilesExceeded', { maxFiles: MAX_EVIDENCE_FILES_PER_GRIEVANCE }),
      )
      return
    }

    const accepted: StagedEvidenceItem[] = []
    for (const file of selected) {
      if (accepted.length >= remainingSlots) {
        setDetailError(
          t('evidence.errors.maxFilesExceeded', { maxFiles: MAX_EVIDENCE_FILES_PER_GRIEVANCE }),
        )
        break
      }
      const errCode = validateClientEvidenceFile(file)
      if (errCode) {
        setDetailError(
          t(`evidence.errors.${errCode}`, {
            name: file.name,
            maxSizeMb: 10,
          }),
        )
        continue
      }
      accepted.push({
        localId: `${file.name}-${file.size}-${Date.now()}-${Math.random()}`,
        file,
        status: 'queued',
        progress: 0,
      })
    }

    if (accepted.length > 0) {
      setDetailQueue((prev) => [...prev, ...accepted])
    }
  }

  const uploadDetailItem = async (target: StagedEvidenceItem) => {
    if (props.mode !== 'detail') return
    setDetailQueue((prev) =>
      prev.map((item) =>
        item.localId === target.localId
          ? { ...item, status: 'uploading', progress: 5, errorMessage: undefined }
          : item,
      ),
    )

    try {
      const uploaded = await uploadGrievanceEvidence(
        props.grievanceId,
        target.file,
        (percent) => {
          setDetailQueue((prev) =>
            prev.map((item) =>
              item.localId === target.localId ? { ...item, progress: percent } : item,
            ),
          )
        },
      )
      setDetailQueue((prev) => prev.filter((item) => item.localId !== target.localId))
      props.onAttachmentsChanged([...props.attachments, uploaded])
    } catch (err) {
      const message =
        err instanceof LokSunoApiError && err.message.trim()
          ? err.message
          : t('evidence.errors.uploadGeneric')
      setDetailQueue((prev) =>
        prev.map((item) =>
          item.localId === target.localId
            ? { ...item, status: 'failed', progress: 0, errorMessage: message }
            : item,
        ),
      )
    }
  }

  const handleUploadAllDetail = async () => {
    if (props.mode !== 'detail' || isUploadingDetail) return
    const pending = detailQueue.filter((i) => i.status === 'queued' || i.status === 'failed')
    if (pending.length === 0) return

    setDetailError(null)
    setIsUploadingDetail(true)
    try {
      let currentAttachments = [...props.attachments]
      for (const item of pending) {
        setDetailQueue((prev) =>
          prev.map((q) =>
            q.localId === item.localId
              ? { ...q, status: 'uploading', progress: 5, errorMessage: undefined }
              : q,
          ),
        )
        try {
          const uploaded = await uploadGrievanceEvidence(
            props.grievanceId,
            item.file,
            (percent) => {
              setDetailQueue((prev) =>
                prev.map((q) => (q.localId === item.localId ? { ...q, progress: percent } : q)),
              )
            },
          )
          currentAttachments = [...currentAttachments, uploaded]
          props.onAttachmentsChanged(currentAttachments)
          setDetailQueue((prev) => prev.filter((q) => q.localId !== item.localId))
        } catch (err) {
          const message =
            err instanceof LokSunoApiError && err.message.trim()
              ? err.message
              : t('evidence.errors.uploadGeneric')
          setDetailQueue((prev) =>
            prev.map((q) =>
              q.localId === item.localId
                ? { ...q, status: 'failed', progress: 0, errorMessage: message }
                : q,
            ),
          )
        }
      }
    } finally {
      setIsUploadingDetail(false)
    }
  }

  const handleOpenSignedAttachment = async (attachment: GrievanceAttachmentItem) => {
    if (props.mode !== 'detail' || openingId) return
    setDetailError(null)
    setOpeningId(attachment.id)
    try {
      const signed = await requestEvidenceSignedUrl(props.grievanceId, attachment.id)
      const anchor = document.createElement('a')
      anchor.href = signed.signed_url
      anchor.target = '_blank'
      anchor.rel = 'noopener noreferrer'
      anchor.download = signed.filename
      anchor.style.display = 'none'
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
    } catch (err) {
      setDetailError(
        err instanceof LokSunoApiError && err.message.trim()
          ? err.message
          : t('evidence.errors.signedUrlError'),
      )
    } finally {
      setOpeningId(null)
    }
  }

  const handleDeleteAttachment = async (attachmentId: string) => {
    if (props.mode !== 'detail' || deletingId) return
    setDetailError(null)
    setDeletingId(attachmentId)
    try {
      await deleteGrievanceEvidence(props.grievanceId, attachmentId)
      setConfirmDeleteId(null)
      props.onAttachmentsChanged(props.attachments.filter((item) => item.id !== attachmentId))
    } catch (err) {
      setDetailError(
        err instanceof LokSunoApiError && err.message.trim()
          ? err.message
          : t('evidence.errors.deleteError'),
      )
    } finally {
      setDeletingId(null)
    }
  }

  if (props.mode === 'staging') {
    const canAddMore = props.stagedItems.length < MAX_EVIDENCE_FILES_PER_GRIEVANCE
    return (
      <div className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/70 p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <label htmlFor={inputId} className="block text-sm font-medium text-[var(--ls-ink)]">
              {t('evidence.heading')}
            </label>
            <p className="mt-1 text-xs text-[var(--ls-muted)]">
              {t('evidence.helperText', {
                maxFiles: MAX_EVIDENCE_FILES_PER_GRIEVANCE,
                maxSizeMb: 10,
              })}
            </p>
          </div>
          <input
            ref={fileInputRef}
            id={inputId}
            type="file"
            aria-label={t('evidence.heading')}
            multiple
            accept={EVIDENCE_INPUT_ACCEPT}
            disabled={props.disabled || !canAddMore}
            onChange={(e) => {
              const files = Array.from(e.target.files ?? [])
              e.target.value = ''
              if (files.length > 0) {
                props.onAddFiles(files)
              }
            }}
            className="sr-only"
          />
          <button
            type="button"
            disabled={props.disabled || !canAddMore}
            onClick={openFilePicker}
            className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {t('evidence.selectFilesButton')}
          </button>
        </div>

        {props.validationMessage ? (
          <p
            role="alert"
            className="rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900"
          >
            {props.validationMessage}
          </p>
        ) : null}

        {props.stagedItems.length > 0 ? (
          <div className="space-y-2">
            <p className="text-xs font-medium text-[var(--ls-ink)]">{t('evidence.queuedTitle')}</p>
            <ul className="space-y-2">
              {props.stagedItems.map((item) => (
                <li
                  key={item.localId}
                  className="space-y-1.5 rounded-md border border-[var(--ls-border)] bg-white px-3 py-2 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <span translate="no" className="notranslate font-medium text-[var(--ls-ink)]">
                        {item.file.name}
                      </span>{' '}
                      <span className="text-[var(--ls-muted)]">
                        ({formatEvidenceBytes(item.file.size)})
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-2 py-0.5 text-[11px] text-[var(--ls-ink)]">
                        {item.status === 'uploading'
                          ? t('evidence.status.uploading', { percent: item.progress })
                          : t(`evidence.status.${item.status}`)}
                      </span>
                      {item.status === 'queued' && !props.disabled ? (
                        <button
                          type="button"
                          onClick={() => props.onRemoveStaged(item.localId)}
                          className="rounded border border-[var(--ls-border)] bg-white px-2 py-0.5 text-[11px] font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
                        >
                          {t('evidence.removeBeforeUpload')}
                        </button>
                      ) : null}
                    </div>
                  </div>
                  {item.status === 'uploading' ? (
                    <div
                      role="progressbar"
                      aria-label={t('evidence.progressAriaLabel', { name: item.file.name })}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={item.progress}
                      className="h-1.5 w-full overflow-hidden rounded bg-slate-200"
                    >
                      <div
                        className="h-full bg-[var(--ls-brand-800)] transition-all"
                        style={{ width: `${item.progress}%` }}
                      />
                    </div>
                  ) : null}
                  {item.errorMessage ? (
                    <p className="text-[11px] text-red-800">{item.errorMessage}</p>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    )
  }

  const remainingSlots = Math.max(0, MAX_EVIDENCE_FILES_PER_GRIEVANCE - props.attachments.length)

  return (
    <section className="rounded-lg border border-[var(--ls-border)] bg-white p-6 shadow-xs">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--ls-border)] pb-4">
        <div>
          <h2 className="text-sm font-semibold text-[var(--ls-ink)]">{t('evidence.detailHeading')}</h2>
          <p className="mt-1 text-xs text-[var(--ls-muted)]">
            {t('evidence.helperText', {
              maxFiles: MAX_EVIDENCE_FILES_PER_GRIEVANCE,
              maxSizeMb: 10,
            })}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileInputRef}
            id={inputId}
            type="file"
            aria-label={t('evidence.heading')}
            multiple
            accept={EVIDENCE_INPUT_ACCEPT}
            disabled={isUploadingDetail || remainingSlots <= 0}
            onChange={handleDetailFileChange}
            className="sr-only"
          />
          <button
            type="button"
            disabled={isUploadingDetail || remainingSlots <= 0}
            onClick={openFilePicker}
            className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {t('evidence.addFilesButton')}
          </button>
          {detailQueue.length > 0 ? (
            <button
              type="button"
              disabled={isUploadingDetail}
              onClick={() => void handleUploadAllDetail()}
              className="rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-medium text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-50"
            >
              {isUploadingDetail ? t('evidence.uploadingLabel') : t('evidence.uploadSelectedButton')}
            </button>
          ) : null}
        </div>
      </div>

      {props.initialUploadWarning ? (
        <p
          role="alert"
          className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-950"
        >
          {props.initialUploadWarning}
        </p>
      ) : null}

      {detailError ? (
        <p
          role="alert"
          className="mt-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900"
        >
          {detailError}
        </p>
      ) : null}

      {detailQueue.length > 0 ? (
        <ul className="mt-4 space-y-2">
          {detailQueue.map((item) => (
            <li
              key={item.localId}
              className="space-y-1.5 rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-3 py-2.5 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <span translate="no" className="notranslate font-medium text-[var(--ls-ink)]">
                    {item.file.name}
                  </span>{' '}
                  <span className="text-[var(--ls-muted)]">({formatEvidenceBytes(item.file.size)})</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="rounded border border-[var(--ls-border)] bg-white px-2 py-0.5 text-[11px] text-[var(--ls-ink)]">
                    {item.status === 'uploading'
                      ? t('evidence.status.uploading', { percent: item.progress })
                      : t(`evidence.status.${item.status}`)}
                  </span>
                  {item.status === 'failed' ? (
                    <button
                      type="button"
                      disabled={isUploadingDetail}
                      onClick={() => void uploadDetailItem(item)}
                      className="rounded border border-[var(--ls-brand-800)] bg-white px-2 py-0.5 text-[11px] font-medium text-[var(--ls-brand-800)] hover:bg-[var(--ls-brand-100)]"
                    >
                      {t('evidence.retryUpload')}
                    </button>
                  ) : null}
                  {item.status !== 'uploading' ? (
                    <button
                      type="button"
                      onClick={() =>
                        setDetailQueue((prev) => prev.filter((q) => q.localId !== item.localId))
                      }
                      className="rounded border border-[var(--ls-border)] bg-white px-2 py-0.5 text-[11px] font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
                    >
                      {t('evidence.removeBeforeUpload')}
                    </button>
                  ) : null}
                </div>
              </div>
              {item.status === 'uploading' ? (
                <div
                  role="progressbar"
                  aria-label={t('evidence.progressAriaLabel', { name: item.file.name })}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={item.progress}
                  className="h-1.5 w-full overflow-hidden rounded bg-slate-200"
                >
                  <div
                    className="h-full bg-[var(--ls-brand-800)] transition-all"
                    style={{ width: `${item.progress}%` }}
                  />
                </div>
              ) : null}
              {item.errorMessage ? (
                <p className="text-[11px] text-red-800">{item.errorMessage}</p>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}

      {props.attachments.length === 0 ? (
        <p className="mt-4 text-xs text-[var(--ls-muted)]">{t('evidence.emptyState')}</p>
      ) : (
        <ul className="mt-4 space-y-2.5">
          {props.attachments.map((att) => (
            <li
              key={att.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-2.5 text-xs"
            >
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span translate="no" className="notranslate font-medium text-[var(--ls-ink)]">
                    {att.original_filename}
                  </span>
                  <span className="rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-1.5 py-0.5 text-[11px] text-[var(--ls-ink)]">
                    {att.verified_mime_type}
                  </span>
                  <span className="text-[var(--ls-muted)]">
                    {formatEvidenceBytes(att.file_size_bytes)}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-[var(--ls-muted)]">
                  <span>{formatDateTime(att.created_at)}</span>
                  {att.exif_stripped ? (
                    <span className="rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-emerald-900">
                      {t('evidence.exifStrippedBadge')}
                    </span>
                  ) : null}
                  <span>{t('evidence.scanStatusLabel')}</span>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={openingId === att.id}
                  onClick={() => void handleOpenSignedAttachment(att)}
                  className="rounded-md border border-[var(--ls-brand-800)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--ls-brand-800)] hover:bg-[var(--ls-brand-100)] disabled:opacity-50"
                >
                  {openingId === att.id
                    ? t('evidence.openingLink')
                    : t('evidence.viewDownloadButton')}
                </button>
                {confirmDeleteId === att.id ? (
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={deletingId === att.id}
                      onClick={() => void handleDeleteAttachment(att.id)}
                      className="rounded-md bg-red-700 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-red-800 disabled:opacity-50"
                    >
                      {deletingId === att.id ? t('evidence.deletingButton') : 'Confirm removal'}
                    </button>
                    <button
                      type="button"
                      disabled={deletingId === att.id}
                      onClick={() => setConfirmDeleteId(null)}
                      className="rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] disabled:opacity-50"
                    >
                      {t('common.cancel')}
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={deletingId === att.id}
                    onClick={() => setConfirmDeleteId(att.id)}
                    className="rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] disabled:opacity-50"
                  >
                    {t('evidence.deleteButton')}
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
