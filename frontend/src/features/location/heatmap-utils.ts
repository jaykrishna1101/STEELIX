import type { TranslationKey } from '../../i18n/i18n'

export interface HeatmapStyleSpec {
  color: string
  fillColor: string
  fillOpacity: number
  tier: 'low' | 'medium' | 'high'
  labelKey: TranslationKey
}

/**
 * Restrained white/navy/blue visual density scale aligned with LokSuno design tokens.
 */
export function getHeatmapCellStyle(intensity: number): HeatmapStyleSpec {
  if (intensity > 0.66) {
    return {
      color: '#0f2942',
      fillColor: '#1e3a8a',
      fillOpacity: 0.62,
      tier: 'high',
      labelKey: 'newGrievance.mapLayers.heatmap.legendHigh',
    }
  }
  if (intensity > 0.33) {
    return {
      color: '#1d4ed8',
      fillColor: '#3b82f6',
      fillOpacity: 0.48,
      tier: 'medium',
      labelKey: 'newGrievance.mapLayers.heatmap.legendMedium',
    }
  }
  return {
    color: '#2563eb',
    fillColor: '#93c5fd',
    fillOpacity: 0.34,
    tier: 'low',
    labelKey: 'newGrievance.mapLayers.heatmap.legendLow',
  }
}

export function gridSizeDegreesToRadiusMetres(gridSizeDeg: number): number {
  const safeDeg = Math.min(Math.max(gridSizeDeg, 0.0025), 0.05)
  return Math.round(safeDeg * 111_320 * 0.48)
}
