import type { Coordinates } from './location-types'

/**
 * Tile layer configuration model adapted from Sahana Eden's GIS layer abstraction
 * (modules/core/gis/layers.py and static/scripts/S3/s3.ui.gis.js) so basemap providers
 * can be swapped cleanly without modifying map UI components.
 */
export interface MapTileProviderConfig {
  id: string
  name: string
  url: string
  attribution: string
  maxZoom: number
  minZoom: number
}

export const OSM_STANDARD_TILE_PROVIDER: MapTileProviderConfig = {
  id: 'osm-standard',
  name: 'OpenStreetMap',
  url:
    (import.meta.env.VITE_MAP_TILE_URL as string | undefined)?.trim() ||
    'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
  attribution:
    (import.meta.env.VITE_MAP_TILE_ATTRIBUTION as string | undefined)?.trim() ||
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  maxZoom: 19,
  minZoom: 9,
}

export const ACTIVE_TILE_PROVIDER: MapTileProviderConfig = OSM_STANDARD_TILE_PROVIDER

export const DEFAULT_MAP_VIEWPORT: {
  fallbackCenter: Coordinates
  fallbackZoom: number
  gpsCaptureZoom: number
} = {
  // Regional map framing fallback only; never persisted as grievance coordinates.
  fallbackCenter: { lat: 21.1458, lng: 79.0882 },
  fallbackZoom: 12,
  gpsCaptureZoom: 16,
}

export const NAGPUR_DISTRICT_BOUNDS = {
  south: 20.55,
  west: 78.25,
  north: 21.75,
  east: 79.75,
} as const

export function isWithinNagpurDistrict(lat: number, lng: number): boolean {
  return (
    Number.isFinite(lat) &&
    Number.isFinite(lng) &&
    lat >= NAGPUR_DISTRICT_BOUNDS.south &&
    lat <= NAGPUR_DISTRICT_BOUNDS.north &&
    lng >= NAGPUR_DISTRICT_BOUNDS.west &&
    lng <= NAGPUR_DISTRICT_BOUNDS.east
  )
}

export const LOW_ACCURACY_THRESHOLD_METRES = 100
export const GEOLOCATION_TIMEOUT_MS = 10_000
