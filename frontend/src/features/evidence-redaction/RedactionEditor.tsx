import React, { useEffect, useRef, useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type {
  BoundingBox,
  EvidencePreviewResponse,
  EvidenceRedactionResponse,
  RedactionStyle,
} from './types'

interface RedactionEditorProps {
  attachmentId: string
  imageBase64?: string
  onRedacted?: (res: EvidenceRedactionResponse) => void
  onClose?: () => void
}

export const RedactionEditor: React.FC<RedactionEditorProps> = ({
  attachmentId,
  imageBase64,
  onRedacted,
  onClose,
}) => {
  const { t } = useLocale()
  const [style, setStyle] = useState<RedactionStyle>('SOLID_BLACK')
  const [reason, setReason] = useState('')
  const [boxes, setBoxes] = useState<BoundingBox[]>([
    { x: 10, y: 10, width: 60, height: 40 },
  ])
  const [preview, setPreview] = useState<EvidencePreviewResponse | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [redactedResult, setRedactedResult] = useState<EvidenceRedactionResponse | null>(null)

  const imgRef = useRef<HTMLImageElement | null>(null)
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null)
  const [dragDraft, setDragDraft] = useState<BoundingBox | null>(null)

  useEffect(() => {
    if (imageBase64 || !attachmentId) {
      return
    }
    let active = true
    const timer = window.setTimeout(() => {
      if (!active) return
      setPreviewLoading(true)
      setPreviewError(null)
      import('./api')
        .then(({ fetchEvidencePreview }) => fetchEvidencePreview(attachmentId))
        .then((res) => {
          if (!active) return
          setPreview(res)
          setBoxes([
            {
              x: Math.min(20, Math.max(0, res.width - 2)),
              y: Math.min(20, Math.max(0, res.height - 2)),
              width: Math.max(1, Math.min(120, res.width - Math.min(20, res.width - 2))),
              height: Math.max(1, Math.min(80, res.height - Math.min(20, res.height - 2))),
            },
          ])
        })
        .catch((err: unknown) => {
          if (!active) return
          setPreviewError(err instanceof Error ? err.message : String(err))
        })
        .finally(() => {
          if (active) setPreviewLoading(false)
        })
    }, 0)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [attachmentId, imageBase64])

  const effectiveMime = preview?.mime_type || 'image/png'
  const effectiveSrc = preview
    ? `data:${effectiveMime};base64,${preview.image_base64}`
    : imageBase64
      ? `data:image/png;base64,${imageBase64}`
      : null

  const maxW = preview?.width ?? 4096
  const maxH = preview?.height ?? 4096

  const toImagePoint = (clientX: number, clientY: number): { x: number; y: number } | null => {
    const imgEl = imgRef.current
    if (!imgEl || !preview) return null
    const rect = imgEl.getBoundingClientRect()
    if (rect.width <= 0 || rect.height <= 0) return null
    const scaleX = preview.width / rect.width
    const scaleY = preview.height / rect.height
    const x = Math.max(0, Math.min(preview.width - 1, Math.round((clientX - rect.left) * scaleX)))
    const y = Math.max(0, Math.min(preview.height - 1, Math.round((clientY - rect.top) * scaleY)))
    return { x, y }
  }

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    const pt = toImagePoint(e.clientX, e.clientY)
    if (!pt) return
    setDragStart(pt)
    setDragDraft({ x: pt.x, y: pt.y, width: 1, height: 1 })
  }

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragStart) return
    const pt = toImagePoint(e.clientX, e.clientY)
    if (!pt) return
    const x0 = Math.min(dragStart.x, pt.x)
    const y0 = Math.min(dragStart.y, pt.y)
    const x1 = Math.max(dragStart.x, pt.x)
    const y1 = Math.max(dragStart.y, pt.y)
    setDragDraft({
      x: x0,
      y: y0,
      width: Math.max(4, x1 - x0),
      height: Math.max(4, y1 - y0),
    })
  }

  const handlePointerUp = () => {
    if (dragDraft && dragDraft.width >= 4 && dragDraft.height >= 4) {
      setBoxes((prev) => [...prev, dragDraft])
    }
    setDragStart(null)
    setDragDraft(null)
  }

  const handleAddBox = () => {
    setBoxes((prev) => [
      ...prev,
      {
        x: Math.min(20, Math.max(0, maxW - 10)),
        y: Math.min(20, Math.max(0, maxH - 10)),
        width: Math.min(100, Math.max(1, maxW - 20)),
        height: Math.min(60, Math.max(1, maxH - 20)),
      },
    ])
  }

  const handleRemoveBox = (idx: number) => {
    setBoxes((prev) => prev.filter((_, i) => i !== idx))
  }

  const handleUpdateBox = (idx: number, field: keyof BoundingBox, val: number) => {
    const clean = Number.isFinite(val) ? Math.max(0, Math.round(val)) : 0
    setBoxes((prev) =>
      prev.map((b, i) => {
        if (i !== idx) return b
        if (field === 'width' || field === 'height') {
          return { ...b, [field]: Math.max(1, clean) }
        }
        return { ...b, [field]: clean }
      })
    )
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!reason.trim() || reason.trim().length < 3) {
      setErrorMsg(t('redaction.reasonRequired'))
      return
    }
    if (boxes.length === 0) {
      setErrorMsg(t('redaction.boxRequired'))
      return
    }
    if (preview) {
      const oob = boxes.find(
        (b) =>
          b.x < 0 ||
          b.y < 0 ||
          b.width <= 0 ||
          b.height <= 0 ||
          b.x + b.width > preview.width ||
          b.y + b.height > preview.height
      )
      if (oob) {
        setErrorMsg(
          `Redaction box (${oob.x}, ${oob.y}, ${oob.width}x${oob.height}) exceeds image bounds (${preview.width}x${preview.height}).`
        )
        return
      }
    }

    setIsSubmitting(true)
    setErrorMsg(null)

    try {
      const { submitEvidenceRedaction } = await import('./api')
      const res = await submitEvidenceRedaction({
        attachment_id: attachmentId,
        reason: reason.trim(),
        redaction_style: style,
        bounding_boxes: boxes,
        ...(imageBase64 ? { image_base64: imageBase64 } : {}),
      })
      setRedactedResult(res)
      if (onRedacted) {
        onRedacted(res)
      }
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : String(err))
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div
      data-testid="evidence-redaction-editor"
      className="bg-[var(--ls-surface)] border border-[var(--ls-border)] rounded-lg p-5 shadow-sm space-y-4 max-w-3xl"
    >
      <div className="flex items-center justify-between border-b pb-3 border-[var(--ls-border)]">
        <div>
          <h3 className="font-semibold text-[var(--ls-ink)]">{t('redaction.editorTitle')}</h3>
          <p className="text-xs text-[var(--ls-muted)]">
            {t('redaction.editorSubtitle')}
            {preview ? ` · ${preview.width}×${preview.height} px` : ''}
          </p>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="text-xs px-2.5 py-1 text-[var(--ls-muted)] hover:text-[var(--ls-ink)]"
          >
            {t('common.close')}
          </button>
        )}
      </div>

      {(previewError || errorMsg) && (
        <div
          role="alert"
          className="p-3 text-xs bg-[var(--ls-danger-soft)] text-[var(--ls-danger-fg)] rounded-lg border border-[var(--ls-danger)]/20"
        >
          {previewError || errorMsg}
        </div>
      )}

      {previewLoading && (
        <div className="p-6 text-center text-xs text-[var(--ls-muted)] border border-dashed border-[var(--ls-border)] rounded-lg">
          Loading authoritative evidence image…
        </div>
      )}

      {!previewLoading && effectiveSrc && (
        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-xs text-[var(--ls-muted)]">
            <span>Drag directly across the image to add a redaction box</span>
            {preview && <span className="font-mono">{preview.width}×{preview.height}</span>}
          </div>
          <div
            className="relative inline-block max-w-full overflow-hidden rounded border border-[var(--ls-border)] bg-[var(--ls-surface-subtle)] select-none cursor-crosshair"
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
          >
            <img
              ref={imgRef}
              src={effectiveSrc}
              alt="Stored evidence attachment preview"
              className="block max-h-80 w-auto pointer-events-none"
            />
            {preview &&
              [...boxes, ...(dragDraft ? [dragDraft] : [])].map((b, idx) => (
                <div
                  key={`${idx}-${b.x}-${b.y}`}
                  style={{
                    left: `${(b.x / preview.width) * 100}%`,
                    top: `${(b.y / preview.height) * 100}%`,
                    width: `${(b.width / preview.width) * 100}%`,
                    height: `${(b.height / preview.height) * 100}%`,
                  }}
                  className="absolute border-2 border-red-600 bg-red-600/20 pointer-events-none"
                />
              ))}
          </div>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label
              htmlFor="redaction-style-select"
              className="block text-xs font-medium text-[var(--ls-ink)] mb-1"
            >
              {t('redaction.styleLabel')}
            </label>
            <select
              id="redaction-style-select"
              value={style}
              onChange={(e) => setStyle(e.target.value as RedactionStyle)}
              className="w-full text-xs p-2 border border-[var(--ls-border)] rounded-lg bg-[var(--ls-surface)] text-[var(--ls-ink)]"
            >
              <option value="SOLID_BLACK">{t('redaction.styleSolidBlack')}</option>
              <option value="BLUR">{t('redaction.styleBlur')}</option>
              <option value="PIXELATE">{t('redaction.stylePixelate')}</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="redaction-reason-input"
              className="block text-xs font-medium text-[var(--ls-ink)] mb-1"
            >
              {t('redaction.reasonLabel')}
            </label>
            <input
              id="redaction-reason-input"
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder={t('redaction.reasonPlaceholder')}
              className="w-full text-xs p-2 border border-[var(--ls-border)] rounded-lg bg-[var(--ls-surface)] text-[var(--ls-ink)]"
            />
          </div>
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-[var(--ls-ink)]">
              {t('redaction.regionsTitle')} ({boxes.length})
            </span>
            <button
              type="button"
              onClick={handleAddBox}
              className="text-xs px-2.5 py-1 bg-[var(--ls-surface-subtle)] hover:bg-[var(--ls-surface-muted)] text-[var(--ls-ink)] rounded-md font-medium border border-[var(--ls-border)]"
            >
              + {t('redaction.addRegion')}
            </button>
          </div>

          <div className="space-y-2 max-h-40 overflow-y-auto pr-1">
            {boxes.map((b, i) => (
              <div
                key={i}
                className="flex flex-wrap items-center gap-2 text-xs bg-[var(--ls-surface-subtle)] p-2 rounded border border-[var(--ls-border)]"
              >
                <span className="text-[var(--ls-muted)] font-mono w-5">#{i + 1}</span>
                <label className="text-[11px] text-[var(--ls-muted)]">X:</label>
                <input
                  type="number"
                  min={0}
                  max={Math.max(0, maxW - 1)}
                  aria-label={`Region ${i + 1} X`}
                  value={b.x}
                  onChange={(e) => handleUpdateBox(i, 'x', Number(e.target.value))}
                  className="w-16 p-1 border border-[var(--ls-border)] rounded text-xs bg-[var(--ls-surface)] text-[var(--ls-ink)]"
                />
                <label className="text-[11px] text-[var(--ls-muted)]">Y:</label>
                <input
                  type="number"
                  min={0}
                  max={Math.max(0, maxH - 1)}
                  aria-label={`Region ${i + 1} Y`}
                  value={b.y}
                  onChange={(e) => handleUpdateBox(i, 'y', Number(e.target.value))}
                  className="w-16 p-1 border border-[var(--ls-border)] rounded text-xs bg-[var(--ls-surface)] text-[var(--ls-ink)]"
                />
                <label className="text-[11px] text-[var(--ls-muted)]">W:</label>
                <input
                  type="number"
                  min={1}
                  max={maxW}
                  aria-label={`Region ${i + 1} Width`}
                  value={b.width}
                  onChange={(e) => handleUpdateBox(i, 'width', Number(e.target.value))}
                  className="w-16 p-1 border border-[var(--ls-border)] rounded text-xs bg-[var(--ls-surface)] text-[var(--ls-ink)]"
                />
                <label className="text-[11px] text-[var(--ls-muted)]">H:</label>
                <input
                  type="number"
                  min={1}
                  max={maxH}
                  aria-label={`Region ${i + 1} Height`}
                  value={b.height}
                  onChange={(e) => handleUpdateBox(i, 'height', Number(e.target.value))}
                  className="w-16 p-1 border border-[var(--ls-border)] rounded text-xs bg-[var(--ls-surface)] text-[var(--ls-ink)]"
                />
                <button
                  type="button"
                  onClick={() => handleRemoveBox(i)}
                  className="ml-auto text-[var(--ls-danger)] hover:opacity-80 px-1.5 font-semibold"
                  title="Remove"
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        </div>

        <button
          type="submit"
          disabled={isSubmitting || previewLoading || Boolean(previewError)}
          className="w-full py-2 px-4 bg-[var(--ls-brand-800)] hover:bg-[var(--ls-brand-900)] text-white text-xs font-semibold rounded-lg shadow-sm disabled:opacity-50"
        >
          {isSubmitting ? t('redaction.applying') : t('redaction.applyButton')}
        </button>
      </form>

      {redactedResult && (
        <div className="mt-4 pt-4 border-t border-[var(--ls-border)] space-y-2">
          <h4 className="text-xs font-semibold text-[var(--ls-ink)]">
            {t('redaction.previewTitle')}
          </h4>
          <div className="flex justify-center p-3 bg-[var(--ls-surface-subtle)] rounded-lg">
            <img
              src={`data:image/webp;base64,${redactedResult.redacted_image_base64}`}
              alt="Redacted Result"
              className="max-h-60 rounded border border-[var(--ls-border)] shadow-sm"
            />
          </div>
          <p className="text-[11px] text-[var(--ls-muted)] font-mono text-center">
            SHA256: {redactedResult.redacted_sha256}
          </p>
        </div>
      )}
    </div>
  )
}
