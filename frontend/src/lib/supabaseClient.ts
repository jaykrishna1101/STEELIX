import { createClient, type SupabaseClient } from '@supabase/supabase-js'

const supabaseUrl = (import.meta.env.VITE_SUPABASE_URL as string | undefined)?.trim() ?? ''
const supabasePublishableKey =
  (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string | undefined)?.trim() ?? ''

let cachedClient: SupabaseClient | null = null

export function isSupabaseAuthConfigured(): boolean {
  return Boolean(supabaseUrl && supabasePublishableKey)
}

export function getMagicLinkRedirectUrl(): string {
  if (typeof window !== 'undefined' && window.location?.origin) {
    return `${window.location.origin}/auth/callback`
  }
  return 'http://127.0.0.1:5173/auth/callback'
}

export function getSupabaseClient(): SupabaseClient | null {
  if (!isSupabaseAuthConfigured()) {
    return null
  }
  if (!cachedClient) {
    cachedClient = createClient(supabaseUrl, supabasePublishableKey, {
      auth: {
        flowType: 'pkce',
        autoRefreshToken: true,
        persistSession: true,
        // Auth callback exchange is handled once deterministically by authService
        // to avoid React StrictMode / double-exchange PKCE code_verifier races.
        detectSessionInUrl: false,
      },
    })
  }
  return cachedClient
}
