import React, { useId } from 'react'
import { translateCanonicalStatus, translatePriorityLevel } from '../../i18n/i18n'
import { useLocale } from '../../i18n/localeContextState'
import type { PriorityLevel } from '../../types/citizen'
import type {
  OfficerQueueFilterOptions,
  PivotAggregation,
  PivotDataSource,
  PivotDimension,
  PivotFilters,
  PivotMeasure,
} from '../../types/officer'

export interface PivotBuilderControlsProps {
  filters: PivotFilters
  filterOptions?: OfficerQueueFilterOptions
  validMeasureAggregations: Record<string, PivotAggregation[]>
  onChangeFilter: <K extends keyof PivotFilters>(key: K, value: PivotFilters[K]) => void
  onReset: () => void
}

const DIMENSIONS: PivotDimension[] = [
  'department',
  'category',
  'jurisdiction',
  'priority',
  'status',
]

const MEASURES: PivotMeasure[] = [
  'total_intake',
  'active_backlog',
  'unassigned_backlog',
  'resolved_only_count',
  'closed_count',
  'resolved_or_closed_count',
  'resolution_rate_pct',
  'resolution_hours',
  'sla_compliance_rate_pct',
]

export const PivotBuilderControls: React.FC<PivotBuilderControlsProps> = ({
  filters,
  filterOptions,
  validMeasureAggregations,
  onChangeFilter,
  onReset,
}) => {
  const { t, tDynamic } = useLocale()
  const baseId = useId()

  const activeMeasure = filters.measure ?? 'total_intake'
  const allowedAggs = validMeasureAggregations[activeMeasure] ?? ['count']

  const uniqueDepartments = Array.from(
    new Map(
      (filterOptions?.departments ?? []).map((dept) => [dept.department_id, dept]),
    ).values(),
  )
  const uniqueCategories = Array.from(
    new Set((filterOptions?.categories ?? []).map((c) => c.category_name)),
  )

  return (
    <section
      aria-label={t('officerPivot.builderHeading')}
      className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-xs"
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <label
            htmlFor={`${baseId}-row-dim`}
            className="block text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('officerPivot.rowDimensionLabel')}
          </label>
          <select
            id={`${baseId}-row-dim`}
            value={filters.row_dimension ?? 'department'}
            onChange={(e) => onChangeFilter('row_dimension', e.target.value as PivotDimension)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            {DIMENSIONS.map((dim) => (
              <option key={dim} value={dim} disabled={dim === filters.col_dimension}>
                {t(`officerPivot.dimensions.${dim}`)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor={`${baseId}-col-dim`}
            className="block text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('officerPivot.colDimensionLabel')}
          </label>
          <select
            id={`${baseId}-col-dim`}
            value={filters.col_dimension ?? ''}
            onChange={(e) =>
              onChangeFilter('col_dimension', (e.target.value || '') as PivotDimension | '')
            }
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            <option value="">{t('officerPivot.noColumnDimension')}</option>
            {DIMENSIONS.map((dim) => (
              <option key={dim} value={dim} disabled={dim === filters.row_dimension}>
                {t(`officerPivot.dimensions.${dim}`)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor={`${baseId}-measure`}
            className="block text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('officerPivot.measureLabel')}
          </label>
          <select
            id={`${baseId}-measure`}
            value={activeMeasure}
            onChange={(e) => {
              const nextMeasure = e.target.value as PivotMeasure
              onChangeFilter('measure', nextMeasure)
              const nextAllowed = validMeasureAggregations[nextMeasure] ?? ['count']
              if (!nextAllowed.includes(filters.aggregation ?? 'count')) {
                onChangeFilter('aggregation', nextAllowed[0])
              }
            }}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            {MEASURES.map((m) => (
              <option key={m} value={m}>
                {t(`officerPivot.measures.${m}`)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor={`${baseId}-agg`}
            className="block text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('officerPivot.aggregationLabel')}
          </label>
          <select
            id={`${baseId}-agg`}
            value={filters.aggregation ?? allowedAggs[0]}
            onChange={(e) => onChangeFilter('aggregation', e.target.value as PivotAggregation)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            {allowedAggs.map((agg) => (
              <option key={agg} value={agg}>
                {t(`officerPivot.aggregations.${agg}`)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor={`${baseId}-source`}
            className="block text-xs font-medium text-[var(--ls-ink)]"
          >
            {t('officerPivot.dataSourceLabel')}
          </label>
          <select
            id={`${baseId}-source`}
            value={filters.data_source ?? 'LIVE_OPERATIONAL'}
            onChange={(e) => onChangeFilter('data_source', e.target.value as PivotDataSource)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            <option value="LIVE_OPERATIONAL">{t('officerPivot.sources.LIVE_OPERATIONAL')}</option>
            <option value="SYNTHETIC_DEMO">{t('officerPivot.sources.SYNTHETIC_DEMO')}</option>
          </select>
        </div>

        <div>
          <label htmlFor={`${baseId}-dept`} className="block text-xs font-medium text-[var(--ls-ink)]">
            {t('officerQueue.departmentLabel')}
          </label>
          <select
            id={`${baseId}-dept`}
            value={filters.department_id ?? ''}
            onChange={(e) => onChangeFilter('department_id', e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            <option value="">{t('officerQueue.allDepartments')}</option>
            {uniqueDepartments.map((d) => (
              <option key={d.department_id} value={d.department_id}>
                {d.department_name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor={`${baseId}-jur`} className="block text-xs font-medium text-[var(--ls-ink)]">
            {t('officerQueue.jurisdictionLabel')}
          </label>
          <select
            id={`${baseId}-jur`}
            value={filters.jurisdiction_id ?? ''}
            onChange={(e) => onChangeFilter('jurisdiction_id', e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            <option value="">{t('officerQueue.allJurisdictions')}</option>
            {(filterOptions?.jurisdictions ?? []).map((j) => (
              <option key={j.id} value={j.id}>
                {j.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor={`${baseId}-cat`} className="block text-xs font-medium text-[var(--ls-ink)]">
            {t('officerQueue.categoryLabel')}
          </label>
          <select
            id={`${baseId}-cat`}
            value={filters.category ?? ''}
            onChange={(e) => onChangeFilter('category', e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            <option value="">{t('officerQueue.allCategories')}</option>
            {uniqueCategories.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor={`${baseId}-prio`} className="block text-xs font-medium text-[var(--ls-ink)]">
            {t('officerQueue.priorityLabel')}
          </label>
          <select
            id={`${baseId}-prio`}
            value={filters.priority ?? ''}
            onChange={(e) => onChangeFilter('priority', e.target.value as PriorityLevel | '')}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            <option value="">{t('officerQueue.allPriorities')}</option>
            {(filterOptions?.priorities ?? ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']).map((p) => (
              <option key={p} value={p}>
                {translatePriorityLevel(tDynamic, p)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor={`${baseId}-status`} className="block text-xs font-medium text-[var(--ls-ink)]">
            {t('officerQueue.statusLabel')}
          </label>
          <select
            id={`${baseId}-status`}
            value={filters.status ?? ''}
            onChange={(e) => onChangeFilter('status', e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          >
            <option value="">{t('officerQueue.allStatuses')}</option>
            {(filterOptions?.statuses ?? []).map((st) => (
              <option key={st} value={st}>
                {translateCanonicalStatus(tDynamic, st, st)}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor={`${baseId}-from`} className="block text-xs font-medium text-[var(--ls-ink)]">
            {t('officerQueue.dateFromLabel')}
          </label>
          <input
            id={`${baseId}-from`}
            type="date"
            value={filters.date_from ?? ''}
            onChange={(e) => onChangeFilter('date_from', e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          />
        </div>

        <div>
          <label htmlFor={`${baseId}-to`} className="block text-xs font-medium text-[var(--ls-ink)]">
            {t('officerQueue.dateToLabel')}
          </label>
          <input
            id={`${baseId}-to`}
            type="date"
            value={filters.date_to ?? ''}
            onChange={(e) => onChangeFilter('date_to', e.target.value)}
            className="mt-1 block w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-sm text-[var(--ls-ink)]"
          />
        </div>
      </div>

      <div className="mt-3 flex justify-end">
        <button
          type="button"
          onClick={onReset}
          className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
        >
          {t('officerQueue.resetFilters')}
        </button>
      </div>
    </section>
  )
}
