import { type ComponentProps, useCallback, useEffect, useId, useState } from 'react'
import { GeoJSON, MapContainer, Popup, TileLayer } from 'react-leaflet'
import { ACTIVE_TILE_PROVIDER, DEFAULT_MAP_VIEWPORT } from '../features/location/map-config'
import { useLocale } from '../i18n/localeContextState'
import { fetchTemporalGeoViews } from '../services/loksunoApi'
import type {
  TemporalDataSource,
  TemporalGeoViewResponse,
  TemporalJurisdictionAggregate,
  TimeGrain,
} from '../types/citizen'

interface TemporalGeoViewPanelProps {
  initialDateFrom?: string
  initialDateTo?: string
  initialGrain?: TimeGrain
  initialDataSource?: TemporalDataSource
  departmentId?: string | null
  jurisdictionId?: string | null
}

function colorForAggregate(agg: TemporalJurisdictionAggregate): string {
  if (agg.suppressed || !agg.boundary_available) return '#94a3b8'
  if (agg.intensity >= 0.67) return '#1e3a8a'
  if (agg.intensity >= 0.34) return '#3b82f6'
  return '#93c5fd'
}

export const TemporalGeoViewPanel: React.FC<TemporalGeoViewPanelProps> = ({
  initialDateFrom = '2026-10-01',
  initialDateTo = '2026-11-30',
  initialGrain = 'monthly',
  initialDataSource = 'LIVE_OPERATIONAL',
  departmentId = null,
  jurisdictionId = null,
}) => {
  const { t } = useLocale()
  const fromId = useId()
  const toId = useId()
  const grainId = useId()
  const sourceId = useId()
  const activePeriodId = useId()
  const comparePeriodId = useId()

  const [dateFrom, setDateFrom] = useState(initialDateFrom)
  const [dateTo, setDateTo] = useState(initialDateTo)
  const [grain, setGrain] = useState<TimeGrain>(initialGrain)
  const [dataSource, setDataSource] = useState<TemporalDataSource>(initialDataSource)
  const [activePeriod, setActivePeriod] = useState<string | null>(null)
  const [comparePeriod, setComparePeriod] = useState<string>('')

  const [data, setData] = useState<TemporalGeoViewResponse | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadTemporalViews = useCallback(
    async (opts?: { nextActive?: string | null; nextCompare?: string }) => {
      setIsLoading(true)
      setError(null)
      try {
        const res = await fetchTemporalGeoViews({
          grain,
          dataSource,
          dateFrom,
          dateTo,
          departmentId,
          jurisdictionId,
          activePeriod: opts?.nextActive !== undefined ? opts.nextActive : activePeriod,
          comparePeriod: (opts?.nextCompare !== undefined ? opts.nextCompare : comparePeriod) || null,
        })
        setData(res)
        if (res.active_period) {
          setActivePeriod(res.active_period)
        }
      } catch {
        setData(null)
        setError(t('newGrievance.mapLayers.temporalGeo.loadError'))
      } finally {
        setIsLoading(false)
      }
    },
    [grain, dataSource, dateFrom, dateTo, departmentId, jurisdictionId, activePeriod, comparePeriod, t],
  )

  useEffect(() => {
    let cancelled = false
    const init = async () => {
      try {
        const res = await fetchTemporalGeoViews({
          grain: initialGrain,
          dataSource: initialDataSource,
          dateFrom: initialDateFrom,
          dateTo: initialDateTo,
          departmentId,
          jurisdictionId,
          activePeriod: null,
          comparePeriod: null,
        })
        if (!cancelled) {
          setData(res)
          if (res.active_period) {
            setActivePeriod(res.active_period)
          }
          setError(null)
        }
      } catch {
        if (!cancelled) {
          setData(null)
          setError(t('newGrievance.mapLayers.temporalGeo.loadError'))
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false)
        }
      }
    }
    void init()
    return () => {
      cancelled = true
    }
  }, [initialGrain, initialDataSource, initialDateFrom, initialDateTo, departmentId, jurisdictionId, t])

  const periods = data?.periods ?? []
  const currentPeriod = activePeriod ?? data?.active_period ?? null
  const activeIdx = currentPeriod ? periods.findIndex((p) => p.period_start === currentPeriod) : -1

  const activeAggregates = (data?.jurisdiction_aggregates ?? []).filter(
    (agg) => (!currentPeriod || agg.period_start === currentPeriod) && agg.boundary_available && agg.geometry,
  )

  const handleSelectPeriod = (nextPeriod: string) => {
    setActivePeriod(nextPeriod)
    void loadTemporalViews({ nextActive: nextPeriod })
  }

  return (
    <section
      aria-label={t('newGrievance.mapLayers.temporalGeo.title')}
      className="space-y-4 rounded-lg border border-[var(--ls-border)] bg-white p-4 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-[var(--ls-ink)]">
          {t('newGrievance.mapLayers.temporalGeo.title')}
        </h2>
        {data ? (
          <span className="rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-2 py-0.5 text-[11px] font-medium text-[var(--ls-ink)]">
            {t('newGrievance.mapLayers.temporalGeo.provenanceNote', {
              source: data.source_provenance.source_label,
              timezone: data.source_provenance.timezone,
              k: String(data.source_provenance.k_suppression_threshold),
            })}
          </span>
        ) : null}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="space-y-1">
          <label htmlFor={fromId} className="block font-medium text-[var(--ls-ink)]">
            {t('newGrievance.mapLayers.temporalGeo.dateFromLabel')}
          </label>
          <input
            id={fromId}
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
          />
        </div>

        <div className="space-y-1">
          <label htmlFor={toId} className="block font-medium text-[var(--ls-ink)]">
            {t('newGrievance.mapLayers.temporalGeo.dateToLabel')}
          </label>
          <input
            id={toId}
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
          />
        </div>

        <div className="space-y-1">
          <label htmlFor={grainId} className="block font-medium text-[var(--ls-ink)]">
            {t('newGrievance.mapLayers.temporalGeo.grainLabel')}
          </label>
          <select
            id={grainId}
            value={grain}
            onChange={(e) => setGrain(e.target.value as TimeGrain)}
            className="w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
          >
            <option value="daily">{t('newGrievance.mapLayers.temporalGeo.grainDaily')}</option>
            <option value="weekly">{t('newGrievance.mapLayers.temporalGeo.grainWeekly')}</option>
            <option value="monthly">{t('newGrievance.mapLayers.temporalGeo.grainMonthly')}</option>
          </select>
        </div>

        <div className="space-y-1">
          <label htmlFor={sourceId} className="block font-medium text-[var(--ls-ink)]">
            {t('newGrievance.mapLayers.temporalGeo.sourceLabel')}
          </label>
          <select
            id={sourceId}
            value={dataSource}
            onChange={(e) => setDataSource(e.target.value as TemporalDataSource)}
            className="w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
          >
            <option value="LIVE_OPERATIONAL">{t('newGrievance.mapLayers.temporalGeo.sourceLive')}</option>
            <option value="SYNTHETIC_DEMO">{t('newGrievance.mapLayers.temporalGeo.sourceSynthetic')}</option>
          </select>
        </div>

        <div className="flex items-end">
          <button
            type="button"
            onClick={() => {
              setActivePeriod(null)
              void loadTemporalViews({ nextActive: null })
            }}
            className="w-full rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-medium text-white hover:bg-[var(--ls-brand-700)]"
          >
            {t('newGrievance.mapLayers.temporalGeo.applyFilters')}
          </button>
        </div>
      </div>

      {periods.length > 0 ? (
        <div className="grid grid-cols-1 gap-3 rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-3 sm:grid-cols-3">
          <div className="flex items-end gap-2">
            <button
              type="button"
              disabled={activeIdx <= 0}
              onClick={() => {
                if (activeIdx > 0) handleSelectPeriod(periods[activeIdx - 1].period_start)
              }}
              className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {t('newGrievance.mapLayers.temporalGeo.previousPeriod')}
            </button>
            <button
              type="button"
              disabled={activeIdx < 0 || activeIdx >= periods.length - 1}
              onClick={() => {
                if (activeIdx >= 0 && activeIdx < periods.length - 1) {
                  handleSelectPeriod(periods[activeIdx + 1].period_start)
                }
              }}
              className="rounded border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {t('newGrievance.mapLayers.temporalGeo.nextPeriod')}
            </button>
          </div>

          <div className="space-y-1">
            <label htmlFor={activePeriodId} className="block font-medium text-[var(--ls-ink)]">
              {t('newGrievance.mapLayers.temporalGeo.activePeriodLabel')}
            </label>
            <select
              id={activePeriodId}
              value={currentPeriod ?? ''}
              onChange={(e) => handleSelectPeriod(e.target.value)}
              className="w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
            >
              {periods.map((p) => (
                <option key={p.period_start} value={p.period_start}>
                  {p.period_label}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1">
            <label htmlFor={comparePeriodId} className="block font-medium text-[var(--ls-ink)]">
              {t('newGrievance.mapLayers.temporalGeo.comparePeriodLabel')}
            </label>
            <select
              id={comparePeriodId}
              value={comparePeriod}
              onChange={(e) => {
                const next = e.target.value
                setComparePeriod(next)
                void loadTemporalViews({ nextCompare: next })
              }}
              className="w-full rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs text-[var(--ls-ink)]"
            >
              <option value="">{t('newGrievance.mapLayers.temporalGeo.noComparison')}</option>
              {periods.map((p) => (
                <option key={p.period_start} value={p.period_start}>
                  {p.period_label}
                </option>
              ))}
            </select>
          </div>
        </div>
      ) : null}

      {isLoading ? (
        <p role="status" aria-live="polite" className="text-[var(--ls-muted)]">
          {t('newGrievance.mapLayers.temporalGeo.loading')}
        </p>
      ) : null}

      {error ? (
        <p
          role="alert"
          className="rounded border border-amber-300 bg-amber-50 px-3 py-2 text-amber-950"
        >
          {error}
        </p>
      ) : null}

      {!isLoading && !error && data && periods.length === 0 ? (
        <p role="status" className="rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-3 py-2 text-[var(--ls-ink)]">
          {t('newGrievance.mapLayers.temporalGeo.emptyState')}
        </p>
      ) : null}

      {data?.comparison_summary ? (
        <p className="rounded border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)] px-3 py-2 text-[var(--ls-ink)]">
          {data.comparison_summary.suppressed
            ? t('newGrievance.mapLayers.temporalGeo.comparisonSuppressed')
            : t('newGrievance.mapLayers.temporalGeo.comparisonSummary', {
                active: String(data.comparison_summary.active_total ?? 0),
                compare: String(data.comparison_summary.compare_total ?? 0),
                delta: String(data.comparison_summary.delta ?? 0),
              })}
        </p>
      ) : null}

      <div
        role="region"
        aria-label={t('newGrievance.mapLayers.temporalGeo.mapAriaLabel')}
        className="overflow-hidden rounded-lg border border-[var(--ls-border)] bg-slate-100"
      >
        <MapContainer
          center={[DEFAULT_MAP_VIEWPORT.fallbackCenter.lat, DEFAULT_MAP_VIEWPORT.fallbackCenter.lng]}
          zoom={DEFAULT_MAP_VIEWPORT.fallbackZoom}
          scrollWheelZoom={true}
          className="h-64 w-full sm:h-72"
        >
          <TileLayer
            url={ACTIVE_TILE_PROVIDER.url}
            attribution={ACTIVE_TILE_PROVIDER.attribution}
            maxZoom={ACTIVE_TILE_PROVIDER.maxZoom}
            minZoom={ACTIVE_TILE_PROVIDER.minZoom}
          />
          {activeAggregates.map((agg) => (
            <GeoJSON
              key={`${agg.period_start}-${agg.jurisdiction_id}`}
              data={agg.geometry as unknown as ComponentProps<typeof GeoJSON>['data']}
              pathOptions={{
                color: '#0f2942',
                weight: 1.5,
                fillColor: colorForAggregate(agg),
                fillOpacity: 0.45,
              }}
            >
              <Popup>
                <div className="space-y-0.5 text-xs text-[var(--ls-ink)]">
                  <p className="font-semibold">
                    {agg.jurisdiction_name} ({agg.jurisdiction_code})
                  </p>
                  <p>{agg.period_start}</p>
                  <p>
                    {agg.suppressed
                      ? t('newGrievance.mapLayers.temporalGeo.suppressedCount')
                      : String(agg.count ?? 0)}
                  </p>
                </div>
              </Popup>
            </GeoJSON>
          ))}
        </MapContainer>
      </div>

      {data && data.missing_boundary_jurisdictions.length > 0 ? (
        <div
          role="status"
          className="rounded-md border border-amber-300 bg-amber-50 p-2.5 text-[11px] text-amber-950"
        >
          <p className="font-semibold">
            {t('newGrievance.mapLayers.temporalGeo.missingBoundariesTitle')}
          </p>
          <ul className="mt-1 list-disc pl-4">
            {data.missing_boundary_jurisdictions.map((jur) => (
              <li key={jur.jurisdiction_id}>
                {jur.jurisdiction_name} ({jur.jurisdiction_code})
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {data && data.legend.length > 0 ? (
        <div className="flex flex-wrap items-center gap-3 text-[11px] text-[var(--ls-ink)]">
          <span className="font-semibold text-[var(--ls-ink)]">
            {t('newGrievance.mapLayers.temporalGeo.legendTitle')}:
          </span>
          {data.legend.map((bucket) => (
            <span key={bucket.id} className="inline-flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="inline-block h-3 w-3 rounded-xs border border-slate-400"
                style={{ backgroundColor: bucket.color }}
              />
              <span>{bucket.label}</span>
            </span>
          ))}
        </div>
      ) : null}
    </section>
  )
}
