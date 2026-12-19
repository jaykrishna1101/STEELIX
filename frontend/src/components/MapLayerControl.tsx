import { useId } from 'react'
import type { MapLayerCategory, MapLayerDefinition, MapLayerId } from '../features/location/map-layers'
import { resolveCategoryLabel, resolveJurisdictionLabel } from '../i18n/controlledCatalog'
import { useLocale } from '../i18n/localeContextState'
import type { CitizenHeatmapResponse, MapBoundaryFeatureItem } from '../types/citizen'

interface MapLayerControlProps {
  layers: MapLayerDefinition[]
  isOpen: boolean
  isLoadingData: boolean
  loadError: string | null
  heatmapVisible: boolean
  heatmapData: CitizenHeatmapResponse | null
  heatmapLoading: boolean
  heatmapCategoryFilter: string
  categoryOptions: { categoryId: string; rawName: string }[]
  talukaBoundariesVisible: boolean
  talukaBoundaries: MapBoundaryFeatureItem[]
  visibleTalukaCodes: Set<string>
  onToggleSingleTaluka: (code: string) => void
  onSelectAllTalukas: () => void
  onClearAllTalukas: () => void
  onZoomToVisibleTalukas: () => void
  onChangeHeatmapCategory: (categoryId: string) => void
  onTogglePanel: () => void
  onClosePanel: () => void
  onToggleLayer: (layerId: MapLayerId) => void
  onResetView: () => void
}

const CATEGORY_ORDER: readonly MapLayerCategory[] = [
  'base',
  'citizen_overlay',
  'administrative_overlay',
]

export const MapLayerControl: React.FC<MapLayerControlProps> = ({
  layers,
  isOpen,
  isLoadingData,
  loadError,
  heatmapVisible,
  heatmapData,
  heatmapLoading,
  heatmapCategoryFilter,
  categoryOptions,
  talukaBoundariesVisible,
  talukaBoundaries,
  visibleTalukaCodes,
  onToggleSingleTaluka,
  onSelectAllTalukas,
  onClearAllTalukas,
  onZoomToVisibleTalukas,
  onChangeHeatmapCategory,
  onTogglePanel,
  onClosePanel,
  onToggleLayer,
  onResetView,
}) => {
  const { t, nativeLanguage } = useLocale()
  const panelId = useId()
  const filterId = useId()
  const activeCount = layers.filter((layer) => layer.available && layer.visible).length

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--ls-border)] bg-white px-3 py-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            aria-expanded={isOpen}
            aria-controls={panelId}
            onClick={onTogglePanel}
            className={
              isOpen
                ? 'inline-flex items-center gap-1.5 rounded-md bg-[var(--ls-brand-800)] px-3 py-1.5 text-xs font-medium text-white hover:bg-[var(--ls-brand-700)]'
                : 'inline-flex items-center gap-1.5 rounded-md border border-[var(--ls-brand-800)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-brand-800)] hover:bg-[var(--ls-brand-100)]'
            }
          >
            <span>{t('newGrievance.mapLayers.toggleButton')}</span>
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-[var(--ls-ink)]">
              {t('newGrievance.mapLayers.activeCount', { count: activeCount })}
            </span>
          </button>

          <div className="flex flex-wrap items-center gap-1.5">
            {layers
              .filter((layer) => layer.available && layer.visible)
              .map((layer) => (
                <span
                  key={layer.id}
                  className="inline-flex items-center rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-2 py-0.5 text-[11px] font-medium text-[var(--ls-ink)]"
                >
                  {t(layer.nameKey)}
                </span>
              ))}
          </div>
        </div>

        <button
          type="button"
          onClick={onResetView}
          className="rounded-md border border-[var(--ls-border)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
        >
          {t('newGrievance.mapLayers.resetViewButton')}
        </button>
      </div>

      {isOpen ? (
        <div
          id={panelId}
          role="region"
          aria-label={t('newGrievance.mapLayers.panelAriaLabel')}
          onKeyDown={(event) => {
            if (event.key === 'Escape') {
              event.stopPropagation()
              onClosePanel()
            }
          }}
          className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-white p-3.5 shadow-xs"
        >
          {isLoadingData ? (
            <p role="status" aria-live="polite" className="text-xs text-[var(--ls-muted)]">
              {t('newGrievance.mapLayers.loading')}
            </p>
          ) : null}

          {loadError ? (
            <p
              role="alert"
              className="rounded border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs text-amber-950"
            >
              {loadError}
            </p>
          ) : null}

          {CATEGORY_ORDER.map((category) => {
            const groupLayers = layers.filter((layer) => layer.category === category)
            if (groupLayers.length === 0) return null

            return (
              <div key={category} className="space-y-2 border-t border-[var(--ls-border)] pt-2.5 first:border-t-0 first:pt-0">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--ls-ink)]">
                  {t(`newGrievance.mapLayers.categories.${category}`)}
                </h3>
                <ul className="space-y-2">
                  {groupLayers.map((layer) => {
                    const disabled = !layer.available || Boolean(layer.isBaseLayer)
                    return (
                      <li
                        key={layer.id}
                        className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/60 p-2.5"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <label className="flex cursor-pointer items-start gap-2.5 text-xs text-[var(--ls-ink)]">
                            <input
                              type="checkbox"
                              checked={layer.available && layer.visible}
                              disabled={disabled}
                              onChange={() => onToggleLayer(layer.id)}
                              className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--ls-brand-800)] disabled:cursor-not-allowed disabled:opacity-50"
                            />
                            <span className="space-y-0.5">
                              <span className="block font-medium text-[var(--ls-ink)]">
                                {t(layer.nameKey)}
                              </span>
                              <span className="block text-[var(--ls-muted)]">
                                {t(layer.descriptionKey)}
                              </span>
                            </span>
                          </label>

                          <div className="flex flex-wrap items-center gap-1.5">
                            {(layer.id === 'my_submitted_grievances' ||
                              layer.id === 'grievance_clusters' ||
                              layer.id === 'grievance_heatmap') &&
                            layer.available &&
                            typeof layer.featureCount === 'number' ? (
                              <span className="rounded border border-[var(--ls-border)] bg-white px-2 py-0.5 text-[11px] text-[var(--ls-ink)]">
                                {t('newGrievance.mapLayers.featureCount', {
                                  count: layer.featureCount,
                                })}
                              </span>
                            ) : null}
                            {layer.id === 'taluka_boundaries' &&
                            layer.available &&
                            typeof layer.featureCount === 'number' ? (
                              <span className="rounded border border-[var(--ls-border)] bg-white px-2 py-0.5 text-[11px] text-[var(--ls-ink)]">
                                {t('newGrievance.mapLayers.talukaBoundaryCount', {
                                  count: layer.featureCount,
                                })}
                              </span>
                            ) : null}
                            {!layer.available || layer.visible ? (
                              <span
                                className={
                                  layer.available
                                    ? 'rounded border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)] px-2 py-0.5 text-[11px] font-medium text-[var(--ls-brand-900)]'
                                    : 'rounded border border-[var(--ls-border)] bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-[var(--ls-ink)]'
                                }
                              >
                                {layer.available
                                  ? t('newGrievance.mapLayers.badges.active')
                                  : t('newGrievance.mapLayers.badges.unavailable')}
                              </span>
                            ) : null}
                          </div>
                        </div>

                        <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 pl-6 text-[11px] text-[var(--ls-muted)]">
                          <span>{t(layer.dataSourceKey)}</span>
                          <span>{t(layer.privacyKey)}</span>
                        </div>

                        {!layer.available && layer.unavailableReasonKey ? (
                          <p className="mt-1.5 pl-6 text-[11px] text-[var(--ls-ink)]">
                            {t(layer.unavailableReasonKey)}
                          </p>
                        ) : null}
                      </li>
                    )
                  })}
                </ul>
              </div>
            )
          })}
        </div>
      ) : null}

      {talukaBoundariesVisible && talukaBoundaries.length > 0 ? (
        <div
          role="region"
          aria-label={t('newGrievance.mapLayers.talukaPanel.heading')}
          className="space-y-2 rounded-lg border border-[var(--ls-border)] bg-white px-3 py-2.5 text-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-[var(--ls-ink)]">
              {t('newGrievance.mapLayers.talukaPanel.heading')}
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={onSelectAllTalukas}
                className="rounded border border-[var(--ls-border)] bg-white px-2 py-0.5 text-[11px] font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
              >
                {t('newGrievance.mapLayers.talukaPanel.showAll')}
              </button>
              <button
                type="button"
                onClick={onClearAllTalukas}
                className="rounded border border-[var(--ls-border)] bg-white px-2 py-0.5 text-[11px] font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
              >
                {t('newGrievance.mapLayers.talukaPanel.hideAll')}
              </button>
              <button
                type="button"
                onClick={onZoomToVisibleTalukas}
                disabled={visibleTalukaCodes.size === 0}
                className="rounded border border-[var(--ls-brand-800)] bg-white px-2 py-0.5 text-[11px] font-medium text-[var(--ls-brand-800)] hover:bg-[var(--ls-brand-100)] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {t('newGrievance.mapLayers.talukaPanel.zoomToSelected')}
              </button>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {talukaBoundaries.map((boundary) => {
              const checked = visibleTalukaCodes.has(boundary.code)
              const displayName = resolveJurisdictionLabel(
                { jurisdiction_code: boundary.code, name: boundary.name },
                nativeLanguage,
              )
              return (
                <label
                  key={boundary.code}
                  className={
                    checked
                      ? 'inline-flex cursor-pointer items-center gap-1.5 rounded border border-[var(--ls-brand-800)]/45 bg-[var(--ls-brand-100)]/70 px-2 py-1 text-[11px] font-medium text-[var(--ls-ink)]'
                      : 'inline-flex cursor-pointer items-center gap-1.5 rounded border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-2 py-1 text-[11px] text-[var(--ls-ink)]'
                  }
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => onToggleSingleTaluka(boundary.code)}
                    className="h-3.5 w-3.5 accent-[var(--ls-brand-800)]"
                  />
                  <span translate="no" className="notranslate">
                    {displayName}
                  </span>
                </label>
              )
            })}
          </div>

          <p className="text-[11px] text-[var(--ls-muted)]">
            {t('newGrievance.mapLayers.talukaPanel.attributionNote')}
          </p>
        </div>
      ) : null}

      {heatmapVisible ? (
        <div
          role="region"
          aria-label={t('newGrievance.mapLayers.heatmap.legendTitle')}
          className="space-y-2 rounded-lg border border-[var(--ls-border)] bg-white px-3 py-2.5 text-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-semibold text-[var(--ls-ink)]">
                {t('newGrievance.mapLayers.heatmap.legendTitle')}
              </span>
              <span className="inline-flex items-center gap-1.5 text-[var(--ls-ink)]">
                <span
                  aria-hidden="true"
                  className="inline-block h-3 w-3 rounded-full border border-[var(--ls-brand-800)] bg-blue-300"
                />
                {t('newGrievance.mapLayers.heatmap.legendLow')}
              </span>
              <span className="inline-flex items-center gap-1.5 text-[var(--ls-ink)]">
                <span
                  aria-hidden="true"
                  className="inline-block h-3 w-3 rounded-full border border-[var(--ls-brand-800)] bg-[var(--ls-brand-100)]0"
                />
                {t('newGrievance.mapLayers.heatmap.legendMedium')}
              </span>
              <span className="inline-flex items-center gap-1.5 text-[var(--ls-ink)]">
                <span
                  aria-hidden="true"
                  className="inline-block h-3 w-3 rounded-full border border-slate-900 bg-blue-900"
                />
                {t('newGrievance.mapLayers.heatmap.legendHigh')}
              </span>
            </div>

            {categoryOptions.length > 0 ? (
              <div className="flex items-center gap-2">
                <label htmlFor={filterId} className="text-[11px] font-medium text-[var(--ls-ink)]">
                  {t('newGrievance.mapLayers.heatmap.filterCategoryLabel')}
                </label>
                <select
                  id={filterId}
                  value={heatmapCategoryFilter}
                  onChange={(e) => onChangeHeatmapCategory(e.target.value)}
                  className="rounded border border-[var(--ls-border)] bg-white px-2 py-1 text-xs text-[var(--ls-ink)]"
                >
                  <option value="">{t('newGrievance.mapLayers.heatmap.allCategories')}</option>
                  {categoryOptions.map((cat) => (
                    <option
                      key={cat.categoryId}
                      value={cat.categoryId}
                      translate="no"
                      className="notranslate"
                    >
                      {resolveCategoryLabel(cat.categoryId, cat.rawName, nativeLanguage)}
                    </option>
                  ))}
                </select>
              </div>
            ) : null}
          </div>

          {heatmapLoading ? (
            <p role="status" aria-live="polite" className="text-[11px] text-[var(--ls-muted)]">
              {t('newGrievance.mapLayers.heatmap.loading')}
            </p>
          ) : heatmapData ? (
            <div className="space-y-1 text-[11px] text-[var(--ls-muted)]">
              <p>
                {t('newGrievance.mapLayers.heatmap.thresholdNote', {
                  threshold: heatmapData.min_cell_threshold,
                })}
              </p>
              {heatmapData.cells.length === 0 ? (
                <p role="status" className="text-[var(--ls-ink)]">
                  {t('newGrievance.mapLayers.heatmap.emptyState', {
                    threshold: heatmapData.min_cell_threshold,
                  })}
                </p>
              ) : null}
              {heatmapData.suppressed_records > 0 ? (
                <p>
                  {t('newGrievance.mapLayers.heatmap.suppressedNote', {
                    suppressed: heatmapData.suppressed_records,
                  })}
                </p>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
