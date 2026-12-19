import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import { NotificationOutboxMonitor } from './NotificationOutboxMonitor'
import type { OutboxListResponse } from './types'

const mockOutbox: OutboxListResponse = {
  total: 2,
  storage_mode: 'persisted',
  items: [
    {
      id: '11111111-2222-3333-4444-555555555555',
      recipient_email: 'user@nanded.gov.in',
      subject: 'Grievance Registered',
      body_text: 'Your case has been registered.',
      status: 'SENT',
      retry_count: 0,
      max_retries: 5,
      idempotency_key: 'NOTIF-01',
      next_retry_at: '2026-11-28T10:00:00Z',
      sent_at: '2026-11-28T10:01:00Z',
      created_at: '2026-11-28T10:00:00Z',
    },
    {
      id: '22222222-3333-4444-5555-666666666666',
      recipient_email: 'officer@nanded.gov.in',
      subject: 'SLA Escalation Alert',
      body_text: 'A high priority grievance requires review.',
      status: 'PENDING',
      retry_count: 1,
      max_retries: 5,
      idempotency_key: 'NOTIF-02',
      next_retry_at: '2026-11-28T10:10:00Z',
      sent_at: null,
      created_at: '2026-11-28T10:05:00Z',
    },
  ],
}

describe('NotificationOutboxMonitor', () => {
  it('renders fallback when no outbox data is provided', () => {
    render(<NotificationOutboxMonitor initialOutbox={null} />)
    expect(screen.getByText(/no outbox notifications found/i)).toBeInTheDocument()
  })

  it('renders outbox queue table with delivery badges and dispatch button', () => {
    render(<NotificationOutboxMonitor initialOutbox={mockOutbox} />)

    expect(screen.getByTestId('notification-outbox-monitor')).toBeInTheDocument()
    expect(screen.getByText(/transactional notification outbox/i)).toBeInTheDocument()
    expect(screen.getByText('user@nanded.gov.in')).toBeInTheDocument()
    expect(screen.getByText('SENT')).toBeInTheDocument()
    expect(screen.getByText('PENDING')).toBeInTheDocument()

    // Dispatch button
    const btn = screen.getByRole('button', { name: /dispatch outbox/i })
    expect(btn).toBeInTheDocument()
    fireEvent.click(btn)
  })
})
