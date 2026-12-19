import React from 'react'
import { StatusPill } from '../../components/StatusPill'
import { resolveCategoryLabel, resolveSubcategoryLabel } from '../../i18n/controlledCatalog'
import { translateCanonicalStatus, translatePriorityLevel } from '../../i18n/i18n'
import { useLocale } from '../../i18n/localeContextState'
import type { PriorityLevel } from '../../types/citizen'
import type { OfficerQueueCaseCardItem } from '../../types/officer'

export interface OfficerQueueCardProps {
  item: OfficerQueueCaseCardItem
  onOpenCase: (item: OfficerQueueCaseCardItem) => void
  headingLevel?: 2 | 3
}

function priorityClasses(priority: PriorityLevel | null): string {
  if (priority === 'CRITICAL') {
    return 'border-red-200 bg-red-50 text-red-900'
  }
  if (priority === 'HIGH') {
    return 'border-amber-200 bg-amber-50 text-amber-900'
  }
  if (priority === 'MEDIUM') {
    return 'border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)] text-[var(--ls-brand-900)]'
  }
  if (priority === 'LOW') {
    return 'border-[var(--ls-border)] bg-slate-100 text-[var(--ls-ink)]'
  }
  return 'border-[var(--ls-border)] bg-white text-[var(--ls-muted)]'
}

export const OfficerQueueCard: React.FC<OfficerQueueCardProps> = ({
  item,
  onOpenCase,
  headingLevel = 2,
}) => {
  const { t, tDynamic, nativeLanguage, formatDate } = useLocale()
  const statusLabel = translateCanonicalStatus(
    tDynamic,
    item.canonical_status,
    item.status_label,
  )
  const categoryDisplay = resolveCategoryLabel(item.category_id, item.category_name, nativeLanguage)
  const subcategoryDisplay = resolveSubcategoryLabel(
    item.category_id,
    item.subcategory,
    nativeLanguage,
  )

  return (
    <li className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-xs">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span
              translate="no"
              className="notranslate font-mono text-xs font-semibold text-[var(--ls-brand-900)]"
            >
              {item.tracking_ref}
            </span>
            <StatusPill canonicalStatus={item.canonical_status} label={statusLabel} />
            <span
              className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-semibold ${priorityClasses(item.priority)}`}
            >
              {item.priority
                ? translatePriorityLevel(tDynamic, item.priority)
                : t('officerQueue.priorityMissing')}
            </span>
            {item.is_sensitive ? (
              <span className="inline-flex items-center rounded border border-rose-200 bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-900">
                {t('officerQueue.sensitiveBadge')}
              </span>
            ) : null}
          </div>

          {headingLevel === 3 ? (
            <h3 translate="no" className="notranslate mt-2 text-sm font-semibold text-[var(--ls-ink)]">
              {item.title}
            </h3>
          ) : (
            <h2 translate="no" className="notranslate mt-2 text-sm font-semibold text-[var(--ls-ink)]">
              {item.title}
            </h2>
          )}
          <p
            translate="no"
            className="notranslate mt-1 line-clamp-2 text-xs leading-relaxed text-[var(--ls-muted)]"
          >
            {item.public_summary}
          </p>
        </div>

        <button
          type="button"
          onClick={() => onOpenCase(item)}
          className="shrink-0 rounded-md bg-[var(--ls-brand-800)] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[var(--ls-brand-700)]"
        >
          {t('officerQueue.openCase')}
        </button>
      </div>

      <dl className="mt-4 grid grid-cols-1 gap-3 border-t border-[var(--ls-border)] pt-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <dt className="text-[var(--ls-muted)]">{t('officerQueue.categoryLabel')}</dt>
          <dd translate="no" className="notranslate mt-0.5 font-medium text-[var(--ls-ink)]">
            {categoryDisplay} — {subcategoryDisplay}
          </dd>
        </div>

        <div>
          <dt className="text-[var(--ls-muted)]">{t('officerQueue.departmentLabel')}</dt>
          <dd translate="no" className="notranslate mt-0.5 font-medium text-[var(--ls-ink)]">
            {item.department_name}
          </dd>
        </div>

        <div>
          <dt className="text-[var(--ls-muted)]">{t('officerQueue.jurisdictionLabel')}</dt>
          <dd translate="no" className="notranslate mt-0.5 font-medium text-[var(--ls-ink)]">
            {[item.taluka_name, item.locality].filter(Boolean).join(', ')}
          </dd>
        </div>

        <div>
          <dt className="text-[var(--ls-muted)]">{t('officerQueue.assignmentLabel')}</dt>
          <dd className="mt-0.5 font-medium text-[var(--ls-ink)]">
            {item.assigned_officer_id === null
              ? t('officerQueue.unassignedBadge')
              : item.is_assigned_to_me
                ? t('officerQueue.assignedToYou')
                : t('officerQueue.assignedOfficer')}
          </dd>
        </div>
      </dl>

      <div className="mt-3 flex flex-wrap items-center gap-4 border-t border-[var(--ls-border)] pt-3 font-mono text-[11px] text-[var(--ls-muted)]">
        <span>{t('officerQueue.submittedOn', { date: formatDate(item.created_at) })}</span>
        <span>{t('officerQueue.updatedOn', { date: formatDate(item.updated_at) })}</span>
        <span>
          {item.sla_due_at
            ? t('officerQueue.slaDueOn', { date: formatDate(item.sla_due_at) })
            : t('officerQueue.slaMissing')}
        </span>
      </div>
    </li>
  )
}
