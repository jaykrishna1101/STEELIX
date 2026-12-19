import React from 'react'
import {
  resolveCategoryLabel,
  resolveDepartmentLabel,
  resolveSubcategoryLabel,
} from '../../i18n/controlledCatalog'
import { translatePriorityLevel } from '../../i18n/i18n'
import { useLocale } from '../../i18n/localeContextState'
import type { CategoryMasterItem } from '../../types/citizen'

export const GrievancePolicySummaryCard: React.FC<{ entry: CategoryMasterItem }> = ({ entry }) => {
  const { t, tDynamic, nativeLanguage } = useLocale()
  return (
    <div
      role="region"
      aria-live="polite"
      aria-label={t('newGrievance.derivedPolicyAriaLabel')}
      className="rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-4 text-xs"
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div>
          <span className="block text-[var(--ls-muted)]">
            {t('newGrievance.responsibleDepartment')}
          </span>
          <span
            translate="no"
            className="notranslate mt-0.5 block font-medium text-[var(--ls-ink)]"
          >
            {resolveDepartmentLabel(
              entry.responsible_department_code,
              entry.responsible_department_name,
              nativeLanguage,
            )}
          </span>
        </div>
        <div>
          <span className="block text-[var(--ls-muted)]">
            {t('newGrievance.defaultPriority')}
          </span>
          <span className="mt-0.5 block font-medium text-[var(--ls-ink)]">
            {translatePriorityLevel(tDynamic, entry.default_priority)}
          </span>
        </div>
        <div>
          <span className="block text-[var(--ls-muted)]">{t('newGrievance.targetSla')}</span>
          <span className="mt-0.5 block font-medium text-[var(--ls-ink)]">
            {t('newGrievance.workingDays', { days: entry.sla_days })}
          </span>
        </div>
      </div>
      {entry.sensitive ? (
        <p className="mt-3 rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-amber-950">
          {t('newGrievance.sensitiveNotice')}
        </p>
      ) : null}
    </div>
  )
}

export const ConfirmRoutingLabel: React.FC<{ entry: CategoryMasterItem }> = ({ entry }) => {
  const { t, nativeLanguage } = useLocale()
  const categoryDisplay = resolveCategoryLabel(
    entry.category_id,
    entry.category_name,
    nativeLanguage,
  )
  const subcategoryDisplay = resolveSubcategoryLabel(
    entry.category_id,
    entry.subcategory,
    nativeLanguage,
  )
  const departmentDisplay = resolveDepartmentLabel(
    entry.responsible_department_code,
    entry.responsible_department_name,
    nativeLanguage,
  )

  const template = t('newGrievance.confirmRoutingPrompt', {
    category: '__CATEGORY__',
    department: '__DEPARTMENT__',
  })
  const segments = template.split(/(__CATEGORY__|__DEPARTMENT__)/)
  return (
    <>
      {segments.map((part, idx) => {
        if (part === '__CATEGORY__') {
          return (
            <strong key={`cat-${idx}`} translate="no" className="notranslate">
              {categoryDisplay} — {subcategoryDisplay}
            </strong>
          )
        }
        if (part === '__DEPARTMENT__') {
          return (
            <strong key={`dept-${idx}`} translate="no" className="notranslate">
              {departmentDisplay}
            </strong>
          )
        }
        return <React.Fragment key={`txt-${idx}`}>{part}</React.Fragment>
      })}
    </>
  )
}
