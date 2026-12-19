import type { TranslationKey } from '../../i18n/i18n'
import type { CitizenMapLayersResponse } from '../../types/citizen'

/**
 * Modular GIS layer registry adapted from Sahana Eden's Layer / GISLayerEntityModel
 * catalog pattern (eden/modules/core/gis/layers.py, eden/modules/s3db/gis.py, and
 * eden/static/scripts/S3/s3.gis.js) and FixMyStreet's multi-marker overlay controls
 * (fixmystreet/web/js/map-OpenLayers.js).
 */
export type MapLayerCategory = 'base' | 'citizen_overlay' | 'administrative_overlay'

export type MapLayerId =
  | 'osm_standard'
  | 'current_grievance_pin'
  | 'my_submitted_grievances'
  | 'grievance_clusters'
  | 'grievance_heatmap'
  | 'shared_grievance_heatmap'
  | 'taluka_boundaries'
  | 'department_service_areas'

export interface MapLayerDefinition {
  id: MapLayerId
  category: MapLayerCategory
  nameKey: TranslationKey
  descriptionKey: TranslationKey
  dataSourceKey: TranslationKey
  privacyKey: TranslationKey
  defaultVisible: boolean
  visible: boolean
  available: boolean
  unavailableReasonKey?: TranslationKey
  featureCount?: number
  isBaseLayer?: boolean
}

export const INITIAL_MAP_LAYERS: readonly MapLayerDefinition[] = [
  {
    id: 'osm_standard',
    category: 'base',
    nameKey: 'newGrievance.mapLayers.items.osm_standard.name',
    descriptionKey: 'newGrievance.mapLayers.items.osm_standard.description',
    dataSourceKey: 'newGrievance.mapLayers.sources.osm',
    privacyKey: 'newGrievance.mapLayers.privacy.noPiiTiles',
    defaultVisible: true,
    visible: true,
    available: true,
    isBaseLayer: true,
  },
  {
    id: 'current_grievance_pin',
    category: 'citizen_overlay',
    nameKey: 'newGrievance.mapLayers.items.current_grievance_pin.name',
    descriptionKey: 'newGrievance.mapLayers.items.current_grievance_pin.description',
    dataSourceKey: 'newGrievance.mapLayers.sources.browserGps',
    privacyKey: 'newGrievance.mapLayers.privacy.localUntilSubmit',
    defaultVisible: true,
    visible: true,
    available: true,
  },
  {
    id: 'my_submitted_grievances',
    category: 'citizen_overlay',
    nameKey: 'newGrievance.mapLayers.items.my_submitted_grievances.name',
    descriptionKey: 'newGrievance.mapLayers.items.my_submitted_grievances.description',
    dataSourceKey: 'newGrievance.mapLayers.sources.citizenRecords',
    privacyKey: 'newGrievance.mapLayers.privacy.ownNonSensitiveOnly',
    defaultVisible: false,
    visible: false,
    available: true,
    featureCount: 0,
  },
  {
    id: 'grievance_clusters',
    category: 'citizen_overlay',
    nameKey: 'newGrievance.mapLayers.items.grievance_clusters.name',
    descriptionKey: 'newGrievance.mapLayers.items.grievance_clusters.description',
    dataSourceKey: 'newGrievance.mapLayers.sources.citizenRecords',
    privacyKey: 'newGrievance.mapLayers.privacy.ownNonSensitiveOnly',
    defaultVisible: false,
    visible: false,
    available: true,
    featureCount: 0,
  },
  {
    id: 'grievance_heatmap',
    category: 'citizen_overlay',
    nameKey: 'newGrievance.mapLayers.items.grievance_heatmap.name',
    descriptionKey: 'newGrievance.mapLayers.items.grievance_heatmap.description',
    dataSourceKey: 'newGrievance.mapLayers.sources.serverGridAggregation',
    privacyKey: 'newGrievance.mapLayers.privacy.aggregatedOwnThreshold',
    defaultVisible: false,
    visible: false,
    available: true,
    featureCount: 0,
  },
  {
    id: 'shared_grievance_heatmap',
    category: 'administrative_overlay',
    nameKey: 'newGrievance.mapLayers.items.shared_grievance_heatmap.name',
    descriptionKey: 'newGrievance.mapLayers.items.shared_grievance_heatmap.description',
    dataSourceKey: 'newGrievance.mapLayers.sources.sharedPolicyPending',
    privacyKey: 'newGrievance.mapLayers.privacy.crossCitizenRestricted',
    defaultVisible: false,
    visible: false,
    available: false,
    unavailableReasonKey: 'newGrievance.mapLayers.unavailable.crossCitizenNotAuthorised',
    featureCount: 0,
  },
  {
    id: 'taluka_boundaries',
    category: 'administrative_overlay',
    nameKey: 'newGrievance.mapLayers.items.taluka_boundaries.name',
    descriptionKey: 'newGrievance.mapLayers.items.taluka_boundaries.description',
    dataSourceKey: 'newGrievance.mapLayers.sources.jurisdictionsDb',
    privacyKey: 'newGrievance.mapLayers.privacy.publicBoundaryOnly',
    defaultVisible: false,
    visible: false,
    available: false,
    unavailableReasonKey: 'newGrievance.mapLayers.unavailable.noVerifiedBoundaryGeometry',
    featureCount: 0,
  },
  {
    id: 'department_service_areas',
    category: 'administrative_overlay',
    nameKey: 'newGrievance.mapLayers.items.department_service_areas.name',
    descriptionKey: 'newGrievance.mapLayers.items.department_service_areas.description',
    dataSourceKey: 'newGrievance.mapLayers.sources.departmentsDb',
    privacyKey: 'newGrievance.mapLayers.privacy.publicBoundaryOnly',
    defaultVisible: false,
    visible: false,
    available: false,
    unavailableReasonKey: 'newGrievance.mapLayers.unavailable.noVerifiedServiceAreaGeometry',
    featureCount: 0,
  },
]

export function createInitialMapLayers(): MapLayerDefinition[] {
  return INITIAL_MAP_LAYERS.map((layer) => ({ ...layer }))
}

/**
 * Toggle visibility for a single overlay layer.
 * Unavailable layers cannot be toggled visible so unverified data is never shown.
 */
export function toggleMapLayerVisibility(
  layers: MapLayerDefinition[],
  layerId: MapLayerId,
): MapLayerDefinition[] {
  return layers.map((layer) => {
    if (layer.id !== layerId) return layer
    if (!layer.available || layer.isBaseLayer) {
      return layer
    }
    return {
      ...layer,
      visible: !layer.visible,
    }
  })
}

const SERVER_UNAVAILABLE_REASON_MAP: Record<string, TranslationKey> = {
  NO_VERIFIED_BOUNDARY_GEOMETRY: 'newGrievance.mapLayers.unavailable.noVerifiedBoundaryGeometry',
  NO_VERIFIED_SERVICE_AREA_GEOMETRY:
    'newGrievance.mapLayers.unavailable.noVerifiedServiceAreaGeometry',
  CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED:
    'newGrievance.mapLayers.unavailable.crossCitizenNotAuthorised',
}

/**
 * Reconcile backend layer availability without resetting active pin state or forcing
 * unavailable layers visible.
 */
export function applyServerLayerAvailability(
  layers: MapLayerDefinition[],
  serverData: CitizenMapLayersResponse,
): MapLayerDefinition[] {
  const byId = new Map(serverData.layers.map((entry) => [entry.id, entry]))

  return layers.map((layer) => {
    if (layer.id === 'osm_standard' || layer.id === 'current_grievance_pin') {
      return layer
    }
    const meta = byId.get(layer.id)
    if (!meta) return layer

    const nextAvailable = meta.available
    const nextReasonKey = meta.unavailable_reason
      ? SERVER_UNAVAILABLE_REASON_MAP[meta.unavailable_reason]
      : undefined

    return {
      ...layer,
      available: nextAvailable,
      visible: nextAvailable ? layer.visible : false,
      unavailableReasonKey: nextAvailable ? undefined : nextReasonKey ?? layer.unavailableReasonKey,
      featureCount: meta.feature_count,
    }
  })
}

export function resetMapLayersToDefault(layers: MapLayerDefinition[]): MapLayerDefinition[] {
  return layers.map((layer) => ({
    ...layer,
    visible: layer.available ? layer.defaultVisible : false,
  }))
}
