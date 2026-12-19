import type L from 'leaflet'
import type { AreaShapeKind, GeoJsonPolygonGeometry } from '../../types/citizen'

/**
 * Reusable temporary GeoJSON polygon validation & Geoman extraction helpers.
 * Client checks mirror backend PostGIS safeguards (SRID 4326 [lng, lat] order,
 * ring closure, vertex ceiling, area ceiling, and self-intersection prevention).
 */
export const DEFAULT_MAX_AREA_VERTICES = 100
export const DEFAULT_MAX_AREA_SQ_KM = 250

export type AreaValidationErrorCode =
  | 'INCOMPLETE_POLYGON'
  | 'INVALID_COORDINATES'
  | 'SELF_INTERSECTING'
  | 'ZERO_AREA'
  | 'TOO_MANY_VERTICES'
  | 'AREA_TOO_LARGE'

export type AreaValidationResult =
  | {
      valid: true
      polygon: GeoJsonPolygonGeometry
      vertexCount: number
      areaSqKm: number
    }
  | {
      valid: false
      reason: AreaValidationErrorCode
    }

function orientation(p: [number, number], q: [number, number], r: [number, number]): number {
  const val = (q[1] - p[1]) * (r[0] - q[0]) - (q[0] - p[0]) * (r[1] - q[1])
  if (Math.abs(val) <= 1e-12) return 0
  return val > 0 ? 1 : 2
}

function onSegment(p: [number, number], q: [number, number], r: [number, number]): boolean {
  return (
    Math.min(p[0], r[0]) - 1e-12 <= q[0] &&
    q[0] <= Math.max(p[0], r[0]) + 1e-12 &&
    Math.min(p[1], r[1]) - 1e-12 <= q[1] &&
    q[1] <= Math.max(p[1], r[1]) + 1e-12
  )
}

function segmentsIntersect(
  p1: [number, number],
  q1: [number, number],
  p2: [number, number],
  q2: [number, number],
): boolean {
  const o1 = orientation(p1, q1, p2)
  const o2 = orientation(p1, q1, q2)
  const o3 = orientation(p2, q2, p1)
  const o4 = orientation(p2, q2, q1)

  if (o1 !== o2 && o3 !== o4) return true
  if (o1 === 0 && onSegment(p1, p2, q1)) return true
  if (o2 === 0 && onSegment(p1, q2, q1)) return true
  if (o3 === 0 && onSegment(p2, p1, q2)) return true
  if (o4 === 0 && onSegment(p2, q1, q2)) return true
  return false
}

/** Spherical excess approximation in square km over WGS84 degrees. */
export function computeApproxPolygonAreaSqKm(ring: readonly [number, number][]): number {
  if (ring.length < 4) return 0
  const earthRadiusKm = 6371.0088
  const rad = Math.PI / 180
  let total = 0
  for (let i = 0; i < ring.length - 1; i += 1) {
    const [lon1, lat1] = ring[i]
    const [lon2, lat2] = ring[i + 1]
    total +=
      (lon2 - lon1) *
      rad *
      (2 + Math.sin(lat1 * rad) + Math.sin(lat2 * rad))
  }
  return Math.abs((total * earthRadiusKm * earthRadiusKm) / 2)
}

export function validatePolygonGeoJson(
  candidate: unknown,
  options?: { maxVertices?: number; maxAreaSqKm?: number },
): AreaValidationResult {
  const maxVertices = options?.maxVertices ?? DEFAULT_MAX_AREA_VERTICES
  const maxAreaSqKm = options?.maxAreaSqKm ?? DEFAULT_MAX_AREA_SQ_KM

  if (!candidate || typeof candidate !== 'object') {
    return { valid: false, reason: 'INCOMPLETE_POLYGON' }
  }
  const maybe = candidate as { type?: unknown; coordinates?: unknown }
  if (maybe.type !== 'Polygon' || !Array.isArray(maybe.coordinates) || maybe.coordinates.length !== 1) {
    return { valid: false, reason: 'INCOMPLETE_POLYGON' }
  }
  const rawRing = maybe.coordinates[0]
  if (!Array.isArray(rawRing) || rawRing.length < 4) {
    return { valid: false, reason: 'INCOMPLETE_POLYGON' }
  }
  if (rawRing.length > maxVertices) {
    return { valid: false, reason: 'TOO_MANY_VERTICES' }
  }

  const ring: [number, number][] = []
  for (const pt of rawRing) {
    if (!Array.isArray(pt) || pt.length < 2) {
      return { valid: false, reason: 'INVALID_COORDINATES' }
    }
    const lng = Number(pt[0])
    const lat = Number(pt[1])
    if (
      !Number.isFinite(lng) ||
      !Number.isFinite(lat) ||
      lng < -180 ||
      lng > 180 ||
      lat < -90 ||
      lat > 90
    ) {
      return { valid: false, reason: 'INVALID_COORDINATES' }
    }
    ring.push([Number(lng.toFixed(6)), Number(lat.toFixed(6))])
  }

  const first = ring[0]
  const last = ring[ring.length - 1]
  if (Math.abs(first[0] - last[0]) > 1e-6 || Math.abs(first[1] - last[1]) > 1e-6) {
    ring.push([first[0], first[1]])
  } else {
    ring[ring.length - 1] = [first[0], first[1]]
  }

  const uniqueCount = ring.length - 1
  if (uniqueCount < 3) {
    return { valid: false, reason: 'INCOMPLETE_POLYGON' }
  }

  for (let i = 0; i < uniqueCount; i += 1) {
    const a1 = ring[i]
    const a2 = ring[i + 1]
    for (let j = i + 1; j < uniqueCount; j += 1) {
      if (j === i + 1 || (i === 0 && j === uniqueCount - 1)) continue
      if (segmentsIntersect(a1, a2, ring[j], ring[j + 1])) {
        return { valid: false, reason: 'SELF_INTERSECTING' }
      }
    }
  }

  let planarSignedArea = 0
  for (let i = 0; i < uniqueCount; i += 1) {
    const [x1, y1] = ring[i]
    const [x2, y2] = ring[i + 1]
    planarSignedArea += x1 * y2 - x2 * y1
  }
  if (Math.abs(planarSignedArea) * 0.5 <= 1e-12) {
    return { valid: false, reason: 'ZERO_AREA' }
  }

  const areaSqKm = computeApproxPolygonAreaSqKm(ring)
  if (!Number.isFinite(areaSqKm) || areaSqKm <= 0) {
    return { valid: false, reason: 'ZERO_AREA' }
  }
  if (areaSqKm > maxAreaSqKm) {
    return { valid: false, reason: 'AREA_TOO_LARGE' }
  }

  return {
    valid: true,
    polygon: { type: 'Polygon', coordinates: [ring] },
    vertexCount: uniqueCount,
    areaSqKm: Number(areaSqKm.toFixed(3)),
  }
}

export function extractPolygonFromLeafletLayer(
  layer: L.Layer & { toGeoJSON?: () => { geometry?: unknown } },
  shapeKind: AreaShapeKind,
): { validation: AreaValidationResult; shapeKind: AreaShapeKind } {
  const geo = layer.toGeoJSON?.()
  return {
    validation: validatePolygonGeoJson(geo?.geometry),
    shapeKind,
  }
}
