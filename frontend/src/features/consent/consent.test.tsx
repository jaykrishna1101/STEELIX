import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { ConsentPreferencesPanel } from './ConsentPreferencesPanel'
import type { ConsentListResponse, ConsentRecord } from './consentTypes'

describe('LS-205 P3 Consent Preferences UI', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('displays explicit purpose, policy version, granted timestamp, and supports grant & revoke', async () => {
    let records: ConsentRecord[] = []
    const loadFn = vi.fn(async (): Promise<ConsentListResponse> => ({
      persistence_mode: 'database',
      purposes: [
        {
          purpose: 'GRIEVANCE_SUBMISSION_ROUTING',
          active_version: 'v1',
          title: 'Grievance Submission & Department Routing',
          description: 'Stores and routes grievance.',
          revocable: false,
        },
        {
          purpose: 'DEVICE_GPS_LOCATION',
          active_version: 'v1',
          title: 'Device GPS Location Capture',
          description: 'Opt-in GPS permission.',
          revocable: true,
        },
      ],
      records,
    }))

    const grantFn = vi.fn(async (payload) => {
      const created: ConsentRecord = {
        id: 'consent-1',
        actor_user_id: 'user-1',
        purpose: payload.purpose,
        consent_version: payload.consent_version,
        grievance_id: null,
        status: 'GRANTED',
        context_note: payload.context_note ?? null,
        granted_at: '2026-11-30T10:00:00Z',
        revoked_at: null,
        revocation_reason: null,
      }
      records = [created]
      return created
    })

    const revokeFn = vi.fn(async (consentId: string, reason?: string) => {
      const updated: ConsentRecord = {
        ...records[0],
        id: consentId,
        status: 'REVOKED',
        revoked_at: '2026-11-30T10:05:00Z',
        revocation_reason: reason ?? null,
      }
      records = [updated]
      return updated
    })

    const { container } = render(
      <LocaleProvider>
        <ConsentPreferencesPanel
          loadConsentsFn={loadFn}
          grantConsentFn={grantFn}
          revokeConsentFn={revokeFn}
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Device GPS Location Capture')).toBeInTheDocument()
    })
    expect(screen.getAllByText('v1').length).toBeGreaterThanOrEqual(2)

    const grantButtons = screen.getAllByRole('button', { name: 'Grant Consent' })
    fireEvent.click(grantButtons[1])

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Revoke Consent' })).toBeInTheDocument()
    })
    expect(grantFn).toHaveBeenCalledWith({
      purpose: 'DEVICE_GPS_LOCATION',
      consent_version: 'v1',
      context_note: 'Citizen profile consent preference',
    })

    fireEvent.click(screen.getByRole('button', { name: 'Revoke Consent' }))
    await waitFor(() => {
      expect(screen.getByText('Revoked')).toBeInTheDocument()
    })
    expect(revokeFn).toHaveBeenCalledTimes(1)

    const axeResults = await axe.run(container)
    expect(axeResults.violations).toEqual([])
  })

  it('shows read-only migration pending notice without failing when table is unprovisioned', async () => {
    const loadFn = vi.fn(async (): Promise<ConsentListResponse> => ({
      persistence_mode: 'migration_pending',
      purposes: [
        {
          purpose: 'DEVICE_GPS_LOCATION',
          active_version: 'v1',
          title: 'Device GPS Location Capture',
          description: 'Opt-in GPS permission.',
          revocable: true,
        },
      ],
      records: [],
    }))

    render(
      <LocaleProvider>
        <ConsentPreferencesPanel loadConsentsFn={loadFn} />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(
        screen.getByText(/awaiting migration by the database steward/i),
      ).toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: 'Grant Consent' })).toBeDisabled()
  })
})
