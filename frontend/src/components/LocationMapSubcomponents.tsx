import React, { useEffect, useMemo } from 'react'
import { CircleMarker, Marker, Popup, useMap, useMapEvents } from 'react-leaflet'
import type { Coordinates } from '../features/location/location-types'
import { DEFAULT_MAP_VIEWPORT } from '../features/location/map-config'
import type { GrievanceMarkerCluster, ViewportBounds } from '../features/location/marker-clustering'
import type { MapBoundaryFeatureItem, MapGrievanceMarkerItem } from '../types/citizen'
import { buildClusterBadgeIcon, computeBoundariesBounds } from './locationMapHelpers'

export const MapInteractionWatcher: React.FC<{
  disablePinClick?: boolean
  onSelectPin: (coords: Coordinates) => void
  onViewportChange: (zoom: number, bounds: ViewportBounds | null) => void
}> = ({ disablePinClick = false, onSelectPin, onViewportChange }) => {
  const map = useMapEvents({
    click(event) {
      if (disablePinClick) return
      onSelectPin({ lat: event.latlng.lat, lng: event.latlng.lng })
    },
    zoomend() {
      const b = map.getBounds()
      onViewportChange(map.getZoom(), {
        north: b.getNorth(),
        south: b.getSouth(),
        east: b.getEast(),
        west: b.getWest(),
      })
    },
    moveend() {
      const b = map.getBounds()
      onViewportChange(map.getZoom(), {
        north: b.getNorth(),
        south: b.getSouth(),
        east: b.getEast(),
        west: b.getWest(),
      })
    },
  })

  useEffect(() => {
    const b = map.getBounds()
    onViewportChange(map.getZoom(), {
      north: b.getNorth(),
      south: b.getSouth(),
      east: b.getEast(),
      west: b.getWest(),
    })
  }, [map, onViewportChange])

  return null
}

export const MapViewportSync: React.FC<{
  center: Coordinates
  resetNonce: number
  searchRadiusMode?: boolean
}> = ({ center, resetNonce, searchRadiusMode = false }) => {
  const map = useMap()
  useEffect(() => {
    const defaultZoom = searchRadiusMode ? 14 : DEFAULT_MAP_VIEWPORT.gpsCaptureZoom
    const targetZoom =
      resetNonce > 0
        ? defaultZoom
        : searchRadiusMode
          ? map.getZoom() || defaultZoom
          : Math.max(map.getZoom(), DEFAULT_MAP_VIEWPORT.gpsCaptureZoom)
    map.setView([center.lat, center.lng], targetZoom)
  }, [map, center.lat, center.lng, resetNonce, searchRadiusMode])
  return null
}

export const TalukaBoundsFitter: React.FC<{
  boundaries: MapBoundaryFeatureItem[]
  fitNonce: number
}> = ({ boundaries, fitNonce }) => {
  const map = useMap()
  useEffect(() => {
    if (fitNonce <= 0 || boundaries.length === 0) return
    const bounds = computeBoundariesBounds(boundaries)
    if (bounds && typeof map.fitBounds === 'function') {
      map.fitBounds(bounds, { padding: [24, 24] })
    }
  }, [map, boundaries, fitNonce])
  return null
}

export const ClusterMarkerItem: React.FC<{
  cluster: GrievanceMarkerCluster
  ariaLabel: string
}> = ({ cluster, ariaLabel }) => {
  const map = useMap()
  const icon = useMemo(() => buildClusterBadgeIcon(cluster.count), [cluster.count])

  return (
    <Marker
      position={[cluster.lat, cluster.lng]}
      icon={icon}
      title={ariaLabel}
      eventHandlers={{
        click() {
          map.fitBounds(cluster.bounds, {
            padding: [32, 32],
            maxZoom: Math.min(18, map.getZoom() + 2),
          })
        },
      }}
    />
  )
}

export const CitizenPinMarker: React.FC<{ item: MapGrievanceMarkerItem; prefix: string }> = ({
  item,
  prefix,
}) => (
  <CircleMarker
    key={`${prefix}-${item.id}`}
    center={[item.latitude, item.longitude]}
    radius={7}
    pathOptions={{
      color: '#0f2942',
      fillColor: '#475569',
      fillOpacity: 0.85,
      weight: 2,
    }}
  >
    <Popup>
      <div className="space-y-0.5 text-xs">
        <div translate="no" className="notranslate font-mono font-semibold text-slate-900">
          {item.tracking_ref}
        </div>
        <div translate="no" className="notranslate font-medium text-slate-800">
          {item.title}
        </div>
        <div className="text-slate-600">
          {item.category_name} · {item.status_label}
        </div>
      </div>
    </Popup>
  </CircleMarker>
)
