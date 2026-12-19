import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import { OperationalReplayStudio } from './OperationalReplayStudio'
import type { OperationalReplayResponse } from './types'

const mockTimeline: OperationalReplayResponse = {
  grievance_id: '12345678-1234-1234-1234-123456789abc',
  tracking_ref: 'LS-2026-REPLAY99',
  total_events: 2,
  storage_mode: 'persisted',
  events: [
    {
      event_id: 'EVT-001',
      event_type: 'STATUS_TRANSITION',
      timestamp: '2026-11-20T10:00:00Z',
      actor_kind: 'CITIZEN',
      summary: "Grievance registered in status 'SUBMITTED'",
      payload: { to_status: 'SUBMITTED' },
      sequence_index: 0,
    },
    {
      event_id: 'EVT-002',
      event_type: 'STATUS_TRANSITION',
      timestamp: '2026-11-22T14:30:00Z',
      actor_kind: 'OFFICER',
      summary: "Status changed from 'SUBMITTED' to 'IN_PROGRESS'",
      payload: { from_status: 'SUBMITTED', to_status: 'IN_PROGRESS' },
      sequence_index: 1,
    },
  ],
}

describe('OperationalReplayStudio', () => {
  it('renders fallback when no timeline provided', () => {
    render(<OperationalReplayStudio timeline={null} />)
    expect(screen.getByText(/no operational events recorded/i)).toBeInTheDocument()
  })

  it('renders scrubber slider, reconstructed state banner, and advances step', () => {
    render(<OperationalReplayStudio timeline={mockTimeline} />)

    expect(screen.getByTestId('operational-replay-studio')).toBeInTheDocument()
    expect(screen.getByText(/LS-2026-REPLAY99/i)).toBeInTheDocument()
    expect(screen.getByText('Step 1 of 2')).toBeInTheDocument()
    expect(screen.getByText('SUBMITTED')).toBeInTheDocument()

    // Step forward button
    const forwardBtn = screen.getByRole('button', { name: '▶' })
    fireEvent.click(forwardBtn)

    expect(screen.getByText('Step 2 of 2')).toBeInTheDocument()
    expect(screen.getByText('IN_PROGRESS')).toBeInTheDocument()
  })
})
