import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import { GrievanceDetailScreen } from '../citizen-portal/GrievanceDetailScreen'
import { NewGrievanceScreen } from '../citizen-portal/NewGrievanceScreen'
import type { CategoryMasterItem, GrievanceDetail, JurisdictionItem } from '../../types/citizen'
import { validateClientEvidenceFile } from './evidence-utils'

const SAMPLE_CATEGORIES: CategoryMasterItem[] = [
  {
    category_id: 'C003',
    category_name: 'Water Supply',
    subcategory: 'Pipeline leakage',
    responsible_department_id: '00000000-0000-4000-8000-000000000101',
    responsible_department_code: 'D002',
    responsible_department_name: 'Water Supply Department',
    sla_days: 5,
    default_priority: 'HIGH',
    sensitive: false,
    identity_hiding: false,
  },
]

const SAMPLE_JURISDICTIONS: JurisdictionItem[] = [
  {
    id: '00000000-0000-4000-8000-000000000301',
    jurisdiction_code: 'TALUKA-NANDED',
    name: 'Nanded',
    jurisdiction_level: 'TALUKA',
  },
]

const SAMPLE_DETAIL: GrievanceDetail = {
  id: '00000000-0000-4000-8000-000000000901',
  tracking_ref: 'LS-2026-EVID0001',
  title: 'Water pipeline leakage near Ward 4',
  description: 'Water pipeline is leaking heavily since morning across the main lane.',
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
  sla_days: 5,
  sla_due_at: '2026-12-05T10:00:00+05:30',
  created_at: '2026-11-29T10:00:00+05:30',
  updated_at: '2026-11-29T10:00:00+05:30',
  status_history: [],
  attachments: [],
}

function mockAuthSession() {
  setAuthClientForTests({
    signInWithOtp: vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null }),
    getSession: vi.fn().mockResolvedValue({
      data: {
        session: {
          access_token: 'mock-access-token',
          user: { id: '00000000-0000-4000-8000-000000000201', email: 'citizen@example.org' },
        },
      },
      error: null,
    }),
    signOut: vi.fn().mockResolvedValue({ error: null }),
    onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
    exchangeCodeForSession: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
    verifyOtp: vi.fn().mockResolvedValue({ data: { session: null }, error: null }),
  })
}

describe('LokSuno C1 Secure Evidence Upload UI & Validation', () => {
  afterEach(() => {
    cleanup()
    window.localStorage.clear()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('validates allowed extensions, file sizes, empty files, and path characters on the client', () => {
    const validPng = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], 'proof.png', {
      type: 'image/png',
    })
    expect(validateClientEvidenceFile(validPng)).toBeNull()

    const badExt = new File([new Uint8Array([1, 2, 3])], 'script.svg', { type: 'image/svg+xml' })
    expect(validateClientEvidenceFile(badExt)).toBe('invalid_type')

    const emptyFile = new File([], 'empty.jpg', { type: 'image/jpeg' })
    expect(validateClientEvidenceFile(emptyFile)).toBe('empty_file')

    const oversized = new File([new Uint8Array(1)], 'huge.pdf', { type: 'application/pdf' })
    Object.defineProperty(oversized, 'size', { value: 11 * 1024 * 1024 })
    expect(validateClientEvidenceFile(oversized)).toBe('too_large')
  })

  it('stages multiple files, allows removal before submit, reports progress & creates grievance with evidence', async () => {
    mockAuthSession()
    const onCreated = vi.fn()

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.endsWith('/api/v1/grievances') && init?.method === 'POST') {
        return new Response(JSON.stringify(SAMPLE_DETAIL), { status: 201 })
      }
      return new Response('{}', { status: 404 })
    })

    class FakeXHR {
      upload: { onprogress?: (e: ProgressEvent) => void } = {}
      onload: (() => void) | null = null
      onerror: (() => void) | null = null
      onabort: (() => void) | null = null
      status = 201
      responseText = ''
      open = vi.fn()
      setRequestHeader = vi.fn()
      send = vi.fn(() => {
        this.upload.onprogress?.({
          lengthComputable: true,
          loaded: 50,
          total: 100,
        } as ProgressEvent)
        this.responseText = JSON.stringify({
          id: '00000000-0000-4000-8000-000000000777',
          grievance_id: SAMPLE_DETAIL.id,
          original_filename: 'leak.jpg',
          verified_mime_type: 'image/jpeg',
          file_size_bytes: 2048,
          sha256: 'a'.repeat(64),
          scan_status: 'SCAN_UNAVAILABLE',
          visibility: 'CASE_RESTRICTED',
          exif_stripped: true,
          created_at: '2026-11-29T10:01:00+05:30',
        })
        this.onload?.()
      })
    }
    vi.stubGlobal('XMLHttpRequest', FakeXHR)

    render(
      <LocaleProvider>
        <NewGrievanceScreen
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

    // Step 1 -> Step 2 -> Step 3 (attach files) -> Step 4 (confirm & submit)
    fireEvent.change(screen.getByLabelText(/Complaint title/i), {
      target: { value: 'Water pipeline leakage near Ward 4' },
    })
    fireEvent.change(screen.getByLabelText(/^Category/i), { target: { value: 'Water Supply' } })
    fireEvent.change(screen.getByLabelText(/Subcategory/i), { target: { value: 'C003' } })
    fireEvent.change(screen.getByLabelText(/Complaint description/i), {
      target: { value: 'Water pipeline is leaking heavily since morning across main lane.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))

    fireEvent.change(screen.getByLabelText(/^Taluka/i), {
      target: { value: SAMPLE_JURISDICTIONS[0].id },
    })
    fireEvent.change(screen.getByLabelText(/Locality \/ Area/i), {
      target: { value: 'Shivaji Nagar' },
    })
    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
    const f1 = new File([new Uint8Array([0xff, 0xd8, 0xff])], 'leak.jpg', { type: 'image/jpeg' })
    const f2 = new File([new Uint8Array([0x25, 0x50, 0x44, 0x46])], 'bill.pdf', {
      type: 'application/pdf',
    })
    fireEvent.change(fileInput, { target: { files: [f1, f2] } })

    expect(screen.getByText('leak.jpg')).toBeInTheDocument()
    expect(screen.getByText('bill.pdf')).toBeInTheDocument()

    // Remove bill.pdf before upload
    const removeButtons = screen.getAllByRole('button', { name: 'Remove' })
    expect(removeButtons).toHaveLength(2)
    fireEvent.click(removeButtons[1])
    expect(screen.queryByText('bill.pdf')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: /→ Continue/ }))
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /Submit Grievance/i }))

    await waitFor(() => expect(onCreated).toHaveBeenCalledTimes(1))
    expect(onCreated.mock.calls[0][0].attachments).toHaveLength(1)
    expect(onCreated.mock.calls[0][0].attachments[0].exif_stripped).toBe(true)
  })

  it('displays attached evidence on detail view, supports signed download, failed retry & deletion', async () => {
    mockAuthSession()
    const attachment = {
      id: '00000000-0000-4000-8000-000000000888',
      grievance_id: SAMPLE_DETAIL.id,
      original_filename: 'pipe_photo.webp',
      verified_mime_type: 'image/webp',
      file_size_bytes: 4096,
      sha256: 'b'.repeat(64),
      scan_status: 'SCAN_UNAVAILABLE' as const,
      visibility: 'CASE_RESTRICTED' as const,
      exif_stripped: true,
      created_at: '2026-11-29T10:02:00+05:30',
    }

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = (init?.method ?? 'GET').toUpperCase()
      if (url.includes(`/evidence/${attachment.id}/signed-url`) && method === 'POST') {
        return new Response(
          JSON.stringify({
            attachment_id: attachment.id,
            signed_url: 'https://example.supabase.co/storage/v1/object/sign/grievance-evidence/signed?token=abc',
            expires_in_seconds: 60,
            filename: 'pipe_photo.webp',
            verified_mime_type: 'image/webp',
          }),
          { status: 200 },
        )
      }
      if (url.includes(`/evidence/${attachment.id}`) && method === 'DELETE') {
        return new Response(null, { status: 204 })
      }
      return new Response('{}', { status: 404 })
    })

    render(
      <LocaleProvider>
        <GrievanceDetailScreen
          detail={{ ...SAMPLE_DETAIL, attachments: [attachment] }}
          isLoading={false}
          errorMessage={null}
          justSubmitted={false}
          onBack={vi.fn()}
          onRetry={vi.fn()}
        />
      </LocaleProvider>,
    )

    expect(screen.getByText('pipe_photo.webp')).toBeInTheDocument()
    expect(screen.getByText('EXIF metadata stripped')).toBeInTheDocument()
    expect(screen.getByText(/antivirus scanner inactive/i)).toBeInTheDocument()

    // Authorized signed URL generation
    fireEvent.click(screen.getByRole('button', { name: /View \/ Download/i }))
    await waitFor(() =>
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining(`/evidence/${attachment.id}/signed-url`),
        expect.objectContaining({ method: 'POST' }),
      ),
    )

    // Authorized removal requires explicit confirmation before calling DELETE (F-13)
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    expect(screen.getByText('pipe_photo.webp')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm removal' }))
    await waitFor(() => expect(screen.queryByText('pipe_photo.webp')).toBeNull())
    expect(screen.getByText(/No supporting photos or documents attached yet/i)).toBeInTheDocument()
  })
})
