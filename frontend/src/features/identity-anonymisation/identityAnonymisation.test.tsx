import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { AnonymisationInspector } from './AnonymisationInspector'
import type { AnonymisedGrievanceProjection } from './types'

const mockProjection: AnonymisedGrievanceProjection = {
  id: 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee',
  tracking_ref: 'LS-2026-TEST444',
  title: 'Water Pipe Leakage on Airport Road',
  canonical_status: 'IN_PROGRESS',
  priority: 'MEDIUM',
  category_name: 'Water Supply',
  broad_locality: 'Airport Road',
  broad_taluka: 'Nanded',
  pseudonym_reporter: 'Citizen #f8a12c',
  masked_contact: null,
  exact_coordinates_withheld: true,
  is_sensitive: false,
  redacted_fields: ['exact_gps_coordinates', 'citizen_full_name', 'raw_complaint_text'],
  created_at: '2026-11-28T10:00:00Z',
  updated_at: '2026-11-28T12:00:00Z',
}

describe('AnonymisationInspector', () => {
  it('renders fallback when no projection is provided', () => {
    render(<AnonymisationInspector projection={null} />)
    expect(screen.getByText(/no grievance projection loaded/i)).toBeInTheDocument()
  })

  it('renders projection details with pseudonym and security badges', () => {
    const handleAudienceChange = vi.fn()
    render(
      <AnonymisationInspector
        projection={mockProjection}
        onAudienceChange={handleAudienceChange}
      />
    )

    expect(screen.getByTestId('anonymisation-inspector')).toBeInTheDocument()
    expect(screen.getByText('LS-2026-TEST444')).toBeInTheDocument()
    expect(screen.getByText('Citizen #f8a12c')).toBeInTheDocument()
    expect(screen.getByText(/exact gps coordinates withheld/i)).toBeInTheDocument()
    expect(screen.getByText(/exact_gps_coordinates, citizen_full_name, raw_complaint_text/i)).toBeInTheDocument()

    // Test audience switch button
    const openDataBtn = screen.getByRole('button', { name: /OPEN_DATA/i })
    fireEvent.click(openDataBtn)
    expect(handleAudienceChange).toHaveBeenCalledWith('OPEN_DATA')
  })
})
