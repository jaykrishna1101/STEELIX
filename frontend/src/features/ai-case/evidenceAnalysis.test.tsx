import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { EvidenceAnalysisCard } from './EvidenceAnalysisCard'
import type { EvidenceAnalysisResult } from './contracts'

describe('B02 EvidenceAnalysisCard', () => {
  it('renders cautious observations, quality feedback, and advisory disclaimer', () => {
    const sample: EvidenceAnalysisResult = {
      evidence_id: 'ev-1',
      mime_type: 'image/jpeg',
      visible_observations: [
        { label: 'road_surface_damage', detail: 'Possible road surface damage referenced', confidence: 0.71 },
      ],
      issue_characteristics: ['road_surface_damage'],
      relevance_hint: 'Attachment aligns with citizen description, subject to officer verification.',
      quality_feedback: 'Image resolution is low; a clearer photo may help.',
      confidence: 0.58,
      confidence_band: 'low',
      uncertainty_notes: ['Low image dimensions'],
      is_official_verification: false,
    }

    render(
      <LocaleProvider>
        <EvidenceAnalysisCard analysis={sample} />
      </LocaleProvider>,
    )

    expect(screen.getByText('AI Evidence Summary')).toBeInTheDocument()
    expect(screen.getByText(/Image resolution is low/)).toBeInTheDocument()
    expect(screen.getByText(/advisory only and require officer verification/i)).toBeInTheDocument()
  })

  it('renders loading and error states cleanly', () => {
    const { rerender } = render(
      <LocaleProvider>
        <EvidenceAnalysisCard analysis={null} isLoading />
      </LocaleProvider>,
    )
    expect(screen.getByRole('status')).toHaveTextContent(/Analysing uploaded evidence/i)

    rerender(
      <LocaleProvider>
        <EvidenceAnalysisCard analysis={null} error="Unsupported file type" />
      </LocaleProvider>,
    )
    expect(screen.getByRole('alert')).toHaveTextContent('Unsupported file type')
  })
})
