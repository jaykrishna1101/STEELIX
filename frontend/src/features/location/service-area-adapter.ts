import { fetchDepartmentsCatalog, fetchDepartmentServiceAreas } from '../../services/loksunoApi'
import type { DepartmentCatalogItem, DepartmentServiceAreasResponse } from '../../types/citizen'

/**
 * Typed service-area provider adapter so future authoritative coverage sources
 * can be connected without rebuilding the map UI.
 */
export interface ServiceAreaAdapter {
  listDepartments: () => Promise<DepartmentCatalogItem[]>
  getDepartmentServiceAreas: (options: {
    departmentId: string
    jurisdictionId?: string | null
  }) => Promise<DepartmentServiceAreasResponse>
}

export const defaultServiceAreaAdapter: ServiceAreaAdapter = {
  listDepartments: fetchDepartmentsCatalog,
  getDepartmentServiceAreas: fetchDepartmentServiceAreas,
}
