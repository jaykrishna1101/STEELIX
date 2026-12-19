import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import type { CategoryMasterItem, CitizenProfile, JurisdictionItem } from '../../types/citizen'
import { DashboardScreen } from '../citizen-portal/DashboardScreen'
import { NewGrievanceScreen } from '../citizen-portal/NewGrievanceScreen'
import { OfflineDraftBanner } from './OfflineDraftBanner'
import {
  createIndexedDbDraftStorage,
  createMemoryDraftStorage,
} from './offlineDraftStorage'
import {
  hasMeaningfulDraftContent,
  isDraftExpired,
  OFFLINE_DRAFT_SCHEMA_VERSION,
  OFFLINE_DRAFT_TTL_MS,
  sanitizeDraftFields,
  validateDraftRecord,
  type OfflineGrievanceDraft,
} from './offlineDraftTypes'

const SAMPLE_CATEGORIES: CategoryMasterItem[] = [
  {
    category_id: 'C003',
    category_name: 'Water Supply',
    subcategory: 'Pipeline leakage',
    responsible_department_id: 'dept-2',
    responsible_department_code: 'D002',
    responsible_department_name: 'Water Supply Department',
    sla_days: 3,
    default_priority: 'HIGH',
    sensitive: false,
    identity_hiding: false,
  },
]

const SAMPLE_JURISDICTIONS: JurisdictionItem[] = [
  {
    id: 'jur-nanded',
    jurisdiction_code: 'TALUKA-NANDED',
    name: 'Nanded',
    jurisdiction_level: 'TALUKA',
  },
]

const SAMPLE_PROFILE: CitizenProfile = {
  id: 'user-a',
  email: 'user.a@example.com',
  display_name: 'Asha Patil',
  preferred_language: 'en',
  profile_complete: true,
  account_role: 'citizen',
}

function createFakeIdbFactory(): IDBFactory {
  const stores = new Map<string, Map<string, unknown>>()

  const makeRequest = <T,>(executor: () => T) => {
    const req: {
      result: T | undefined
      error: DOMException | null
      onsuccess: ((ev: Event) => void) | null
      onerror: ((ev: Event) => void) | null
    } = {
      result: undefined,
      error: null,
      onsuccess: null,
      onerror: null,
    }
    queueMicrotask(() => {
      try {
        req.result = executor()
        req.onsuccess?.(new Event('success'))
      } catch (err) {
        req.error = err as DOMException
        req.onerror?.(new Event('error'))
      }
    })
    return req as unknown as IDBRequest<T>
  }

  return {
    open(name: string) {
      const openReq: {
        result: IDBDatabase | undefined
        error: DOMException | null
        onupgradeneeded: ((ev: IDBVersionChangeEvent) => void) | null
        onsuccess: ((ev: Event) => void) | null
        onerror: ((ev: Event) => void) | null
        onblocked: ((ev: Event) => void) | null
      } = {
        result: undefined,
        error: null,
        onupgradeneeded: null,
        onsuccess: null,
        onerror: null,
        onblocked: null,
      }

      const db = {
        objectStoreNames: {
          contains: (storeName: string) => stores.has(`${name}:${storeName}`),
        },
        createObjectStore: (storeName: string) => {
          const key = `${name}:${storeName}`
          if (!stores.has(key)) {
            stores.set(key, new Map())
          }
          return {} as IDBObjectStore
        },
        transaction: (storeName: string) => {
          const map = stores.get(`${name}:${storeName}`) ?? new Map<string, unknown>()
          stores.set(`${name}:${storeName}`, map)
          const tx: {
            error: DOMException | null
            oncomplete: ((ev: Event) => void) | null
            onerror: ((ev: Event) => void) | null
            onabort: ((ev: Event) => void) | null
            objectStore: () => unknown
          } = {
            error: null,
            oncomplete: null,
            onerror: null,
            onabort: null,
            objectStore: () => ({
              get: (key: string) => makeRequest(() => map.get(key)),
              getAll: () => makeRequest(() => Array.from(map.values())),
              put: (val: { userId: string }) =>
                makeRequest(() => {
                  map.set(val.userId, val)
                  return val.userId
                }),
              delete: (key: string) =>
                makeRequest(() => {
                  map.delete(key)
                  return undefined
                }),
            }),
          }
          setTimeout(() => {
            tx.oncomplete?.(new Event('complete'))
          }, 0)
          return tx as unknown as IDBTransaction
        },
        close: () => undefined,
      } as unknown as IDBDatabase

      queueMicrotask(() => {
        openReq.result = db
        if (!stores.has(`${name}:grievance_drafts`)) {
          openReq.onupgradeneeded?.(new Event('upgradeneeded') as IDBVersionChangeEvent)
        }
        openReq.onsuccess?.(new Event('success'))
      })

      return openReq as unknown as IDBOpenDBRequest
    },
  } as unknown as IDBFactory
}

describe('LS-202 C7 Offline Draft Preservation', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('sanitizes fields, rejects expired/cross-user drafts, and detects empty drafts', () => {
    const clean = sanitizeDraftFields({
      title: 'Leak\x00age near\x07 gate',
      description: 'Line 1\nLine 2\x00',
    })
    expect(clean.title).toBe('Leakage near gate')
    expect(clean.description).toBe('Line 1\nLine 2')

    expect(
      hasMeaningfulDraftContent({
        title: '   ',
        categoryName: '',
        categoryId: '',
        description: '\n  ',
        jurisdictionId: '',
        locality: '',
      }),
    ).toBe(false)

    const now = 1_800_000_000_000
    const draft: OfflineGrievanceDraft = {
      schemaVersion: OFFLINE_DRAFT_SCHEMA_VERSION,
      userId: 'user-a',
      status: 'LOCAL_DRAFT',
      title: 'Burst pipe',
      categoryName: 'Water Supply',
      categoryId: 'C003',
      description: 'Water flowing continuously on main road.',
      jurisdictionId: 'jur-nanded',
      locality: 'Shivaji Nagar',
      savedAt: new Date(now).toISOString(),
      expiresAt: new Date(now + OFFLINE_DRAFT_TTL_MS).toISOString(),
    }

    expect(isDraftExpired(draft, now + 1000)).toBe(false)
    expect(isDraftExpired(draft, now + OFFLINE_DRAFT_TTL_MS + 1)).toBe(true)
    expect(validateDraftRecord(draft, 'user-a', now + 1000)).not.toBeNull()
    expect(validateDraftRecord(draft, 'user-b', now + 1000)).toBeNull()
    expect(validateDraftRecord(draft, 'user-a', now + OFFLINE_DRAFT_TTL_MS + 1)).toBeNull()
  })

  it('isolates drafts per user in IndexedDB, purges expired drafts, and degrades gracefully when unavailable', async () => {
    const storage = createIndexedDbDraftStorage(createFakeIdbFactory())
    expect(storage.isAvailable()).toBe(true)

    const t0 = 1_800_000_000_000
    await storage.saveDraft(
      'user-a',
      {
        title: 'Water valve leak',
        categoryName: 'Water Supply',
        categoryId: 'C003',
        description: 'Valve leaking near ward office.',
        jurisdictionId: 'jur-nanded',
        locality: 'Wazirabad',
      },
      t0,
    )

    // User B cannot read User A's local draft
    expect(await storage.loadDraft('user-b', t0 + 1000)).toBeNull()
    const loadedA = await storage.loadDraft('user-a', t0 + 1000)
    expect(loadedA?.title).toBe('Water valve leak')

    // Expired draft is purged on read
    expect(await storage.loadDraft('user-a', t0 + OFFLINE_DRAFT_TTL_MS + 5000)).toBeNull()
    expect(await storage.loadDraft('user-a', t0 + 1000)).toBeNull()

    // Clearing via empty fields removes record
    await storage.saveDraft(
      'user-a',
      {
        title: 'Temporary',
        categoryName: '',
        categoryId: '',
        description: '',
        jurisdictionId: '',
        locality: '',
      },
      t0,
    )
    expect(
      await storage.saveDraft(
        'user-a',
        {
          title: '   ',
          categoryName: '',
          categoryId: '',
          description: '',
          jurisdictionId: '',
          locality: '',
        },
        t0 + 10,
      ),
    ).toBeNull()
    expect(await storage.loadDraft('user-a', t0 + 20)).toBeNull()

    // Unavailable IndexedDB fallback
    const unavailable = createIndexedDbDraftStorage(null)
    expect(unavailable.isAvailable()).toBe(false)
    expect(await unavailable.loadDraft('user-a')).toBeNull()
  })

  it('auto-saves in NewGrievanceScreen, resumes safely without pre-checking confirmation, and clears on submit', async () => {
    const storage = createMemoryDraftStorage()
    const onCreated = vi.fn()

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: 'g-101',
          tracking_ref: 'LS-2026-DEADBEEF',
          title: 'Main pipe burst near school',
          description: 'Drinking water supply pipe burst near school gate since 6 AM.',
          category_id: 'C003',
          category_name: 'Water Supply',
          subcategory: 'Pipeline leakage',
          department_name: 'Water Supply Department',
          taluka_name: 'Nanded',
          locality: 'Shivaji Nagar',
          canonical_status: 'SUBMITTED',
          status_label: 'Submitted',
          priority: 'HIGH',
          is_sensitive: false,
          identity_hiding: false,
          sla_days: 3,
          sla_due_at: '2026-12-03T10:00:00Z',
          created_at: '2026-11-30T10:00:00Z',
          updated_at: '2026-11-30T10:00:00Z',
          status_history: [],
        }),
        { status: 201 },
      ),
    )
    vi.stubGlobal('localStorage', window.localStorage)

    // Mock Supabase session token lookup via authService test client
    const { setAuthClientForTests } = await import('../../services/authService')
    setAuthClientForTests({
      signInWithOtp: vi.fn(),
      getSession: vi.fn().mockResolvedValue({
        data: { session: { access_token: 'mock-token', user: { id: 'user-a' } } },
        error: null,
      }),
      signOut: vi.fn(),
      onAuthStateChange: vi.fn().mockReturnValue({
        data: { subscription: { unsubscribe: vi.fn() } },
      }),
      exchangeCodeForSession: vi.fn(),
      verifyOtp: vi.fn(),
    })

    const firstRender = render(
      <LocaleProvider>
        <NewGrievanceScreen
          citizenUserId="user-a"
          draftStorage={storage}
          categories={SAMPLE_CATEGORIES}
          jurisdictions={SAMPLE_JURISDICTIONS}
          catalogLoading={false}
          catalogError={null}
          onRetryCatalog={vi.fn()}
          onCreated={onCreated}
          onCancel={vi.fn()}
        />
      </LocaleProvider>,
    )

    fireEvent.change(screen.getByLabelText(/Complaint title/i), {
      target: { value: 'Main pipe burst near school' },
    })
    fireEvent.change(screen.getByLabelText(/^Category/i), { target: { value: 'Water Supply' } })
    fireEvent.change(screen.getByLabelText(/Subcategory/i), { target: { value: 'C003' } })
    fireEvent.change(screen.getByLabelText(/Complaint description/i), {
      target: { value: 'Drinking water supply pipe burst near school gate since 6 AM.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    fireEvent.change(screen.getByLabelText(/Taluka/i), { target: { value: 'jur-nanded' } })
    fireEvent.change(screen.getByLabelText(/Locality \/ Area/i), {
      target: { value: 'Shivaji Nagar' },
    })

    // Unmounting flushes the unsent draft to storage
    firstRender.unmount()

    const flushed = await storage.loadDraft('user-a')
    expect(flushed?.title).toBe('Main pipe burst near school')

    // Re-open form: recovery prompt appears
    render(
      <LocaleProvider>
        <NewGrievanceScreen
          citizenUserId="user-a"
          draftStorage={storage}
          categories={SAMPLE_CATEGORIES}
          jurisdictions={SAMPLE_JURISDICTIONS}
          catalogLoading={false}
          catalogError={null}
          onRetryCatalog={vi.fn()}
          onCreated={onCreated}
          onCancel={vi.fn()}
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText(/Resume your unsent local draft\?/i)).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Resume Draft/i }))

    expect(screen.getByLabelText(/Complaint title/i)).toHaveValue('Main pipe burst near school')
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    expect(screen.getByLabelText(/Locality \/ Area/i)).toHaveValue('Shivaji Nagar')
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    // Confirmation checkbox must remain unchecked until citizen reviews and confirms
    expect(screen.getByRole('checkbox')).not.toBeChecked()

    fireEvent.click(screen.getByRole('checkbox'))
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /Submit Grievance/i }))
    })

    await waitFor(() => {
      expect(onCreated).toHaveBeenCalledTimes(1)
    })
    expect(await storage.loadDraft('user-a')).toBeNull()
    setAuthClientForTests(null)
  })

  it('shows local draft recovery card on DashboardScreen and allows discarding', async () => {
    const storage = createMemoryDraftStorage()
    await storage.saveDraft('user-a', {
      title: 'Streetlight outage in Vazirabad',
      categoryName: '',
      categoryId: '',
      description: 'Streetlights off for 4 nights.',
      jurisdictionId: '',
      locality: 'Vazirabad',
    })

    const onResumeDraft = vi.fn()
    render(
      <LocaleProvider>
        <DashboardScreen
          profile={SAMPLE_PROFILE}
          grievanceData={{
            counts: { total: 0, under_review: 0, in_progress: 0, resolved: 0, closed: 0 },
            items: [],
          }}
          isLoading={false}
          errorMessage={null}
          onRetry={vi.fn()}
          onRaiseGrievance={vi.fn()}
          onResumeDraft={onResumeDraft}
          onViewAll={vi.fn()}
          onOpenDetail={vi.fn()}
          draftStorage={storage}
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(
        screen.getByText(/You have an unsent grievance draft on this device/i),
      ).toBeInTheDocument()
    })
    expect(screen.getByText('Streetlight outage in Vazirabad')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Resume Draft/i }))
    expect(onResumeDraft).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: /Discard Draft/i }))
    await waitFor(() => {
      expect(
        screen.queryByText(/You have an unsent grievance draft on this device/i),
      ).not.toBeInTheDocument()
    })
    expect(await storage.loadDraft('user-a')).toBeNull()
  })

  it('has zero axe accessibility violations on OfflineDraftBanner', async () => {
    const now = Date.now()
    const { container } = render(
      <LocaleProvider>
        <OfflineDraftBanner
          variant="dashboard"
          draft={{
            schemaVersion: OFFLINE_DRAFT_SCHEMA_VERSION,
            userId: 'user-a',
            status: 'LOCAL_DRAFT',
            title: 'Blocked drainage near bus stand',
            categoryName: '',
            categoryId: '',
            description: 'Overflowing drain.',
            jurisdictionId: '',
            locality: 'Bus Stand Road',
            savedAt: new Date(now).toISOString(),
            expiresAt: new Date(now + OFFLINE_DRAFT_TTL_MS).toISOString(),
          }}
          onResume={vi.fn()}
          onDiscard={vi.fn()}
        />
      </LocaleProvider>,
    )

    const results = await axe.run(container)
    expect(results.violations).toEqual([])
  })
})
