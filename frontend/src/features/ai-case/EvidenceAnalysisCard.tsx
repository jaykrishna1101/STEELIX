import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { EvidenceAnalysisResult } from './contracts'

interface EvidenceAnalysisCardProps {
  analysis: EvidenceAnalysisResult | null
  isLoading?: boolean
  error?: string | null
}

export const EvidenceAnalysisCard: React.FC<EvidenceAnalysisCardProps> = ({
  analysis,
  isLoading = false,
  error = null,
}) => {
  const { t } = useLocale()

  if (isLoading) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600"
      >
        {t('aiCase.evidenceLoading')}
      </div>
    )
  }

  if (error) {
    return (
      <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
        {error}
      </div>
    )
  }

  if (!analysis) {
    return (
      <div className="rounded-lg border border-dashed border-slate-200 p-4 text-xs text-slate-500">
        {t('aiCase.evidenceEmpty')}
      </div>
    )
  }

  return (
    <section
      aria-label={t('aiCase.evidenceHeading')}
      className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 shadow-2xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
        <h3 className="text-sm font-semibold text-slate-900">{t('aiCase.evidenceHeading')}</h3>
        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
          {t('aiCase.confidenceLabel')}: {Math.round(analysis.confidence * 100)}% (
          {analysis.confidence_band})
        </span>
      </div>

      <p className="text-xs text-slate-700">{analysis.relevance_hint}</p>

      {analysis.quality_feedback && (
        <div
          role="note"
          className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
        >
          {analysis.quality_feedback}
        </div>
      )}

      {analysis.issue_characteristics.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {analysis.issue_characteristics.map((tag) => (
            <span
              key={tag}
              className="rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-800"
            >
              {tag}
            </span>
          ))}
        </div>
      )}

      {analysis.visible_observations.length > 0 && (
        <ul className="space-y-1 text-xs text-slate-600">
          {analysis.visible_observations.map((obs, idx) => (
            <li key={`${obs.label}-${idx}`}>
              <span className="font-medium text-slate-800">{obs.label}:</span> {obs.detail}
            </li>
          ))}
        </ul>
      )}

      <p className="rounded-md bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-500">
        {t('aiCase.advisoryDisclaimer')}
      </p>
    </section>
  )
}
