import { expect, test } from '@playwright/test'

test('A07/A08 floating companion observes live DOM and highlights target in Chromium', async ({
  page,
}) => {
  let capturedObservationRoute = ''
  let capturedElementCount = 0

  await page.route('**/api/v1/ai/support/sessions', async (route) => {
    await route.fulfill({
      status: 201,
      contentType: 'application/json',
      body: JSON.stringify({
        session_id: '11111111-1111-1111-1111-111111111111',
        owner_type: 'anonymous',
        status: 'ACTIVE',
        preferred_language: 'en',
        anonymous_session_token: 'anon-e2e-token',
        expires_at: '2026-12-01T23:59:00Z',
        messages: [],
      }),
    })
  })

  await page.route('**/api/v1/ai/support/sessions/*/messages', async (route) => {
    const body = route.request().postDataJSON() as {
      page_observation?: { route?: string; elements?: unknown[] }
    }
    capturedObservationRoute = body.page_observation?.route ?? ''
    capturedElementCount = body.page_observation?.elements?.length ?? 0

    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        message_id: '22222222-2222-2222-2222-222222222222',
        session_id: '11111111-1111-1111-1111-111111111111',
        intent: 'support.app_navigation',
        confidence_band: 'high',
        clarification_needed: false,
        reply: 'Use the highlighted Emergency 112 link for immediate emergencies.',
        language: 'en',
        citations: [],
        suggested_actions: [],
        tool_executions: [{ tool_name: 'highlight_element', status: 'succeeded', duration_ms: 2 }],
        dynamic_guide_action: {
          action: 'highlight_element',
          target_id: 'citizen.emergency_112',
          explanation: 'Direct 112 emergency dialler.',
          expected_outcome: 'Opens tel:112',
          language: 'en',
          candidate_targets: [],
        },
        guidance_state: {
          status: 'GUIDING',
          goal: 'Where is emergency call?',
          current_route: '/track',
          page_state_revision: 1,
          highlighted_target: 'citizen.emergency_112',
          recommended_action: 'highlight_element',
          expected_outcome: 'Opens tel:112',
          observed_actions: [],
          completed_milestones: [],
          retry_count: 0,
        },
        emergency_bypass_triggered: false,
        handoff_recommended: false,
        provider_used: 'gemini',
        model_used: 'gemini-3.5-flash-lite',
        fallback_used: false,
        trace_id: 'tr_e2e',
      }),
    })
  })

  await page.goto('/track')

  const launcher = page.getByRole('button', { name: /Open LokSuno Support Assistant/i })
  await expect(launcher).toBeVisible()
  await launcher.click()

  const input = page.getByPlaceholder('Ask LokSuno Sahayak...')
  await input.fill('Where is the red emergency button?')
  await page.getByRole('button', { name: 'Send' }).click()

  await expect(
    page.getByText('Use the highlighted Emergency 112 link for immediate emergencies.'),
  ).toBeVisible()
  expect(capturedObservationRoute).toBe('/track')
  expect(capturedElementCount).toBeGreaterThan(0)

  // driver.js spotlight popover appears on the live DOM target
  await expect(page.locator('.driver-popover')).toBeVisible()
  await expect(page.locator('.driver-popover')).toContainText('Direct 112 emergency dialler.')
})
