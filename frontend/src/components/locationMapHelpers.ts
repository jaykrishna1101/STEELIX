import L from 'leaflet'
import markerIcon2x from 'leaflet/dist/images/marker-icon-2x.png'
import markerIcon from 'leaflet/dist/images/marker-icon.png'
import markerShadow from 'leaflet/dist/images/marker-shadow.png'
import type { MapBoundaryFeatureItem } from '../types/citizen'

export const DEFAULT_PIN_ICON = L.icon({
  iconUrl: markerIcon,
  iconRetinaUrl: markerIcon2x,
  shadowUrl: markerShadow,
  iconSize: [25, 41],
  iconAnchor: [12, 41],
  shadowSize: [41, 41],
})

export function buildClusterBadgeIcon(count: number): L.DivIcon {
  return L.divIcon({
    className: 'loksuno-cluster-badge',
    html: `<span style="display:flex;align-items:center;justify-content:center;width:32px;height:32px;border-radius:9999px;background:#0f2942;color:#ffffff;border:2px solid #ffffff;box-shadow:0 1px 4px rgba(15,23,42,0.35);font-size:12px;font-weight:700;">${count}</span>`,
    iconSize: [32, 32],
    iconAnchor: [16, 16],
  })
}

function collectCoordsBounds(
  coords: unknown,
  acc: { minLat: number; maxLat: number; minLng: number; maxLng: number },
) {
  if (!Array.isArray(coords) || coords.length === 0) return
  if (typeof coords[0] === 'number' && typeof coords[1] === 'number') {
    const lng = coords[0]
    const lat = coords[1]
    if (Number.isFinite(lat) && Number.isFinite(lng)) {
      acc.minLat = Math.min(acc.minLat, lat)
      acc.maxLat = Math.max(acc.maxLat, lat)
      acc.minLng = Math.min(acc.minLng, lng)
      acc.maxLng = Math.max(acc.maxLng, lng)
    }
    return
  }
  for (const child of coords) {
    collectCoordsBounds(child, acc)
  }
}

export function computeBoundariesBounds(
  boundaries: MapBoundaryFeatureItem[],
): [[number, number], [number, number]] | null {
  const acc = { minLat: Infinity, maxLat: -Infinity, minLng: Infinity, maxLng: -Infinity }
  for (const b of boundaries) {
    collectCoordsBounds(b.geometry?.coordinates, acc)
  }
  if (!Number.isFinite(acc.minLat) || !Number.isFinite(acc.maxLat)) {
    return null
  }
  return [
    [acc.minLat, acc.minLng],
    [acc.maxLat, acc.maxLng],
  ]
}
