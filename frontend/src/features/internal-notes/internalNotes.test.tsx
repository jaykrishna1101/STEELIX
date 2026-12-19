import axe from 'axe-core'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { setAuthClientForTests } from '../../services/authService'
import { InternalOfficerNotesPanel } from './InternalOfficerNotesPanel'

describe('O12 InternalOfficerNotesPanel', () => {
  afterEach(() => {
    cleanup()
    setAuthClientForTests(null)
    vi.restoreAllMocks()
  })

  it('displays staff-only notes, appends new note, and passes axe check', async () => {
    setAuthClientForTests({
      signInWithOtp: vi.fn(),
      getSession: vi.fn().mockResolvedValue({
        data: { session: { access_token: 'tok', user: { id: '1', email: 'o@gov.in' } } },
        error: null,
      }),
      signOut: vi.fn(),
      onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
      exchangeCodeForSession: vi.fn(),
      verifyOtp: vi.fn(),
    })

    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            grievance_id: '00000000-0000-4000-8000-000000001201',
            tracking_ref: 'LS-2026-N12',
            storage_mode: 'database',
            items: [
              {
                id: 'n1',
                grievance_id: '00000000-0000-4000-8000-000000001201',
                author_user_id: 'u1',
                note_type: 'INVESTIGATION',
                note_body: 'Valve pressure checked by ward engineer.',
                is_internal_only: true,
                created_at: '2026-11-30T09:00:00Z',
              },
            ],
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: 'n2',
            grievance_id: '00000000-0000-4000-8000-000000001201',
            author_user_id: 'u1',
            note_type: 'INVESTIGATION',
            note_body: 'Contractor tender approved.',
            is_internal_only: true,
            created_at: '2026-11-30T10:00:00Z',
          }),
          { status: 201 },
        ),
      )

    const { container } = render(
      <LocaleProvider isAuthenticated>
        <InternalOfficerNotesPanel grievanceRefOrId="LS-2026-N12" />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Valve pressure checked by ward engineer.')).toBeTruthy()
    })

    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    expect(results.violations).toHaveLength(0)

    fireEvent.change(screen.getByLabelText('Internal note'), {
      target: { value: 'Contractor tender approved.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Add internal note' }))

    await waitFor(() => {
      expect(screen.getByText('Contractor tender approved.')).toBeTruthy()
    })
  })
})
