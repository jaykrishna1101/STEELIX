import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocationMapPicker } from '../../components/LocationMapPicker'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import type { CategoryMasterItem, MapGrievanceMarkerItem } from '../../types/citizen'
import { getHeatmapCellStyle, gridSizeDegreesToRadiusMetres } from './heatmap-utils'
import { clusterGrievanceMarkers } from './marker-clustering'

const fitBoundsSpy = vi.fn()
let currentZoom = 12
let currentBounds = {
  getNorth: () => 19.3,
  getSouth: () => 19.0,
  getEast: () => 77.5,
  getWest: () => 77.1,
}
let zoomEndHandler: (() => void) | undefined

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children, center }: { children: React.ReactNode; center: [number, number] }) => (
    <div data-testid="leaflet-map-container" data-center={`${center[0]},${center[1]}`}>
      {children}
      <button
        type="button"
        data-testid="simulate-zoom-in"
        onClick={() => {
          currentZoom = 18
          zoomEndHandler?.()
        }}
      >
        SimulateZoomIn
      </button>
      <div className="leaflet-control-attribution">
        <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors
      </div>
    </div>
  ),
  TileLayer: ({ url }: { url: string }) => <div data-testid="leaflet-tile-layer" data-url={url} />,
  Circle: ({
    center,
    radius,
    children,
  }: {
    center: [number, number]
    radius: number
    children?: React.ReactNode
  }) => (
    <div data-testid="leaflet-circle" data-center={`${center[0]},${center[1]}`} data-radius={radius}>
      {children}
    </div>
  ),
  CircleMarker: ({ center, children }: { center: [number, number]; children?: React.ReactNode }) => (
    <div data-testid="leaflet-overlay-marker" data-center={`${center[0]},${center[1]}`}>
      {children}
    </div>
  ),
  GeoJSON: () => <div data-testid="leaflet-geojson" />,
  Popup: ({ children }: { children?: React.ReactNode }) => <div data-testid="leaflet-popup">{children}</div>,
  Marker: ({
    position,
    title,
    eventHandlers,
  }: {
    position: [number, number]
    title?: string
    eventHandlers?: { click?: () => void }
  }) => (
    <button
      type="button"
      data-testid={title ? 'leaflet-cluster-marker' : 'leaflet-selected-marker'}
      aria-label={title}
      data-position={`${position[0]},${position[1]}`}
      onClick={() => eventHandlers?.click?.()}
    >
      {title || 'SelectedPin'}
    </button>
  ),
  useMap: () => ({
    getZoom: () => currentZoom,
    getBounds: () => currentBounds,
    setView: vi.fn(),
    fitBounds: fitBoundsSpy,
  }),
  useMapEvents: (handlers: { zoomend?: () => void }) => {
    zoomEndHandler = handlers.zoomend
    return {
      getZoom: () => currentZoom,
      getBounds: () => currentBounds,
    }
  },
}))

const SAMPLE_MARKERS: MapGrievanceMarkerItem[] = [
  {
    id: 'g-1',
    tracking_ref: 'LS-2026-0001',
    title: 'Pipeline leak A',
    category_id: 'C003',
    category_name: 'Water Supply',
    canonical_status: 'SUBMITTED',
    status_label: 'Submitted',
    latitude: 19.1383,
    longitude: 77.321,
    accuracy_metres: 15,
    created_at: '2026-11-28T10:00:00Z',
  },
  {
    id: 'g-2',
    tracking_ref: 'LS-2026-0002',
    title: 'Pipeline leak B',
    category_id: 'C003',
    category_name: 'Water Supply',
    canonical_status: 'SUBMITTED',
    status_label: 'Submitted',
    latitude: 19.1386,
    longitude: 77.3214,
    accuracy_metres: 18,
    created_at: '2026-11-28T10:05:00Z',
  },
  {
    id: 'g-3',
    tracking_ref: 'LS-2026-0003',
    title: 'Distant streetlight',
    category_id: 'C001',
    category_name: 'Streetlight',
    canonical_status: 'SUBMITTED',
    status_label: 'Submitted',
    latitude: 19.22,
    longitude: 77.42,
    accuracy_metres: 20,
    created_at: '2026-11-28T10:10:00Z',
  },
]

const CATEGORIES: CategoryMasterItem[] = [
  {
    category_id: 'C003',
    category_name: 'Water Supply',
    subcategory: 'Pipeline leakage',
    responsible_department_id: '00000000-0000-4000-8000-000000000010',
    responsible_department_code: 'DEPT-WATER',
    responsible_department_name: 'Water Department',
    sla_days: 3,
    default_priority: 'HIGH',
    sensitive: false,
    identity_hiding: false,
  },
]

function mockAuthSession() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-access-token',
          user: { id: '00000000-0000-4000-8000-000000000201', email: 'citizen@example.org' },
        },
      },
      error: null,
    }),
    signOut: vi.fn().mockResolvedValue({ error: null }),
    onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
    exchangeCodeForSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
  })
}

describe('LokSuno G6 Clustering Engine & Heatmap Visualisation', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    fitBoundsSpy.mockClear()
    currentZoom = 12
    currentBounds = {
      getNorth: () => 19.3,
      getSouth: () => 19.0,
      getEast: () => 77.5,
      getWest: () => 77.1,
    }
    vi.restoreAllMocks()
  })

  it('handles single-marker, multi-marker clustering, zoom expansion, and viewport filtering', () => {
    const empty = clusterGrievanceMarkers([], { zoom: 12 })
    expect(empty).toEqual([])

    const single = clusterGrievanceMarkers([SAMPLE_MARKERS[0]], { zoom: 12 })
    expect(single).toHaveLength(1)
    expect(single[0].count).toBe(1)

    // At zoom 12, g-1 and g-2 cluster together while distant g-3 stays single
    const zoomedOut = clusterGrievanceMarkers(SAMPLE_MARKERS, { zoom: 12 })
    expect(zoomedOut).toHaveLength(2)
    const cluster = zoomedOut.find((c) => c.count === 2)
    expect(cluster?.items.map((i) => i.id)).toEqual(['g-1', 'g-2'])

    // Zooming in to 18 expands all markers individually
    const zoomedIn = clusterGrievanceMarkers(SAMPLE_MARKERS, { zoom: 18 })
    expect(zoomedIn).toHaveLength(3)
    expect(zoomedIn.every((c) => c.count === 1)).toBe(true)

    // Viewport bounds exclude distant marker g-3
    const bounded = clusterGrievanceMarkers(SAMPLE_MARKERS, {
      zoom: 12,
      bounds: { north: 19.16, south: 19.12, east: 77.34, west: 77.3 },
    })
    expect(bounded).toHaveLength(1)
    expect(bounded[0].count).toBe(2)
  })

  it('computes restrained heatmap color tiers and radius bounds', () => {
    expect(getHeatmapCellStyle(0.2).tier).toBe('low')
    expect(getHeatmapCellStyle(0.5).tier).toBe('medium')
    expect(getHeatmapCellStyle(0.9).tier).toBe('high')
    expect(gridSizeDegreesToRadiusMetres(0.005)).toBeGreaterThan(200)
  })

  it('clusters markers on map, expands on zoom, displays heatmap legend & cells, and keeps shared heatmap disabled', async () => {
    mockAuthSession()
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/api/v1/map/layers')) {
        return new Response(
          JSON.stringify({
            layers: [
              { id: 'my_submitted_grievances', available: true, unavailable_reason: null, feature_count: 3 },
              { id: 'grievance_clusters', available: true, unavailable_reason: null, feature_count: 3 },
              { id: 'grievance_heatmap', available: true, unavailable_reason: null, feature_count: 3 },
              {
                id: 'shared_grievance_heatmap',
                available: false,
                unavailable_reason: 'CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED',
                feature_count: 0,
              },
              {
                id: 'taluka_boundaries',
                available: false,
                unavailable_reason: 'NO_VERIFIED_BOUNDARY_GEOMETRY',
                feature_count: 0,
              },
              {
                id: 'department_service_areas',
                available: false,
                unavailable_reason: 'NO_VERIFIED_SERVICE_AREA_GEOMETRY',
                feature_count: 0,
              },
            ],
            my_grievances: SAMPLE_MARKERS,
            taluka_boundaries: [],
            department_service_areas: [],
          }),
          { status: 200 },
        )
      }
      if (url.includes('/api/v1/map/heatmap')) {
        const isFiltered = url.includes('category_id=C003')
        return new Response(
          JSON.stringify(
            isFiltered
              ? {
                  available: true,
                  unavailable_reason: null,
                  scope: 'citizen_own',
                  grid_size_deg: 0.005,
                  min_cell_threshold: 2,
                  total_eligible_records: 1,
                  suppressed_records: 1,
                  max_cell_count: 0,
                  cells: [],
                  shared_heatmap_available: false,
                  shared_heatmap_unavailable_reason: 'CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED',
                }
              : {
                  available: true,
                  unavailable_reason: null,
                  scope: 'citizen_own',
                  grid_size_deg: 0.005,
                  min_cell_threshold: 2,
                  total_eligible_records: 4,
                  suppressed_records: 1,
                  max_cell_count: 3,
                  cells: [{ cell_lat: 19.14, cell_lng: 77.32, count: 3, intensity: 1.0 }],
                  shared_heatmap_available: false,
                  shared_heatmap_unavailable_reason: 'CROSS_CITIZEN_AGGREGATION_NOT_AUTHORISED',
                },
          ),
          { status: 200 },
        )
      }
      return new Response('{}', { status: 404 })
    })

    render(
      <LocaleProvider>
        <LocationMapPicker
          pinCoords={{ lat: 19.1383, lng: 77.321 }}
          gpsOrigin={{ lat: 19.1383, lng: 77.321 }}
          accuracyMetres={24}
          categories={CATEGORIES}
          onMovePin={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Map layers/i }))
    await waitFor(() => {
      expect(screen.getAllByText('3 saved pins').length).toBe(3)
    })

    // Shared public heatmap stays disabled
    const sharedHeatmapCheckbox = screen.getByLabelText(/Shared public heatmap/i) as HTMLInputElement
    expect(sharedHeatmapCheckbox.disabled).toBe(true)

    // Enable clustering -> shows 1 cluster of 2 and 1 single pin
    fireEvent.click(screen.getByLabelText(/Grievance marker clusters/i))
    const clusterMarker = screen.getByTestId('leaflet-cluster-marker')
    expect(clusterMarker.getAttribute('aria-label')).toContain('2 clustered grievances')

    // Clicking cluster zooms in via fitBounds
    fireEvent.click(clusterMarker)
    expect(fitBoundsSpy).toHaveBeenCalledTimes(1)

    // Simulating zoom=18 expands cluster into individual pins
    fireEvent.click(screen.getByTestId('simulate-zoom-in'))
    expect(screen.queryByTestId('leaflet-cluster-marker')).toBeNull()
    expect(screen.getAllByTestId('leaflet-overlay-marker').length).toBe(3)

    // Enable density heatmap -> legend + cells + suppression notice render cleanly
    fireEvent.click(screen.getByLabelText(/Grievance density heatmap/i))
    await waitFor(() => {
      expect(screen.getByText('3 confirmed grievances in this grid cell')).toBeTruthy()
    })
    expect(screen.getByRole('region', { name: 'Density legend' })).toBeTruthy()
    expect(screen.getByText(/1 low-density pin\(s\) suppressed/i)).toBeTruthy()

    // Filtering to sparse category shows empty-state threshold message cleanly
    fireEvent.change(screen.getByLabelText('Filter heatmap category'), {
      target: { value: 'C003' },
    })
    await waitFor(() => {
      expect(screen.getByText(/No density cells meet the minimum privacy threshold/i)).toBeTruthy()
    })

    // Selected pin and OSM attribution remain preserved
    expect(screen.getByTestId('leaflet-selected-marker')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'OpenStreetMap' })).toBeTruthy()
  })
})
