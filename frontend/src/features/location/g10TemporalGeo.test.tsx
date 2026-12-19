import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { TemporalGeoViewPanel } from '../../components/TemporalGeoViewPanel'
import { LocaleProvider } from '../../i18n/LocaleContext'

const { mockFetchTemporalGeoViews } = vi.hoisted(() => ({
  mockFetchTemporalGeoViews: vi.fn(),
}))

vi.mock('../../services/loksunoApi', () => ({
  fetchTemporalGeoViews: mockFetchTemporalGeoViews,
}))

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="leaflet-map">{children}</div>
  ),
  TileLayer: () => <div data-testid="leaflet-tile-layer" />,
  GeoJSON: ({
    data,
    children,
  }: {
    data: { type?: string }
    children?: React.ReactNode
  }) => (
    <div data-testid="leaflet-geojson" data-geom-type={data?.type ?? 'unknown'}>
      {children}
    </div>
  ),
  Popup: ({ children }: { children?: React.ReactNode }) => (
    <div data-testid="leaflet-popup">{children}</div>
  ),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

const JUR_NANDED = '44444444-4444-4444-8444-444444444444'
const JUR_KINWAT = '55555555-5555-4555-8555-555555555555'

const POLY = {
  type: 'MultiPolygon',
  coordinates: [
    [
      [
        [77.2, 19.1],
        [77.3, 19.1],
        [77.3, 19.2],
        [77.2, 19.2],
        [77.2, 19.1],
      ],
    ],
  ],
}

describe('G10 Time-based Geographic Views', () => {
  it('renders temporal choropleth, period navigation, comparison summary, missing boundary notice, legend, and passes axe', async () => {
    mockFetchTemporalGeoViews.mockResolvedValue({
      grain: 'monthly',
      data_source: 'LIVE_OPERATIONAL',
      date_from: '2026-10-01',
      date_to: '2026-11-30',
      department_id: null,
      jurisdiction_id: null,
      active_period: '2026-11-01',
      compare_period: '2026-10-01',
      periods: [
        {
          period_start: '2026-10-01',
          period_label: 'Oct 2026',
          total_count: 15,
          suppressed: false,
          jurisdiction_count: 2,
        },
        {
          period_start: '2026-11-01',
          period_label: 'Nov 2026',
          total_count: 18,
          suppressed: false,
          jurisdiction_count: 1,
        },
      ],
      jurisdiction_aggregates: [
        {
          period_start: '2026-10-01',
          jurisdiction_id: JUR_NANDED,
          jurisdiction_code: 'MH-NANDED-01',
          jurisdiction_name: 'Nanded',
          jurisdiction_level: 'TALUKA',
          count: 12,
          suppressed: false,
          intensity: 0.667,
          boundary_available: true,
          geometry: POLY,
        },
        {
          period_start: '2026-11-01',
          jurisdiction_id: JUR_NANDED,
          jurisdiction_code: 'MH-NANDED-01',
          jurisdiction_name: 'Nanded',
          jurisdiction_level: 'TALUKA',
          count: 18,
          suppressed: false,
          intensity: 1.0,
          boundary_available: true,
          geometry: POLY,
        },
      ],
      missing_boundary_jurisdictions: [
        {
          jurisdiction_id: JUR_KINWAT,
          jurisdiction_code: 'MH-KINWAT-02',
          jurisdiction_name: 'Kinwat',
          jurisdiction_level: 'TALUKA',
          reason: 'MISSING_BOUNDARY_GEOMETRY',
        },
      ],
      comparison_summary: {
        active_period: '2026-11-01',
        compare_period: '2026-10-01',
        active_total: 18,
        compare_total: 15,
        delta: 3,
        suppressed: false,
      },
      legend: [
        {
          id: 'high',
          label: 'High volume',
          color: '#1e3a8a',
          min_intensity: 0.67,
          max_intensity: 1.0,
        },
      ],
      source_provenance: {
        data_source: 'LIVE_OPERATIONAL',
        source_label: 'Live Operational Grievances (app.grievances)',
        is_synthetic: false,
        timezone: 'Asia/Kolkata',
        aggregation_level: 'jurisdiction',
        k_suppression_threshold: 5,
        boundary_disclaimer: 'Reference boundaries only.',
      },
    })

    const { container } = render(
      <LocaleProvider>
        <TemporalGeoViewPanel />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('leaflet-geojson')).toHaveAttribute('data-geom-type', 'MultiPolygon')
    })

    expect(screen.getByText(/Comparison: 18 vs 15 \(delta: 3\)/i)).toBeInTheDocument()
    expect(screen.getByText(/Kinwat \(MH-KINWAT-02\)/i)).toBeInTheDocument()
    expect(screen.getByText(/High volume/i)).toBeInTheDocument()

    // Navigate to previous period
    fireEvent.click(screen.getByRole('button', { name: /Previous period/i }))
    await waitFor(() => {
      expect(mockFetchTemporalGeoViews).toHaveBeenCalledWith(
        expect.objectContaining({ activePeriod: '2026-10-01' }),
      )
    })

    const results = await axe.run(container)
    expect(results.violations).toHaveLength(0)
  })

  it('handles empty state and API error state cleanly', async () => {
    mockFetchTemporalGeoViews.mockRejectedValueOnce(new Error('Network error'))

    render(
      <LocaleProvider>
        <TemporalGeoViewPanel />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(
        screen.getByText(/Unable to load time-based geographic aggregates/i),
      ).toBeInTheDocument()
    })

    mockFetchTemporalGeoViews.mockResolvedValueOnce({
      grain: 'daily',
      data_source: 'SYNTHETIC_DEMO',
      date_from: '2026-11-01',
      date_to: '2026-11-05',
      department_id: null,
      jurisdiction_id: null,
      active_period: null,
      compare_period: null,
      periods: [],
      jurisdiction_aggregates: [],
      missing_boundary_jurisdictions: [],
      comparison_summary: null,
      legend: [],
      source_provenance: {
        data_source: 'SYNTHETIC_DEMO',
        source_label: 'Historical Demo Dataset (app.historical_grievances / SYNTHETIC_DEMO)',
        is_synthetic: true,
        timezone: 'Asia/Kolkata',
        aggregation_level: 'jurisdiction',
        k_suppression_threshold: 5,
        boundary_disclaimer: 'Reference boundaries only.',
      },
    })

    fireEvent.change(screen.getByLabelText(/Time granularity/i), { target: { value: 'daily' } })
    fireEvent.change(screen.getByLabelText(/Data source/i), { target: { value: 'SYNTHETIC_DEMO' } })
    fireEvent.click(screen.getByRole('button', { name: /Apply filters/i }))

    await waitFor(() => {
      expect(
        screen.getByText(/No non-sensitive jurisdiction aggregates found/i),
      ).toBeInTheDocument()
    })
  })
})
