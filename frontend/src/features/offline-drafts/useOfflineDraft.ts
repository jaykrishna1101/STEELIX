import { useCallback, useEffect, useRef, useState } from 'react'
import { getDefaultOfflineDraftStorage } from './offlineDraftStorage'
import {
  hasMeaningfulDraftContent,
  type OfflineDraftFields,
  type OfflineDraftStorage,
  type OfflineGrievanceDraft,
} from './offlineDraftTypes'

export type DraftSaveState = 'idle' | 'saving' | 'saved' | 'unavailable'

interface UseOfflineDraftOptions {
  userId?: string | null
  storage?: OfflineDraftStorage
  debounceMs?: number
}

export interface UseOfflineDraftResult {
  existingDraft: OfflineGrievanceDraft | null
  isLoadingDraft: boolean
  saveState: DraftSaveState
  lastSavedAt: string | null
  refreshDraft: () => Promise<OfflineGrievanceDraft | null>
  scheduleSave: (fields: OfflineDraftFields) => void
  saveNow: (fields: OfflineDraftFields) => Promise<OfflineGrievanceDraft | null>
  clearDraft: () => Promise<void>
  dismissExistingDraftBanner: () => void
  cancelPendingSave: () => void
}

export function useOfflineDraft({
  userId,
  storage,
  debounceMs = 400,
}: UseOfflineDraftOptions): UseOfflineDraftResult {
  const activeStorage = storage ?? getDefaultOfflineDraftStorage()
  const [existingDraft, setExistingDraft] = useState<OfflineGrievanceDraft | null>(null)
  const [isLoadingDraft, setIsLoadingDraft] = useState(
    Boolean(userId && activeStorage.isAvailable()),
  )
  const [saveState, setSaveState] = useState<DraftSaveState>(() =>
    activeStorage.isAvailable() ? 'idle' : 'unavailable',
  )
  const [lastSavedAt, setLastSavedAt] = useState<string | null>(null)

  const timerRef = useRef<number | null>(null)
  const mountedRef = useRef(true)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current)
        timerRef.current = null
      }
    }
  }, [])

  const cancelPendingSave = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current)
      timerRef.current = null
    }
  }, [])

  const refreshDraft = useCallback(async (): Promise<OfflineGrievanceDraft | null> => {
    if (!userId) {
      if (mountedRef.current) {
        setExistingDraft(null)
        setIsLoadingDraft(false)
      }
      return null
    }
    if (!activeStorage.isAvailable()) {
      if (mountedRef.current) {
        setExistingDraft(null)
        setIsLoadingDraft(false)
        setSaveState('unavailable')
      }
      return null
    }

    if (mountedRef.current) {
      setIsLoadingDraft(true)
    }
    try {
      const loaded = await activeStorage.loadDraft(userId)
      if (mountedRef.current) {
        setExistingDraft(loaded)
        if (loaded) {
          setLastSavedAt(loaded.savedAt)
        }
      }
      return loaded
    } catch {
      if (mountedRef.current) {
        setExistingDraft(null)
        setSaveState('unavailable')
      }
      return null
    } finally {
      if (mountedRef.current) {
        setIsLoadingDraft(false)
      }
    }
  }, [activeStorage, userId])

  useEffect(() => {
    let active = true
    if (!userId || !activeStorage.isAvailable()) {
      return () => {
        active = false
      }
    }

    void activeStorage
      .loadDraft(userId)
      .then((loaded) => {
        if (!active || !mountedRef.current) return
        setExistingDraft(loaded)
        if (loaded) {
          setLastSavedAt(loaded.savedAt)
        }
        setIsLoadingDraft(false)
      })
      .catch(() => {
        if (!active || !mountedRef.current) return
        setExistingDraft(null)
        setSaveState('unavailable')
        setIsLoadingDraft(false)
      })

    return () => {
      active = false
    }
  }, [activeStorage, userId])

  const saveNow = useCallback(
    async (fields: OfflineDraftFields): Promise<OfflineGrievanceDraft | null> => {
      cancelPendingSave()
      if (!userId) return null
      if (!activeStorage.isAvailable()) {
        if (mountedRef.current) {
          setSaveState('unavailable')
        }
        return null
      }

      const meaningful = hasMeaningfulDraftContent(fields)
      if (mountedRef.current && meaningful) {
        setSaveState('saving')
      }
      try {
        const saved = await activeStorage.saveDraft(userId, fields)
        if (mountedRef.current) {
          if (saved) {
            setLastSavedAt(saved.savedAt)
            setSaveState('saved')
          } else {
            setLastSavedAt(null)
            setSaveState('idle')
          }
        }
        return saved
      } catch {
        if (mountedRef.current) {
          setSaveState('unavailable')
        }
        return null
      }
    },
    [activeStorage, cancelPendingSave, userId],
  )

  const scheduleSave = useCallback(
    (fields: OfflineDraftFields) => {
      cancelPendingSave()
      if (!userId || !activeStorage.isAvailable()) return
      timerRef.current = window.setTimeout(() => {
        timerRef.current = null
        void saveNow(fields)
      }, debounceMs)
    },
    [activeStorage, cancelPendingSave, debounceMs, saveNow, userId],
  )

  const clearDraft = useCallback(async () => {
    cancelPendingSave()
    if (userId && activeStorage.isAvailable()) {
      try {
        await activeStorage.clearDraft(userId)
      } catch {
        // Best-effort clear; local UI state is still reset cleanly.
      }
    }
    if (mountedRef.current) {
      setExistingDraft(null)
      setLastSavedAt(null)
      setSaveState(activeStorage.isAvailable() ? 'idle' : 'unavailable')
    }
  }, [activeStorage, cancelPendingSave, userId])

  const dismissExistingDraftBanner = useCallback(() => {
    setExistingDraft(null)
  }, [])

  return {
    existingDraft,
    isLoadingDraft,
    saveState,
    lastSavedAt,
    refreshDraft,
    scheduleSave,
    saveNow,
    clearDraft,
    dismissExistingDraftBanner,
    cancelPendingSave,
  }
}
