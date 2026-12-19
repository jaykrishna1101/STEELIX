import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Open311AdapterSandbox } from './Open311AdapterSandbox'
import * as open311Api from './api'

describe('Open311AdapterSandbox UI Component', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.spyOn(open311Api, 'fetchOpen311Services').mockResolvedValue([
      {
        service_code: 'ROAD_POTHOLE',
        service_name: 'Pothole or Road Damage',
        description: 'Road potholes, craters, or asphalt breakdown',
        metadata: true,
        type: 'realtime',
        keywords: ['road', 'pothole'],
        group: 'infrastructure',
      },
      {
        service_code: 'WATER_LEAK',
        service_name: 'Water Pipe Leakage',
        description: 'Broken water mains or pipe leaks',
        metadata: true,
        type: 'realtime',
        keywords: ['water', 'leak'],
        group: 'utilities',
      },
    ])
  })

  it('renders Open311 service catalog and form elements', async () => {
    render(<Open311AdapterSandbox />)

    expect(screen.getByRole('heading', { name: /Open311 GeoReport v2 Integration/i })).toBeInTheDocument()

    await waitFor(() => {
      expect(screen.getByText('Pothole or Road Damage')).toBeInTheDocument()
      expect(screen.getByText('Water Pipe Leakage')).toBeInTheDocument()
    })
  })

  it('submits a new Open311 request and displays reference ID', async () => {
    vi.spyOn(open311Api, 'createOpen311Request').mockResolvedValue([
      {
        service_request_id: '311-TEST9999',
        service_notice: 'The request has been accepted by LokSuno intake engine.',
        account_id: 'citizen-123',
      },
    ])

    render(<Open311AdapterSandbox />)

    await waitFor(() => {
      expect(screen.getByText('Pothole or Road Damage')).toBeInTheDocument()
    })

    const descInput = screen.getByLabelText(/Description/i)
    fireEvent.change(descInput, { target: { value: 'Severe road crater on Station Road' } })

    const submitBtn = screen.getByRole('button', { name: /Submit Open311 Request/i })
    fireEvent.click(submitBtn)

    await waitFor(() => {
      expect(screen.getByText(/311-TEST9999/)).toBeInTheDocument()
    })
  })
})
