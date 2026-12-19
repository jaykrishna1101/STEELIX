export interface OfficerWorkspacePrefs {
  defaultQueue: 'work_queue' | 'priority_queue'
  pageSize: 10 | 20 | 50
  density: 'comfortable' | 'compact'
  slaCountdownAlerts: boolean
  emailDigestEnabled: boolean
}

const PREFS_STORAGE_KEY_PREFIX = 'loksuno_officer_workspace_prefs_v2'

export const DEFAULT_OFFICER_PREFS: OfficerWorkspacePrefs = {
  defaultQueue: 'work_queue',
  pageSize: 20,
  density: 'compact',
  slaCountdownAlerts: true,
  emailDigestEnabled: false,
}

function prefsStorageKey(userId?: string | null): string {
  return userId ? `${PREFS_STORAGE_KEY_PREFIX}:${userId}` : `${PREFS_STORAGE_KEY_PREFIX}:anon`
}

export function loadOfficerWorkspacePrefs(userId?: string | null): OfficerWorkspacePrefs {
  if (typeof window === 'undefined') return DEFAULT_OFFICER_PREFS
  try {
    const raw = window.localStorage.getItem(prefsStorageKey(userId))
    if (!raw) return DEFAULT_OFFICER_PREFS
    return { ...DEFAULT_OFFICER_PREFS, ...(JSON.parse(raw) as Partial<OfficerWorkspacePrefs>) }
  } catch {
    return DEFAULT_OFFICER_PREFS
  }
}

export function saveOfficerWorkspacePrefs(
  userId: string | null | undefined,
  prefs: OfficerWorkspacePrefs,
): void {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(prefsStorageKey(userId), JSON.stringify(prefs))
  } catch {
    // ignore quota errors
  }
}
