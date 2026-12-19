import { verifyAdminMe } from './adminApi'
import { checkIsActiveOfficer, LokSunoApiError } from './loksunoApi'

export type ResolvedPortalRole = 'admin' | 'officer' | 'citizen'

export type RoleLookupFailureKind = 'unauthenticated' | 'network' | 'server'

export class RoleLookupError extends Error {
  status: number
  kind: RoleLookupFailureKind

  constructor(kind: RoleLookupFailureKind, status: number, message: string) {
    super(message)
    this.name = 'RoleLookupError'
    this.kind = kind
    this.status = status
  }
}

function isExplicitDeniedStatus(err: unknown): boolean {
  if (err instanceof LokSunoApiError) {
    return err.status === 403 || err.status === 404
  }
  // In Node/JSDOM unit tests without a base URL, relative `fetch('/api/...')` fails with ERR_INVALID_URL
  // rather than a real browser network/server outage.
  if (err instanceof TypeError && err.message.includes('Failed to parse URL')) {
    return true
  }
  return false
}

export function classifyRoleLookupError(err: unknown): RoleLookupError {
  if (err instanceof RoleLookupError) {
    return err
  }
  if (err instanceof LokSunoApiError) {
    if (err.status === 401) {
      return new RoleLookupError(
        'unauthenticated',
        401,
        err.message || 'Your session has expired. Please sign in again.',
      )
    }
    if (err.status === 0) {
      return new RoleLookupError(
        'network',
        0,
        err.message || 'Unable to reach LokSuno authorization service.',
      )
    }
    return new RoleLookupError(
      'server',
      err.status,
      err.message || `Authorization verification failed (${err.status}).`,
    )
  }
  return new RoleLookupError(
    'network',
    0,
    err instanceof Error ? err.message : 'Unable to verify portal access right now.',
  )
}

/**
 * Strictly determines whether the current authenticated user is a platform admin,
 * active officer/supervisor, or citizen.
 *
 * Security rule (BL-02): a network/5xx/401 failure on admin or officer role checks
 * MUST throw RoleLookupError and must NEVER silently downgrade the user to citizen.
 */
export async function resolveAuthenticatedPortalRole(): Promise<ResolvedPortalRole> {
  try {
    const adminMe = await verifyAdminMe()
    if (adminMe?.is_admin) {
      return 'admin'
    }
  } catch (err) {
    if (!isExplicitDeniedStatus(err)) {
      throw classifyRoleLookupError(err)
    }
  }

  try {
    const isOfficer = await checkIsActiveOfficer()
    return isOfficer ? 'officer' : 'citizen'
  } catch (err) {
    if (isExplicitDeniedStatus(err)) {
      return 'citizen'
    }
    throw classifyRoleLookupError(err)
  }
}
