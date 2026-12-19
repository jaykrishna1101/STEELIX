import React, { useState } from 'react'
import { useLocale } from '../i18n/localeContextState'
import { downloadGrievanceReceipt, LokSunoApiError } from '../services/loksunoApi'

export type ReceiptButtonVariant = 'banner' | 'toolbar' | 'compact'

interface ReceiptDownloadButtonProps {
  trackingRef: string
  variant?: ReceiptButtonVariant
  onError?: (message: string | null) => void
}

const VARIANT_CLASSES: Record<ReceiptButtonVariant, string> = {
  banner:
    'inline-flex items-center gap-2 rounded-md bg-[var(--ls-brand-800)] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:cursor-not-allowed disabled:opacity-60',
  toolbar:
    'inline-flex items-center gap-2 rounded-md bg-[var(--ls-brand-800)] px-4 py-2 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)] disabled:cursor-not-allowed disabled:opacity-60',
  compact:
    'inline-flex items-center gap-1.5 rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-semibold text-[var(--ls-ink)] hover:bg-[var(--ls-brand-50)] disabled:cursor-not-allowed disabled:opacity-60',
}

export const ReceiptDownloadButton: React.FC<ReceiptDownloadButtonProps> = ({
  trackingRef,
  variant = 'compact',
  onError,
}) => {
  const { t } = useLocale()
  const [isDownloading, setIsDownloading] = useState(false)

  const handleClick = async () => {
    if (isDownloading) {
      return
    }
    setIsDownloading(true)
    onError?.(null)
    let objectUrl: string | null = null
    try {
      const { blob, filename } = await downloadGrievanceReceipt(trackingRef)
      objectUrl = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = objectUrl
      link.download = filename
      link.style.display = 'none'
      document.body.appendChild(link)
      link.click()
      link.remove()
    } catch (err) {
      const message =
        err instanceof LokSunoApiError && err.message.trim()
          ? err.message
          : t('grievanceDetail.downloadReceiptError')
      onError?.(message)
    } finally {
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl)
      }
      setIsDownloading(false)
    }
  }

  return (
    <button
      type="button"
      data-support-target="citizen.download_receipt"
      onClick={() => void handleClick()}
      disabled={isDownloading}
      aria-busy={isDownloading}
      className={VARIANT_CLASSES[variant]}
    >
      <svg
        aria-hidden="true"
        viewBox="0 0 20 20"
        fill="currentColor"
        className={variant === 'compact' ? 'h-3.5 w-3.5 shrink-0' : 'h-4 w-4 shrink-0'}
      >
        <path d="M10.75 2.75a.75.75 0 0 0-1.5 0v8.614L6.295 8.235a.75.75 0 1 0-1.09 1.03l4.25 4.5a.75.75 0 0 0 1.09 0l4.25-4.5a.75.75 0 0 0-1.09-1.03l-2.955 3.129V2.75Z" />
        <path d="M3.5 12.75a.75.75 0 0 0-1.5 0v2.5A2.75 2.75 0 0 0 4.75 18h10.5A2.75 2.75 0 0 0 18 15.25v-2.5a.75.75 0 0 0-1.5 0v2.5c0 .69-.56 1.25-1.25 1.25H4.75c-.69 0-1.25-.56-1.25-1.25v-2.5Z" />
      </svg>
      <span>
        {isDownloading ? t('grievanceDetail.downloadingReceipt') : t('grievanceDetail.downloadReceipt')}
      </span>
    </button>
  )
}
