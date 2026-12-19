import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { TriageRecommendationResult } from './contracts'

interface TriageRecommendationPanelProps {
  recommendation: TriageRecommendationResult | null
  isLoading?: boolean
  error?: string | null
}

export const TriageRecommendationPanel: React.FC<TriageRecommendationPanelProps> = ({
  recommendation,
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
        {t('aiCase.triageLoading')}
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

  if (!recommendation) {
    return null
  }

  return (
    <section
      aria-label={t('aiCase.triageHeading')}
      className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 shadow-2xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
        <h3 className="text-sm font-semibold text-slate-900">{t('aiCase.triageHeading')}</h3>
        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
          {t('aiCase.confidenceLabel')}:{' '}
          {recommendation.confidence != null
            ? `${Math.round(recommendation.confidence * 100)}%`
            : 'Not provided'}
        </span>
      </div>

      {recommendation.requires_human_review && (
        <div
          role="note"
          className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900"
        >
          {t('aiCase.humanReviewRequired')}
        </div>
      )}

      <dl className="grid grid-cols-1 gap-2 text-xs sm:grid-cols-2">
        <div>
          <dt className="text-slate-500">{t('aiCase.triageCategoryLabel')}</dt>
          <dd className="font-medium text-slate-900">
            {recommendation.recommended_subcategory ?? recommendation.recommended_category_id ?? '-'}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">{t('aiCase.triageDepartmentLabel')}</dt>
          <dd className="font-medium text-slate-900">
            {recommendation.recommended_department_code ?? '-'}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">{t('aiCase.triagePriorityLabel')}</dt>
          <dd className="font-medium text-slate-900">{recommendation.recommended_priority}</dd>
        </div>
        <div>
          <dt className="text-slate-500">{t('aiCase.triageJurisdictionLabel')}</dt>
          <dd className="font-medium text-slate-900">
            {recommendation.recommended_jurisdiction_code ?? '-'}
          </dd>
        </div>
      </dl>

      <p className="text-xs text-slate-700">{recommendation.urgency_rationale}</p>
    </section>
  )
}
