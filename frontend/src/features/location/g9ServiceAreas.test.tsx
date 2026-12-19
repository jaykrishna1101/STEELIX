import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocationMapPicker } from '../../components/LocationMapPicker'
import { LocaleProvider } from '../../i18n/LocaleContext'
import type { ServiceAreaAdapter } from './service-area-adapter'

const { mockFetchCitizenMapLayers, mockFetchCitizenHeatmap, mockFetchJurisdictionCatalog } =
  vi.hoisted(() => ({
    mockFetchCitizenMapLayers: vi.fn(),
    mockFetchCitizenHeatmap: vi.fn(),
    mockFetchJurisdictionCatalog: vi.fn(),
  }))

vi.mock('../../services/loksunoApi', () => ({
  fetchCitizenMapLayers: mockFetchCitizenMapLayers,
  fetchCitizenHeatmap: mockFetchCitizenHeatmap,
  fetchJurisdictionCatalog: mockFetchJurisdictionCatalog,
  fetchDepartmentsCatalog: vi.fn(),
  fetchDepartmentServiceAreas: vi.fn(),
}))

vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="leaflet-map">{children}</div>
  ),
  TileLayer: () => <div data-testid="leaflet-tile-layer" />,
  Marker: ({ children }: { children?: React.ReactNode }) => (
    <div data-testid="leaflet-marker">{children}</div>
  ),
  Circle: ({ children }: { children?: React.ReactNode }) => (
    <div data-testid="leaflet-circle">{children}</div>
  ),
  CircleMarker: ({ children }: { children?: React.ReactNode }) => (
    <div data-testid="leaflet-circle-marker">{children}</div>
  ),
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
  useMap: () => ({
    setView: vi.fn(),
    getZoom: () => 14,
    getBounds: () => ({
      getNorth: () => 19.2,
      getSouth: () => 19.1,
      getEast: () => 77.4,
      getWest: () => 77.2,
    }),
  }),
  useMapEvents: () => ({
    getZoom: () => 14,
    getBounds: () => ({
      getNorth: () => 19.2,
      getSouth: () => 19.1,
      getEast: () => 77.4,
      getWest: () => 77.2,
    }),
  }),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

const DEPT_WATER = '22222222-2222-4222-8222-222222222222'
const DEPT_ROADS = '33333333-3333-4333-8333-333333333333'
const JUR_NANDED = '44444444-4444-4444-8444-444444444444'

function setupBaseMocks() {
  mockFetchCitizenMapLayers.mockResolvedValue({
    layers: [
      { id: 'my_submitted_grievances', available: true, unavailable_reason: null, feature_count: 0 },
      { id: 'grievance_clusters', available: true, unavailable_reason: null, feature_count: 0 },
      { id: 'grievance_heatmap', available: true, unavailable_reason: null, feature_count: 0 },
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
    my_grievances: [],
    taluka_boundaries: [],
    department_service_areas: [],
  })
  mockFetchJurisdictionCatalog.mockResolvedValue([
    {
      id: JUR_NANDED,
      jurisdiction_code: 'MH-NANDED-01',
      name: 'Nanded',
      jurisdiction_level: 'TALUKA',
    },
  ])
}

describe('G9 Department Service-Area Visualisation', () => {
  it('renders verified coverage polygons, provenance, legend, and passes axe audit', async () => {
    setupBaseMocks()

    const adapter: ServiceAreaAdapter = {
      listDepartments: vi.fn().mockResolvedValue([
        {
          id: DEPT_WATER,
          source_department_id: 'DEPT-WATER',
          department_name: 'Water Supply & Sanitation',
          service_scope: 'Municipal water network',
          jurisdiction_type: 'TALUKA',
        },
      ]),
      getDepartmentServiceAreas: vi.fn().mockResolvedValue({
        department: {
          id: DEPT_WATER,
          source_department_id: 'DEPT-WATER',
          department_name: 'Water Supply & Sanitation',
          service_scope: 'Municipal water network',
          jurisdiction_type: 'TALUKA',
        },
        jurisdiction_id: null,
        coverage_available: true,
        availability_status: 'VERIFIED_AVAILABLE',
        verification_status: 'VERIFIED',
        unavailable_reason: null,
        source_provenance: {
          source_label: 'District Gazetteer GIS Registry',
          is_authoritative: true,
          is_synthetic_uniform_mapping: false,
          osm_reference_only_disclaimer:
            'OSM jurisdiction boundaries are visual reference boundaries only and are not legally authoritative departmental service-area polygons.',
          notes: 'Showing 1 verified service-area polygon(s) for Water Supply & Sanitation.',
        },
        features: [
          {
            id: JUR_NANDED,
            department_id: DEPT_WATER,
            department_name: 'Water Supply & Sanitation',
            jurisdiction_id: JUR_NANDED,
            jurisdiction_code: 'MH-NANDED-01',
            jurisdiction_name: 'Nanded',
            jurisdiction_level: 'TALUKA',
            coverage_source: 'District Gazetteer GIS Registry',
            verification_status: 'VERIFIED',
            verified_at: '2026-11-01T00:00:00Z',
            highlighted: true,
            geometry: {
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
            },
          },
        ],
        legend: [
          {
            id: 'selected_service_area',
            label: 'Verified Department Service Area',
            color: '#1d4ed8',
            style: 'solid',
          },
        ],
      }),
    }

    const { container } = render(
      <LocaleProvider>
        <LocationMapPicker
          pinCoords={{ lat: 19.1383, lng: 77.321 }}
          gpsOrigin={{ lat: 19.1383, lng: 77.321 }}
          accuracyMetres={12}
          serviceAreaAdapter={adapter}
          onMovePin={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Map layers/i }))
    const deptSelect = await screen.findByLabelText(/^Department$/i)
    await waitFor(() => {
      expect(screen.getByRole('option', { name: /Water Supply & Sanitation/i })).toBeInTheDocument()
    })
    fireEvent.change(deptSelect, { target: { value: DEPT_WATER } })

    await waitFor(() => {
      expect(
        screen.getByText(/Coverage provenance: District Gazetteer GIS Registry/i),
      ).toBeInTheDocument()
    })
    expect(screen.getByTestId('leaflet-geojson')).toHaveAttribute('data-geom-type', 'MultiPolygon')
    expect(screen.getByText(/Verified Department Service Area/i)).toBeInTheDocument()

    // Also test jurisdiction filter triggers scoped call
    const jurSelect = screen.getByLabelText(/Jurisdiction filter/i)
    fireEvent.change(jurSelect, { target: { value: JUR_NANDED } })
    await waitFor(() => {
      expect(adapter.getDepartmentServiceAreas).toHaveBeenLastCalledWith({
        departmentId: DEPT_WATER,
        jurisdictionId: JUR_NANDED,
      })
    })

    const results = await axe.run(container)
    expect(results.violations).toHaveLength(0)
  })

  it('shows explicit unavailable state and renders zero polygons for uniform synthetic mappings', async () => {
    setupBaseMocks()

    const adapter: ServiceAreaAdapter = {
      listDepartments: vi.fn().mockResolvedValue([
        {
          id: DEPT_ROADS,
          source_department_id: 'DEPT-ROADS',
          department_name: 'Public Works',
          service_scope: 'Roads',
          jurisdiction_type: 'TALUKA',
        },
      ]),
      getDepartmentServiceAreas: vi.fn().mockResolvedValue({
        department: {
          id: DEPT_ROADS,
          source_department_id: 'DEPT-ROADS',
          department_name: 'Public Works',
          service_scope: 'Roads',
          jurisdiction_type: 'TALUKA',
        },
        jurisdiction_id: null,
        coverage_available: false,
        availability_status: 'UNAVAILABLE_SYNTHETIC_UNIFORM_MAPPING',
        verification_status: 'UNVERIFIED_SYNTHETIC_UNIFORM',
        unavailable_reason: 'SYNTHETIC_UNIFORM_MAPPING_NOT_VERIFIED',
        source_provenance: {
          source_label: 'app.department_jurisdictions (synthetic uniform import)',
          is_authoritative: false,
          is_synthetic_uniform_mapping: true,
          osm_reference_only_disclaimer:
            'OSM jurisdiction boundaries are visual reference boundaries only and are not legally authoritative departmental service-area polygons.',
          notes:
            'All 20 departments are uniformly linked to the same 16 jurisdictions (320 links). Uniform mappings are synthetic and cannot be displayed as verified department-specific service coverage.',
        },
        features: [],
        legend: [
          {
            id: 'unavailable_coverage',
            label: 'Unverified / Unavailable Coverage',
            color: '#64748b',
            style: 'muted',
          },
        ],
      }),
    }

    render(
      <LocaleProvider>
        <LocationMapPicker
          pinCoords={{ lat: 19.1383, lng: 77.321 }}
          gpsOrigin={{ lat: 19.1383, lng: 77.321 }}
          accuracyMetres={12}
          serviceAreaAdapter={adapter}
          onMovePin={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.click(screen.getByRole('button', { name: /Map layers/i }))
    const deptSelect = await screen.findByLabelText(/^Department$/i)
    await waitFor(() => {
      expect(screen.getByRole('option', { name: /Public Works/i })).toBeInTheDocument()
    })
    fireEvent.change(deptSelect, { target: { value: DEPT_ROADS } })

    await waitFor(() => {
      expect(
        screen.getByText(/Verified department service area unavailable/i),
      ).toBeInTheDocument()
    })
    expect(screen.getByText(/Uniform mappings are synthetic/i)).toBeInTheDocument()
    expect(screen.queryByTestId('leaflet-geojson')).not.toBeInTheDocument()
  })
})
