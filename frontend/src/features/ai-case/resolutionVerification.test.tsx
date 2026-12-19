import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { LocaleProvider } from '../../i18n/LocaleContext'
import { ResolutionVerificationCard } from './ResolutionVerificationCard'
import type { ResolutionVerificationResult } from './contracts'

describe('B08 ResolutionVerificationCard', () => {
  it('renders citizen explanation and unresolved points for dispute assistance', () => {
    const verification: ResolutionVerificationResult = {
      grievance_id: 'grv-801',
      resolution_summary: 'Inspected street area.',
      addressed_points: [],
      unresolved_points: ['No post-resolution photo attached.'],
      citizen_explanation: 'Some points remain unverified; you may submit feedback.',
      recommends_reopen_or_dispute: true,
      confidence: 0.58,
      official_status_changed: false,
    }

    render(
      <LocaleProvider>
        <ResolutionVerificationCard verification={verification} />
      </LocaleProvider>,
    )

    expect(screen.getByText('AI Resolution Verification')).toBeInTheDocument()
    expect(screen.getByText(/No post-resolution photo attached/i)).toBeInTheDocument()
  })
})
