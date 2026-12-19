import React from 'react'
import {
  NavIconActivity,
  NavIconBuilding,
  NavIconShieldCheck,
  NavIconUsers,
} from '../../components/NavIcons'
import type { WorkspaceNavItem } from '../../components/WorkspaceShell'

export function getAdminNavItems(activePath: string): WorkspaceNavItem[] {
  const isPeople =
    activePath.startsWith('/admin/people') || activePath.startsWith('/admin/settings')
  const isDepartments =
    activePath.startsWith('/admin/departments') || activePath.startsWith('/admin/ai-employees')
  const isGovernance = activePath.startsWith('/admin/governance')
  const isOperations =
    !isPeople &&
    !isDepartments &&
    !isGovernance &&
    (activePath === '/admin' ||
      activePath === '/admin/' ||
      activePath.startsWith('/admin/operations'))

  return [
    {
      id: 'people',
      label: 'People',
      href: '/admin/people',
      active: isPeople,
      icon: React.createElement(NavIconUsers),
    },
    {
      id: 'departments',
      label: 'Departments',
      href: '/admin/departments',
      active: isDepartments,
      icon: React.createElement(NavIconBuilding),
    },
    {
      id: 'operations',
      label: 'Operations',
      href: '/admin/operations',
      active: isOperations,
      icon: React.createElement(NavIconActivity),
    },
    {
      id: 'governance',
      label: 'Governance',
      href: '/admin/governance',
      active: isGovernance,
      icon: React.createElement(NavIconShieldCheck),
    },
  ]
}
