import type { AuthError, Session, SupabaseClient } from '@supabase/supabase-js'
import { clearGoogleTranslation } from '../i18n/googleTranslate'
import {
  clearAllCitizenDraftBridges,
} from '../features/ai-support/grievanceDraftBridge'
import { clearAllStoredAvatars } from './avatarStorage'
import {
  getMagicLinkRedirectUrl,
  getSupabaseClient,
  isSupabaseAuthConfigured,
} from '../lib/supabaseClient'

export interface CitizenAuthSession {
  isAuthenticated: boolean
  userId: string | null
  email: string | null
  // Frontend always displays Citizen scope; Officer privilege requires server-side admin provisioning.
  accountRole: 'citizen'
  restoredFromStorage: boolean
}

export type AuthErrorCode =
  | 'not_configured'
  | 'invalid_email'
  | 'rate_limited'
  | 'pkce_verifier_missing'
  | 'expired_or_invalid'
  | 'network_or_unknown'

export interface AuthActionError {
  code: AuthErrorCode
  message: string
  cooldownSeconds?: number
}

export interface CallbackProcessResult {
  session: CitizenAuthSession | null
  callbackOutcome: 'none' | 'signed_in' | 'password_recovery' | 'error'
  error?: AuthActionError
}

export type MinimalAuthClient = Pick<
  SupabaseClient['auth'],
  | 'signInWithOtp'
  | 'getSession'
  | 'signOut'
  | 'onAuthStateChange'
  | 'exchangeCodeForSession'
  | 'verifyOtp'
> &
  Partial<
    Pick<
      SupabaseClient['auth'],
      'setSession' | 'signInWithPassword' | 'signUp' | 'signInWithOAuth' | 'updateUser'
    >
  >

let testOverrideClient: MinimalAuthClient | null = null
let inFlightCallbackKey: string | null = null
let inFlightCallbackPromise: Promise<CallbackProcessResult> | null = null

export function setAuthClientForTests(client: MinimalAuthClient | null): void {
  testOverrideClient = client
  inFlightCallbackKey = null
  inFlightCallbackPromise = null
}

function resolveAuthClient(): MinimalAuthClient | null {
  if (testOverrideClient) return testOverrideClient
  return getSupabaseClient()?.auth ?? null
}

export function isAuthServiceAvailable(): boolean {
  return Boolean(testOverrideClient) || isSupabaseAuthConfigured()
}

export function sessionToCitizenAuth(
  session: Pick<Session, 'user'> | null | undefined,
  restoredFromStorage = false,
): CitizenAuthSession | null {
  if (!session?.user) return null
  return {
    isAuthenticated: true,
    userId: session.user.id,
    email: session.user.email ?? null,
    accountRole: 'citizen',
    restoredFromStorage,
  }
}

export function mapFriendlyAuthError(
  err: Partial<AuthError> | Error | null | undefined,
): AuthActionError {
  const rawMessage = (err?.message ?? '').toLowerCase()
  const code = err && 'code' in err ? String(err.code ?? '').toLowerCase() : ''
  const status = err && 'status' in err ? Number(err.status ?? 0) : 0

  if (
    status === 429 ||
    code.includes('rate_limit') ||
    rawMessage.includes('rate limit') ||
    rawMessage.includes('security purposes') ||
    rawMessage.includes('too many requests')
  ) {
    const secMatch = rawMessage.match(/(\d+)\s*seconds?/)
    const cooldownSeconds = secMatch?.[1] ? Math.max(15, Number(secMatch[1])) : 60
    return {
      code: 'rate_limited',
      cooldownSeconds,
      message: `Please wait about ${cooldownSeconds} seconds before requesting another Magic Link.`,
    }
  }

  if (
    code.includes('pkce_code_verifier_not_found') ||
    rawMessage.includes('code verifier')
  ) {
    return {
      code: 'pkce_verifier_missing',
      message:
        'Could not verify the sign-in link in this browser session. Please open the link in the same browser and exact address (for example http://127.0.0.1:5173 vs http://localhost:5173) where you requested it.',
    }
  }

  if (
    code.includes('email_address_invalid') ||
    code.includes('invalid_email') ||
    ((code.includes('email') || rawMessage.includes('email')) &&
      rawMessage.includes('invalid') &&
      !rawMessage.includes('link') &&
      !rawMessage.includes('token') &&
      !rawMessage.includes('otp'))
  ) {
    return {
      code: 'invalid_email',
      message: 'Please enter a valid email address to receive your sign-in link.',
    }
  }

  if (
    code.includes('otp_expired') ||
    code.includes('bad_oauth_callback') ||
    code.includes('flow_state') ||
    rawMessage.includes('expired') ||
    rawMessage.includes('invalid') ||
    rawMessage.includes('already used') ||
    rawMessage.includes('pkce')
  ) {
    return {
      code: 'expired_or_invalid',
      message:
        'This sign-in link has expired or has already been used. Please request a fresh Magic Link below.',
    }
  }

  return {
    code: 'network_or_unknown',
    message:
      'We could not complete email authentication right now. Please check your connection and try again.',
  }
}

export async function sendCitizenMagicLink(
  emailInput: string,
  redirectUrl = getMagicLinkRedirectUrl(),
): Promise<{ ok: boolean; normalizedEmail: string; error?: AuthActionError }> {
  inFlightCallbackKey = null
  inFlightCallbackPromise = null
  const normalizedEmail = emailInput.trim().toLowerCase()
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalizedEmail)) {
    return {
      ok: false,
      normalizedEmail,
      error: {
        code: 'invalid_email',
        message: 'Please enter a valid email address.',
      },
    }
  }

  const auth = resolveAuthClient()
  if (!auth) {
    return {
      ok: false,
      normalizedEmail,
      error: {
        code: 'not_configured',
        message: 'Live Supabase Auth environment variables are not configured in this browser.',
      },
    }
  }

  try {
    // Official passwordless Magic Link call (no password, no OAuth, no privileged metadata)
    const { error } = await auth.signInWithOtp({
      email: normalizedEmail,
      options: {
        emailRedirectTo: redirectUrl,
        shouldCreateUser: true,
      },
    })
    if (error) {
      return {
        ok: false,
        normalizedEmail,
        error: mapFriendlyAuthError(error),
      }
    }
    return { ok: true, normalizedEmail }
  } catch (err) {
    return {
      ok: false,
      normalizedEmail,
      error: mapFriendlyAuthError(err instanceof Error ? err : null),
    }
  }
}

async function runAuthCallbackAndRestoreSession(): Promise<CallbackProcessResult> {
  const auth = resolveAuthClient()
  if (!auth) {
    return { session: null, callbackOutcome: 'none' }
  }

  const hasWindow = typeof window !== 'undefined'
  const searchParams = hasWindow ? new URLSearchParams(window.location.search) : new URLSearchParams()
  const hashRaw =
    hasWindow && window.location.hash.startsWith('#') ? window.location.hash.slice(1) : ''
  const hashParams = new URLSearchParams(hashRaw)

  const urlError = searchParams.get('error') ?? hashParams.get('error')
  const urlErrorCode = searchParams.get('error_code') ?? hashParams.get('error_code')
  const urlErrorDesc = searchParams.get('error_description') ?? hashParams.get('error_description')
  const authCode = searchParams.get('code')
  const tokenHash = searchParams.get('token_hash')
  const otpType = searchParams.get('type')
  const hashType = hashParams.get('type')
  const hashAccessToken = hashParams.get('access_token')
  const hashRefreshToken = hashParams.get('refresh_token')
  const isRecoveryFlow =
    otpType === 'recovery' ||
    hashType === 'recovery' ||
    otpType === 'invite' ||
    hashType === 'invite' ||
    searchParams.get('recovery') === '1' ||
    (hasWindow &&
      (window.location.pathname.startsWith('/reset-password') ||
        (window.location.pathname.startsWith('/forgot-password') &&
          searchParams.get('mode') === 'reset')))
  const isCallbackRoute = hasWindow && window.location.pathname.endsWith('/auth/callback')
  const hasCallbackSignal = Boolean(
    isCallbackRoute || urlError || urlErrorCode || authCode || tokenHash || hashAccessToken,
  )

  const scrubCallbackUrl = () => {
    if (!hasWindow || !window.history?.replaceState) return
    const nextPath = isRecoveryFlow
      ? '/forgot-password?mode=reset'
      : isCallbackRoute
        ? '/portal'
        : window.location.pathname || '/portal'
    window.history.replaceState({}, document.title, nextPath)
  }

  if (urlError || urlErrorCode) {
    scrubCallbackUrl()
    return {
      session: null,
      callbackOutcome: 'error',
      error: mapFriendlyAuthError({
        message: urlErrorDesc ?? urlError ?? 'expired or invalid link',
        code: urlErrorCode ?? urlError ?? 'otp_expired',
      } as AuthError),
    }
  }

  try {
    if (
      tokenHash &&
      (otpType === 'magiclink' ||
        otpType === 'email' ||
        otpType === 'recovery' ||
        otpType === 'invite')
    ) {
      const { data, error } = await auth.verifyOtp({
        token_hash: tokenHash,
        type: otpType,
      })
      scrubCallbackUrl()
      if (error) {
        return {
          session: null,
          callbackOutcome: 'error',
          error: mapFriendlyAuthError(error),
        }
      }
      const mapped = sessionToCitizenAuth(data.session, false)
      return {
        session: mapped,
        callbackOutcome: mapped ? (isRecoveryFlow ? 'password_recovery' : 'signed_in') : 'error',
        error: mapped
          ? undefined
          : {
              code: 'expired_or_invalid',
              message:
                'This verification link could not establish a session. Please request a fresh link.',
            },
      }
    }

    if (authCode) {
      const { data: exData, error: exErr } = await auth.exchangeCodeForSession(authCode)
      scrubCallbackUrl()
      if (exErr) {
        return {
          session: null,
          callbackOutcome: 'error',
          error: mapFriendlyAuthError(exErr),
        }
      }
      const mapped = sessionToCitizenAuth(exData.session, false)
      return {
        session: mapped,
        callbackOutcome: mapped ? (isRecoveryFlow ? 'password_recovery' : 'signed_in') : 'error',
        error: mapped
          ? undefined
          : {
              code: 'expired_or_invalid',
              message: 'Could not verify the callback link. Please request a new link.',
            },
      }
    }

    if (hashAccessToken && hashRefreshToken && auth.setSession) {
      const { data: setData, error: setErr } = await auth.setSession({
        access_token: hashAccessToken,
        refresh_token: hashRefreshToken,
      })
      scrubCallbackUrl()
      if (setErr) {
        return {
          session: null,
          callbackOutcome: 'error',
          error: mapFriendlyAuthError(setErr),
        }
      }
      const mapped = sessionToCitizenAuth(setData.session, false)
      return {
        session: mapped,
        callbackOutcome: mapped ? (isRecoveryFlow ? 'password_recovery' : 'signed_in') : 'error',
        error: mapped
          ? undefined
          : {
              code: 'expired_or_invalid',
              message: 'Could not establish session from sign-in link. Please request a new link.',
            },
      }
    }

    const { data: initialData, error: initialErr } = await auth.getSession()
    if (initialErr) {
      if (hasCallbackSignal) scrubCallbackUrl()
      return {
        session: null,
        callbackOutcome: hasCallbackSignal ? 'error' : 'none',
        error: hasCallbackSignal ? mapFriendlyAuthError(initialErr) : undefined,
      }
    }

    if (initialData.session) {
      if (hasCallbackSignal) scrubCallbackUrl()
      return {
        session: sessionToCitizenAuth(initialData.session, !hasCallbackSignal),
        callbackOutcome: isRecoveryFlow
          ? 'password_recovery'
          : hasCallbackSignal
            ? 'signed_in'
            : 'none',
      }
    }

    if (isCallbackRoute) {
      scrubCallbackUrl()
      return {
        session: null,
        callbackOutcome: 'error',
        error: {
          code: 'expired_or_invalid',
          message:
            'The sign-in callback is incomplete or expired. Please enter your email for a fresh Magic Link.',
        },
      }
    }

    return { session: null, callbackOutcome: 'none' }
  } catch (err) {
    if (hasCallbackSignal) scrubCallbackUrl()
    return {
      session: null,
      callbackOutcome: hasCallbackSignal ? 'error' : 'none',
      error: hasCallbackSignal
        ? mapFriendlyAuthError(err instanceof Error ? err : null)
        : undefined,
    }
  }
}

export async function processAuthCallbackAndRestoreSession(): Promise<CallbackProcessResult> {
  const hasWindow = typeof window !== 'undefined'
  const currentUrlKey = hasWindow
    ? `${window.location.pathname}${window.location.search}${window.location.hash}`
    : 'ssr'

  const isCallbackUrl =
    hasWindow &&
    (window.location.pathname.endsWith('/auth/callback') ||
      window.location.search.includes('code=') ||
      window.location.search.includes('token_hash=') ||
      window.location.search.includes('error=') ||
      window.location.hash.includes('access_token=') ||
      window.location.hash.includes('error='))

  // Deduplicate callback processing across React StrictMode double-mounts so a single
  // PKCE code is never exchanged twice or lost after URL scrubbing.
  if (inFlightCallbackPromise && (inFlightCallbackKey === currentUrlKey || currentUrlKey === '/')) {
    return inFlightCallbackPromise
  }

  if (isCallbackUrl) {
    inFlightCallbackKey = currentUrlKey
    inFlightCallbackPromise = runAuthCallbackAndRestoreSession()
    return inFlightCallbackPromise
  }

  return runAuthCallbackAndRestoreSession()
}

export function subscribeCitizenAuthState(
  onSessionChange: (session: CitizenAuthSession | null) => void,
): () => void {
  const auth = resolveAuthClient()
  if (!auth) return () => undefined
  const {
    data: { subscription },
  } = auth.onAuthStateChange((_event, nextSession) => {
    onSessionChange(sessionToCitizenAuth(nextSession, false))
  })
  return () => subscription.unsubscribe()
}

export async function getCurrentAccessToken(): Promise<string | null> {
  const auth = resolveAuthClient()
  if (!auth) return null
  try {
    const { data, error } = await auth.getSession()
    if (error || !data.session?.access_token) {
      return null
    }
    return data.session.access_token
  } catch {
    return null
  }
}

export async function getCurrentCitizenSession(): Promise<CitizenAuthSession | null> {
  const auth = resolveAuthClient()
  if (!auth) return null
  try {
    const { data, error } = await auth.getSession()
    if (error || !data.session) {
      return null
    }
    return sessionToCitizenAuth(data.session, true)
  } catch {
    return null
  }
}

export async function signInWithEmailPassword(
  email: string,
  password: string,
): Promise<{ session: CitizenAuthSession | null; error?: AuthActionError }> {
  const auth = resolveAuthClient()
  if (!auth || !auth.signInWithPassword) {
    return {
      session: null,
      error: {
        code: 'not_configured',
        message: 'Supabase authentication is not configured in this environment.',
      },
    }
  }
  const normalizedEmail = email.trim().toLowerCase()
  if (!normalizedEmail || !password) {
    return {
      session: null,
      error: {
        code: 'invalid_email',
        message: 'Please enter both email and password.',
      },
    }
  }

  try {
    const { data, error } = await auth.signInWithPassword({
      email: normalizedEmail,
      password,
    })
    if (error) {
      return {
        session: null,
        error: {
          code: 'expired_or_invalid',
          message: error.message || 'Invalid email or password.',
        },
      }
    }
    return { session: sessionToCitizenAuth(data.session, false) }
  } catch (err) {
    return {
      session: null,
      error: mapFriendlyAuthError(err instanceof Error ? err : null),
    }
  }
}

export async function signUpWithEmailPassword(
  email: string,
  password: string,
): Promise<{ session: CitizenAuthSession | null; needsConfirmation?: boolean; error?: AuthActionError }> {
  const auth = resolveAuthClient()
  if (!auth || !auth.signUp) {
    return {
      session: null,
      error: {
        code: 'not_configured',
        message: 'Supabase authentication is not configured in this environment.',
      },
    }
  }
  const normalizedEmail = email.trim().toLowerCase()
  if (!normalizedEmail || !password) {
    return {
      session: null,
      error: {
        code: 'invalid_email',
        message: 'Please enter both email and password.',
      },
    }
  }

  try {
    const { data, error } = await auth.signUp({
      email: normalizedEmail,
      password,
      options: {
        emailRedirectTo: getMagicLinkRedirectUrl(),
      },
    })
    if (error) {
      return {
        session: null,
        error: {
          code: 'expired_or_invalid',
          message: error.message || 'Unable to create account.',
        },
      }
    }
    if (!data.session) {
      return { session: null, needsConfirmation: true }
    }
    return { session: sessionToCitizenAuth(data.session, false) }
  } catch (err) {
    return {
      session: null,
      error: mapFriendlyAuthError(err instanceof Error ? err : null),
    }
  }
}

export async function signInWithGoogle(): Promise<{ ok: boolean; error?: AuthActionError }> {
  const auth = resolveAuthClient()
  if (!auth || !auth.signInWithOAuth) {
    return {
      ok: false,
      error: {
        code: 'not_configured',
        message: 'Supabase authentication is not configured in this environment.',
      },
    }
  }

  try {
    const { error } = await auth.signInWithOAuth({
      provider: 'google',
      options: {
        redirectTo: getMagicLinkRedirectUrl(),
      },
    })
    if (error) {
      return {
        ok: false,
        error: mapFriendlyAuthError(error),
      }
    }
    return { ok: true }
  } catch (err) {
    return {
      ok: false,
      error: mapFriendlyAuthError(err instanceof Error ? err : null),
    }
  }
}

export async function updateRecoveredPassword(
  newPassword: string,
): Promise<{ ok: boolean; error?: AuthActionError }> {
  const auth = resolveAuthClient()
  if (!auth || !auth.updateUser) {
    return {
      ok: false,
      error: {
        code: 'not_configured',
        message: 'Supabase authentication is not configured in this environment.',
      },
    }
  }
  if (newPassword.length < 8) {
    return {
      ok: false,
      error: {
        code: 'expired_or_invalid',
        message: 'New password must be at least 8 characters long.',
      },
    }
  }
  try {
    const { error } = await auth.updateUser({ password: newPassword })
    if (error) {
      return { ok: false, error: mapFriendlyAuthError(error) }
    }
    return { ok: true }
  } catch (err) {
    return {
      ok: false,
      error: mapFriendlyAuthError(err instanceof Error ? err : null),
    }
  }
}

export async function signOutCitizenSession(): Promise<{ ok: boolean; error?: AuthActionError }> {
  const auth = resolveAuthClient()
  inFlightCallbackKey = null
  inFlightCallbackPromise = null
  clearGoogleTranslation()
  clearAllCitizenDraftBridges()
  clearAllStoredAvatars()
  if (typeof window !== 'undefined') {
    try {
      window.sessionStorage.removeItem('loksuno_pending_auth_return_to')
    } catch {
      // ignore storage access issues
    }
  }
  if (!auth) return { ok: true }
  try {
    const { error } = await auth.signOut({ scope: 'local' })
    if (error) {
      return { ok: false, error: mapFriendlyAuthError(error) }
    }
    return { ok: true }
  } catch (err) {
    return { ok: false, error: mapFriendlyAuthError(err instanceof Error ? err : null) }
  }
}

export async function signOutAndRedirectToLogin(
  redirectPath = '/login',
): Promise<{ ok: boolean; error?: AuthActionError }> {
  const res = await signOutCitizenSession()
  if (res.ok && typeof window !== 'undefined') {
    window.location.assign(redirectPath)
  }
  return res
}
