import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import { RedactionEditor } from './RedactionEditor'

describe('RedactionEditor', () => {
  it('renders editor fields, style dropdown, and bounding box controls', () => {
    render(
      <RedactionEditor
        attachmentId="11111111-2222-3333-4444-555555555555"
        imageBase64="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
      />
    )

    expect(screen.getByTestId('evidence-redaction-editor')).toBeInTheDocument()
    expect(screen.getByText(/visual evidence redaction/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/redaction method/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/redaction justification/i)).toBeInTheDocument()

    // Default 1 region box exists
    expect(screen.getByText(/redaction regions \(1\)/i)).toBeInTheDocument()

    // Add another region
    fireEvent.click(screen.getByRole('button', { name: /\+ add region/i }))
    expect(screen.getByText(/redaction regions \(2\)/i)).toBeInTheDocument()
  })

  it('validates minimum reason length on submission', async () => {
    render(
      <RedactionEditor
        attachmentId="11111111-2222-3333-4444-555555555555"
        imageBase64="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
      />
    )

    // Submit with empty reason
    fireEvent.click(screen.getByRole('button', { name: /apply redaction/i }))
    expect(
      screen.getByText(/justification of at least 3 characters is required/i)
    ).toBeInTheDocument()
  })
})
