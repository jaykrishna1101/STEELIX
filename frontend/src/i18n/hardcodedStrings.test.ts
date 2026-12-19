/**
 * Adapted from Claude-Office's tests/hardcoded-strings.test.ts pattern.
 * Ensures no citizen-facing JSX component leaks untranslated English text or labels
 * outside the typed locale catalogs.
 */
import { describe, expect, it } from 'vitest'

const RAW_CITIZEN_SOURCES = import.meta.glob(
  [
    '../components/*.tsx',
    '../accessibility/*.tsx',
    '!../accessibility/*.test.tsx',
    '../layouts/*.tsx',
    '../features/citizen-portal/*.tsx',
    '!../features/citizen-portal/*.test.tsx',
  ],
  {
    eager: true,
    query: '?raw',
    import: 'default',
  },
) as Record<string, string>

// Matches plain text words between JSX tags (ignoring expressions inside {...})
const JSX_TEXT = />([^<>{}]*[A-Za-z]{3,}[^<>{}]*)</g
// Matches readable string attributes carrying literal English text
const READ_ATTR = /\b(title|aria-label|placeholder|alt)="([^"]*[A-Za-z][^"]*)"/g

function scanHardcodedStrings(sourcePath: string, content: string): string[] {
  const lines = content.split('\n')
  const findings: string[] = []

  lines.forEach((line, index) => {
    const trimmed = line.trim()
    if (trimmed.startsWith('//') || trimmed.startsWith('*') || trimmed.startsWith('/*')) {
      return
    }
    for (const match of line.matchAll(JSX_TEXT)) {
      const text = match[1].trim()
      if (!text || /[=;]|=>|\)\s*$/.test(text)) continue
      // Skip TypeScript generic return/callback fragments (e.g. `>Promise<`, `(prev =>`)
      const around = line.slice(Math.max(0, (match.index ?? 0) - 24), (match.index ?? 0) + match[0].length + 24)
      if (text === 'Promise' || text.startsWith('(') || around.includes('=>')) continue
      findings.push(`${sourcePath}:${index + 1}: "${text}"`)
    }
    for (const match of line.matchAll(READ_ATTR)) {
      findings.push(`${sourcePath}:${index + 1}: ${match[1]}="${match[2]}"`)
    }
  })

  return findings
}

describe('LokSuno citizen UI has no hardcoded visible English strings', () => {
  const entries = Object.entries(RAW_CITIZEN_SOURCES).sort(([a], [b]) => a.localeCompare(b))

  it('covers all citizen UI modules', () => {
    expect(entries.length).toBeGreaterThanOrEqual(20)
  })

  it.each(entries)('%s routes visible strings through t()', (sourcePath, content) => {
    expect(scanHardcodedStrings(sourcePath, content)).toEqual([])
  })
})
