import React from 'react'
import { useLocale } from '../../i18n/localeContextState'
import type { PivotCell, PivotReportResponse } from '../../types/officer'

export interface PivotMatrixTableProps {
  report: PivotReportResponse
  onDrilldownCell: (cell: PivotCell, rowLabel: string, colLabel: string) => void
}

function formatCellValue(
  val: number | null,
  measure: string,
  naText: string,
): string {
  if (val === null || val === undefined) return naText
  if (measure === 'resolution_rate_pct') return `${val}%`
  if (measure === 'resolution_hours') return `${val} h`
  return String(val)
}

export const PivotMatrixTable: React.FC<PivotMatrixTableProps> = ({
  report,
  onDrilldownCell,
}) => {
  const { t } = useLocale()

  return (
    <section
      aria-label={t('officerPivot.matrixHeading')}
      className="rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
        <h2 className="text-base font-semibold text-[var(--ls-ink)]">
          {t('officerPivot.matrixHeading')}
        </h2>
        <span className="rounded-full border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-2.5 py-0.5 text-xs text-[var(--ls-ink)]">
          {t(`officerPivot.sources.${report.data_source}`)}
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-[var(--ls-border)] text-left text-xs">
          <thead className="bg-[var(--ls-surface-paper)] text-[var(--ls-muted)]">
            <tr>
              <th scope="col" className="px-3 py-2.5 font-medium">
                {t(`officerPivot.dimensions.${report.row_dimension}`)}
              </th>
              {report.columns.map((col) => (
                <th key={col.key} scope="col" className="px-3 py-2.5 text-right font-medium">
                  {col.label}
                </th>
              ))}
              {report.aggregation === 'count' ? (
                <th scope="col" className="px-3 py-2.5 text-right font-medium">
                  {t('officerPivot.rowTotal')}
                </th>
              ) : null}
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--ls-border)] bg-white">
            {report.rows.map((row) => (
              <tr key={row.row_key} className="hover:bg-[var(--ls-surface-paper)]">
                <th scope="row" className="px-3 py-2.5 font-medium text-[var(--ls-ink)]">
                  {row.row_label}
                </th>
                {row.cells.map((cell, idx) => {
                  const colLabel = report.columns[idx]?.label ?? cell.col_key
                  return (
                    <td key={`${cell.row_key}-${cell.col_key}`} className="px-3 py-2.5 text-right">
                      {cell.suppressed ? (
                        <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-[var(--ls-muted)]">
                          {t('officerPerformance.suppressedCell')}
                        </span>
                      ) : cell.drillable ? (
                        <button
                          type="button"
                          onClick={() => onDrilldownCell(cell, row.row_label, colLabel)}
                          aria-label={`${row.row_label} / ${colLabel}: ${formatCellValue(
                            cell.value,
                            report.measure,
                            t('officerPerformance.notAvailableShort'),
                          )} — ${t('officerPivot.drilldownAction')}`}
                          className="rounded px-2 py-0.5 font-semibold tabular-nums text-[var(--ls-brand-800)] underline decoration-blue-300 hover:bg-[var(--ls-brand-100)] focus:outline-none focus:ring-2 focus:ring-[var(--ls-brand-800)]"
                        >
                          {formatCellValue(
                            cell.value,
                            report.measure,
                            t('officerPerformance.notAvailableShort'),
                          )}
                        </button>
                      ) : (
                        <span className="tabular-nums text-[var(--ls-ink)]">
                          {formatCellValue(
                            cell.value,
                            report.measure,
                            t('officerPerformance.notAvailableShort'),
                          )}
                        </span>
                      )}
                    </td>
                  )
                })}
                {report.aggregation === 'count' ? (
                  <td className="px-3 py-2.5 text-right font-semibold tabular-nums text-[var(--ls-ink)]">
                    {row.row_total_suppressed
                      ? t('officerPerformance.suppressedCell')
                      : (row.row_total ?? '—')}
                  </td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
