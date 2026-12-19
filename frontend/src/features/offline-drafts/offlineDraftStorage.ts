import {
  hasMeaningfulDraftContent,
  isDraftExpired,
  OFFLINE_DRAFT_SCHEMA_VERSION,
  OFFLINE_DRAFT_TTL_MS,
  sanitizeDraftFields,
  validateDraftRecord,
  type OfflineDraftFields,
  type OfflineDraftStorage,
  type OfflineGrievanceDraft,
} from './offlineDraftTypes'

export const OFFLINE_DRAFT_DB_NAME = 'loksuno_offline_drafts'
export const OFFLINE_DRAFT_DB_VERSION = 1
export const OFFLINE_DRAFT_STORE_NAME = 'grievance_drafts'

function openDraftDatabase(factory: IDBFactory): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    let request: IDBOpenDBRequest
    try {
      request = factory.open(OFFLINE_DRAFT_DB_NAME, OFFLINE_DRAFT_DB_VERSION)
    } catch (err) {
      reject(err instanceof Error ? err : new Error('Unable to open IndexedDB.'))
      return
    }

    request.onupgradeneeded = () => {
      const db = request.result
      if (!db.objectStoreNames.contains(OFFLINE_DRAFT_STORE_NAME)) {
        db.createObjectStore(OFFLINE_DRAFT_STORE_NAME, { keyPath: 'userId' })
      }
    }

    request.onsuccess = () => {
      resolve(request.result)
    }

    request.onerror = () => {
      reject(request.error ?? new Error('Failed to open IndexedDB draft database.'))
    }

    request.onblocked = () => {
      reject(new Error('IndexedDB draft database upgrade was blocked.'))
    }
  })
}

function runStoreRequest<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error ?? new Error('IndexedDB request failed.'))
  })
}

function awaitTransaction(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error ?? new Error('IndexedDB transaction failed.'))
    tx.onabort = () => reject(tx.error ?? new Error('IndexedDB transaction aborted.'))
  })
}

export function createIndexedDbDraftStorage(
  idbFactory: IDBFactory | null | undefined =
    typeof window !== 'undefined' && 'indexedDB' in window ? window.indexedDB : null,
): OfflineDraftStorage {
  const isAvailable = () => Boolean(idbFactory)

  const withDb = async <T>(fn: (db: IDBDatabase) => Promise<T>): Promise<T> => {
    if (!idbFactory) {
      throw new Error('IndexedDB is unavailable in this browser environment.')
    }
    const db = await openDraftDatabase(idbFactory)
    try {
      return await fn(db)
    } finally {
      db.close()
    }
  }

  const clearDraft = async (userId: string): Promise<void> => {
    if (!userId || !idbFactory) return
    await withDb(async (db) => {
      const tx = db.transaction(OFFLINE_DRAFT_STORE_NAME, 'readwrite')
      const store = tx.objectStore(OFFLINE_DRAFT_STORE_NAME)
      store.delete(userId)
      await awaitTransaction(tx)
    })
  }

  const loadDraft = async (
    userId: string,
    nowMs = Date.now(),
  ): Promise<OfflineGrievanceDraft | null> => {
    if (!userId || !idbFactory) return null
    return withDb(async (db) => {
      const tx = db.transaction(OFFLINE_DRAFT_STORE_NAME, 'readonly')
      const store = tx.objectStore(OFFLINE_DRAFT_STORE_NAME)
      const raw = await runStoreRequest<unknown>(store.get(userId))
      await awaitTransaction(tx)

      if (raw === undefined || raw === null) {
        return null
      }

      const validated = validateDraftRecord(raw, userId, nowMs)
      if (!validated) {
        // Purge expired, empty, or corrupted records so stale drafts are never offered again.
        const cleanupTx = db.transaction(OFFLINE_DRAFT_STORE_NAME, 'readwrite')
        cleanupTx.objectStore(OFFLINE_DRAFT_STORE_NAME).delete(userId)
        await awaitTransaction(cleanupTx)
        return null
      }

      return validated
    })
  }

  const saveDraft = async (
    userId: string,
    fields: OfflineDraftFields,
    nowMs = Date.now(),
  ): Promise<OfflineGrievanceDraft | null> => {
    if (!userId) return null
    const sanitized = sanitizeDraftFields(fields)
    if (!hasMeaningfulDraftContent(sanitized)) {
      await clearDraft(userId)
      return null
    }
    if (!idbFactory) {
      throw new Error('IndexedDB is unavailable in this browser environment.')
    }

    const record: OfflineGrievanceDraft = {
      schemaVersion: OFFLINE_DRAFT_SCHEMA_VERSION,
      userId,
      status: 'LOCAL_DRAFT',
      ...sanitized,
      savedAt: new Date(nowMs).toISOString(),
      expiresAt: new Date(nowMs + OFFLINE_DRAFT_TTL_MS).toISOString(),
    }

    await withDb(async (db) => {
      const tx = db.transaction(OFFLINE_DRAFT_STORE_NAME, 'readwrite')
      tx.objectStore(OFFLINE_DRAFT_STORE_NAME).put(record)
      await awaitTransaction(tx)
    })

    return record
  }

  const purgeExpiredDrafts = async (nowMs = Date.now()): Promise<number> => {
    if (!idbFactory) return 0
    return withDb(async (db) => {
      const tx = db.transaction(OFFLINE_DRAFT_STORE_NAME, 'readwrite')
      const store = tx.objectStore(OFFLINE_DRAFT_STORE_NAME)
      const all = await runStoreRequest<unknown[]>(store.getAll())
      let removed = 0
      for (const entry of all) {
        if (!entry || typeof entry !== 'object') continue
        const rec = entry as Partial<OfflineGrievanceDraft>
        if (
          typeof rec.userId === 'string' &&
          (rec.schemaVersion !== OFFLINE_DRAFT_SCHEMA_VERSION ||
            typeof rec.expiresAt !== 'string' ||
            isDraftExpired({ expiresAt: rec.expiresAt }, nowMs))
        ) {
          store.delete(rec.userId)
          removed += 1
        }
      }
      await awaitTransaction(tx)
      return removed
    })
  }

  return {
    isAvailable,
    loadDraft,
    saveDraft,
    clearDraft,
    purgeExpiredDrafts,
  }
}

export function createMemoryDraftStorage(
  initialDrafts: OfflineGrievanceDraft[] = [],
): OfflineDraftStorage {
  const store = new Map<string, OfflineGrievanceDraft>()
  for (const draft of initialDrafts) {
    store.set(draft.userId, draft)
  }

  return {
    isAvailable: () => true,
    async loadDraft(userId, nowMs = Date.now()) {
      if (!userId) return null
      const raw = store.get(userId)
      if (!raw) return null
      const valid = validateDraftRecord(raw, userId, nowMs)
      if (!valid) {
        store.delete(userId)
        return null
      }
      return valid
    },
    async saveDraft(userId, fields, nowMs = Date.now()) {
      if (!userId) return null
      const sanitized = sanitizeDraftFields(fields)
      if (!hasMeaningfulDraftContent(sanitized)) {
        store.delete(userId)
        return null
      }
      const record: OfflineGrievanceDraft = {
        schemaVersion: OFFLINE_DRAFT_SCHEMA_VERSION,
        userId,
        status: 'LOCAL_DRAFT',
        ...sanitized,
        savedAt: new Date(nowMs).toISOString(),
        expiresAt: new Date(nowMs + OFFLINE_DRAFT_TTL_MS).toISOString(),
      }
      store.set(userId, record)
      return record
    },
    async clearDraft(userId) {
      if (!userId) return
      store.delete(userId)
    },
    async purgeExpiredDrafts(nowMs = Date.now()) {
      let removed = 0
      for (const [key, value] of store.entries()) {
        if (isDraftExpired(value, nowMs)) {
          store.delete(key)
          removed += 1
        }
      }
      return removed
    },
  }
}

let defaultStorageInstance: OfflineDraftStorage | null = null

export function getDefaultOfflineDraftStorage(): OfflineDraftStorage {
  if (!defaultStorageInstance) {
    defaultStorageInstance = createIndexedDbDraftStorage()
  }
  return defaultStorageInstance
}
