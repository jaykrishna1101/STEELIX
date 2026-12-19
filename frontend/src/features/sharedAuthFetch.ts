import { getCurrentAccessToken } from '../services/authService'

export const API_V1_BASE = `${(
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')}/api/v1`

/**
 * Shared authenticated fetch helper for feature modules.
 * Strictly uses the active verified Supabase session access token.
 */
export async function featureAuthFetch(
  path: string,
  options: RequestInit = {},
): Promise<Response> {
  const token = (await getCurrentAccessToken().catch(() => null)) || ''

  const headers = new Headers(options.headers || {})
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  const url = path.startsWith('http') ? path : `${API_V1_BASE}${path}`
  return fetch(url, { ...options, headers })
}
