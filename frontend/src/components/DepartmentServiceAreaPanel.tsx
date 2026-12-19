import { useId } from 'react'
import { useLocale } from '../i18n/localeContextState'
import type {
  DepartmentCatalogItem,
  DepartmentServiceAreasResponse,
  JurisdictionItem,
} from '../types/citizen'

interface DepartmentServiceAreaPanelProps {
  departments: DepartmentCatalogItem[]
  jurisdictions: JurisdictionItem[]
  selectedDepartmentId: string
  selectedJurisdictionId: string
  serviceAreaData: DepartmentServiceAreasResponse | null
  isLoading: boolean
  error: string | null
  onSelectDepartment: (departmentId: string) => void
  onSelectJurisdiction: (jurisdictionId: string) => void
}

export const DepartmentServiceAreaPanel: React.FC<DepartmentServiceAreaPanelProps> = ({
  departments,
  jurisdictions,
  selectedDepartmentId,
  selectedJurisdictionId,
  serviceAreaData,
  isLoading,
  error,
  onSelectDepartment,
  onSelectJurisdiction,
}) => {
  const { t } = useLocale()
  const deptSelectId = useId()
  const jurSelectId = useId()

  const verificationBadge =
    serviceAreaData?.verification_status === 'VERIFIED'
      ? t('newGrievance.mapLayers.serviceArea.verificationVerified')
      : serviceAreaData?.verification_status === 'UNVERIFIED_SYNTHETIC_UNIFORM'
        ? t('newGrievance.mapLayers.serviceArea.verificationUnverified')
        : t('newGrievance.mapLayers.serviceArea.verificationUnavailable')

  return (
    <section
      aria-label={t('newGrievance.mapLayers.serviceArea.sectionTitle')}
      className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-white p-3.5 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--ls-ink)]">
          {t('newGrievance.mapLayers.serviceArea.sectionTitle')}
        </h3>
        {serviceAreaData ? (
          <span
            className={
              serviceAreaData.coverage_available
                ? 'rounded border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)] px-2 py-0.5 text-[11px] font-medium text-[var(--ls-brand-900)]'
                : 'rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-950'
            }
          >
            {verificationBadge}
          </span>
        ) : null}
      </div>

      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        <div className="space-y-1">
          <label htmlFor={deptSelectId} className="block font-medium text-[var(--ls-ink)]">
            {t('newGrievance.mapLayers.serviceArea.departmentLabel')}
          </label>
          <select
            id={deptSelectId}
            value={selectedDepartmentId}
            onChange={(event) => onSelectDepartment(event.target.value)}
            className="w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
          >
            <option value="">
              {t('newGrievance.mapLayers.serviceArea.selectDepartmentPlaceholder')}
            </option>
            {departments.map((dept) => (
              <option key={dept.id} value={dept.id}>
                {dept.department_name}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-1">
          <label htmlFor={jurSelectId} className="block font-medium text-[var(--ls-ink)]">
            {t('newGrievance.mapLayers.serviceArea.jurisdictionLabel')}
          </label>
          <select
            id={jurSelectId}
            value={selectedJurisdictionId}
            disabled={!selectedDepartmentId}
            onChange={(event) => onSelectJurisdiction(event.target.value)}
            className="w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)] disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-[var(--ls-muted)]"
          >
            <option value="">{t('newGrievance.mapLayers.serviceArea.allJurisdictions')}</option>
            {jurisdictions.map((jur) => (
              <option key={jur.id} value={jur.id}>
                {jur.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {isLoading ? (
        <p role="status" aria-live="polite" className="text-[var(--ls-muted)]">
          {t('newGrievance.mapLayers.serviceArea.loading')}
        </p>
      ) : null}

      {error ? (
        <p
          role="alert"
          className="rounded border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-amber-950"
        >
          {error}
        </p>
      ) : null}

      {serviceAreaData ? (
        <div className="space-y-2.5">
          {!serviceAreaData.coverage_available ? (
            <div
              role="status"
              className="rounded-md border border-amber-300 bg-amber-50/80 p-2.5 text-amber-950"
            >
              <p className="font-semibold">
                {t('newGrievance.mapLayers.serviceArea.unavailableTitle')}
              </p>
              <p className="mt-1 text-[11px] text-amber-900">
                {serviceAreaData.source_provenance.notes}
              </p>
            </div>
          ) : (
            <p className="text-[11px] font-medium text-[var(--ls-brand-900)]">
              {t('newGrievance.mapLayers.serviceArea.featureCount', {
                count: serviceAreaData.features.length,
              })}
            </p>
          )}

          <div className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-2.5 text-[11px] text-[var(--ls-ink)]">
            <p className="font-semibold text-[var(--ls-ink)]">
              {t('newGrievance.mapLayers.serviceArea.provenanceLabel')}:{' '}
              {serviceAreaData.source_provenance.source_label}
            </p>
            <p className="mt-0.5 text-[var(--ls-muted)]">
              {serviceAreaData.source_provenance.osm_reference_only_disclaimer}
            </p>
          </div>

          {serviceAreaData.legend.length > 0 ? (
            <div className="flex flex-wrap items-center gap-3 pt-0.5 text-[11px] text-[var(--ls-ink)]">
              <span className="font-semibold text-[var(--ls-ink)]">
                {t('newGrievance.mapLayers.serviceArea.legendTitle')}:
              </span>
              {serviceAreaData.legend.map((entry) => (
                <span key={entry.id} className="inline-flex items-center gap-1.5">
                  <span
                    aria-hidden="true"
                    className={
                      entry.style === 'dashed'
                        ? 'inline-block h-3 w-3 rounded-xs border-2 border-dashed'
                        : 'inline-block h-3 w-3 rounded-xs border'
                    }
                    style={{
                      borderColor: entry.color,
                      backgroundColor: entry.style === 'solid' ? '#dbeafe' : 'transparent',
                    }}
                  />
                  <span>{entry.label}</span>
                </span>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  )
}
