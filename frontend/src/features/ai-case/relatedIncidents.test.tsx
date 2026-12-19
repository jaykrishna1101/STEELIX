import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { RelatedIncidentsPanel } from './RelatedIncidentsPanel'
import type { RelatedIncidentDetectionResult } from './contracts'

describe('B05 RelatedIncidentsPanel', () => {
  it('renders related incident suggestions while preserving individual references', () => {
    const result: RelatedIncidentDetectionResult = {
      source_grievance_id: 'grv-1',
      preserve_individual_references: true,
      auto_merged: false,
      suggestions: [
        {
          target_grievance_id: 'grv-2',
          target_reference: 'LS-1002',
          match_type: 'multi_citizen_same_incident',
          similarity_score: 0.85,
          matched_signals: ['category_match', 'geo_proximity_250m'],
          explanation: 'Multiple reports near the same location; preserve both references.',
        },
      ],
    }

    render(
      <LocaleProvider>
        <RelatedIncidentsPanel result={result} />
      </LocaleProvider>,
    )

    expect(screen.getByText('Related & Duplicate Incidents')).toBeInTheDocument()
    expect(screen.getByText('LS-1002')).toBeInTheDocument()
    expect(screen.getByText(/Individual references preserved/i)).toBeInTheDocument()
  })
})
