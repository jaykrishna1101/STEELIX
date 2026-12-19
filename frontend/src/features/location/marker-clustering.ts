import type { MapGrievanceMarkerItem } from '../../types/citizen'

/**
 * Spatial pixel-distance marker clustering ported from Sahana Eden's OpenLayers
 * Cluster strategy configuration (eden/modules/core/gis/layers.py: CLUSTER_DISTANCE,
 * CLUSTER_THRESHOLD and eden/static/scripts/S3/s3.gis.js: recluster on zoom/bounds)
 * combined with FixMyStreet's viewport bounds check (Around.pm).
 *
 * Pure visualisation grouping only: never merges or mutates database grievance IDs.
 */
export const DEFAULT_CLUSTER_DISTANCE_PX = 40
export const DEFAULT_CLUSTER_THRESHOLD = 2
export const MAX_CLUSTER_ZOOM = 17

export interface ViewportBounds {
  north: number
  south: number
  east: number
  west: number
}

export interface GrievanceMarkerCluster {
  id: string
  lat: number
  lng: number
  count: number
  items: MapGrievanceMarkerItem[]
  bounds: [[number, number], [number, number]]
}

interface ProjectedMarker {
  item: MapGrievanceMarkerItem
  px: number
  py: number
}

export function latLngToWebMercatorPixel(
  lat: number,
  lng: number,
  zoom: number,
): { x: number; y: number } {
  const scale = 256 * Math.pow(2, zoom)
  const x = ((lng + 180) / 360) * scale
  const clampedLat = Math.max(-85.05112878, Math.min(85.05112878, lat))
  const sinLat = Math.sin((clampedLat * Math.PI) / 180)
  const y = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale
  return { x, y }
}

export function isWithinViewportBounds(
  lat: number,
  lng: number,
  bounds?: ViewportBounds | null,
): boolean {
  if (!bounds) return true
  const latPad = Math.abs(bounds.north - bounds.south) * 0.1
  const lngPad = Math.abs(bounds.east - bounds.west) * 0.1
  return (
    lat >= bounds.south - latPad &&
    lat <= bounds.north + latPad &&
    lng >= bounds.west - lngPad &&
    lng <= bounds.east + lngPad
  )
}

export function clusterGrievanceMarkers(
  markers: readonly MapGrievanceMarkerItem[],
  options: {
    zoom: number
    bounds?: ViewportBounds | null
    distancePx?: number
    threshold?: number
  },
): GrievanceMarkerCluster[] {
  const zoom = Math.max(0, Math.min(20, options.zoom))
  const distancePx = options.distancePx ?? DEFAULT_CLUSTER_DISTANCE_PX
  const threshold = Math.max(2, options.threshold ?? DEFAULT_CLUSTER_THRESHOLD)

  const visibleMarkers = markers.filter(
    (m) =>
      Number.isFinite(m.latitude) &&
      Number.isFinite(m.longitude) &&
      isWithinViewportBounds(m.latitude, m.longitude, options.bounds),
  )

  if (visibleMarkers.length === 0) {
    return []
  }

  // Expand all markers cleanly at street-level zoom so overlapping pins become individual.
  if (zoom >= MAX_CLUSTER_ZOOM || visibleMarkers.length < threshold) {
    return visibleMarkers.map((item) => ({
      id: `single-${item.id}`,
      lat: item.latitude,
      lng: item.longitude,
      count: 1,
      items: [item],
      bounds: [
        [item.latitude, item.longitude],
        [item.latitude, item.longitude],
      ],
    }))
  }

  const projected: ProjectedMarker[] = visibleMarkers.map((item) => {
    const pt = latLngToWebMercatorPixel(item.latitude, item.longitude, zoom)
    return { item, px: pt.x, py: pt.y }
  })

  const visited = new Array<boolean>(projected.length).fill(false)
  const clusters: GrievanceMarkerCluster[] = []
  const distSqLimit = distancePx * distancePx

  for (let i = 0; i < projected.length; i += 1) {
    if (visited[i]) continue
    visited[i] = true
    const seed = projected[i]
    const group: ProjectedMarker[] = [seed]

    for (let j = i + 1; j < projected.length; j += 1) {
      if (visited[j]) continue
      const candidate = projected[j]
      const dx = seed.px - candidate.px
      const dy = seed.py - candidate.py
      if (dx * dx + dy * dy <= distSqLimit) {
        visited[j] = true
        group.push(candidate)
      }
    }

    if (group.length >= threshold) {
      const items = group.map((g) => g.item)
      let minLat = items[0].latitude
      let maxLat = items[0].latitude
      let minLng = items[0].longitude
      let maxLng = items[0].longitude
      let sumLat = 0
      let sumLng = 0
      for (const item of items) {
        sumLat += item.latitude
        sumLng += item.longitude
        if (item.latitude < minLat) minLat = item.latitude
        if (item.latitude > maxLat) maxLat = item.latitude
        if (item.longitude < minLng) minLng = item.longitude
        if (item.longitude > maxLng) maxLng = item.longitude
      }
      const avgLat = Math.round((sumLat / items.length) * 1_000_000) / 1_000_000
      const avgLng = Math.round((sumLng / items.length) * 1_000_000) / 1_000_000
      clusters.push({
        id: `cluster-${items.map((entry) => entry.id).sort().join('_')}`,
        lat: avgLat,
        lng: avgLng,
        count: items.length,
        items,
        bounds: [
          [minLat, minLng],
          [maxLat, maxLng],
        ],
      })
    } else {
      for (const g of group) {
        clusters.push({
          id: `single-${g.item.id}`,
          lat: g.item.latitude,
          lng: g.item.longitude,
          count: 1,
          items: [g.item],
          bounds: [
            [g.item.latitude, g.item.longitude],
            [g.item.latitude, g.item.longitude],
          ],
        })
      }
    }
  }

  return clusters
}
