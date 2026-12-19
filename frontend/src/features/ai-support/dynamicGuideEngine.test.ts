import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { registerAppElements } from './appIntelligence'
import { clearActiveHighlight, executeDynamicGuideAction } from './dynamicGuideEngine'

describe('A08 Dynamic Guide Highlighting Engine', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
  })

  afterEach(() => {
    clearActiveHighlight()
    vi.restoreAllMocks()
  })

  it('rejects arbitrary CSS/JS selectors and recovers cleanly on missing targets', async () => {
    const missingSpy = vi.fn()
    const bad = await executeDynamicGuideAction(
      {
        action: 'highlight_element',
        target_id: 'button[onclick="alert(1)"]',
        explanation: 'Unsafe selector',
        language: 'en',
        candidate_targets: [],
      },
      { onMissingTarget: missingSpy },
    )
    expect(bad).toBe(false)
    expect(missingSpy).toHaveBeenCalled()
  })

  it('highlights newly registered elements and waits for delayed DOM rendering', async () => {
    registerAppElements([
      {
        element_id: 'citizen.newly_added_widget',
        accessible_name: 'Ward Summary',
        element_type: 'button',
        purpose: 'Download ward summary',
        page: '/',
        feature: 'Ward Summary',
        available_interaction: 'click',
        prerequisites: [],
        expected_outcome: 'Summary opens',
        required_permissions: 'public',
        help_text: 'Ward summary control',
      },
    ])

    setTimeout(() => {
      const btn = document.createElement('button')
      btn.setAttribute('data-support-target', 'citizen.newly_added_widget')
      btn.textContent = 'Ward Summary'
      document.body.appendChild(btn)
    }, 30)

    const ok = await executeDynamicGuideAction({
      action: 'highlight_element',
      target_id: 'citizen.newly_added_widget',
      explanation: 'Click Ward Summary to view ward stats.',
      expected_outcome: 'Summary opens',
      language: 'en',
      candidate_targets: [],
    })
    expect(ok).toBe(true)
  })
})
