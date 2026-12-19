import React, { useEffect, useState } from 'react'
import type { LifecycleEvidenceItem } from '../types/citizen'
import {
  formatEvidenceBytes,
  type LifecycleSignedUrlResult,
  type StagedLifecycleUploadRow,
} from '../utils/lifecycleEvidenceFiles'

export type { LifecycleSignedUrlResult, StagedLifecycleUploadRow }

export interface LifecycleEvidenceGalleryProps {
  title?: string
  items: LifecycleEvidenceItem[]
  onRequestSignedUrl: (evidenceId: string) => Promise<LifecycleSignedUrlResult>
  emptyText?: string
  removeLabel?: string
  onRemoveStaged?: (evidenceId: string) => Promise<void> | void
}

export const LifecycleEvidenceGallery: React.FC<LifecycleEvidenceGalleryProps> = ({
  title,
  items,
  onRequestSignedUrl,
  emptyText,
  removeLabel = 'Remove',
  onRemoveStaged,
}) => {
  const [previewUrlMap, setPreviewUrlMap] = useState<Record<string, LifecycleSignedUrlResult>>({})
  const [busyId, setBusyId] = useState<string | null>(null)
  const [signError, setSignError] = useState<string | null>(null)

  async function handleInspect(item: LifecycleEvidenceItem) {
    if (previewUrlMap[item.id]) {
      setPreviewUrlMap((prev) => {
        const next = { ...prev }
        delete next[item.id]
        return next
      })
      return
    }
    setBusyId(item.id)
    setSignError(null)
    try {
      const res = await onRequestSignedUrl(item.id)
      setPreviewUrlMap((prev) => ({ ...prev, [item.id]: res }))
    } catch (err) {
      setSignError(err instanceof Error ? err.message : 'Unable to open authorized preview.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-2">
      {title ? (
        <p className="text-xs font-semibold text-[var(--ls-ink)]">{title}</p>
      ) : null}

      {signError ? (
        <div role="alert" className="rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900">
          {signError}
        </div>
      ) : null}

      {items.length === 0 ? (
        emptyText ? <p className="text-xs text-[var(--ls-muted)]">{emptyText}</p> : null
      ) : (
        <ul className="space-y-2">
          {items.map((item) => {
            const activePreview = previewUrlMap[item.id]
            return (
              <li
                key={item.id}
                className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0 space-y-0.5">
                    <p translate="no" className="notranslate truncate font-medium text-[var(--ls-ink)]">
                      {item.original_filename}
                    </p>
                    <p className="text-[11px] text-[var(--ls-muted)]">
                      {item.verified_mime_type} · {formatEvidenceBytes(item.file_size_bytes)}
                      {item.image_width && item.image_height
                        ? ` · ${item.image_width}×${item.image_height}px`
                        : ''}
                      {item.exif_stripped ? ' · EXIF stripped' : ''} · {item.upload_state}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={busyId === item.id}
                      onClick={() => void handleInspect(item)}
                      className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 text-[11px] font-medium text-[var(--ls-ink)] hover:bg-slate-50 disabled:opacity-60"
                    >
                      {busyId === item.id
                        ? 'Loading...'
                        : activePreview
                          ? 'Hide Preview'
                          : 'View File'}
                    </button>
                    {item.upload_state === 'STAGED' && onRemoveStaged ? (
                      <button
                        type="button"
                        onClick={() => void onRemoveStaged(item.id)}
                        className="rounded border border-red-200 bg-white px-2.5 py-1 text-[11px] font-medium text-red-800 hover:bg-red-50"
                      >
                        {removeLabel}
                      </button>
                    ) : null}
                  </div>
                </div>

                {activePreview ? (
                  <div className="mt-2.5 rounded border border-[var(--ls-border)] bg-white p-2">
                    {activePreview.verified_mime_type.startsWith('image/') ? (
                      <img
                        src={activePreview.signed_url}
                        alt={activePreview.filename}
                        className="max-h-64 w-auto rounded object-contain"
                      />
                    ) : activePreview.verified_mime_type.startsWith('video/') ? (
                      <video
                        controls
                        preload="metadata"
                        src={activePreview.signed_url}
                        className="max-h-64 w-full rounded bg-slate-950"
                      />
                    ) : (
                      <a
                        href={activePreview.signed_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-medium text-[var(--ls-brand-800)] underline"
                      >
                        Open PDF ({activePreview.filename})
                      </a>
                    )}
                  </div>
                ) : null}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

export interface StagedUploadQueueListProps {
  rows: StagedLifecycleUploadRow[]
  onRetry: (localId: string) => void
  onRemoveLocal: (localId: string) => void
}

export const StagedUploadQueueList: React.FC<StagedUploadQueueListProps> = ({
  rows,
  onRetry,
  onRemoveLocal,
}) => {
  useEffect(() => {
    return () => {
      rows.forEach((r) => {
        if (r.previewUrl) URL.revokeObjectURL(r.previewUrl)
      })
    }
  }, [rows])

  if (rows.length === 0) return null

  return (
    <ul className="space-y-2">
      {rows.map((row) => (
        <li
          key={row.localId}
          className="rounded-md border border-[var(--ls-border)] bg-white p-2.5 text-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2.5">
              {row.previewUrl ? (
                <img
                  src={row.previewUrl}
                  alt={row.file.name}
                  className="h-10 w-10 shrink-0 rounded border border-[var(--ls-border)] object-cover"
                />
              ) : null}
              <div className="min-w-0">
                <p translate="no" className="notranslate truncate font-medium text-[var(--ls-ink)]">
                  {row.file.name}
                </p>
                <p className="text-[11px] text-[var(--ls-muted)]">
                  {formatEvidenceBytes(row.file.size)} ·{' '}
                  {row.status === 'uploading'
                    ? `Uploading ${row.progress}%`
                    : row.status === 'staged'
                      ? 'Staged cleanly'
                      : row.error || 'Upload failed'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              {row.status === 'failed' ? (
                <button
                  type="button"
                  onClick={() => onRetry(row.localId)}
                  className="rounded border border-[var(--ls-brand-800)] bg-white px-2.5 py-1 text-[11px] font-semibold text-[var(--ls-brand-800)] hover:bg-[var(--ls-brand-100)]"
                >
                  Retry Upload
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => onRemoveLocal(row.localId)}
                className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1 text-[11px] text-[var(--ls-ink)] hover:bg-slate-50"
              >
                Remove
              </button>
            </div>
          </div>
          {row.status === 'uploading' ? (
            <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
              <div
                className="h-full bg-[var(--ls-brand-800)] transition-all"
                style={{ width: `${row.progress}%` }}
              />
            </div>
          ) : null}
        </li>
      ))}
    </ul>
  )
}
