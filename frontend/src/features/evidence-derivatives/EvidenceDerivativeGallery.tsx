import React, { useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { DerivativeSpec, EvidenceValidationResponse } from './types'

interface EvidenceDerivativeGalleryProps {
  validationResult: EvidenceValidationResponse | null
  onClose?: () => void
}

export const EvidenceDerivativeGallery: React.FC<EvidenceDerivativeGalleryProps> = ({
  validationResult,
  onClose,
}) => {
  const { t } = useLocale()
  const [selectedType, setSelectedType] = useState<string>('PREVIEW')

  if (!validationResult) {
    return (
      <div className="p-4 bg-gray-50 dark:bg-gray-800 rounded-lg text-sm text-gray-500">
        {t('evidence.noEvidence')}
      </div>
    )
  }

  const selectedDerivative =
    validationResult.derivatives.find((d: DerivativeSpec) => d.derivative_type === selectedType) ||
    validationResult.derivatives[0]

  return (
    <div
      data-testid="evidence-derivative-gallery"
      className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-lg p-5 shadow-sm space-y-4"
    >
      <div className="flex items-center justify-between border-b pb-3 border-gray-100 dark:border-gray-800">
        <div>
          <h3 className="font-semibold text-gray-900 dark:text-gray-100">
            {t('evidence.galleryTitle')}
          </h3>
          <p className="text-xs text-gray-500">{t('evidence.gallerySubtitle')}</p>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="text-xs px-2.5 py-1 text-gray-500 hover:text-gray-700 dark:text-gray-400"
          >
            {t('common.close')}
          </button>
        )}
      </div>

      {/* Security & Sanitation Badges */}
      <div className="flex flex-wrap gap-2 text-xs">
        {validationResult.exif_stripped && (
          <span className="px-2.5 py-1 bg-green-50 text-green-700 dark:bg-green-950 dark:text-green-300 rounded-full font-medium flex items-center gap-1">
            ✓ {t('evidence.badgeExifStripped')}
          </span>
        )}
        {validationResult.orientation_corrected && (
          <span className="px-2.5 py-1 bg-[var(--ls-brand-100)] text-[var(--ls-brand-800)] dark:bg-blue-950 dark:text-blue-300 rounded-full font-medium flex items-center gap-1">
            ✓ {t('evidence.badgeOrientationCorrected')}
          </span>
        )}
        <span className="px-2.5 py-1 bg-purple-50 text-purple-700 dark:bg-purple-950 dark:text-purple-300 rounded-full font-medium">
          {validationResult.verified_mime_type}
        </span>
        <span className="px-2.5 py-1 bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300 rounded-full">
          {Math.round(validationResult.original_size_bytes / 1024)} KB
        </span>
      </div>

      {/* Derivative Selection Tabs */}
      <div className="flex gap-2 border-b border-gray-100 dark:border-gray-800 pb-2">
        {validationResult.derivatives.map((d: DerivativeSpec) => (
          <button
            key={d.derivative_type}
            type="button"
            onClick={() => setSelectedType(d.derivative_type)}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              selectedType === d.derivative_type
                ? 'bg-[var(--ls-brand-800)] text-white'
                : 'bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300 hover:bg-gray-200'
            }`}
          >
            {d.derivative_type} ({d.width}×{d.height})
          </button>
        ))}
      </div>

      {/* Image Preview Canvas */}
      {selectedDerivative && (
        <div className="flex flex-col items-center justify-center p-4 bg-gray-50 dark:bg-gray-950 rounded-lg min-h-[200px]">
          {selectedDerivative.content_base64 ? (
            <img
              src={`data:${selectedDerivative.mime_type};base64,${selectedDerivative.content_base64}`}
              alt={`Derivative ${selectedDerivative.derivative_type}`}
              className="max-h-80 object-contain rounded border border-gray-200 dark:border-gray-800 shadow-sm"
            />
          ) : (
            <p className="text-xs text-gray-400">{t('evidence.remoteAssetPlaceholder')}</p>
          )}
          <div className="mt-3 text-center text-xs text-gray-500 space-y-0.5">
            <p>
              {selectedDerivative.width} × {selectedDerivative.height} px •{' '}
              {Math.round(selectedDerivative.file_size_bytes / 1024)} KB
            </p>
            <p className="font-mono text-[10px] text-gray-400 truncate max-w-xs">
              SHA256: {selectedDerivative.sha256.slice(0, 16)}…
            </p>
          </div>
        </div>
      )}
    </div>
  )
}
