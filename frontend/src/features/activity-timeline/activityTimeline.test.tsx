import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { CitizenActivityTimeline } from './CitizenActivityTimeline'
import type { CitizenActivityTimelineResponse } from './timelineTypes'

describe('LS-206 C10 Citizen Activity Timeline UI', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('renders live status transitions + allowlisted audit milestones and supports filtering', async () => {
    const loadTimeline = vi.fn(async (): Promise<CitizenActivityTimelineResponse> => ({
      grievance_id: 'g-1',
      tracking_ref: 'LS-2026-TL001',
      current_status: 'IN_PROGRESS',
      current_status_label: 'In Progress',
      items: [
        {
          id: 'status:1',
          source: 'status_history',
          occurred_at: '2026-11-30T08:00:00Z',
          event_type: 'STATUS_TRANSITION',
          status_code: 'SUBMITTED',
          status_label: 'Submitted',
          actor_role: 'citizen',
          reason_code: 'CITIZEN_SUBMITTED',
          safe_note: 'Grievance submitted via LokSuno citizen portal.',
          safe_details: {},
        },
        {
          id: 'audit:2',
          source: 'audit_event',
          occurred_at: '2026-11-30T08:05:00Z',
          event_type: 'AUDIT_MILESTONE',
          status_code: null,
          status_label: null,
          actor_role: 'citizen',
          reason_code: 'RECEIPT_DOWNLOADED',
          safe_note: null,
          safe_details: { tracking_ref: 'LS-2026-TL001' },
        },
        {
          id: 'status:3',
          source: 'status_history',
          occurred_at: '2026-11-30T08:15:00Z',
          event_type: 'STATUS_TRANSITION',
          status_code: 'IN_PROGRESS',
          status_label: 'In Progress',
          actor_role: 'officer',
          reason_code: 'OFFICER_STARTED',
          safe_note: 'Field inspection scheduled.',
          safe_details: {},
        },
      ],
    }))

    const { container } = render(
      <LocaleProvider>
        <CitizenActivityTimeline
          trackingRef="LS-2026-TL001"
          fallbackHistory={[]}
          loadTimelineFn={loadTimeline}
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Acknowledgement receipt downloaded')).toBeInTheDocument()
    })
    expect(screen.getByText('Field inspection scheduled.')).toBeInTheDocument()
    expect(screen.getByText('Department Officer')).toBeInTheDocument()

    // Filter to Milestones only
    fireEvent.click(screen.getByRole('button', { name: 'Milestones' }))
    expect(screen.getByText('Acknowledgement receipt downloaded')).toBeInTheDocument()
    expect(screen.queryByText('Field inspection scheduled.')).not.toBeInTheDocument()

    // Filter to Status updates only
    fireEvent.click(screen.getByRole('button', { name: 'Status updates' }))
    expect(screen.queryByText('Acknowledgement receipt downloaded')).not.toBeInTheDocument()
    expect(screen.getByText('Field inspection scheduled.')).toBeInTheDocument()

    // Back to All
    fireEvent.click(screen.getByRole('button', { name: 'All' }))
    expect(screen.getByText('Acknowledgement receipt downloaded')).toBeInTheDocument()

    const axeResults = await axe.run(container)
    expect(axeResults.violations).toEqual([])
  })

  it('falls back seamlessly to status_history if timeline endpoint fails', async () => {
    const loadTimeline = vi.fn().mockRejectedValue(new Error('404'))

    render(
      <LocaleProvider>
        <CitizenActivityTimeline
          trackingRef="LS-2026-TL002"
          fallbackHistory={[
            {
              id: 'hist-1',
              from_status: null,
              to_status: 'SUBMITTED',
              to_status_label: 'Submitted',
              actor_kind: 'citizen',
              reason_code: 'CITIZEN_SUBMITTED',
              safe_note: 'Grievance submitted via LokSuno citizen portal.',
              created_at: '2026-11-30T08:00:00Z',
            },
          ]}
          loadTimelineFn={loadTimeline}
        />
      </LocaleProvider>,
    )

    await waitFor(() => {
      expect(loadTimeline).toHaveBeenCalledWith('LS-2026-TL002')
    })
    expect(screen.getByText('Grievance submitted via LokSuno citizen portal.')).toBeInTheDocument()
  })
})
