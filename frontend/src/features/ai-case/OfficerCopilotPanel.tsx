import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { OfficerCopilotBrief } from './contracts'

interface OfficerCopilotPanelProps {
  brief: OfficerCopilotBrief | null
  isLoading?: boolean
}

export const OfficerCopilotPanel: React.FC<OfficerCopilotPanelProps> = ({
  brief,
  isLoading = false,
}) => {
  const { t } = useLocale()

  if (isLoading) {
    return (
      <div role="status" className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
        {t('aiCase.copilotLoading')}
      </div>
    )
  }

  if (!brief) return null

  return (
    <section
      aria-label={t('aiCase.copilotHeading')}
      className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 shadow-2xs"
    >
      <div className="flex items-center justify-between border-b border-slate-100 pb-2">
        <h3 className="text-sm font-semibold text-slate-900">{t('aiCase.copilotHeading')}</h3>
        <span className="rounded bg-emerald-100 px-2 py-0.5 text-[11px] font-medium text-emerald-800">
          {t('aiCase.draftOnlyBadge')}
        </span>
      </div>

      <p className="text-xs text-slate-700">{brief.case_summary}</p>

      {brief.investigation_checklist.length > 0 && (
        <div>
          <h4 className="text-xs font-semibold text-slate-800">{t('aiCase.checklistHeading')}</h4>
          <ul className="mt-1 list-disc pl-5 text-xs text-slate-600">
            {brief.investigation_checklist.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ul>
        </div>
      )}

      {brief.draft_citizen_reply && (
        <div className="rounded-md border border-blue-200 bg-blue-50 p-3 text-xs text-blue-900">
          <div className="font-semibold">{t('aiCase.draftReplyHeading')}</div>
          <p className="mt-1">{brief.draft_citizen_reply}</p>
        </div>
      )}
    </section>
  )
}
