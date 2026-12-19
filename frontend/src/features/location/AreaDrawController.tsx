import '@geoman-io/leaflet-geoman-free'
import L from 'leaflet'
import { useEffect, useRef } from 'react'
import { useMap } from 'react-leaflet'
import type { AreaShapeKind, GeoJsonPolygonGeometry } from '../../types/citizen'
import {
  type AreaValidationErrorCode,
  extractPolygonFromLeafletLayer,
} from './area-selection-utils'

export type AreaDrawTool = 'idle' | 'draw_polygon' | 'draw_rectangle' | 'edit'

interface AreaDrawControllerProps {
  activeTool: AreaDrawTool
  selectedGeometry: GeoJsonPolygonGeometry | null
  shapeKind: AreaShapeKind
  onGeometryCommitted: (
    geometry: GeoJsonPolygonGeometry,
    shapeKind: AreaShapeKind,
    vertexCount: number,
    areaSqKm: number,
  ) => void
  onGeometryEdited: (
    geometry: GeoJsonPolygonGeometry,
    vertexCount: number,
    areaSqKm: number,
  ) => void
  onValidationError: (reason: AreaValidationErrorCode) => void
  onToolChange: (tool: AreaDrawTool) => void
}

const SELECTION_PATH_OPTIONS: L.PathOptions = {
  color: '#1d4ed8',
  fillColor: '#3b82f6',
  fillOpacity: 0.14,
  weight: 2,
}

/**
 * Encapsulates @geoman-io/leaflet-geoman-free drawing & vertex-editing on the shared
 * React-Leaflet MapContainer. Maintains at most one temporary search geometry at a time.
 */
export const AreaDrawController: React.FC<AreaDrawControllerProps> = ({
  activeTool,
  selectedGeometry,
  shapeKind,
  onGeometryCommitted,
  onGeometryEdited,
  onValidationError,
  onToolChange,
}) => {
  const map = useMap()
  const activeLayerRef = useRef<L.Layer | null>(null)
  const latestCallbacks = useRef({
    onGeometryCommitted,
    onGeometryEdited,
    onValidationError,
    onToolChange,
  })
  const latestShapeKindRef = useRef<AreaShapeKind>(shapeKind)

  useEffect(() => {
    latestCallbacks.current = {
      onGeometryCommitted,
      onGeometryEdited,
      onValidationError,
      onToolChange,
    }
    latestShapeKindRef.current = shapeKind
  }, [onGeometryCommitted, onGeometryEdited, onValidationError, onToolChange, shapeKind])

  const attachLayerHandlers = (layer: L.Layer, kind: AreaShapeKind) => {
    layer.on('pm:edit', () => {
      const extracted = extractPolygonFromLeafletLayer(
        layer as L.Layer & { toGeoJSON?: () => { geometry?: unknown } },
        kind,
      )
      if (!extracted.validation.valid) {
        latestCallbacks.current.onValidationError(extracted.validation.reason)
        return
      }
      latestCallbacks.current.onGeometryEdited(
        extracted.validation.polygon,
        extracted.validation.vertexCount,
        extracted.validation.areaSqKm,
      )
    })
  }

  // Subscribe to Geoman creation & self-intersection events on map mount
  useEffect(() => {
    const pmMap = (map as L.Map & { pm?: L.PM.PMMap }).pm
    if (!pmMap) return

    pmMap.setGlobalOptions({ allowSelfIntersection: false })

    const handleCreate: L.PM.CreateEventHandler = (event) => {
      const layer = event.layer as L.Polygon | L.Rectangle
      const createdKind: AreaShapeKind =
        event.shape === 'Rectangle' ? 'rectangle' : 'polygon'

      const extracted = extractPolygonFromLeafletLayer(layer, createdKind)
      if (!extracted.validation.valid) {
        if (map.hasLayer(layer)) {
          map.removeLayer(layer)
        }
        pmMap.disableDraw()
        latestCallbacks.current.onValidationError(extracted.validation.reason)
        latestCallbacks.current.onToolChange('idle')
        return
      }

      if (activeLayerRef.current && activeLayerRef.current !== layer && map.hasLayer(activeLayerRef.current)) {
        map.removeLayer(activeLayerRef.current)
      }
      if (typeof layer.setStyle === 'function') {
        layer.setStyle(SELECTION_PATH_OPTIONS)
      }
      activeLayerRef.current = layer
      attachLayerHandlers(layer, createdKind)

      pmMap.disableDraw()
      latestCallbacks.current.onGeometryCommitted(
        extracted.validation.polygon,
        createdKind,
        extracted.validation.vertexCount,
        extracted.validation.areaSqKm,
      )
      latestCallbacks.current.onToolChange('idle')
    }

    const handleIntersect = () => {
      latestCallbacks.current.onValidationError('SELF_INTERSECTING')
    }

    map.on('pm:create', handleCreate)
    map.on('pm:intersect', handleIntersect)

    return () => {
      map.off('pm:create', handleCreate)
      map.off('pm:intersect', handleIntersect)
      pmMap.disableDraw()
      pmMap.disableGlobalEditMode()
      if (activeLayerRef.current && map.hasLayer(activeLayerRef.current)) {
        map.removeLayer(activeLayerRef.current)
      }
      activeLayerRef.current = null
    }
  }, [map])

  // Clear or restore active temporary polygon when selectedGeometry toggles cleanly
  useEffect(() => {
    if (!selectedGeometry) {
      if (activeLayerRef.current && map.hasLayer(activeLayerRef.current)) {
        map.removeLayer(activeLayerRef.current)
      }
      activeLayerRef.current = null
      return
    }
    if (
      !activeLayerRef.current &&
      typeof L.geoJSON === 'function' &&
      typeof (map as L.Map & { addLayer?: unknown }).addLayer === 'function'
    ) {
      const group = L.geoJSON(selectedGeometry, {
        style: () => SELECTION_PATH_OPTIONS,
      })
      const children = group.getLayers()
      if (children.length > 0) {
        const layer = children[0]
        layer.addTo(map)
        activeLayerRef.current = layer
        attachLayerHandlers(layer, latestShapeKindRef.current)
      }
    }
  }, [map, selectedGeometry])

  // Synchronize active Geoman drawing / edit mode
  useEffect(() => {
    const pmMap = (map as L.Map & { pm?: L.PM.PMMap }).pm
    if (!pmMap) return

    pmMap.disableDraw()
    const layerWithPm = activeLayerRef.current as (L.Layer & { pm?: L.PM.PMLayer }) | null
    layerWithPm?.pm?.disable?.()
    pmMap.disableGlobalEditMode()

    if (activeTool === 'draw_polygon') {
      pmMap.enableDraw('Polygon', {
        allowSelfIntersection: false,
        templineStyle: { color: '#1d4ed8', weight: 2 },
        hintlineStyle: { color: '#1d4ed8', dashArray: [5, 5] },
        pathOptions: SELECTION_PATH_OPTIONS,
      })
    } else if (activeTool === 'draw_rectangle') {
      pmMap.enableDraw('Rectangle', {
        allowSelfIntersection: false,
        pathOptions: SELECTION_PATH_OPTIONS,
      })
    } else if (activeTool === 'edit' && layerWithPm?.pm) {
      layerWithPm.pm.enable({
        allowSelfIntersection: false,
      })
    }
  }, [map, activeTool])

  return null
}
