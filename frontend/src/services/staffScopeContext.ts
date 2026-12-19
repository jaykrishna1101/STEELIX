import { createContext, useContext } from 'react'
import type { OfficerContextResponse, StaffRole } from '../features/officer-dashboard/types'
import type { StaffScopeDepartment } from '../types/officer'

export interface StaffScopeValue {
  actorUserId: string
  primaryRole: StaffRole
  isSupervisor: boolean
  isAdmin: boolean
  assignments: OfficerContextResponse['assignments']
  permittedDepartments: StaffScopeDepartment[]
}

const DEFAULT_STAFF_SCOPE: StaffScopeValue = {
  actorUserId: '',
  primaryRole: 'officer',
  isSupervisor: false,
  isAdmin: false,
  assignments: [],
  permittedDepartments: [],
}

export const StaffScopeContext = createContext<StaffScopeValue | null>(null)

export function useStaffScope(): StaffScopeValue {
  return useContext(StaffScopeContext) ?? DEFAULT_STAFF_SCOPE
}
