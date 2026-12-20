import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { ResolutionVerificationResult } from './contracts'

interface ResolutionVerificationCardProps {
  verification: ResolutionVerificationResult | null
}

export const ResolutionVerificationCard: React.FC<ResolutionVerificationCardProps> = ({
  verification,
}) => {
  const { t } = useLocale()
  if (!verification) return null

  return (
    <section
      aria-label={t('aiCase.resolutionHeading')}
      className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 shadow-2xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
        <h3 className="text-sm font-semibold text-slate-900">{t('aiCase.resolutionHeading')}</h3>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-900">
            {verification.visual_comparison_performed
              ? 'Model-generated visual & checklist check'
              : 'Non-binding deterministic check'}
          </span>
          {verification.spatial_scope_mismatch_detected ? (
            <span className="rounded-full border border-red-200 bg-red-50 px-2 py-0.5 text-[11px] font-medium text-red-800">
              Spatial / scope mismatch flagged
            </span>
          ) : null}
          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
            {verification.recommends_reopen_or_dispute
              ? 'Checklist outcome: Review recommended'
              : 'Checklist outcome: Text terms match'}
          </span>
        </div>
      </div>

      <p className="text-xs text-slate-700">{verification.citizen_explanation}</p>
      {verification.visual_comparison_summary ? (
        <p className="rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
          {verification.visual_comparison_summary}
        </p>
      ) : null}

      {verification.unresolved_points.length > 0 && (
        <div
          role="note"
          className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900"
        >
          <div className="font-semibold">{t('aiCase.unresolvedPointsHeading')}</div>
          <ul className="mt-1 list-disc pl-5">
            {verification.unresolved_points.map((pt) => (
              <li key={pt}>{pt}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
