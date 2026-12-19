import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import { EvidenceDerivativeGallery } from './EvidenceDerivativeGallery'
import type { EvidenceValidationResponse } from './types'

const mockValidationResponse: EvidenceValidationResponse = {
  is_valid: true,
  verified_mime_type: 'image/jpeg',
  canonical_extension: 'jpg',
  original_size_bytes: 1048576,
  original_dimensions: [1200, 900],
  exif_stripped: true,
  orientation_corrected: true,
  storage_mode: 'in_memory',
  derivatives: [
    {
      derivative_type: 'THUMBNAIL',
      mime_type: 'image/webp',
      width: 200,
      height: 150,
      file_size_bytes: 15000,
      sha256: 'abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890',
      content_base64: 'UklGRhoAAABXRUJQVlA4TA0AAAAvAAAAEAcQERGIiP4H',
    },
    {
      derivative_type: 'PREVIEW',
      mime_type: 'image/webp',
      width: 800,
      height: 600,
      file_size_bytes: 90000,
      sha256: '123456abcdef7890123456abcdef7890123456abcdef7890123456abcdef7890',
      content_base64: 'UklGRhoAAABXRUJQVlA4TA0AAAAvAAAAEAcQERGIiP4H',
    },
  ],
}

describe('EvidenceDerivativeGallery', () => {
  it('renders fallback when no validation result is provided', () => {
    render(<EvidenceDerivativeGallery validationResult={null} />)
    expect(screen.getByText(/no evidence derivatives generated yet/i)).toBeInTheDocument()
  })

  it('renders sanitized evidence badges and derivative tabs', () => {
    render(<EvidenceDerivativeGallery validationResult={mockValidationResponse} />)

    expect(screen.getByTestId('evidence-derivative-gallery')).toBeInTheDocument()
    expect(screen.getByText(/exif & gps stripped/i)).toBeInTheDocument()
    expect(screen.getByText(/orientation normalized/i)).toBeInTheDocument()
    expect(screen.getByText(/1024 KB/i)).toBeInTheDocument()

    // Derivative tab buttons
    expect(screen.getByRole('button', { name: /THUMBNAIL/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /PREVIEW/i })).toBeInTheDocument()

    // Image alt
    const img = screen.getByRole('img', { name: /Derivative PREVIEW/i })
    expect(img).toBeInTheDocument()

    // Switch to thumbnail
    fireEvent.click(screen.getByRole('button', { name: /THUMBNAIL/i }))
    expect(screen.getByRole('img', { name: /Derivative THUMBNAIL/i })).toBeInTheDocument()
  })
})
