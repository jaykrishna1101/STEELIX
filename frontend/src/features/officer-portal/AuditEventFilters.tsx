import React, { useId } from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { AuditActorType, AuditComparisonFilters } from '../../types/officer'

export interface AuditEventFiltersProps {
  filters: AuditComparisonFilters
  availableEventTypes: string[]
  allowedFields: Record<string, string>
  onChangeFilter: <K extends keyof AuditComparisonFilters>(
    key: K,
    value: AuditComparisonFilters[K],
  ) => void
  onReset: () => void
}

const ACTOR_TYPES: AuditActorType[] = ['officer', 'supervisor', 'agent', 'system', 'citizen']

export const AuditEventFilters: React.FC<AuditEventFiltersProps> = ({
  filters,
  availableEventTypes,
  allowedFields,
  onChangeFilter,
  onReset,
}) => {
  const { t } = useLocale()
  const baseId = useId()

  return (
    <section
      aria-label={t('officerAudit.filtersHeading')}
      className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-xs"
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <div>
          <label
            htmlFor={`${baseId}-event-type`}
            className="block text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('officerAudit.eventTypeLabel')}
          </label>
          <select
            id={`${baseId}-event-type`}
            value={filters.event_type ?? ''}
            onChange={(e) => onChangeFilter('event_type', e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            <option value="">{t('officerAudit.allEventTypes')}</option>
            {availableEventTypes.map((et) => (
              <option key={et} value={et}>
                {et}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor={`${baseId}-actor-type`}
            className="block text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('officerAudit.actorTypeLabel')}
          </label>
          <select
            id={`${baseId}-actor-type`}
            value={filters.actor_type ?? ''}
            onChange={(e) => onChangeFilter('actor_type', e.target.value as AuditActorType | '')}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            <option value="">{t('officerAudit.allActorTypes')}</option>
            {ACTOR_TYPES.map((at) => (
              <option key={at} value={at}>
                {t(`officerAudit.actorTypes.${at}`)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor={`${baseId}-field`}
            className="block text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('officerAudit.changedFieldLabel')}
          </label>
          <select
            id={`${baseId}-field`}
            value={filters.field_name ?? ''}
            onChange={(e) => onChangeFilter('field_name', e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            <option value="">{t('officerAudit.allFields')}</option>
            {Object.entries(allowedFields).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor={`${baseId}-date-from`}
            className="block text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('officerQueue.dateFromLabel')}
          </label>
          <input
            id={`${baseId}-date-from`}
            type="date"
            value={filters.date_from ?? ''}
            onChange={(e) => onChangeFilter('date_from', e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          />
        </div>

        <div>
          <label
            htmlFor={`${baseId}-date-to`}
            className="block text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('officerQueue.dateToLabel')}
          </label>
          <input
            id={`${baseId}-date-to`}
            type="date"
            value={filters.date_to ?? ''}
            onChange={(e) => onChangeFilter('date_to', e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          />
        </div>

        <div className="flex items-end">
          <button
            type="button"
            onClick={onReset}
            className="w-full rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-sm font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] focus:outline-none focus:ring-2 focus:ring-slate-500"
          >
            {t('officerQueue.resetFilters')}
          </button>
        </div>
      </div>
    </section>
  )
}
