import { getSupabaseClient } from '../lib/supabaseClient'

const AVATAR_STORAGE_PREFIX = 'loksuno_profile_avatar'
const AVATAR_EVENT = 'loksuno:avatar-updated'

function resolveAvatarKey(userId?: string | null): string {
  const clean = (userId ?? '').trim()
  return clean ? `${AVATAR_STORAGE_PREFIX}:${clean}` : `${AVATAR_STORAGE_PREFIX}:anon`
}

export function getStoredAvatar(userId?: string | null): string | null {
  if (typeof window === 'undefined') return null
  try {
    const val = window.localStorage.getItem(resolveAvatarKey(userId))
    return val && val.startsWith('data:image/') ? val : null
  } catch {
    return null
  }
}

export async function saveStoredAvatar(dataUrl: string, userId?: string | null): Promise<void> {
  const key = resolveAvatarKey(userId)
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.setItem(key, dataUrl)
    } catch {
      // ignore storage quota errors
    }
    window.dispatchEvent(
      new CustomEvent(AVATAR_EVENT, { detail: { key, dataUrl } }),
    )
  }

  try {
    const client = getSupabaseClient()
    if (client) {
      await client.auth.updateUser({ data: { avatar_url: dataUrl } })
    }
  } catch {
    // Best-effort metadata sync; local storage already updated.
  }
}

export async function removeStoredAvatar(userId?: string | null): Promise<void> {
  const key = resolveAvatarKey(userId)
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.removeItem(key)
    } catch {
      // ignore storage errors
    }
    window.dispatchEvent(
      new CustomEvent(AVATAR_EVENT, { detail: { key, dataUrl: null } }),
    )
  }

  try {
    const client = getSupabaseClient()
    if (client) {
      await client.auth.updateUser({ data: { avatar_url: null } })
    }
  } catch {
    // Best-effort metadata sync.
  }
}

export function subscribeAvatarUpdates(
  callback: (avatarUrl: string | null) => void,
  userId?: string | null,
): () => void {
  if (typeof window === 'undefined') return () => {}
  const key = resolveAvatarKey(userId)

  const handleCustomEvent = (event: Event) => {
    const detail = (event as CustomEvent<{ key?: string; dataUrl?: string | null } | string | null>)
      .detail
    if (detail && typeof detail === 'object') {
      if (detail.key === key) {
        callback(detail.dataUrl ?? getStoredAvatar(userId))
      }
      return
    }
    callback(getStoredAvatar(userId))
  }
  const handleStorageEvent = (event: StorageEvent) => {
    if (event.key === key) {
      callback(getStoredAvatar(userId))
    }
  }

  window.addEventListener(AVATAR_EVENT, handleCustomEvent)
  window.addEventListener('storage', handleStorageEvent)
  return () => {
    window.removeEventListener(AVATAR_EVENT, handleCustomEvent)
    window.removeEventListener('storage', handleStorageEvent)
  }
}

export function clearAllStoredAvatars(): void {
  if (typeof window === 'undefined') return
  try {
    const keysToRemove: string[] = []
    for (let i = 0; i < window.localStorage.length; i += 1) {
      const key = window.localStorage.key(i)
      if (key && key.startsWith(AVATAR_STORAGE_PREFIX)) {
        keysToRemove.push(key)
      }
    }
    for (const key of keysToRemove) {
      window.localStorage.removeItem(key)
      window.dispatchEvent(
        new CustomEvent(AVATAR_EVENT, { detail: { key, dataUrl: null } }),
      )
    }
  } catch {
    // ignore storage errors
  }
}
