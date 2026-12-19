import React, { useState } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { AnonymisedGrievanceProjection, DisclosureAudience } from './types'

interface AnonymisationInspectorProps {
  projection: AnonymisedGrievanceProjection | null
  onAudienceChange?: (audience: DisclosureAudience) => void
  onClose?: () => void
}

export const AnonymisationInspector: React.FC<AnonymisationInspectorProps> = ({
  projection,
  onAudienceChange,
  onClose,
}) => {
  const { t } = useLocale()
  const [selectedAudience, setSelectedAudience] = useState<DisclosureAudience>('PUBLIC')

  const handleAudienceClick = (aud: DisclosureAudience) => {
    setSelectedAudience(aud)
    if (onAudienceChange) {
      onAudienceChange(aud)
    }
  }

  if (!projection) {
    return (
      <div className="p-4 bg-gray-50 dark:bg-gray-800 rounded-lg text-sm text-gray-500">
        {t('anonymisation.noProjection')}
      </div>
    )
  }

  return (
    <div
      data-testid="anonymisation-inspector"
      className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-lg p-5 shadow-sm space-y-4 max-w-xl"
    >
      <div className="flex items-center justify-between border-b pb-3 border-gray-100 dark:border-gray-800">
        <div>
          <h3 className="font-semibold text-gray-900 dark:text-gray-100">
            {t('anonymisation.inspectorTitle')}
          </h3>
          <p className="text-xs text-gray-500">{t('anonymisation.inspectorSubtitle')}</p>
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

      {/* Audience selector tabs */}
      <div className="flex gap-2 border-b border-gray-100 dark:border-gray-800 pb-2">
        {(['PUBLIC', 'OPEN_DATA', 'TRANSPARENCY_REPORT'] as DisclosureAudience[]).map((aud) => (
          <button
            key={aud}
            type="button"
            onClick={() => handleAudienceClick(aud)}
            className={`px-3 py-1 rounded-md text-xs font-medium transition-colors ${
              selectedAudience === aud
                ? 'bg-[var(--ls-brand-800)] text-white'
                : 'bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300 hover:bg-gray-200'
            }`}
          >
            {aud}
          </button>
        ))}
      </div>

      {/* Projection Card */}
      <div className="bg-gray-50 dark:bg-gray-950 p-4 rounded-lg border border-gray-100 dark:border-gray-800 space-y-3">
        <div className="flex items-center justify-between">
          <span className="font-mono text-xs font-bold text-[var(--ls-brand-800)] dark:text-blue-400">
            {projection.tracking_ref}
          </span>
          <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-gray-200 dark:bg-gray-800 text-gray-700 dark:text-gray-300">
            {projection.canonical_status}
          </span>
        </div>

        <h4 className="text-sm font-semibold text-gray-900 dark:text-gray-100">
          {projection.title}
        </h4>

        <div className="grid grid-cols-2 gap-2 text-xs text-gray-600 dark:text-gray-400">
          <div>
            <span className="text-[10px] text-gray-400 block">
              {t('anonymisation.categoryLabel')}
            </span>
            <span>{projection.category_name}</span>
          </div>
          <div>
            <span className="text-[10px] text-gray-400 block">
              {t('anonymisation.localityLabel')}
            </span>
            <span>
              {projection.broad_locality}, {projection.broad_taluka}
            </span>
          </div>
          <div>
            <span className="text-[10px] text-gray-400 block">
              {t('anonymisation.reporterPseudonym')}
            </span>
            <span className="font-semibold text-emerald-600 dark:text-emerald-400">
              {projection.pseudonym_reporter}
            </span>
          </div>
          <div>
            <span className="text-[10px] text-gray-400 block">
              {t('anonymisation.contactMask')}
            </span>
            <span>{projection.masked_contact || t('anonymisation.withheld')}</span>
          </div>
        </div>

        {/* Protection badges */}
        <div className="flex flex-wrap gap-1.5 pt-2 border-t border-gray-200 dark:border-gray-800">
          {projection.exact_coordinates_withheld && (
            <span className="px-2 py-0.5 bg-amber-50 text-amber-700 dark:bg-amber-950 dark:text-amber-300 text-[10px] rounded font-medium">
              🔒 {t('anonymisation.gpsWithheld')}
            </span>
          )}
          {projection.is_sensitive && (
            <span className="px-2 py-0.5 bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300 text-[10px] rounded font-medium">
              🛡️ {t('anonymisation.sensitiveProtected')}
            </span>
          )}
        </div>

        {/* Redacted fields pills */}
        <div className="text-[11px] text-gray-500 pt-1">
          <span className="font-medium text-gray-600 dark:text-gray-400">
            {t('anonymisation.redactedFieldsTitle')}:{' '}
          </span>
          <span className="italic">{projection.redacted_fields.join(', ')}</span>
        </div>
      </div>
    </div>
  )
}
