import React from 'react'
import {
  NavIconAssistant,
  NavIconHome,
  NavIconList,
  NavIconMapPin,
  NavIconPlusSquare,
  NavIconSettings,
  NavIconUser,
} from '../../components/NavIcons'
import type { WorkspaceNavItem } from '../../components/WorkspaceShell'
import type { PortalRoute } from '../../types/citizen'

export function buildStandaloneCitizenNav(
  activeId: 'assistant' | 'citizen_map' | 'settings',
): {
  navItems: WorkspaceNavItem[]
  extraNavItems: WorkspaceNavItem[]
  userMenuItems: WorkspaceNavItem[]
} {
  return {
    navItems: [
      { id: 'dashboard', label: 'Dashboard', href: '/portal', icon: React.createElement(NavIconHome) },
      {
        id: 'new_grievance',
        label: 'New Grievance',
        href: '/portal?view=new_grievance',
        icon: React.createElement(NavIconPlusSquare),
      },
      {
        id: 'my_grievances',
        label: 'My Grievances',
        href: '/portal?view=my_grievances',
        icon: React.createElement(NavIconList),
      },
    ],
    extraNavItems: [
      {
        id: 'assistant',
        label: 'AI Assistant',
        href: '/portal?view=assistant',
        active: activeId === 'assistant',
        icon: React.createElement(NavIconAssistant),
      },
      {
        id: 'citizen_map',
        label: 'Map View',
        href: '/portal?view=citizen_map',
        active: activeId === 'citizen_map',
        icon: React.createElement(NavIconMapPin),
      },
    ],
    userMenuItems: [
      {
        id: 'profile',
        label: 'Profile',
        href: '/portal?view=profile',
        icon: React.createElement(NavIconUser),
      },
      {
        id: 'settings',
        label: 'Settings',
        href: '/citizen/settings',
        active: activeId === 'settings',
        icon: React.createElement(NavIconSettings),
      },
    ],
  }
}

export function getCitizenPortalIcon(route: PortalRoute | 'assistant' | 'citizen_map' | 'settings') {
  switch (route) {
    case 'dashboard':
      return React.createElement(NavIconHome)
    case 'new_grievance':
      return React.createElement(NavIconPlusSquare)
    case 'my_grievances':
    case 'grievance_detail':
      return React.createElement(NavIconList)
    case 'profile':
      return React.createElement(NavIconUser)
    case 'assistant':
      return React.createElement(NavIconAssistant)
    case 'citizen_map':
      return React.createElement(NavIconMapPin)
    case 'settings':
      return React.createElement(NavIconSettings)
  }
}
