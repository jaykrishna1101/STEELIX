import React, { type ComponentProps, useCallback, useEffect, useMemo, useState } from 'react'
import { DEFAULT_PIN_ICON } from './locationMapHelpers'
import {
  CitizenPinMarker,
  ClusterMarkerItem,
  MapInteractionWatcher,
  MapViewportSync,
  TalukaBoundsFitter,
} from './LocationMapSubcomponents'
import {
  Circle,
  CircleMarker,
  GeoJSON,
  MapContainer,
  Marker,
  Popup,
  TileLayer,
} from 'react-leaflet'
import { getHeatmapCellStyle, gridSizeDegreesToRadiusMetres } from '../features/location/heatmap-utils'
import type { Coordinates } from '../features/location/location-types'
import { ACTIVE_TILE_PROVIDER, DEFAULT_MAP_VIEWPORT, NAGPUR_DISTRICT_BOUNDS } from '../features/location/map-config'
import {
  applyServerLayerAvailability,
  createInitialMapLayers,
  type MapLayerDefinition,
  type MapLayerId,
  resetMapLayersToDefault,
  toggleMapLayerVisibility,
} from '../features/location/map-layers'
import {
  clusterGrievanceMarkers,
  type ViewportBounds,
} from '../features/location/marker-clustering'
import { AreaDrawController, type AreaDrawTool } from '../features/location/AreaDrawController'
import type { AreaValidationErrorCode } from '../features/location/area-selection-utils'
import { formatDistanceValue, formatRadiusPresetLabel } from '../features/location/radius-search-utils'
import {
  defaultServiceAreaAdapter,
  type ServiceAreaAdapter,
} from '../features/location/service-area-adapter'
import { resolveJurisdictionLabel } from '../i18n/controlledCatalog'
import { useLocale } from '../i18n/localeContextState'
import {
  fetchCitizenHeatmap,
  fetchCitizenMapLayers,
  fetchJurisdictionCatalog,
} from '../services/loksunoApi'
import type {
  AreaSearchGrievanceItem,
  AreaShapeKind,
  CategoryMasterItem,
  CitizenHeatmapResponse,
  CitizenMapLayersResponse,
  DepartmentCatalogItem,
  DepartmentServiceAreasResponse,
  GeoJsonPolygonGeometry,
  JurisdictionItem,
  RadiusPresetMetres,
  RadiusSearchGrievanceItem,
} from '../types/citizen'
import { DepartmentServiceAreaPanel } from './DepartmentServiceAreaPanel'
import { MapLayerControl } from './MapLayerControl'

interface LocationMapPickerProps {
  pinCoords: Coordinates
  gpsOrigin: Coordinates | null
  accuracyMetres: number | null
  categories?: CategoryMasterItem[]
  searchRadiusMetres?: RadiusPresetMetres | null
  radiusResultItems?: RadiusSearchGrievanceItem[]
  areaSelectionEnabled?: boolean
  areaDrawTool?: AreaDrawTool
  drawnAreaGeometry?: GeoJsonPolygonGeometry | null
  areaShapeKind?: AreaShapeKind
  areaResultItems?: AreaSearchGrievanceItem[]
  onAreaCommitted?: (
    geometry: GeoJsonPolygonGeometry,
    shapeKind: AreaShapeKind,
    vertexCount: number,
    areaSqKm: number,
  ) => void
  onAreaEdited?: (
    geometry: GeoJsonPolygonGeometry,
    vertexCount: number,
    areaSqKm: number,
  ) => void
  onAreaValidationError?: (reason: AreaValidationErrorCode) => void
  onAreaDrawToolChange?: (tool: AreaDrawTool) => void
  onOpenGrievanceDetail?: (refOrId: string) => void
  serviceAreaAdapter?: ServiceAreaAdapter
  onMovePin: (coords: Coordinates) => void
}

/**
 * Interactive Leaflet + OpenStreetMap pin picker with G5 configurable overlays
 * and G6 dynamic marker clustering + server-aggregated density heatmap.
 */
export const LocationMapPicker: React.FC<LocationMapPickerProps> = ({
  pinCoords,
  gpsOrigin,
  accuracyMetres,
  categories = [],
  searchRadiusMetres = null,
  radiusResultItems = [],
  areaSelectionEnabled = false,
  areaDrawTool = 'idle',
  drawnAreaGeometry = null,
  areaShapeKind = 'polygon',
  areaResultItems = [],
  onAreaCommitted,
  onAreaEdited,
  onAreaValidationError,
  onAreaDrawToolChange,
  onOpenGrievanceDetail,
  serviceAreaAdapter = defaultServiceAreaAdapter,
  onMovePin,
}) => {
  const { t, nativeLanguage } = useLocale()
  const [layers, setLayers] = useState<MapLayerDefinition[]>(() => createInitialMapLayers())
  const [isLayerPanelOpen, setIsLayerPanelOpen] = useState(false)
  const [layerData, setLayerData] = useState<CitizenMapLayersResponse | null>(null)
  const [hasLoadedLayers, setHasLoadedLayers] = useState(false)
  const [layersLoading, setLayersLoading] = useState(false)
  const [layersError, setLayersError] = useState<string | null>(null)

  const [heatmapData, setHeatmapData] = useState<CitizenHeatmapResponse | null>(null)
  const [heatmapLoading, setHeatmapLoading] = useState(false)
  const [heatmapCategoryFilter, setHeatmapCategoryFilter] = useState('')
  const [selectedTalukaCodes, setSelectedTalukaCodes] = useState<string[] | null>(null)
  const [talukaFitNonce, setTalukaFitNonce] = useState(0)

  const [departments, setDepartments] = useState<DepartmentCatalogItem[]>([])
  const [jurisdictions, setJurisdictions] = useState<JurisdictionItem[]>([])
  const [hasLoadedServiceCatalog, setHasLoadedServiceCatalog] = useState(false)
  const [selectedDepartmentId, setSelectedDepartmentId] = useState('')
  const [selectedJurisdictionId, setSelectedJurisdictionId] = useState('')
  const [serviceAreaData, setServiceAreaData] = useState<DepartmentServiceAreasResponse | null>(
    null,
  )
  const [serviceAreaLoading, setServiceAreaLoading] = useState(false)
  const [serviceAreaError, setServiceAreaError] = useState<string | null>(null)

  const [viewportState, setViewportState] = useState<{
    zoom: number
    bounds: ViewportBounds | null
  }>({
    zoom: DEFAULT_MAP_VIEWPORT.gpsCaptureZoom,
    bounds: null,
  })
  const [resetViewportNonce, setResetViewportNonce] = useState(0)

  const handleViewportChange = useCallback((zoom: number, bounds: ViewportBounds | null) => {
    setViewportState((prev) => {
      if (
        prev.zoom === zoom &&
        prev.bounds?.north === bounds?.north &&
        prev.bounds?.south === bounds?.south &&
        prev.bounds?.east === bounds?.east &&
        prev.bounds?.west === bounds?.west
      ) {
        return prev
      }
      return { zoom, bounds }
    })
  }, [])

  const categoryOptions = useMemo(() => {
    const seen = new Set<string>()
    const opts: { categoryId: string; rawName: string }[] = []
    for (const c of categories) {
      if (!seen.has(c.category_id)) {
        seen.add(c.category_id)
        opts.push({ categoryId: c.category_id, rawName: `${c.category_name} — ${c.subcategory}` })
      }
    }
    return opts
  }, [categories])

  const ensureLayersLoaded = async () => {
    if (hasLoadedLayers || layersLoading) return
    setLayersLoading(true)
    setLayersError(null)
    try {
      const response = await fetchCitizenMapLayers()
      setLayerData(response)
      setLayers((prev) => applyServerLayerAvailability(prev, response))
      setHasLoadedLayers(true)
    } catch {
      setLayersError(t('newGrievance.mapLayers.loadError'))
    } finally {
      setLayersLoading(false)
    }
  }

  const getLayer = (id: MapLayerId) => layers.find((layer) => layer.id === id)
  const baseVisible = getLayer('osm_standard')?.visible ?? true
  const currentPinVisible = getLayer('current_grievance_pin')?.visible ?? true
  const myGrievancesVisible =
    Boolean(getLayer('my_submitted_grievances')?.available) &&
    Boolean(getLayer('my_submitted_grievances')?.visible)
  const clustersVisible =
    Boolean(getLayer('grievance_clusters')?.available) &&
    Boolean(getLayer('grievance_clusters')?.visible)
  const heatmapVisible =
    Boolean(getLayer('grievance_heatmap')?.available) &&
    Boolean(getLayer('grievance_heatmap')?.visible)
  const talukaBoundariesVisible =
    Boolean(getLayer('taluka_boundaries')?.available) &&
    Boolean(getLayer('taluka_boundaries')?.visible)
  const deptAreasVisible =
    Boolean(getLayer('department_service_areas')?.available) &&
    Boolean(getLayer('department_service_areas')?.visible)

  useEffect(() => {
    if (!heatmapVisible) {
      return
    }
    let cancelled = false
    const run = async () => {
      try {
        const response = await fetchCitizenHeatmap({
          categoryId: heatmapCategoryFilter || null,
          zoom: viewportState.zoom,
        })
        if (!cancelled) {
          setHeatmapData(response)
        }
      } catch {
        if (!cancelled) {
          setLayersError(t('newGrievance.mapLayers.loadError'))
        }
      } finally {
        if (!cancelled) {
          setHeatmapLoading(false)
        }
      }
    }
    void run()
    return () => {
      cancelled = true
    }
  }, [heatmapVisible, heatmapCategoryFilter, viewportState.zoom, t])

  const ensureServiceCatalogLoaded = async () => {
    if (hasLoadedServiceCatalog) return
    setHasLoadedServiceCatalog(true)
    try {
      const [deptList, jurList] = await Promise.all([
        serviceAreaAdapter.listDepartments(),
        fetchJurisdictionCatalog().catch(() => [] as JurisdictionItem[]),
      ])
      setDepartments(deptList)
      setJurisdictions(jurList)
    } catch {
      // Keep map layers functional even if department catalog is unavailable
    }
  }

  useEffect(() => {
    if (!selectedDepartmentId) {
      return
    }
    let cancelled = false
    const run = async () => {
      try {
        const res = await serviceAreaAdapter.getDepartmentServiceAreas({
          departmentId: selectedDepartmentId,
          jurisdictionId: selectedJurisdictionId || null,
        })
        if (!cancelled) {
          setServiceAreaData(res)
          setServiceAreaError(null)
        }
      } catch {
        if (!cancelled) {
          setServiceAreaData(null)
          setServiceAreaError(t('newGrievance.mapLayers.serviceArea.loadError'))
        }
      } finally {
        if (!cancelled) {
          setServiceAreaLoading(false)
        }
      }
    }
    void run()
    return () => {
      cancelled = true
    }
  }, [selectedDepartmentId, selectedJurisdictionId, serviceAreaAdapter, t])

  const handleTogglePanel = () => {
    const nextOpen = !isLayerPanelOpen
    setIsLayerPanelOpen(nextOpen)
    if (nextOpen && !hasLoadedLayers) {
      void ensureLayersLoaded()
    }
    if (nextOpen && !hasLoadedServiceCatalog) {
      void ensureServiceCatalogLoaded()
    }
  }

  const handleToggleLayer = (layerId: MapLayerId) => {
    if (layerId === 'grievance_heatmap' && !heatmapVisible) {
      setHeatmapLoading(true)
    }
    setLayers((prev) => toggleMapLayerVisibility(prev, layerId))
    if (
      (layerId === 'my_submitted_grievances' ||
        layerId === 'grievance_clusters' ||
        layerId === 'grievance_heatmap' ||
        layerId === 'taluka_boundaries') &&
      !hasLoadedLayers
    ) {
      void ensureLayersLoaded()
    }
  }

  const allTalukaBoundaries = useMemo(
    () => layerData?.taluka_boundaries ?? [],
    [layerData?.taluka_boundaries],
  )

  const activeTalukaCodeSet = useMemo(() => {
    if (selectedTalukaCodes === null) {
      return new Set(allTalukaBoundaries.map((b) => b.code))
    }
    return new Set(selectedTalukaCodes)
  }, [allTalukaBoundaries, selectedTalukaCodes])

  const visibleTalukaBoundaries = useMemo(
    () => allTalukaBoundaries.filter((b) => activeTalukaCodeSet.has(b.code)),
    [allTalukaBoundaries, activeTalukaCodeSet],
  )

  const handleToggleSingleTaluka = (code: string) => {
    setSelectedTalukaCodes((prev) => {
      const current = new Set(prev ?? allTalukaBoundaries.map((b) => b.code))
      if (current.has(code)) {
        current.delete(code)
      } else {
        current.add(code)
      }
      return Array.from(current)
    })
  }

  const handleSelectAllTalukas = () => {
    setSelectedTalukaCodes(allTalukaBoundaries.map((b) => b.code))
  }

  const handleClearAllTalukas = () => {
    setSelectedTalukaCodes([])
  }

  const handleZoomToVisibleTalukas = () => {
    setTalukaFitNonce((prev) => prev + 1)
  }

  const handleHeatmapCategoryChange = (categoryId: string) => {
    setHeatmapCategoryFilter(categoryId)
    if (heatmapVisible) {
      setHeatmapLoading(true)
    }
  }

  const handleResetView = () => {
    setLayers((prev) => resetMapLayersToDefault(prev))
    setHeatmapCategoryFilter('')
    setSelectedTalukaCodes(null)
    setTalukaFitNonce(0)
    setSelectedDepartmentId('')
    setSelectedJurisdictionId('')
    setServiceAreaData(null)
    setServiceAreaError(null)
    setResetViewportNonce((prev) => prev + 1)
  }

  const clusteredFeatures = useMemo(() => {
    if (!clustersVisible) return []
    return clusterGrievanceMarkers(layerData?.my_grievances ?? [], {
      zoom: viewportState.zoom,
      bounds: viewportState.bounds,
    })
  }, [clustersVisible, layerData?.my_grievances, viewportState.zoom, viewportState.bounds])

  const syncCenter = resetViewportNonce > 0 ? pinCoords : gpsOrigin ?? pinCoords

  return (
    <div className="space-y-2.5">
      <MapLayerControl
        layers={layers}
        isOpen={isLayerPanelOpen}
        isLoadingData={layersLoading}
        loadError={layersError}
        heatmapVisible={heatmapVisible}
        heatmapData={heatmapData}
        heatmapLoading={heatmapLoading}
        heatmapCategoryFilter={heatmapCategoryFilter}
        categoryOptions={categoryOptions}
        talukaBoundariesVisible={talukaBoundariesVisible}
        talukaBoundaries={allTalukaBoundaries}
        visibleTalukaCodes={activeTalukaCodeSet}
        onToggleSingleTaluka={handleToggleSingleTaluka}
        onSelectAllTalukas={handleSelectAllTalukas}
        onClearAllTalukas={handleClearAllTalukas}
        onZoomToVisibleTalukas={handleZoomToVisibleTalukas}
        onChangeHeatmapCategory={handleHeatmapCategoryChange}
        onTogglePanel={handleTogglePanel}
        onClosePanel={() => setIsLayerPanelOpen(false)}
        onToggleLayer={handleToggleLayer}
        onResetView={handleResetView}
      />

      {isLayerPanelOpen ? (
        <DepartmentServiceAreaPanel
          departments={departments}
          jurisdictions={jurisdictions}
          selectedDepartmentId={selectedDepartmentId}
          selectedJurisdictionId={selectedJurisdictionId}
          serviceAreaData={serviceAreaData}
          isLoading={serviceAreaLoading}
          error={serviceAreaError}
          onSelectDepartment={(deptId) => {
            setSelectedDepartmentId(deptId)
            setSelectedJurisdictionId('')
            setServiceAreaError(null)
            if (!deptId) {
              setServiceAreaData(null)
              setServiceAreaLoading(false)
            } else {
              setServiceAreaLoading(true)
            }
          }}
          onSelectJurisdiction={(jurId) => {
            setSelectedJurisdictionId(jurId)
            if (selectedDepartmentId) {
              setServiceAreaLoading(true)
              setServiceAreaError(null)
            }
          }}
        />
      ) : null}

      <div
        role="region"
        aria-label={t('newGrievance.mapRegionAriaLabel')}
        className="relative z-0 overflow-hidden rounded-lg border border-slate-300 bg-slate-100"
      >
        <MapContainer
          center={[pinCoords.lat, pinCoords.lng]}
          zoom={searchRadiusMetres || areaSelectionEnabled ? 14 : DEFAULT_MAP_VIEWPORT.gpsCaptureZoom}
          minZoom={ACTIVE_TILE_PROVIDER.minZoom}
          maxBounds={[
            [NAGPUR_DISTRICT_BOUNDS.south, NAGPUR_DISTRICT_BOUNDS.west],
            [NAGPUR_DISTRICT_BOUNDS.north, NAGPUR_DISTRICT_BOUNDS.east],
          ]}
          maxBoundsViscosity={1.0}
          scrollWheelZoom={true}
          className="h-64 w-full sm:h-72"
        >
          {baseVisible ? (
            <TileLayer
              url={ACTIVE_TILE_PROVIDER.url}
              attribution={ACTIVE_TILE_PROVIDER.attribution}
              maxZoom={ACTIVE_TILE_PROVIDER.maxZoom}
              minZoom={ACTIVE_TILE_PROVIDER.minZoom}
            />
          ) : null}

          <MapViewportSync
            center={syncCenter}
            resetNonce={resetViewportNonce}
            searchRadiusMode={Boolean(searchRadiusMetres) || areaSelectionEnabled}
          />
          <TalukaBoundsFitter
            boundaries={visibleTalukaBoundaries}
            fitNonce={talukaFitNonce}
          />
          <MapInteractionWatcher
            disablePinClick={areaSelectionEnabled}
            onSelectPin={onMovePin}
            onViewportChange={handleViewportChange}
          />

          {areaSelectionEnabled &&
          onAreaCommitted &&
          onAreaEdited &&
          onAreaValidationError &&
          onAreaDrawToolChange ? (
            <AreaDrawController
              activeTool={areaDrawTool}
              selectedGeometry={drawnAreaGeometry}
              shapeKind={areaShapeKind}
              onGeometryCommitted={onAreaCommitted}
              onGeometryEdited={onAreaEdited}
              onValidationError={onAreaValidationError}
              onToolChange={onAreaDrawToolChange}
            />
          ) : null}

          {talukaBoundariesVisible &&
          visibleTalukaBoundaries.map((boundary) => {
            const localizedName = resolveJurisdictionLabel(
              { jurisdiction_code: boundary.code, name: boundary.name },
              nativeLanguage,
            )
            return (
              <GeoJSON
                key={`taluka-${boundary.id}-${boundary.code}`}
                data={boundary.geometry as unknown as ComponentProps<typeof GeoJSON>['data']}
                pathOptions={{ color: '#0f2942', weight: 2, fillOpacity: 0.08 }}
              >
                <Popup>
                  <div className="space-y-0.5 text-xs text-slate-900">
                    <div className="font-semibold" translate="no">
                      {localizedName}
                    </div>
                    <div className="text-[11px] text-slate-600">
                      {t('newGrievance.mapLayers.talukaPanel.codeLabel')}:{' '}
                      <span translate="no">{boundary.code}</span>
                    </div>
                  </div>
                </Popup>
              </GeoJSON>
            )
          })}

          {deptAreasVisible &&
          layerData?.department_service_areas.map((area) => (
            <GeoJSON
              key={`dept-${area.id}`}
              data={area.geometry as unknown as ComponentProps<typeof GeoJSON>['data']}
              pathOptions={{ color: '#1d4ed8', weight: 1.5, dashArray: '4 4', fillOpacity: 0.06 }}
            />
          ))}

          {serviceAreaData?.coverage_available &&
          serviceAreaData.features.map((feature) => (
            <GeoJSON
              key={`g9-service-${feature.department_id}-${feature.jurisdiction_id}`}
              data={feature.geometry as unknown as ComponentProps<typeof GeoJSON>['data']}
              pathOptions={{
                color: '#1d4ed8',
                weight: feature.highlighted ? 2.5 : 1.5,
                fillColor: '#2563eb',
                fillOpacity: feature.highlighted ? 0.18 : 0.08,
              }}
            >
              <Popup>
                <div className="space-y-0.5 text-xs text-slate-900">
                  <p className="font-semibold">{feature.department_name}</p>
                  <p>
                    {feature.jurisdiction_name} ({feature.jurisdiction_code})
                  </p>
                  <p className="text-[11px] text-slate-600">{feature.coverage_source}</p>
                </div>
              </Popup>
            </GeoJSON>
          ))}

          {heatmapVisible &&
          heatmapData?.cells.map((cell) => {
            const style = getHeatmapCellStyle(cell.intensity)
            const radiusMetres = gridSizeDegreesToRadiusMetres(heatmapData.grid_size_deg)
            return (
              <Circle
                key={`heat-${cell.cell_lat}-${cell.cell_lng}`}
                center={[cell.cell_lat, cell.cell_lng]}
                radius={radiusMetres}
                pathOptions={{
                  color: style.color,
                  fillColor: style.fillColor,
                  fillOpacity: style.fillOpacity,
                  weight: 1.5,
                }}
              >
                <Popup>
                  <div className="text-xs font-medium text-slate-900">
                    {t('newGrievance.mapLayers.heatmap.cellPopupCount', { count: cell.count })}
                  </div>
                </Popup>
              </Circle>
            )
          })}

          {myGrievancesVisible &&
          !clustersVisible &&
          layerData?.my_grievances.map((item) => (
            <CitizenPinMarker key={`raw-${item.id}`} item={item} prefix="my-grievance" />
          ))}

          {clustersVisible &&
          clusteredFeatures.map((cluster) =>
            cluster.count >= 2 ? (
              <ClusterMarkerItem
                key={cluster.id}
                cluster={cluster}
                ariaLabel={t('newGrievance.mapLayers.clusterAriaLabel', {
                  count: cluster.count,
                })}
              />
            ) : (
              <CitizenPinMarker
                key={cluster.id}
                item={cluster.items[0]}
                prefix="cluster-single"
              />
            ),
          )}

          {searchRadiusMetres && searchRadiusMetres > 0 ? (
            <Circle
              center={[pinCoords.lat, pinCoords.lng]}
              radius={searchRadiusMetres}
              pathOptions={{
                color: '#1d4ed8',
                fillColor: '#3b82f6',
                fillOpacity: 0.09,
                weight: 2,
                dashArray: '6 4',
              }}
            >
              <Popup>
                <div className="text-xs font-medium text-slate-900">
                  {t('myGrievances.radiusSearch.circlePopup', {
                    radius: formatRadiusPresetLabel(searchRadiusMetres, {
                      metresUnit: t('myGrievances.radiusSearch.metresUnit'),
                      kmUnit: t('myGrievances.radiusSearch.kmUnit'),
                    }),
                  })}
                </div>
              </Popup>
            </Circle>
          ) : null}

          {radiusResultItems.map((item) => {
            const distanceText = formatDistanceValue(item.distance_metres, {
              metresUnit: t('myGrievances.radiusSearch.metresUnit'),
              kmUnit: t('myGrievances.radiusSearch.kmUnit'),
            })
            return (
              <CircleMarker
                key={`radius-hit-${item.id}`}
                center={[item.latitude, item.longitude]}
                radius={8}
                pathOptions={{
                  color: '#0f2942',
                  fillColor: '#1d4ed8',
                  fillOpacity: 0.9,
                  weight: 2,
                }}
              >
                <Popup>
                  <div className="space-y-1 text-xs">
                    <div translate="no" className="notranslate font-mono font-semibold text-slate-900">
                      {item.tracking_ref}
                    </div>
                    <div translate="no" className="notranslate font-medium text-slate-800">
                      {item.title}
                    </div>
                    <div className="text-slate-600">
                      {item.category_name} · {item.status_label}
                    </div>
                    <div className="font-medium text-blue-900">
                      {t('myGrievances.radiusSearch.distanceAway', { distance: distanceText })}
                    </div>
                    {onOpenGrievanceDetail ? (
                      <button
                        type="button"
                        onClick={() => onOpenGrievanceDetail(item.tracking_ref)}
                        className="mt-1 rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-800 hover:bg-slate-50"
                      >
                        {t('myGrievances.openDetails')}
                      </button>
                    ) : null}
                  </div>
                </Popup>
              </CircleMarker>
            )
          })}

          {areaResultItems.map((item) => (
            <CircleMarker
              key={`area-hit-${item.id}`}
              center={[item.latitude, item.longitude]}
              radius={8}
              pathOptions={{
                color: '#0f2942',
                fillColor: '#1d4ed8',
                fillOpacity: 0.9,
                weight: 2,
              }}
            >
              <Popup>
                <div className="space-y-1 text-xs">
                  <div translate="no" className="notranslate font-mono font-semibold text-slate-900">
                    {item.tracking_ref}
                  </div>
                  <div translate="no" className="notranslate font-medium text-slate-800">
                    {item.title}
                  </div>
                  <div className="text-slate-600">
                    {item.category_name} · {item.status_label}
                  </div>
                  {onOpenGrievanceDetail ? (
                    <button
                      type="button"
                      onClick={() => onOpenGrievanceDetail(item.tracking_ref)}
                      className="mt-1 rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-800 hover:bg-slate-50"
                    >
                      {t('myGrievances.openDetails')}
                    </button>
                  ) : null}
                </div>
              </Popup>
            </CircleMarker>
          ))}

          {!areaSelectionEnabled &&
          currentPinVisible &&
          gpsOrigin &&
          accuracyMetres !== null &&
          accuracyMetres > 0 ? (
            <Circle
              center={[gpsOrigin.lat, gpsOrigin.lng]}
              radius={accuracyMetres}
              pathOptions={{
                color: '#1d4ed8',
                fillColor: '#3b82f6',
                fillOpacity: 0.12,
                weight: 1.5,
              }}
            />
          ) : null}

          {!areaSelectionEnabled && currentPinVisible ? (
            <Marker
              position={[pinCoords.lat, pinCoords.lng]}
              draggable={true}
              icon={DEFAULT_PIN_ICON}
              eventHandlers={{
                dragend(event) {
                  const marker = event.target as L.Marker
                  const next = marker.getLatLng()
                  onMovePin({ lat: next.lat, lng: next.lng })
                },
              }}
            />
          ) : null}
        </MapContainer>
      </div>
    </div>
  )
}
