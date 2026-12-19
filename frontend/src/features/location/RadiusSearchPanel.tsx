import React, { useState } from 'react'
import { LocationMapPicker } from '../../components/LocationMapPicker'
import { StatusPill } from '../../components/StatusPill'
import { resolveCategoryLabel } from '../../i18n/controlledCatalog'
import { translateCanonicalStatus } from '../../i18n/i18n'
import { useLocale } from '../../i18n/localeContextState'
import {
  fetchCitizenGrievancesByArea,
  fetchCitizenGrievancesByRadius,
  LokSunoApiError,
} from '../../services/loksunoApi'
import {
  type AreaSearchResponse,
  type AreaShapeKind,
  type CategoryMasterItem,
  type GeoJsonPolygonGeometry,
  RADIUS_SEARCH_PRESETS,
  type RadiusPresetMetres,
  type RadiusSearchResponse,
} from '../../types/citizen'
import type { AreaDrawTool } from './AreaDrawController'
import type { AreaValidationErrorCode } from './area-selection-utils'
import type { Coordinates } from './location-types'
import { DEFAULT_MAP_VIEWPORT } from './map-config'
import {
  DEFAULT_RADIUS_METRES,
  formatDistanceValue,
  formatRadiusPresetLabel,
  isValidSearchCenter,
} from './radius-search-utils'
import { useBrowserGeolocation } from './useBrowserGeolocation'

interface RadiusSearchPanelProps {
  categories: CategoryMasterItem[]
  onOpenDetail: (refOrId: string) => void
}

const SEARCH_PAGE_SIZE = 10

export const RadiusSearchPanel: React.FC<RadiusSearchPanelProps> = ({
  categories,
  onOpenDetail,
}) => {
  const { t, tDynamic, nativeLanguage, formatDate } = useLocale()
  const geolocation = useBrowserGeolocation()

  // Shared map search mode: G8 Radius search or G7 Draw area search
  const [searchMode, setSearchMode] = useState<'radius' | 'area'>('radius')

  // G8 Radius state
  const [centerOverride, setCenterOverride] = useState<Coordinates | null>(null)
  const [radiusMetres, setRadiusMetres] = useState<RadiusPresetMetres>(DEFAULT_RADIUS_METRES)
  const [isSearchingRadius, setIsSearchingRadius] = useState(false)
  const [radiusError, setRadiusError] = useState<string | null>(null)
  const [radiusResult, setRadiusResult] = useState<RadiusSearchResponse | null>(null)

  // G7 Drawn polygon / rectangle state
  const [areaDrawTool, setAreaDrawTool] = useState<AreaDrawTool>('idle')
  const [drawnGeometry, setDrawnGeometry] = useState<GeoJsonPolygonGeometry | null>(null)
  const [drawnShapeKind, setDrawnShapeKind] = useState<AreaShapeKind>('polygon')
  const [drawnMeta, setDrawnMeta] = useState<{ vertices: number; areaSqKm: number } | null>(null)
  const [isSearchingArea, setIsSearchingArea] = useState(false)
  const [areaError, setAreaError] = useState<string | null>(null)
  const [areaResult, setAreaResult] = useState<AreaSearchResponse | null>(null)

  const searchCenter: Coordinates =
    centerOverride ?? geolocation.state.pinCoords ?? DEFAULT_MAP_VIEWPORT.fallbackCenter

  const unitLabels = {
    metresUnit: t('myGrievances.radiusSearch.metresUnit'),
    kmUnit: t('myGrievances.radiusSearch.kmUnit'),
  }
  const activeRadiusLabel = formatRadiusPresetLabel(radiusMetres, unitLabels)

  const executeRadiusSearch = async (targetPage: number, nextRadius = radiusMetres) => {
    if (!isValidSearchCenter(searchCenter)) {
      setRadiusError(t('myGrievances.radiusSearch.invalidCenterError'))
      return
    }
    setIsSearchingRadius(true)
    setRadiusError(null)
    try {
      const response = await fetchCitizenGrievancesByRadius({
        latitude: searchCenter.lat,
        longitude: searchCenter.lng,
        radiusMetres: nextRadius,
        page: targetPage,
        pageSize: SEARCH_PAGE_SIZE,
      })
      setRadiusResult(response)
    } catch (err) {
      setRadiusError(
        err instanceof LokSunoApiError
          ? err.message
          : t('myGrievances.radiusSearch.errorMessage'),
      )
    } finally {
      setIsSearchingRadius(false)
    }
  }

  const executeAreaSearch = async (targetPage: number) => {
    if (!drawnGeometry) {
      setAreaError(t('myGrievances.areaSearch.validation.INCOMPLETE_POLYGON'))
      return
    }
    setAreaDrawTool('idle')
    setIsSearchingArea(true)
    setAreaError(null)
    try {
      const response = await fetchCitizenGrievancesByArea({
        geometry: drawnGeometry,
        shapeKind: drawnShapeKind,
        page: targetPage,
        pageSize: SEARCH_PAGE_SIZE,
      })
      setAreaResult(response)
    } catch (err) {
      setAreaError(
        err instanceof LokSunoApiError
          ? err.message
          : t('myGrievances.areaSearch.errorMessage'),
      )
    } finally {
      setIsSearchingArea(false)
    }
  }

  const handleRadiusReset = () => {
    setCenterOverride(null)
    geolocation.selectManualFallback()
    setRadiusMetres(DEFAULT_RADIUS_METRES)
    setRadiusResult(null)
    setRadiusError(null)
  }

  const handleClearArea = () => {
    setAreaDrawTool('idle')
    setDrawnGeometry(null)
    setDrawnMeta(null)
    setAreaResult(null)
    setAreaError(null)
  }

  const handleModeSwitch = (nextMode: 'radius' | 'area') => {
    setSearchMode(nextMode)
    if (nextMode === 'radius') {
      setAreaDrawTool('idle')
    }
  }

  const handleValidationError = (reason: AreaValidationErrorCode) => {
    setAreaError(t(`myGrievances.areaSearch.validation.${reason}`))
  }

  const radiusTotalPages = radiusResult
    ? Math.max(1, Math.ceil(radiusResult.total_count / radiusResult.page_size))
    : 1
  const areaTotalPages = areaResult
    ? Math.max(1, Math.ceil(areaResult.total_count / areaResult.page_size))
    : 1

  const activeAreaHint =
    areaDrawTool === 'draw_polygon'
      ? t('myGrievances.areaSearch.hintPolygon')
      : areaDrawTool === 'draw_rectangle'
        ? t('myGrievances.areaSearch.hintRectangle')
        : areaDrawTool === 'edit'
          ? t('myGrievances.areaSearch.hintEdit')
          : t('myGrievances.areaSearch.hintIdle')

  return (
    <section
      aria-label={
        searchMode === 'area'
          ? t('myGrievances.areaSearch.heading')
          : t('myGrievances.radiusSearch.heading')
      }
      className="space-y-4 rounded-lg border border-[var(--ls-border)] bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-[var(--ls-ink)]">
            {searchMode === 'area'
              ? t('myGrievances.areaSearch.heading')
              : t('myGrievances.radiusSearch.heading')}
          </h2>
          <p className="text-xs leading-relaxed text-[var(--ls-muted)]">
            {searchMode === 'area'
              ? t('myGrievances.areaSearch.subtitle')
              : t('myGrievances.radiusSearch.subtitle')}
          </p>
        </div>

        <div
          role="group"
          aria-label={t('myGrievances.areaSearch.modeTabsLabel')}
          className="inline-flex rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] p-0.5 text-xs"
        >
          <button
            type="button"
            aria-pressed={searchMode === 'radius'}
            onClick={() => handleModeSwitch('radius')}
            className={`rounded px-3 py-1 font-semibold transition-colors ${
              searchMode === 'radius'
                ? 'bg-[var(--ls-brand-800)] text-white shadow-2xs'
                : 'text-[var(--ls-muted)] hover:text-[var(--ls-ink)]'
            }`}
          >
            {t('myGrievances.areaSearch.modeRadius')}
          </button>
          <button
            type="button"
            aria-pressed={searchMode === 'area'}
            onClick={() => handleModeSwitch('area')}
            className={`rounded px-3 py-1 font-semibold transition-colors ${
              searchMode === 'area'
                ? 'bg-[var(--ls-brand-800)] text-white shadow-2xs'
                : 'text-[var(--ls-muted)] hover:text-[var(--ls-ink)]'
            }`}
          >
            {t('myGrievances.areaSearch.modeArea')}
          </button>
        </div>
      </div>

      {searchMode === 'radius' ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-3.5 py-2.5 text-xs">
            <div className="space-y-0.5">
              <span translate="no" className="notranslate block font-mono font-medium text-[var(--ls-ink)]">
                {t('myGrievances.radiusSearch.centerLabel', {
                  lat: searchCenter.lat.toFixed(6),
                  lng: searchCenter.lng.toFixed(6),
                })}
              </span>
              <span className="block text-[var(--ls-muted)]">
                {t('myGrievances.radiusSearch.centerHint')}
              </span>
            </div>

            <button
              type="button"
              onClick={() => {
                setCenterOverride(null)
                geolocation.openConsentPrompt()
              }}
              className="rounded-md border border-[var(--ls-brand-800)] bg-white px-3 py-1.5 font-medium text-[var(--ls-brand-800)] hover:bg-[var(--ls-brand-100)]"
            >
              {t('myGrievances.radiusSearch.useMyLocation')}
            </button>
          </div>

          {geolocation.state.status === 'consent_prompt' ? (
            <div
              role="region"
              aria-label={t('newGrievance.consentHeading')}
              className="space-y-2.5 rounded-md border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)]/50 p-3.5 text-xs"
            >
              <p className="font-semibold text-[var(--ls-ink)]">{t('newGrievance.consentHeading')}</p>
              <p className="leading-relaxed text-[var(--ls-ink)]">{t('newGrievance.consentBody')}</p>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setCenterOverride(null)
                    geolocation.confirmConsentAndLocate()
                  }}
                  className="rounded-md bg-[var(--ls-brand-800)] px-3.5 py-1.5 font-medium text-white hover:bg-[var(--ls-brand-700)]"
                >
                  {t('newGrievance.allowDetectLocation')}
                </button>
                <button
                  type="button"
                  onClick={() => geolocation.selectManualFallback()}
                  className="rounded-md border border-[var(--ls-border)] bg-white px-3.5 py-1.5 font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
                >
                  {t('newGrievance.cancelUseManual')}
                </button>
              </div>
            </div>
          ) : null}

          {geolocation.state.status === 'locating' ? (
            <p
              role="status"
              aria-live="polite"
              className="rounded-md border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-3.5 py-2 text-xs text-[var(--ls-ink)]"
            >
              {t('newGrievance.locating')}
            </p>
          ) : null}

          {geolocation.state.status === 'error' && geolocation.state.errorCode ? (
            <div
              role="alert"
              className="rounded-md border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-950"
            >
              {t(`newGrievance.errors.${geolocation.state.errorCode}`)}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div
              role="group"
              aria-label={t('myGrievances.radiusSearch.radiusGroupLabel')}
              className="flex flex-wrap items-center gap-1.5"
            >
              <span className="mr-1 text-xs font-medium text-[var(--ls-ink)]">
                {t('myGrievances.radiusSearch.radiusGroupLabel')}
              </span>
              {RADIUS_SEARCH_PRESETS.map((preset) => {
                const active = radiusMetres === preset
                return (
                  <button
                    key={preset}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setRadiusMetres(preset)}
                    className={`rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                      active
                        ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] text-white'
                        : 'border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]'
                    }`}
                  >
                    {formatRadiusPresetLabel(preset, unitLabels)}
                  </button>
                )
              })}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={isSearchingRadius}
                aria-busy={isSearchingRadius}
                onClick={() => void executeRadiusSearch(1)}
                className="rounded-md bg-[var(--ls-brand-800)] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-50"
              >
                {isSearchingRadius
                  ? t('myGrievances.radiusSearch.searchingButton')
                  : t('myGrievances.radiusSearch.searchButton')}
              </button>
              <button
                type="button"
                onClick={handleRadiusReset}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
              >
                {t('myGrievances.radiusSearch.clearResetButton')}
              </button>
            </div>
          </div>
        </>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                aria-pressed={areaDrawTool === 'draw_polygon'}
                onClick={() => {
                  setAreaError(null)
                  setAreaDrawTool((prev) => (prev === 'draw_polygon' ? 'idle' : 'draw_polygon'))
                }}
                className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
                  areaDrawTool === 'draw_polygon'
                    ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] text-white'
                    : 'border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]'
                }`}
              >
                {t('myGrievances.areaSearch.drawPolygon')}
              </button>
              <button
                type="button"
                aria-pressed={areaDrawTool === 'draw_rectangle'}
                onClick={() => {
                  setAreaError(null)
                  setAreaDrawTool((prev) => (prev === 'draw_rectangle' ? 'idle' : 'draw_rectangle'))
                }}
                className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
                  areaDrawTool === 'draw_rectangle'
                    ? 'border-[var(--ls-brand-800)] bg-[var(--ls-brand-800)] text-white'
                    : 'border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]'
                }`}
              >
                {t('myGrievances.areaSearch.drawRectangle')}
              </button>
              <button
                type="button"
                disabled={!drawnGeometry}
                aria-pressed={areaDrawTool === 'edit'}
                onClick={() => {
                  setAreaError(null)
                  setAreaDrawTool((prev) => (prev === 'edit' ? 'idle' : 'edit'))
                }}
                className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-40 ${
                  areaDrawTool === 'edit'
                    ? 'border-slate-900 bg-slate-900 text-white'
                    : 'border-[var(--ls-border)] bg-white text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]'
                }`}
              >
                {areaDrawTool === 'edit'
                  ? t('myGrievances.areaSearch.finishEditing')
                  : t('myGrievances.areaSearch.editSelection')}
              </button>
              <button
                type="button"
                disabled={!drawnGeometry && areaDrawTool === 'idle' && !areaResult}
                onClick={handleClearArea}
                className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] disabled:opacity-40"
              >
                {t('myGrievances.areaSearch.clearSelection')}
              </button>
            </div>

            <button
              type="button"
              disabled={!drawnGeometry || isSearchingArea}
              aria-busy={isSearchingArea}
              onClick={() => void executeAreaSearch(1)}
              className="rounded-md bg-[var(--ls-brand-800)] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[var(--ls-brand-700)] disabled:opacity-50"
            >
              {isSearchingArea
                ? t('myGrievances.areaSearch.searchingArea')
                : t('myGrievances.areaSearch.searchThisArea')}
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)] px-3.5 py-2 text-xs text-[var(--ls-ink)]">
            <span role="status" aria-live="polite">
              {activeAreaHint}
            </span>
            {drawnGeometry && drawnMeta ? (
              <span className="rounded border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)] px-2 py-0.5 font-medium text-[var(--ls-brand-900)]">
                {t('myGrievances.areaSearch.shapeSummary', {
                  shape:
                    drawnShapeKind === 'rectangle'
                      ? t('myGrievances.areaSearch.shapeKindRectangle')
                      : t('myGrievances.areaSearch.shapeKindPolygon'),
                  vertices: drawnMeta.vertices,
                  area: drawnMeta.areaSqKm.toFixed(2),
                })}
              </span>
            ) : null}
          </div>
        </div>
      )}

      <LocationMapPicker
        pinCoords={searchCenter}
        gpsOrigin={geolocation.state.gpsOrigin}
        accuracyMetres={geolocation.state.accuracyMetres}
        categories={categories}
        searchRadiusMetres={searchMode === 'radius' ? radiusMetres : null}
        radiusResultItems={searchMode === 'radius' ? (radiusResult?.items ?? []) : []}
        areaSelectionEnabled={searchMode === 'area'}
        areaDrawTool={searchMode === 'area' ? areaDrawTool : 'idle'}
        drawnAreaGeometry={searchMode === 'area' ? drawnGeometry : null}
        areaShapeKind={drawnShapeKind}
        areaResultItems={searchMode === 'area' ? (areaResult?.items ?? []) : []}
        onAreaCommitted={(geom, kind, vertices, areaSqKm) => {
          setDrawnGeometry(geom)
          setDrawnShapeKind(kind)
          setDrawnMeta({ vertices, areaSqKm })
          setAreaError(null)
          setAreaResult(null)
        }}
        onAreaEdited={(geom, vertices, areaSqKm) => {
          setDrawnGeometry(geom)
          setDrawnMeta({ vertices, areaSqKm })
          setAreaError(null)
        }}
        onAreaValidationError={handleValidationError}
        onAreaDrawToolChange={setAreaDrawTool}
        onOpenGrievanceDetail={onOpenDetail}
        onMovePin={(next) => {
          setCenterOverride(next)
          setRadiusError(null)
        }}
      />

      {searchMode === 'radius' ? (
        <>
          {radiusError ? (
            <div
              role="alert"
              className="rounded-md border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-900"
            >
              {radiusError}
            </div>
          ) : null}

          {isSearchingRadius ? (
            <div
              role="status"
              aria-live="polite"
              aria-label={t('myGrievances.radiusSearch.loading', { radius: activeRadiusLabel })}
              className="space-y-3 rounded-lg border border-[#e5e5e5] bg-white p-4 animate-pulse"
            >
              <div className="h-4 w-48 rounded bg-[#e5e5e5]" />
              <div className="h-3 w-full rounded bg-[#e5e5e5]" />
              <div className="h-3 w-2/3 rounded bg-[#14213d]/15" />
              <span className="sr-only">
                {t('myGrievances.radiusSearch.loading', { radius: activeRadiusLabel })}
              </span>
            </div>
          ) : null}

          {!isSearchingRadius && radiusResult ? (
            <div className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/60 p-4">
              <p role="status" aria-live="polite" className="text-xs font-semibold text-[var(--ls-ink)]">
                {t('myGrievances.radiusSearch.resultsSummary', {
                  count: radiusResult.total_count,
                  radius: formatRadiusPresetLabel(
                    radiusResult.radius_metres as RadiusPresetMetres,
                    unitLabels,
                  ),
                })}
              </p>

              {radiusResult.items.length === 0 ? (
                <div className="rounded-lg border border-[var(--ls-border)] bg-white px-4 py-6 text-center">
                  <p className="text-sm font-medium text-[var(--ls-ink)]">
                    {t('myGrievances.radiusSearch.emptyTitle', {
                      radius: formatRadiusPresetLabel(
                        radiusResult.radius_metres as RadiusPresetMetres,
                        unitLabels,
                      ),
                    })}
                  </p>
                  <p className="mt-1 text-xs text-[var(--ls-muted)]">
                    {t('myGrievances.radiusSearch.emptyDescription')}
                  </p>
                </div>
              ) : (
                <>
                  <ul className="divide-y divide-[var(--ls-border)] rounded-lg border border-[var(--ls-border)] bg-white">
                    {radiusResult.items.map((item) => {
                      const categoryLabel = resolveCategoryLabel(
                        item.category_id,
                        item.category_name,
                        nativeLanguage,
                      )
                      const distanceText = formatDistanceValue(item.distance_metres, unitLabels)
                      return (
                        <li
                          key={item.id}
                          className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
                        >
                          <div className="min-w-0 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                translate="no"
                                className="notranslate font-mono text-xs font-medium text-[var(--ls-ink)]"
                              >
                                {item.tracking_ref}
                              </span>
                              <StatusPill
                                canonicalStatus={item.canonical_status}
                                label={translateCanonicalStatus(
                                  tDynamic,
                                  item.canonical_status,
                                  item.status_label,
                                )}
                              />
                              <span className="rounded border border-[var(--ls-brand-800)]/30 bg-[var(--ls-brand-100)] px-2 py-0.5 text-[11px] font-medium text-[var(--ls-brand-900)]">
                                {t('myGrievances.radiusSearch.distanceAway', {
                                  distance: distanceText,
                                })}
                              </span>
                            </div>
                            <p
                              translate="no"
                              className="notranslate text-sm font-medium text-[var(--ls-ink)]"
                            >
                              {item.title}
                            </p>
                            <p className="text-xs text-[var(--ls-muted)]">
                              <span translate="no" className="notranslate">
                                {categoryLabel}
                              </span>{' '}
                              · {t('myGrievances.submittedOn', { date: formatDate(item.created_at) })}
                            </p>
                          </div>

                          <button
                            type="button"
                            onClick={() => onOpenDetail(item.tracking_ref)}
                            className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
                          >
                            {t('myGrievances.openDetails')}
                          </button>
                        </li>
                      )
                    })}
                  </ul>

                  {radiusResult.total_count > radiusResult.page_size ? (
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
                      <button
                        type="button"
                        disabled={radiusResult.page <= 1}
                        onClick={() => void executeRadiusSearch(radiusResult.page - 1)}
                        className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1 font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] disabled:opacity-40"
                      >
                        {t('myGrievances.radiusSearch.previousPage')}
                      </button>
                      <span className="text-[var(--ls-muted)]">
                        {t('myGrievances.radiusSearch.pageStatus', {
                          page: radiusResult.page,
                          totalPages: radiusTotalPages,
                        })}
                      </span>
                      <button
                        type="button"
                        disabled={!radiusResult.has_more}
                        onClick={() => void executeRadiusSearch(radiusResult.page + 1)}
                        className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1 font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] disabled:opacity-40"
                      >
                        {t('myGrievances.radiusSearch.nextPage')}
                      </button>
                    </div>
                  ) : null}
                </>
              )}
            </div>
          ) : null}
        </>
      ) : (
        <>
          {areaError ? (
            <div
              role="alert"
              className="rounded-md border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-900"
            >
              {areaError}
            </div>
          ) : null}

          {isSearchingArea ? (
            <div
              role="status"
              aria-live="polite"
              aria-label={t('myGrievances.areaSearch.loading')}
              className="space-y-3 rounded-lg border border-[#e5e5e5] bg-white p-4 animate-pulse"
            >
              <div className="h-4 w-48 rounded bg-[#e5e5e5]" />
              <div className="h-3 w-full rounded bg-[#e5e5e5]" />
              <div className="h-3 w-2/3 rounded bg-[#14213d]/15" />
              <span className="sr-only">{t('myGrievances.areaSearch.loading')}</span>
            </div>
          ) : null}

          {!isSearchingArea && areaResult ? (
            <div className="space-y-3 rounded-lg border border-[var(--ls-border)] bg-[var(--ls-surface-paper)]/60 p-4">
              <p role="status" aria-live="polite" className="text-xs font-semibold text-[var(--ls-ink)]">
                {t('myGrievances.areaSearch.resultsSummary', {
                  count: areaResult.total_count,
                })}
              </p>

              {areaResult.items.length === 0 ? (
                <div className="rounded-lg border border-[var(--ls-border)] bg-white px-4 py-6 text-center">
                  <p className="text-sm font-medium text-[var(--ls-ink)]">
                    {t('myGrievances.areaSearch.emptyTitle')}
                  </p>
                  <p className="mt-1 text-xs text-[var(--ls-muted)]">
                    {t('myGrievances.areaSearch.emptyDescription')}
                  </p>
                </div>
              ) : (
                <>
                  <ul className="divide-y divide-[var(--ls-border)] rounded-lg border border-[var(--ls-border)] bg-white">
                    {areaResult.items.map((item) => {
                      const categoryLabel = resolveCategoryLabel(
                        item.category_id,
                        item.category_name,
                        nativeLanguage,
                      )
                      return (
                        <li
                          key={item.id}
                          className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
                        >
                          <div className="min-w-0 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                translate="no"
                                className="notranslate font-mono text-xs font-medium text-[var(--ls-ink)]"
                              >
                                {item.tracking_ref}
                              </span>
                              <StatusPill
                                canonicalStatus={item.canonical_status}
                                label={translateCanonicalStatus(
                                  tDynamic,
                                  item.canonical_status,
                                  item.status_label,
                                )}
                              />
                            </div>
                            <p
                              translate="no"
                              className="notranslate text-sm font-medium text-[var(--ls-ink)]"
                            >
                              {item.title}
                            </p>
                            <p className="text-xs text-[var(--ls-muted)]">
                              <span translate="no" className="notranslate">
                                {categoryLabel}
                              </span>{' '}
                              · {t('myGrievances.submittedOn', { date: formatDate(item.created_at) })}
                            </p>
                          </div>

                          <button
                            type="button"
                            onClick={() => onOpenDetail(item.tracking_ref)}
                            className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)]"
                          >
                            {t('myGrievances.openDetails')}
                          </button>
                        </li>
                      )
                    })}
                  </ul>

                  {areaResult.total_count > areaResult.page_size ? (
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
                      <button
                        type="button"
                        disabled={areaResult.page <= 1}
                        onClick={() => void executeAreaSearch(areaResult.page - 1)}
                        className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1 font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] disabled:opacity-40"
                      >
                        {t('myGrievances.radiusSearch.previousPage')}
                      </button>
                      <span className="text-[var(--ls-muted)]">
                        {t('myGrievances.radiusSearch.pageStatus', {
                          page: areaResult.page,
                          totalPages: areaTotalPages,
                        })}
                      </span>
                      <button
                        type="button"
                        disabled={!areaResult.has_more}
                        onClick={() => void executeAreaSearch(areaResult.page + 1)}
                        className="rounded-md border border-[var(--ls-border)] bg-white px-3 py-1 font-medium text-[var(--ls-ink)] hover:bg-[var(--ls-surface-paper)] disabled:opacity-40"
                      >
                        {t('myGrievances.radiusSearch.nextPage')}
                      </button>
                    </div>
                  ) : null}
                </>
              )}
            </div>
          ) : null}
        </>
      )}
    </section>
  )
}
