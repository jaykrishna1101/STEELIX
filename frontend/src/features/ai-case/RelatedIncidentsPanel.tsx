import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { RelatedIncidentDetectionResult } from './contracts'

interface RelatedIncidentsPanelProps {
  result: RelatedIncidentDetectionResult | null
  isLoading?: boolean
}

export const RelatedIncidentsPanel: React.FC<RelatedIncidentsPanelProps> = ({
  result,
  isLoading = false,
}) => {
  const { t } = useLocale()

  if (isLoading) {
    return (
      <div role="status" className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
        {t('aiCase.relatedLoading')}
      </div>
    )
  }

  if (!result) return null

  return (
    <section
      aria-label={t('aiCase.relatedHeading')}
      className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 shadow-2xs"
    >
      <div className="flex items-center justify-between border-b border-slate-100 pb-2">
        <h3 className="text-sm font-semibold text-slate-900">{t('aiCase.relatedHeading')}</h3>
        <span className="text-[11px] text-slate-500">{t('aiCase.preserveRefsNote')}</span>
      </div>

      {result.suggestions.length === 0 ? (
        <p className="text-xs text-slate-500">{t('aiCase.relatedEmpty')}</p>
      ) : (
        <ul className="space-y-2">
          {result.suggestions.map((item) => (
            <li
              key={item.target_grievance_id}
              className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono font-semibold text-slate-900">
                  {item.target_reference}
                </span>
                <span className="rounded bg-blue-100 px-2 py-0.5 text-[11px] font-medium text-blue-800">
                  {item.match_type} ({Math.round(item.similarity_score * 100)}%)
                </span>
              </div>
              <p className="mt-1 text-slate-700">{item.explanation}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
