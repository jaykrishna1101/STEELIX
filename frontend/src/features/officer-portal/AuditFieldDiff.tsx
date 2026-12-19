import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { AuditFieldDiff as AuditFieldDiffItem } from '../../types/officer'

export interface AuditFieldDiffProps {
  diffs: AuditFieldDiffItem[]
}

const KIND_BADGE_STYLES: Record<AuditFieldDiffItem['change_kind'], string> = {
  added: 'border-emerald-300 bg-emerald-50 text-emerald-900',
  removed: 'border-red-300 bg-red-50 text-red-900',
  modified: 'border-[var(--ls-border)] bg-slate-100 text-[var(--ls-ink)]',
}

export const AuditFieldDiff: React.FC<AuditFieldDiffProps> = ({ diffs }) => {
  const { t } = useLocale()

  return (
    <div className="space-y-2.5">
      {diffs.map((diff) => (
        <div
          key={diff.field_name}
          className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3 text-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-[var(--ls-ink)]">{diff.field_label}</span>
            <span
              className={`rounded border px-2 py-0.5 text-[11px] font-medium ${KIND_BADGE_STYLES[diff.change_kind]}`}
            >
              {t(`officerAudit.changeKinds.${diff.change_kind}`)}
            </span>
          </div>

          <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div className="rounded border border-[var(--ls-border)] bg-white p-2.5">
              <p className="text-[11px] font-medium text-[var(--ls-muted)]">
                {t('officerAudit.beforeLabel')}
              </p>
              <p className="mt-1 break-words text-[var(--ls-ink)]">
                {diff.before_value !== null && diff.before_value !== ''
                  ? diff.before_value
                  : t('officerAudit.emptyValue')}
              </p>
            </div>
            <div className="rounded border border-[var(--ls-border)] bg-white p-2.5">
              <p className="text-[11px] font-medium text-[var(--ls-muted)]">
                {t('officerAudit.afterLabel')}
              </p>
              <p className="mt-1 break-words font-medium text-[var(--ls-ink)]">
                {diff.after_value !== null && diff.after_value !== ''
                  ? diff.after_value
                  : t('officerAudit.emptyValue')}
              </p>
            </div>
          </div>
        </div>
      ))}
    </div>
  )
}
