import type { RadiusPresetMetres } from '../../types/citizen'
import type { Coordinates } from './location-types'

/**
 * Spatial radius formatting and preset validation adapted from FixMyStreet
 * `/around` and Sahana Eden `GIS.get_bounds_from_radius` distance workflows.
 */
export const DEFAULT_RADIUS_METRES: RadiusPresetMetres = 1000

export function isValidSearchCenter(coords: Coordinates | null | undefined): coords is Coordinates {
  if (!coords) return false
  return (
    Number.isFinite(coords.lat) &&
    Number.isFinite(coords.lng) &&
    coords.lat >= -90 &&
    coords.lat <= 90 &&
    coords.lng >= -180 &&
    coords.lng <= 180
  )
}

export function formatRadiusPresetLabel(
  radiusMetres: RadiusPresetMetres,
  units: { metresUnit: string; kmUnit: string },
): string {
  if (radiusMetres >= 1000) {
    const km = radiusMetres / 1000
    return `${km} ${units.kmUnit}`
  }
  return `${radiusMetres} ${units.metresUnit}`
}

export function formatDistanceValue(
  distanceMetres: number,
  units: { metresUnit: string; kmUnit: string },
): string {
  if (!Number.isFinite(distanceMetres) || distanceMetres < 0) {
    return `0 ${units.metresUnit}`
  }
  if (distanceMetres < 1000) {
    return `${Math.round(distanceMetres)} ${units.metresUnit}`
  }
  return `${(distanceMetres / 1000).toFixed(2)} ${units.kmUnit}`
}
