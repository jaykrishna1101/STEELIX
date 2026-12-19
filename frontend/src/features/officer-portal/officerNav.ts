import React from 'react'
import {
  NavIconInbox,
  NavIconPerformance,
  NavIconPriority,
  NavIconScorecard,
  NavIconSettings,
  NavIconUser,
  NavIconWorkload,
} from '../../components/NavIcons'
import type { WorkspaceNavItem } from '../../components/WorkspaceShell'

export interface OfficerNavOptions {
  isSupervisor?: boolean
}

export function getOfficerNavItems(
  activePath: string,
  options: OfficerNavOptions = {},
): WorkspaceNavItem[] {
  const isGrievances =
    activePath.startsWith('/officer/grievances') ||
    activePath === '/officer/priority' ||
    activePath === '/officer/sla' ||
    activePath === '/officer/calendar' ||
    activePath.startsWith('/officer/audit')

  const isAi =
    activePath === '/officer/ai' || activePath.startsWith('/officer/ai-capabilities')

  const isInsights =
    activePath.startsWith('/officer/insights') ||
    activePath === '/officer/analytics' ||
    activePath === '/officer/performance' ||
    activePath === '/officer/pivot' ||
    activePath === '/officer/scorecards' ||
    activePath === '/officer/trends' ||
    activePath === '/officer/map' ||
    activePath === '/officer/workload'

  const isTeam =
    activePath.startsWith('/officer/team') || activePath.startsWith('/officer/ai-supervisor')

  const isInbox =
    !isGrievances &&
    !isAi &&
    !isInsights &&
    !isTeam &&
    (activePath === '/officer' ||
      activePath === '/officer/escalations' ||
      activePath === '/officer/corrections')

  const items: WorkspaceNavItem[] = [
    {
      id: 'inbox',
      label: 'Inbox',
      href: '/officer',
      active: isInbox,
      icon: React.createElement(NavIconInbox),
    },
    {
      id: 'grievances',
      label: 'Grievances',
      href: '/officer/grievances',
      active: isGrievances,
      icon: React.createElement(NavIconPriority),
    },
    {
      id: 'ai',
      label: 'AI Companion',
      href: '/officer/ai',
      active: isAi,
      icon: React.createElement(NavIconScorecard),
    },
    {
      id: 'insights',
      label: 'Insights',
      href: '/officer/insights',
      active: isInsights,
      icon: React.createElement(NavIconPerformance),
    },
  ]

  if (options.isSupervisor) {
    items.push({
      id: 'team',
      label: 'Team',
      href: '/officer/team',
      active: isTeam,
      icon: React.createElement(NavIconWorkload),
    })
  }

  return items
}

export function getOfficerUserMenuItems(): WorkspaceNavItem[] {
  return [
    {
      id: 'officer_profile',
      label: 'Profile',
      href: '/officer/settings?section=profile',
      icon: React.createElement(NavIconUser),
    },
    {
      id: 'officer_settings',
      label: 'Settings',
      href: '/officer/settings',
      icon: React.createElement(NavIconSettings),
    },
  ]
}
