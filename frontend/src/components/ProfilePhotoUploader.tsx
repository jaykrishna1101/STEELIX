import React, { useEffect, useId, useRef, useState } from 'react'
import { useLocale } from '../i18n/localeContextState'
import {
  getStoredAvatar,
  removeStoredAvatar,
  saveStoredAvatar,
  subscribeAvatarUpdates,
} from '../services/avatarStorage'

export interface ProfilePhotoUploaderProps {
  initials: string
  displayName?: string | null
  userId?: string | null
  onPhotoUpdated?: (message: string) => void
}

const CROP_VIEWPORT = 240
const OUTPUT_SIZE = 256
const MAX_FILE_BYTES = 5 * 1024 * 1024

export const ProfilePhotoUploader: React.FC<ProfilePhotoUploaderProps> = ({
  initials,
  displayName,
  userId = null,
  onPhotoUpdated,
}) => {
  const { t } = useLocale()
  const inputId = useId()
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const [avatarUrl, setAvatarUrl] = useState<string | null>(() => getStoredAvatar(userId))
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  // Cropper modal state
  const [cropSrc, setCropSrc] = useState<string | null>(null)
  const [imgSize, setImgSize] = useState<{ w: number; h: number }>({ w: 1, h: 1 })
  const [zoom, setZoom] = useState<number>(1)
  const [offset, setOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 })
  const [saving, setSaving] = useState(false)
  const dragRef = useRef<{ active: boolean; startX: number; startY: number; origX: number; origY: number }>({
    active: false,
    startX: 0,
    startY: 0,
    origX: 0,
    origY: 0,
  })
  const imgElementRef = useRef<HTMLImageElement | null>(null)

  useEffect(() => {
    let active = true
    void Promise.resolve().then(() => {
      if (active) setAvatarUrl(getStoredAvatar(userId))
    })
    const unsub = subscribeAvatarUpdates(setAvatarUrl, userId)
    return () => {
      active = false
      unsub()
    }
  }, [userId])

  const openFilePicker = () => {
    setErrorMsg(null)
    fileInputRef.current?.click()
  }

  const handleFileSelected = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return

    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
      setErrorMsg('Please choose a JPG, PNG, or WebP image.')
      return
    }
    if (file.size > MAX_FILE_BYTES) {
      setErrorMsg('Image must be 5 MB or smaller.')
      return
    }

    const reader = new FileReader()
    reader.onload = () => {
      const result = typeof reader.result === 'string' ? reader.result : null
      if (!result) {
        setErrorMsg('Could not read the selected image.')
        return
      }
      setErrorMsg(null)
      setZoom(1)
      setOffset({ x: 0, y: 0 })
      setCropSrc(result)
    }
    reader.onerror = () => {
      setErrorMsg('Could not read the selected image.')
    }
    reader.readAsDataURL(file)
  }

  const baseScale = Math.max(CROP_VIEWPORT / imgSize.w, CROP_VIEWPORT / imgSize.h)
  const effectiveScale = baseScale * zoom
  const renderedW = imgSize.w * effectiveScale
  const renderedH = imgSize.h * effectiveScale

  const clampOffset = (nx: number, ny: number, nextZoom = zoom) => {
    const nextScale = baseScale * nextZoom
    const maxX = Math.max(0, (imgSize.w * nextScale - CROP_VIEWPORT) / 2)
    const maxY = Math.max(0, (imgSize.h * nextScale - CROP_VIEWPORT) / 2)
    return {
      x: Math.max(-maxX, Math.min(maxX, nx)),
      y: Math.max(-maxY, Math.min(maxY, ny)),
    }
  }

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId)
    dragRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      origX: offset.x,
      origY: offset.y,
    }
  }

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragRef.current.active) return
    const dx = e.clientX - dragRef.current.startX
    const dy = e.clientY - dragRef.current.startY
    setOffset(clampOffset(dragRef.current.origX + dx, dragRef.current.origY + dy))
  }

  const handlePointerUp = () => {
    dragRef.current.active = false
  }

  const handleSaveCropped = async () => {
    const imgEl = imgElementRef.current
    if (!imgEl || !cropSrc) return

    setSaving(true)
    try {
      const canvas = document.createElement('canvas')
      canvas.width = OUTPUT_SIZE
      canvas.height = OUTPUT_SIZE
      const ctx = canvas.getContext('2d')
      if (!ctx) {
        setErrorMsg('Unable to crop image in this browser.')
        return
      }

      const ratio = OUTPUT_SIZE / CROP_VIEWPORT
      const drawW = renderedW * ratio
      const drawH = renderedH * ratio
      const drawX = (OUTPUT_SIZE - drawW) / 2 + offset.x * ratio
      const drawY = (OUTPUT_SIZE - drawH) / 2 + offset.y * ratio

      ctx.fillStyle = '#ffffff'
      ctx.fillRect(0, 0, OUTPUT_SIZE, OUTPUT_SIZE)
      ctx.drawImage(imgEl, drawX, drawY, drawW, drawH)

      const croppedDataUrl = canvas.toDataURL('image/jpeg', 0.88)
      await saveStoredAvatar(croppedDataUrl, userId)
      setAvatarUrl(croppedDataUrl)
      setCropSrc(null)
      onPhotoUpdated?.('Profile photo updated.')
    } finally {
      setSaving(false)
    }
  }

  const handleRemove = async () => {
    setErrorMsg(null)
    await removeStoredAvatar(userId)
    setAvatarUrl(null)
    onPhotoUpdated?.('Profile photo removed.')
  }

  return (
    <div className="mb-6 rounded-xl border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/60 p-4">
      <div className="flex flex-wrap items-center gap-4">
        <div className="relative h-20 w-20 shrink-0 overflow-hidden rounded-full border-2 border-[#14213d] bg-[#14213d] text-white shadow-xs">
          {avatarUrl ? (
            <img
              src={avatarUrl}
              alt={displayName ? `${displayName} profile photo` : 'Profile photo'}
              className="h-full w-full object-cover"
            />
          ) : (
            <span className="flex h-full w-full items-center justify-center text-xl font-bold tracking-wide">
              {initials}
            </span>
          )}
        </div>

        <div className="min-w-0 flex-1 space-y-1.5">
          <p className="text-sm font-semibold text-[var(--ls-ink)]">{t('photoCrop.heading')}</p>
          <p className="text-xs text-[var(--ls-muted)]">
            Upload a JPG, PNG, or WebP photo and crop it to fit your profile badge.
          </p>
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <input
              ref={fileInputRef}
              id={inputId}
              type="file"
              aria-label={t('photoCrop.uploadAria')}
              accept="image/jpeg,image/png,image/webp"
              onChange={handleFileSelected}
              className="sr-only"
            />
            <button
              type="button"
              onClick={openFilePicker}
              className="rounded-md bg-[var(--ls-brand-800)] px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-[var(--ls-brand-700)]"
            >
              {avatarUrl ? 'Change Photo' : 'Add Photo'}
            </button>
            {avatarUrl && (
              <button
                type="button"
                onClick={() => void handleRemove()}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] transition hover:border-red-300 hover:bg-red-50 hover:text-red-800"
              >
                Remove
              </button>
            )}
          </div>
          {errorMsg && (
            <p role="alert" className="text-xs font-medium text-red-700">
              {errorMsg}
            </p>
          )}
        </div>
      </div>

      {cropSrc && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={t('photoCrop.dialogAria')}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-sm rounded-2xl border border-[var(--ls-border)] bg-white p-5 shadow-xl space-y-4">
            <div className="flex items-center justify-between border-b border-[var(--ls-border)] pb-3">
              <h2 className="ls-serif text-lg font-bold text-[var(--ls-ink)]">
                Crop Profile Photo
              </h2>
              <button
                type="button"
                onClick={() => setCropSrc(null)}
                className="rounded-md px-2 py-1 text-xs font-medium text-[var(--ls-muted)] hover:bg-[var(--ls-surface-paper)] hover:text-[var(--ls-ink)]"
              >
                Cancel
              </button>
            </div>

            <div className="flex flex-col items-center space-y-3">
              <div
                onPointerDown={handlePointerDown}
                onPointerMove={handlePointerMove}
                onPointerUp={handlePointerUp}
                onPointerCancel={handlePointerUp}
                style={{ width: CROP_VIEWPORT, height: CROP_VIEWPORT }}
                className="relative cursor-grab overflow-hidden rounded-full border-4 border-[#14213d] bg-slate-900 select-none touch-none active:cursor-grabbing"
              >
                <img
                  ref={imgElementRef}
                  src={cropSrc}
                  alt={t('photoCrop.previewAlt')}
                  draggable={false}
                  onLoad={(e) => {
                    const el = e.currentTarget
                    setImgSize({
                      w: Math.max(1, el.naturalWidth),
                      h: Math.max(1, el.naturalHeight),
                    })
                  }}
                  style={{
                    width: `${renderedW}px`,
                    height: `${renderedH}px`,
                    transform: `translate(${(CROP_VIEWPORT - renderedW) / 2 + offset.x}px, ${(CROP_VIEWPORT - renderedH) / 2 + offset.y}px)`,
                  }}
                  className="pointer-events-none max-w-none select-none"
                />
              </div>

              <p className="text-[11px] text-[var(--ls-muted)]">
                Drag photo to reposition, or adjust zoom below.
              </p>

              <div className="flex w-full items-center gap-3 px-2">
                <label
                  htmlFor={`${inputId}-zoom`}
                  className="text-xs font-medium text-[var(--ls-ink)]"
                >
                  Zoom
                </label>
                <input
                  id={`${inputId}-zoom`}
                  type="range"
                  min={1}
                  max={3}
                  step={0.05}
                  value={zoom}
                  onChange={(e) => {
                    const nextZoom = Number(e.target.value)
                    setZoom(nextZoom)
                    setOffset((prev) => clampOffset(prev.x, prev.y, nextZoom))
                  }}
                  className="flex-1 accent-[#14213d]"
                />
                <span className="w-10 text-right text-xs tabular-nums text-[var(--ls-muted)]">
                  {zoom.toFixed(1)}x
                </span>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 border-t border-[var(--ls-border)] pt-3">
              <button
                type="button"
                onClick={() => setCropSrc(null)}
                className="rounded-md border border-[var(--ls-border)] bg-white px-4 py-2 text-xs font-semibold text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleSaveCropped()}
                className="rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-60"
              >
                {saving ? 'Saving...' : 'Crop & Save'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
