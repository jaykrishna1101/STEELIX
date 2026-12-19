import { useCallback, useEffect, useState } from 'react'
import { verifyAdminMe } from '../../services/adminApi'
import {
  getCurrentCitizenSession,
  signOutCitizenSession,
  subscribeCitizenAuthState,
} from '../../services/authService'
import { LokSunoApiError } from '../../services/loksunoApi'

export type AdminAuthStatus = 'checking' | 'authorized' | 'unauthenticated' | 'forbidden' | 'error'

export interface AdminSessionState {
  status: AdminAuthStatus
  userId: string | null
  email: string | null
  errorMessage: string | null
  retry: () => void
  signOutToLogin: () => Promise<void>
}

interface CachedAdminSession {
  userId: string
  email: string | null
  verifiedAt: number
}

// Strictly in-memory (never persisted to localStorage/sessionStorage).
// Eliminates redundant blocking "Verifying administrator session…" flashes
// when navigating between /admin/* tabs within the same browser session.
const ADMIN_VERIFY_TTL_MS = 60_000
let cachedAdminSession: CachedAdminSession | null = null
let inFlightVerify: Promise<{ user_id: string; email: string | null }> | null = null
let authListenerBound = false

export function invalidateAdminSessionCache(): void {
  cachedAdminSession = null
  inFlightVerify = null
}

function ensureAuthCacheSubscription(): void {
  if (authListenerBound || typeof window === 'undefined') return
  authListenerBound = true
  subscribeCitizenAuthState((nextSession) => {
    if (!nextSession || (cachedAdminSession && nextSession.userId !== cachedAdminSession.userId)) {
      invalidateAdminSessionCache()
    }
  })
}

async function verifyAdminMeSingleFlight(): Promise<{ user_id: string; email: string | null }> {
  if (!inFlightVerify) {
    inFlightVerify = verifyAdminMe()
      .then((me) => {
        cachedAdminSession = {
          userId: me.user_id,
          email: me.email,
          verifiedAt: Date.now(),
        }
        return me
      })
      .finally(() => {
        inFlightVerify = null
      })
  }
  return inFlightVerify
}

export function useAdminSessionGate(): AdminSessionState {
  ensureAuthCacheSubscription()
  const initialCached = cachedAdminSession
  const [status, setStatus] = useState<AdminAuthStatus>(initialCached ? 'authorized' : 'checking')
  const [userId, setUserId] = useState<string | null>(initialCached?.userId ?? null)
  const [email, setEmail] = useState<string | null>(initialCached?.email ?? null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [retryNonce, setRetryNonce] = useState(0)

  useEffect(() => {
    let active = true
    const runVerify = async () => {
      try {
        const currentSession = await getCurrentCitizenSession()
        if (!active) return
        if (
          cachedAdminSession &&
          currentSession?.userId &&
          cachedAdminSession.userId !== currentSession.userId
        ) {
          invalidateAdminSessionCache()
          setStatus('checking')
          setUserId(null)
          setEmail(null)
        }
        // If we already verified this exact user within TTL and this isn't a manual retry,
        // skip the blocking network call. Backend APIs remain authoritative on every request.
        if (
          retryNonce === 0 &&
          cachedAdminSession &&
          currentSession?.userId === cachedAdminSession.userId &&
          Date.now() - cachedAdminSession.verifiedAt < ADMIN_VERIFY_TTL_MS
        ) {
          setUserId(cachedAdminSession.userId)
          setEmail(cachedAdminSession.email)
          setStatus('authorized')
          return
        }

        const me = await verifyAdminMeSingleFlight()
        if (!active) return
        setUserId(me.user_id)
        setEmail(me.email)
        setErrorMessage(null)
        setStatus('authorized')
      } catch (err) {
        if (!active) return
        if (err instanceof LokSunoApiError && err.status === 401) {
          invalidateAdminSessionCache()
          setStatus('unauthenticated')
        } else if (err instanceof LokSunoApiError && err.status === 403) {
          invalidateAdminSessionCache()
          setErrorMessage(err.message || 'Active platform administrator privileges are required.')
          setStatus('forbidden')
        } else {
          // On transient 5xx/network blip, don't wipe an already-verified session in memory.
          if (!cachedAdminSession) {
            setErrorMessage(
              err instanceof Error
                ? err.message
                : 'Unable to verify administrator session right now.',
            )
            setStatus('error')
          }
        }
      }
    }

    void runVerify()

    return () => {
      active = false
    }
  }, [retryNonce])

  const retry = useCallback(() => {
    invalidateAdminSessionCache()
    setStatus('checking')
    setErrorMessage(null)
    setRetryNonce((n) => n + 1)
  }, [])

  const signOutToLogin = useCallback(async () => {
    invalidateAdminSessionCache()
    await signOutCitizenSession()
    if (typeof window !== 'undefined') {
      window.location.assign('/admin/login')
    }
  }, [])

  return {
    status,
    userId,
    email,
    errorMessage,
    retry,
    signOutToLogin,
  }
}
