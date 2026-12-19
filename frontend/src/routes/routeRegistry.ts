import type { ResolvedPortalRole } from '../services/roleResolution'

export type RoutePortal = 'public' | 'auth' | 'citizen' | 'officer' | 'admin' | 'not_found'

export type CitizenCanonicalView =
  | 'dashboard'
  | 'new_grievance'
  | 'my_grievances'
  | 'grievance_detail'
  | 'assistant'
  | 'citizen_map'
  | 'profile'
  | 'settings'
  | 'setup'

export type OfficerNavKey = 'inbox' | 'grievances' | 'ai' | 'insights' | 'team' | 'settings'

export type OfficerReviewTabKey =
  | 'triage'
  | 'escalations'
  | 'closure_disputes'
  | 'corrections'
  | 'ai_approvals'
  | 'related_incidents'

export type OfficerAnalyticsTabKey =
  | 'performance'
  | 'scorecards'
  | 'trends'
  | 'workload'
  | 'pivot'
  | 'map'

export type OfficerAiTabKey = 'assistant' | 'email_inbox' | 'work_delegation' | 'knowledge'

export type AdminNavKey = 'people' | 'departments' | 'operations' | 'governance' | 'settings'

export type AdminOpsTabKey =
  | 'overview'
  | 'ops_control'
  | 'access_p6'
  | 'retention_p8'
  | 'outbox_i3'
  | 'open311_i1'

export interface ResolvedCitizenLocation {
  view: CitizenCanonicalView
  trackingRef: string | null
  voiceMode: boolean
  settingsSection: string
  citizenViewIntent: boolean
  canonicalPath: string
}

export function splitPathAndQuery(rawUrl: string): { pathname: string; search: string } {
  const withoutHash = rawUrl.split('#')[0] ?? '/'
  const qIndex = withoutHash.indexOf('?')
  if (qIndex === -1) {
    return { pathname: withoutHash || '/', search: '' }
  }
  return {
    pathname: withoutHash.slice(0, qIndex) || '/',
    search: withoutHash.slice(qIndex),
  }
}

export function isAuthCallbackLocation(pathname: string, search: string, hash: string): boolean {
  if (pathname.endsWith('/auth/callback')) {
    return true
  }
  const hasTokenOrCode =
    search.includes('code=') ||
    search.includes('token_hash=') ||
    hash.includes('access_token=') ||
    search.includes('error=') ||
    hash.includes('error=')
  return hasTokenOrCode
}

export function isRecoveryOrInviteCallbackLocation(
  pathname: string,
  search: string,
  hash: string,
): boolean {
  if (pathname.startsWith('/forgot-password') || pathname.startsWith('/reset-password')) {
    return true
  }
  if (!pathname.endsWith('/auth/callback') && pathname !== '/' && pathname !== '') {
    return false
  }
  return (
    search.includes('recovery=1') ||
    search.includes('type=recovery') ||
    hash.includes('type=recovery') ||
    search.includes('type=invite') ||
    hash.includes('type=invite')
  )
}

export function resolveCitizenRoute(pathname: string, search: string): ResolvedCitizenLocation {
  const params = new URLSearchParams(search)
  const rawView = (params.get('view') ?? '').trim().toLowerCase()
  const trackingParam = (params.get('trackingRef') ?? params.get('ref') ?? '').trim()
  const rawSection = (params.get('section') ?? '').trim().toLowerCase()
  const citizenViewIntent = rawView === 'citizen' || params.get('mode') === 'citizen'

  if (pathname.startsWith('/assistant/voice')) {
    return {
      view: 'assistant',
      trackingRef: null,
      voiceMode: true,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: '/portal/assistant/voice',
    }
  }
  if (pathname.startsWith('/assistant') || pathname.startsWith('/portal/assistant/voice') || pathname.startsWith('/portal/assistant')) {
    const voiceMode = pathname.includes('/voice') || params.get('voice') === '1'
    return {
      view: 'assistant',
      trackingRef: null,
      voiceMode,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: voiceMode ? '/portal/assistant/voice' : '/portal/assistant',
    }
  }

  if (pathname.startsWith('/citizen/map') || pathname.startsWith('/portal/map')) {
    return {
      view: 'citizen_map',
      trackingRef: null,
      voiceMode: false,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: '/portal/grievances?view=map',
    }
  }

  if (pathname.startsWith('/citizen/privacy')) {
    return {
      view: 'settings',
      trackingRef: null,
      voiceMode: false,
      settingsSection: 'privacy',
      citizenViewIntent,
      canonicalPath: '/portal/settings?section=privacy',
    }
  }

  if (pathname.startsWith('/citizen/settings')) {
    return {
      view: 'settings',
      trackingRef: null,
      voiceMode: false,
      settingsSection: rawSection || 'notifications',
      citizenViewIntent,
      canonicalPath: `/portal/settings${rawSection ? `?section=${encodeURIComponent(rawSection)}` : ''}`,
    }
  }

  if (pathname.startsWith('/portal/setup')) {
    return {
      view: 'setup',
      trackingRef: null,
      voiceMode: false,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: '/portal/setup',
    }
  }

  if (pathname.startsWith('/portal/settings')) {
    if (rawSection === 'profile') {
      return {
        view: 'profile',
        trackingRef: null,
        voiceMode: false,
        settingsSection: 'profile',
        citizenViewIntent,
        canonicalPath: '/portal/settings?section=profile',
      }
    }
    return {
      view: 'settings',
      trackingRef: null,
      voiceMode: false,
      settingsSection: rawSection || 'notifications',
      citizenViewIntent,
      canonicalPath: rawSection ? `/portal/settings?section=${encodeURIComponent(rawSection)}` : '/portal/settings',
    }
  }

  if (pathname.startsWith('/portal/report')) {
    return {
      view: 'new_grievance',
      trackingRef: null,
      voiceMode: false,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: '/portal/report',
    }
  }

  if (pathname.startsWith('/portal/grievances/')) {
    const rawSegment = pathname.slice('/portal/grievances/'.length).split('/')[0] ?? ''
    let decodedRef: string
    try {
      decodedRef = decodeURIComponent(rawSegment).trim()
    } catch {
      decodedRef = rawSegment.trim()
    }
    if (decodedRef) {
      return {
        view: 'grievance_detail',
        trackingRef: decodedRef,
        voiceMode: false,
        settingsSection: 'profile',
        citizenViewIntent,
        canonicalPath: `/portal/grievances/${encodeURIComponent(decodedRef)}`,
      }
    }
  }

  if (pathname === '/portal/grievances' || pathname.startsWith('/portal/grievances')) {
    if (rawView === 'map' || rawView === 'citizen_map') {
      return {
        view: 'citizen_map',
        trackingRef: null,
        voiceMode: false,
        settingsSection: 'profile',
        citizenViewIntent,
        canonicalPath: '/portal/grievances?view=map',
      }
    }
    if (trackingParam) {
      return {
        view: 'grievance_detail',
        trackingRef: trackingParam,
        voiceMode: false,
        settingsSection: 'profile',
        citizenViewIntent,
        canonicalPath: `/portal/grievances/${encodeURIComponent(trackingParam)}`,
      }
    }
    return {
      view: 'my_grievances',
      trackingRef: null,
      voiceMode: false,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: '/portal/grievances',
    }
  }

  // Legacy query-based routes on `/portal?view=...` or `/?view=...`
  if (trackingParam) {
    return {
      view: 'grievance_detail',
      trackingRef: trackingParam,
      voiceMode: false,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: `/portal/grievances/${encodeURIComponent(trackingParam)}`,
    }
  }
  if (rawView === 'new_grievance') {
    return {
      view: 'new_grievance',
      trackingRef: null,
      voiceMode: false,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: '/portal/report',
    }
  }
  if (rawView === 'my_grievances') {
    return {
      view: 'my_grievances',
      trackingRef: null,
      voiceMode: false,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: '/portal/grievances',
    }
  }
  if (rawView === 'profile') {
    return {
      view: 'profile',
      trackingRef: null,
      voiceMode: false,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: '/portal/settings?section=profile',
    }
  }
  if (rawView === 'assistant') {
    return {
      view: 'assistant',
      trackingRef: null,
      voiceMode: false,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: '/portal/assistant',
    }
  }
  if (rawView === 'citizen_map' || rawView === 'map') {
    return {
      view: 'citizen_map',
      trackingRef: null,
      voiceMode: false,
      settingsSection: 'profile',
      citizenViewIntent,
      canonicalPath: '/portal/grievances?view=map',
    }
  }

  return {
    view: 'dashboard',
    trackingRef: null,
    voiceMode: false,
    settingsSection: 'profile',
    citizenViewIntent,
    canonicalPath: citizenViewIntent ? '/portal?view=citizen' : '/portal',
  }
}

export function getCanonicalPathForCitizenView(
  view: CitizenCanonicalView,
  trackingRef?: string | null,
): string {
  switch (view) {
    case 'new_grievance':
      return '/portal/report'
    case 'my_grievances':
      return '/portal/grievances'
    case 'grievance_detail':
      return trackingRef ? `/portal/grievances/${encodeURIComponent(trackingRef)}` : '/portal/grievances'
    case 'assistant':
      return '/portal/assistant'
    case 'citizen_map':
      return '/portal/grievances?view=map'
    case 'profile':
      return '/portal/settings?section=profile'
    case 'settings':
      return '/portal/settings'
    case 'setup':
      return '/portal/setup'
    case 'dashboard':
    default:
      return '/portal'
  }
}

export function resolveOfficerTrackingRef(pathname: string, search: string): string | null {
  if (pathname.startsWith('/officer/grievances/')) {
    const raw = pathname.slice('/officer/grievances/'.length).split('/')[0] ?? ''
    if (!raw) return null
    try {
      return decodeURIComponent(raw).trim() || null
    } catch {
      return raw.trim() || null
    }
  }
  const params = new URLSearchParams(search)
  const qRef = (params.get('trackingRef') ?? params.get('ref') ?? '').trim()
  return qRef || null
}

export function mapOfficerReviewTab(tabParam: string | null | undefined): OfficerReviewTabKey {
  const key = (tabParam ?? '').trim().toLowerCase()
  switch (key) {
    case 'sla':
    case 'escalations':
      return 'escalations'
    case 'disputes':
    case 'closure_disputes':
      return 'closure_disputes'
    case 'reviews':
    case 'corrections':
      return 'corrections'
    case 'approvals':
    case 'ai_approvals':
      return 'ai_approvals'
    case 'incidents':
    case 'related_incidents':
      return 'related_incidents'
    default:
      return 'triage'
  }
}

export function mapOfficerAnalyticsTab(tabParam: string | null | undefined): OfficerAnalyticsTabKey {
  const key = (tabParam ?? '').trim().toLowerCase()
  switch (key) {
    case 'scorecards':
      return 'scorecards'
    case 'trends':
      return 'trends'
    case 'workload':
      return 'workload'
    case 'explore':
    case 'pivot':
      return 'pivot'
    case 'geography':
    case 'map':
      return 'map'
    case 'overview':
    case 'performance':
    default:
      return 'performance'
  }
}

export function mapOfficerAiTab(tabParam: string | null | undefined): OfficerAiTabKey {
  const key = (tabParam ?? '').trim().toLowerCase()
  switch (key) {
    case 'mail':
    case 'email_inbox':
      return 'email_inbox'
    case 'activity':
    case 'work_delegation':
      return 'work_delegation'
    case 'knowledge':
      return 'knowledge'
    case 'chat':
    case 'assistant':
    default:
      return 'assistant'
  }
}

export function mapAdminOpsTab(tabParam: string | null | undefined): AdminOpsTabKey {
  const key = (tabParam ?? '').trim().toLowerCase()
  switch (key) {
    case 'permissions':
    case 'access_p6':
      return 'access_p6'
    case 'retention':
    case 'holds':
    case 'suppressions':
    case 'retention_p8':
      return 'retention_p8'
    case 'delivery':
    case 'outbox_i3':
      return 'outbox_i3'
    case 'integrations':
    case 'open311_i1':
      return 'open311_i1'
    case 'executions':
    case 'ops_control':
      return 'ops_control'
    case 'overview':
    default:
      return 'overview'
  }
}

/**
 * Validates internal return paths cleanly, rejecting external origins,
 * backslash/protocol tricks, auth callback loops, and cross-portal privilege escalation.
 */
export function validateSafeReturnPath(
  candidate: string | null | undefined,
  portalRole?: ResolvedPortalRole,
): string | null {
  if (!candidate) return null
  const trimmed = candidate.trim()
  if (!trimmed.startsWith('/')) return null
  if (trimmed.startsWith('//') || trimmed.includes('\\')) return null
  if (/[\r\n\t\0]/.test(trimmed)) return null

  const { pathname, search } = splitPathAndQuery(trimmed)
  const lowerPath = pathname.toLowerCase()
  if (lowerPath.includes(':')) return null

  // Reject callback or auth entrypoints as return destinations to prevent loops
  if (
    lowerPath === '/login' ||
    lowerPath === '/register' ||
    lowerPath === '/admin/login' ||
    lowerPath === '/forgot-password' ||
    lowerPath === '/reset-password' ||
    lowerPath === '/auth/confirm' ||
    lowerPath.endsWith('/auth/callback') ||
    lowerPath.startsWith('/admin/ai-employees/gmail/callback')
  ) {
    return null
  }

  if (portalRole === 'citizen') {
    if (lowerPath.startsWith('/officer') || lowerPath.startsWith('/admin')) {
      return null
    }
  } else if (portalRole === 'officer') {
    if (lowerPath.startsWith('/admin')) {
      return null
    }
  } else if (portalRole === 'admin') {
    // Unassigned platform admins must not be routed into protected /officer case routes
    if (lowerPath.startsWith('/officer')) {
      return null
    }
  }

  return `${pathname}${search}`
}

export function buildLoginUrlWithReturn(returnToPath: string): string {
  const safe = validateSafeReturnPath(returnToPath)
  if (!safe || safe === '/portal') {
    return '/login'
  }
  return `/login?returnTo=${encodeURIComponent(safe)}`
}

export const CITIZEN_LEGACY_VIEW_KEYS = new Set([
  'dashboard',
  'new_grievance',
  'my_grievances',
  'assistant',
  'citizen_map',
  'map',
  'profile',
  'citizen',
])
