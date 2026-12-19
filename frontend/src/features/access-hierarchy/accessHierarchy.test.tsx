import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import { AccessHierarchyMatrix } from './AccessHierarchyMatrix'
import type { RolePermissionMatrixResponse } from './types'

const mockMatrix: RolePermissionMatrixResponse = {
  total_permissions: 12,
  tiers: [
    {
      role: 'citizen',
      tier_level: 1,
      display_title: 'Citizen',
      permissions: [
        {
          permission_code: 'grievance:view_own',
          description: 'View grievances submitted by self',
          category: 'Grievance',
        },
      ],
    },
    {
      role: 'officer',
      tier_level: 2,
      display_title: 'Departmental Officer',
      permissions: [
        {
          permission_code: 'grievance:view_own',
          description: 'View grievances submitted by self',
          category: 'Grievance',
        },
        {
          permission_code: 'grievance:view_dept',
          description: 'View cases assigned within departmental scope',
          category: 'Grievance',
        },
      ],
    },
  ],
}

describe('AccessHierarchyMatrix', () => {
  it('renders fallback when no matrix is provided', () => {
    render(<AccessHierarchyMatrix matrix={null} />)
    expect(screen.getByText(/no permission matrix data loaded/i)).toBeInTheDocument()
  })

  it('renders tier cards, permission capabilities, and evaluator input', () => {
    render(<AccessHierarchyMatrix matrix={mockMatrix} />)

    expect(screen.getByTestId('access-hierarchy-matrix')).toBeInTheDocument()
    expect(screen.getByText(/role-based access hierarchy/i)).toBeInTheDocument()
    expect(screen.getByText('Departmental Officer')).toBeInTheDocument()

    // Switch to Citizen tab
    const citizenTab = screen.getByRole('button', { name: /Citizen/i })
    fireEvent.click(citizenTab)
    expect(screen.getByText(/grievance:view_own/i)).toBeInTheDocument()

    // Permission code evaluator input
    expect(screen.getByLabelText(/permission code/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /check access/i })).toBeInTheDocument()
  })
})
