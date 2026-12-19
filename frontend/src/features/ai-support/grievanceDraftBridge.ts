/**
 * Shared agent-to-portal drafting bridge and persistent citizen preference memory.
 * Enables LokSuno Sahayak to store reusable per-user area/taluka details and
 * transfer staged grievance fields, coordinates, and evidence files cleanly into
 * the canonical submission form with IndexedDB persistence and honest failure reporting.
 */

import type { IncidentDurationCode } from '../../types/citizen'
import {
  MAX_EVIDENCE_FILES_PER_GRIEVANCE,
  validateClientEvidenceFile,
} from '../evidence/evidence-utils'

export const CITIZEN_MEMORY_STORAGE_KEY = 'loksuno_sahayak_citizen_memory_v1'
export const AGENT_PREFILL_STORAGE_KEY = 'loksuno_sahayak_prefill_v1'
export const AGENT_DRAFT_READY_EVENT = 'loksuno:agent-draft-ready'
export const OPEN_NEW_GRIEVANCE_EVENT = 'loksuno:open-new-grievance'

export const SAHAYAK_ATTACHMENT_DB_NAME = 'loksuno_sahayak_attachments_v1'
export const SAHAYAK_ATTACHMENT_DB_VERSION = 1
export const SAHAYAK_ATTACHMENT_STORE_NAME = 'staged_attachments'
export const SAHAYAK_ATTACHMENT_TTL_MS = 24 * 60 * 60 * 1000 // 24 hours
const MAX_SERIALIZED_TOTAL_BYTES = 2_000_000

export interface StoredCitizenDraftMemory {
  jurisdictionId?: string
  talukaName?: string
  locality?: string
  lastAddress?: string
  updatedAt: string
}

export interface AgentGpsPayload {
  latitude: number
  longitude: number
  accuracyMetres: number | null
  capturedAt: string
  displayAddress?: string | null
}

export interface SerializedAgentAttachment {
  name: string
  type: string
  lastModified: number
  dataUrl: string
}

interface StoredIdbAttachmentEntry {
  name: string
  type: string
  lastModified: number
  size: number
  buffer: ArrayBuffer
}

interface StoredIdbAttachmentRecord {
  scopeKey: string
  savedAtMs: number
  expiresAtMs: number
  files: StoredIdbAttachmentEntry[]
}

export interface AgentFilledGrievanceDraft {
  createdAt: string
  source: 'sahayak_agent'
  userId?: string
  title: string
  description: string
  categoryName: string
  categoryId: string
  categoryHint?: string
  departmentHint?: string
  jurisdictionId: string
  talukaName?: string
  locality: string
  incidentDate?: string
  incidentDuration?: IncidentDurationCode | ''
  referenceNumber?: string
  desiredOutcome?: string
  confirmedRouting: boolean
  autoSubmit?: boolean
  gpsLocation?: AgentGpsPayload | null
  expectedAttachmentNames?: string[]
  pendingMissingAttachmentNames?: string[]
  serializedFiles?: SerializedAgentAttachment[]
}

export interface PublishPrefillResult {
  totalRequested: number
  stagedInMemoryCount: number
  persistedReloadCount: number
  failedFiles: { name: string; reason: string }[]
  pendingMissingAttachmentNames: string[]
}

export interface LoadedPrefillFilesResult {
  files: File[]
  missingNames: string[]
}

const inMemoryStagedFilesByUser = new Map<string, File[]>()

function resolveMemoryBucketKey(userKey?: string | null): { bucket: string; legacyKey?: string } {
  const clean = userKey?.trim()
  if (clean && clean.length > 0) {
    return { bucket: `user:${clean}`, legacyKey: clean }
  }
  return { bucket: 'default' }
}

function resolveDraftScopeKey(userKey?: string | null): string {
  const clean = userKey?.trim()
  return clean && clean.length > 0 ? `user:${clean}` : '__anon__'
}

function resolvePrefillStorageKey(scopeKey: string): string {
  return scopeKey === '__anon__'
    ? AGENT_PREFILL_STORAGE_KEY
    : `${AGENT_PREFILL_STORAGE_KEY}:${scopeKey}`
}

export function loadCitizenDraftMemory(userKey?: string | null): StoredCitizenDraftMemory | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = window.localStorage.getItem(CITIZEN_MEMORY_STORAGE_KEY)
    if (!raw) return null
    const map = JSON.parse(raw) as Record<string, StoredCitizenDraftMemory>
    const { bucket, legacyKey } = resolveMemoryBucketKey(userKey)
    if (bucket !== 'default') {
      // Strictly isolate signed-in citizen memory: never fall back to map.default
      return map[bucket] ?? (legacyKey ? map[legacyKey] : undefined) ?? null
    }
    return map.default ?? null
  } catch {
    return null
  }
}

export function saveCitizenDraftMemory(
  patch: Partial<StoredCitizenDraftMemory>,
  userKey?: string | null,
): StoredCitizenDraftMemory {
  const nowIso = new Date().toISOString()
  const existing = loadCitizenDraftMemory(userKey)
  const merged: StoredCitizenDraftMemory = {
    ...(existing ?? {}),
    ...patch,
    updatedAt: nowIso,
  }
  if (typeof window !== 'undefined') {
    try {
      const raw = window.localStorage.getItem(CITIZEN_MEMORY_STORAGE_KEY)
      const map: Record<string, StoredCitizenDraftMemory> = raw ? JSON.parse(raw) : {}
      const { bucket } = resolveMemoryBucketKey(userKey)
      map[bucket] = merged
      window.localStorage.setItem(CITIZEN_MEMORY_STORAGE_KEY, JSON.stringify(map))
    } catch {
      // Ignore storage quota / disabled localStorage
    }
  }
  return merged
}

function getIdbFactory(): IDBFactory | null {
  if (typeof window === 'undefined' || !('indexedDB' in window) || !window.indexedDB) {
    return null
  }
  return window.indexedDB
}

function openAttachmentDb(factory: IDBFactory): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    let request: IDBOpenDBRequest
    try {
      request = factory.open(SAHAYAK_ATTACHMENT_DB_NAME, SAHAYAK_ATTACHMENT_DB_VERSION)
    } catch (err) {
      reject(err instanceof Error ? err : new Error('Unable to open attachment IndexedDB.'))
      return
    }
    request.onupgradeneeded = () => {
      const db = request.result
      if (!db.objectStoreNames.contains(SAHAYAK_ATTACHMENT_STORE_NAME)) {
        db.createObjectStore(SAHAYAK_ATTACHMENT_STORE_NAME, { keyPath: 'scopeKey' })
      }
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error ?? new Error('IndexedDB open failed.'))
    request.onblocked = () => reject(new Error('IndexedDB upgrade blocked.'))
  })
}

async function readFileAsArrayBuffer(file: File): Promise<ArrayBuffer> {
  if (typeof file.arrayBuffer === 'function') {
    return file.arrayBuffer()
  }
  return new Promise<ArrayBuffer>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result as ArrayBuffer)
    reader.onerror = () => reject(new Error('read_failed'))
    reader.readAsArrayBuffer(file)
  })
}

async function writeAttachmentsToIndexedDb(
  scopeKey: string,
  files: File[],
): Promise<{ persistedCount: number; errorReason?: string }> {
  const factory = getIdbFactory()
  if (!factory) {
    return { persistedCount: 0, errorReason: 'IndexedDB unavailable in this environment.' }
  }
  if (files.length === 0) {
    await clearAttachmentsFromIndexedDb(scopeKey)
    return { persistedCount: 0 }
  }

  let entries: StoredIdbAttachmentEntry[]
  try {
    entries = await Promise.all(
      files.map(async (file) => ({
        name: file.name,
        type: file.type || 'application/octet-stream',
        lastModified: file.lastModified || Date.now(),
        size: file.size,
        buffer: await readFileAsArrayBuffer(file),
      })),
    )
  } catch {
    return { persistedCount: 0, errorReason: 'Could not read attachment bytes for staging.' }
  }

  let db: IDBDatabase | null = null
  try {
    db = await openAttachmentDb(factory)
    const nowMs = Date.now()
    const record: StoredIdbAttachmentRecord = {
      scopeKey,
      savedAtMs: nowMs,
      expiresAtMs: nowMs + SAHAYAK_ATTACHMENT_TTL_MS,
      files: entries,
    }
    await new Promise<void>((resolve, reject) => {
      const tx = db!.transaction(SAHAYAK_ATTACHMENT_STORE_NAME, 'readwrite')
      const store = tx.objectStore(SAHAYAK_ATTACHMENT_STORE_NAME)
      store.put(record)
      tx.oncomplete = () => resolve()
      tx.onerror = () => reject(tx.error ?? new Error('IndexedDB transaction failed.'))
      tx.onabort = () => reject(tx.error ?? new Error('IndexedDB quota or abort error.'))
    })
    return { persistedCount: files.length }
  } catch (err) {
    const message = err instanceof Error && err.message ? err.message : 'IndexedDB storage error'
    return { persistedCount: 0, errorReason: message }
  } finally {
    db?.close()
  }
}

async function readAttachmentsFromIndexedDb(scopeKey: string): Promise<File[]> {
  const factory = getIdbFactory()
  if (!factory) return []
  let db: IDBDatabase | null = null
  try {
    db = await openAttachmentDb(factory)
    const record = await new Promise<StoredIdbAttachmentRecord | undefined>((resolve, reject) => {
      const tx = db!.transaction(SAHAYAK_ATTACHMENT_STORE_NAME, 'readonly')
      const store = tx.objectStore(SAHAYAK_ATTACHMENT_STORE_NAME)
      const req = store.get(scopeKey)
      req.onsuccess = () => resolve(req.result as StoredIdbAttachmentRecord | undefined)
      req.onerror = () => reject(req.error ?? new Error('IndexedDB read failed.'))
    })
    if (!record) return []
    if (record.expiresAtMs <= Date.now()) {
      await clearAttachmentsFromIndexedDb(scopeKey)
      return []
    }
    return record.files.map(
      (entry) =>
        new File([entry.buffer], entry.name, {
          type: entry.type || 'application/octet-stream',
          lastModified: entry.lastModified || Date.now(),
        }),
    )
  } catch {
    return []
  } finally {
    db?.close()
  }
}

async function clearAttachmentsFromIndexedDb(scopeKey: string): Promise<void> {
  const factory = getIdbFactory()
  if (!factory) return
  let db: IDBDatabase | null = null
  try {
    db = await openAttachmentDb(factory)
    await new Promise<void>((resolve) => {
      const tx = db!.transaction(SAHAYAK_ATTACHMENT_STORE_NAME, 'readwrite')
      tx.objectStore(SAHAYAK_ATTACHMENT_STORE_NAME).delete(scopeKey)
      tx.oncomplete = () => resolve()
      tx.onerror = () => resolve()
      tx.onabort = () => resolve()
    })
  } catch {
    // Best-effort IDB cleanup
  } finally {
    db?.close()
  }
}

async function serializeFilesForReload(files: File[]): Promise<{
  serialized: SerializedAgentAttachment[]
  dropped: { name: string; reason: string }[]
}> {
  if (typeof FileReader === 'undefined' || files.length === 0) {
    return {
      serialized: [],
      dropped: files.map((f) => ({
        name: f.name,
        reason: 'Reload file serialization unavailable in this browser.',
      })),
    }
  }
  const serialized: SerializedAgentAttachment[] = []
  const dropped: { name: string; reason: string }[] = []
  let runningBytes = 0
  for (const file of files) {
    if (runningBytes + file.size > MAX_SERIALIZED_TOTAL_BYTES) {
      dropped.push({
        name: file.name,
        reason: 'Exceeds browser sessionStorage fallback size limit for reload persistence.',
      })
      continue
    }
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(String(reader.result ?? ''))
        reader.onerror = () => reject(new Error('read_failed'))
        reader.readAsDataURL(file)
      })
      if (dataUrl) {
        runningBytes += file.size
        serialized.push({
          name: file.name,
          type: file.type || 'image/jpeg',
          lastModified: file.lastModified || Date.now(),
          dataUrl,
        })
      } else {
        dropped.push({ name: file.name, reason: 'Empty file content during reload staging.' })
      }
    } catch {
      dropped.push({ name: file.name, reason: 'Failed reading attachment bytes.' })
    }
  }
  return { serialized, dropped }
}

function dataUrlToFile(item: SerializedAgentAttachment): File | null {
  try {
    const parts = item.dataUrl.split(',')
    if (parts.length !== 2) return null
    const binary = atob(parts[1])
    const len = binary.length
    const bytes = new Uint8Array(len)
    for (let i = 0; i < len; i += 1) {
      bytes[i] = binary.charCodeAt(i)
    }
    return new File([bytes], item.name, {
      type: item.type || 'image/jpeg',
      lastModified: item.lastModified || Date.now(),
    })
  } catch {
    return null
  }
}

export async function publishAgentPrefillDraft(
  draft: AgentFilledGrievanceDraft,
  files: File[] = [],
  userKey?: string | null,
): Promise<PublishPrefillResult> {
  const effectiveUserId = (userKey ?? draft.userId)?.trim() || undefined
  const scopeKey = resolveDraftScopeKey(effectiveUserId)

  const validFiles: File[] = []
  const failedFiles: { name: string; reason: string }[] = []

  for (const file of files) {
    if (validFiles.length >= MAX_EVIDENCE_FILES_PER_GRIEVANCE) {
      failedFiles.push({
        name: file.name,
        reason: `Exceeds the ${MAX_EVIDENCE_FILES_PER_GRIEVANCE}-file evidence limit.`,
      })
      continue
    }
    const validationError = validateClientEvidenceFile(file)
    if (validationError) {
      failedFiles.push({ name: file.name, reason: validationError })
      continue
    }
    validFiles.push(file)
  }

  inMemoryStagedFilesByUser.set(scopeKey, [...validFiles])

  let persistedReloadCount = 0
  let serializedFiles: SerializedAgentAttachment[] | undefined
  const pendingMissingNames = new Set<string>()

  if (validFiles.length > 0) {
    const idbRes = await writeAttachmentsToIndexedDb(scopeKey, validFiles)
    if (idbRes.persistedCount === validFiles.length) {
      persistedReloadCount = validFiles.length
    } else {
      // Fallback to sessionStorage for small attachments if IndexedDB is unavailable or failed
      const fallback = await serializeFilesForReload(validFiles)
      if (fallback.serialized.length > 0) {
        serializedFiles = fallback.serialized
        persistedReloadCount = fallback.serialized.length
      }
      for (const drop of fallback.dropped) {
        pendingMissingNames.add(drop.name)
        failedFiles.push({
          name: drop.name,
          reason: idbRes.errorReason
            ? `${idbRes.errorReason} (${drop.reason})`
            : drop.reason,
        })
      }
    }
  } else {
    await clearAttachmentsFromIndexedDb(scopeKey)
  }

  const basePayload: AgentFilledGrievanceDraft = {
    ...draft,
    ...(effectiveUserId ? { userId: effectiveUserId } : {}),
    expectedAttachmentNames: validFiles.map((f) => f.name),
    pendingMissingAttachmentNames:
      pendingMissingNames.size > 0 ? Array.from(pendingMissingNames) : undefined,
    serializedFiles,
  }

  if (typeof window !== 'undefined') {
    const storageKey = resolvePrefillStorageKey(scopeKey)
    try {
      window.sessionStorage.setItem(storageKey, JSON.stringify(basePayload))
    } catch {
      // Quota exceeded writing serialized bytes into sessionStorage: keep metadata + mark missing for reload!
      const strippedMissing = validFiles.map((f) => f.name)
      for (const file of validFiles) {
        if (!pendingMissingNames.has(file.name)) {
          pendingMissingNames.add(file.name)
          failedFiles.push({
            name: file.name,
            reason: 'Browser storage quota exceeded; reattach manually if reloading the page.',
          })
        }
      }
      persistedReloadCount = 0
      const metaOnly: AgentFilledGrievanceDraft = {
        ...draft,
        ...(effectiveUserId ? { userId: effectiveUserId } : {}),
        expectedAttachmentNames: strippedMissing,
        pendingMissingAttachmentNames: strippedMissing.length > 0 ? strippedMissing : undefined,
        serializedFiles: undefined,
      }
      try {
        window.sessionStorage.setItem(storageKey, JSON.stringify(metaOnly))
      } catch {
        // SessionStorage unavailable completely; in-SPA event still delivers draft
      }
    }
    window.dispatchEvent(new CustomEvent(AGENT_DRAFT_READY_EVENT, { detail: basePayload }))
  }

  return {
    totalRequested: files.length,
    stagedInMemoryCount: validFiles.length,
    persistedReloadCount,
    failedFiles,
    pendingMissingAttachmentNames: Array.from(pendingMissingNames),
  }
}

export function peekAgentPrefillDraft(userKey?: string | null): AgentFilledGrievanceDraft | null {
  if (typeof window === 'undefined') return null
  const scopeKey = resolveDraftScopeKey(userKey)
  const storageKey = resolvePrefillStorageKey(scopeKey)
  try {
    const raw = window.sessionStorage.getItem(storageKey)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<AgentFilledGrievanceDraft>
    if (parsed.source !== 'sahayak_agent' || typeof parsed.title !== 'string') {
      return null
    }
    if (userKey && parsed.userId && parsed.userId !== userKey.trim()) {
      return null
    }
    return parsed as AgentFilledGrievanceDraft
  } catch {
    return null
  }
}

export function consumeAgentPrefillFiles(
  draft?: AgentFilledGrievanceDraft | null,
  userKey?: string | null,
): File[] {
  const scopeKey = resolveDraftScopeKey(userKey ?? draft?.userId)
  const memFiles = inMemoryStagedFilesByUser.get(scopeKey)
  if (memFiles && memFiles.length > 0) {
    const copy = [...memFiles]
    inMemoryStagedFilesByUser.delete(scopeKey)
    return copy
  }
  const sourceDraft = draft ?? peekAgentPrefillDraft(userKey)
  if (!sourceDraft?.serializedFiles?.length) return []
  return sourceDraft.serializedFiles
    .map(dataUrlToFile)
    .filter((f): f is File => f !== null)
}

export async function loadAgentPrefillFiles(
  draft?: AgentFilledGrievanceDraft | null,
  userKey?: string | null,
): Promise<LoadedPrefillFilesResult> {
  const scopeKey = resolveDraftScopeKey(userKey ?? draft?.userId)
  const sourceDraft = draft ?? peekAgentPrefillDraft(userKey)
  const memFiles = inMemoryStagedFilesByUser.get(scopeKey)
  if (memFiles && memFiles.length > 0) {
    const copy = [...memFiles]
    inMemoryStagedFilesByUser.delete(scopeKey)
    const recoveredSet = new Set(copy.map((f) => f.name))
    const expected = sourceDraft?.expectedAttachmentNames ?? []
    const missingNames = expected.filter((name) => !recoveredSet.has(name))
    return { files: copy, missingNames }
  }

  const idbFiles = await readAttachmentsFromIndexedDb(scopeKey)
  if (idbFiles.length > 0) {
    const recoveredSet = new Set(idbFiles.map((f) => f.name))
    const expected = sourceDraft?.expectedAttachmentNames ?? []
    const missingNames = expected.filter((name) => !recoveredSet.has(name))
    return { files: idbFiles, missingNames }
  }

  const fallbackFiles = sourceDraft?.serializedFiles?.length
    ? sourceDraft.serializedFiles
        .map(dataUrlToFile)
        .filter((f): f is File => f !== null)
    : []
  const recoveredSet = new Set(fallbackFiles.map((f) => f.name))
  const expected = new Set([
    ...(sourceDraft?.expectedAttachmentNames ?? []),
    ...(sourceDraft?.pendingMissingAttachmentNames ?? []),
  ])
  const missingNames = Array.from(expected).filter((name) => !recoveredSet.has(name))
  return { files: fallbackFiles, missingNames }
}

export function clearAgentPrefillDraft(userKey?: string | null): void {
  const scopeKey = resolveDraftScopeKey(userKey)
  inMemoryStagedFilesByUser.delete(scopeKey)
  if (typeof window !== 'undefined') {
    try {
      window.sessionStorage.removeItem(resolvePrefillStorageKey(scopeKey))
    } catch {
      // Ignore
    }
  }
  void clearAttachmentsFromIndexedDb(scopeKey)
}

export function clearAllCitizenDraftBridges(): void {
  inMemoryStagedFilesByUser.clear()
  if (typeof window !== 'undefined') {
    try {
      const toRemove: string[] = []
      for (let i = 0; i < window.sessionStorage.length; i += 1) {
        const key = window.sessionStorage.key(i)
        if (key && key.startsWith(AGENT_PREFILL_STORAGE_KEY)) {
          toRemove.push(key)
        }
      }
      toRemove.forEach((key) => window.sessionStorage.removeItem(key))
    } catch {
      // Ignore
    }
  }
}

export function requestCitizenPortalNewGrievance(
  onNavigateRoute?: (route: string) => void,
): void {
  if (typeof window === 'undefined') return
  const evt = new CustomEvent(OPEN_NEW_GRIEVANCE_EVENT, { cancelable: true })
  window.dispatchEvent(evt)

  // If CitizenPortal is mounted at /portal and handled the SPA transition via preventDefault(), stay in-SPA
  if (evt.defaultPrevented) {
    return
  }

  const target = '/portal?view=new_grievance'
  if (onNavigateRoute) {
    onNavigateRoute(target)
    return
  }
  window.location.assign(target)
}
