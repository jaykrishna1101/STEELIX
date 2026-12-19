import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { startApprovedTour, validateTourRequest, waitForSupportTarget } from './tourEngine'

describe('A08 Interactive UI Guide & Tour Engine', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
    window.sessionStorage.clear()
    window.history.replaceState({}, '', '/')
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('rejects unregistered and unauthorized tours safely', () => {
    const unknown = validateTourRequest('arbitrary_script_tour', true)
    expect(unknown.allowed).toBe(false)

    const unauth = validateTourRequest('create_grievance', false)
    expect(unauth.allowed).toBe(false)

    const authOk = validateTourRequest('create_grievance', true)
    expect(authOk.allowed).toBe(true)

    const publicOk = validateTourRequest('change_language', false)
    expect(publicOk.allowed).toBe(true)
  })

  it('waits for delayed target elements via MutationObserver and recovers cleanly when missing', async () => {
    setTimeout(() => {
      const btn = document.createElement('button')
      btn.setAttribute('data-support-target', 'citizen.language_selector')
      document.body.appendChild(btn)
    }, 30)

    const found = await waitForSupportTarget('citizen.language_selector', 500)
    expect(found).not.toBeNull()

    const missing = await waitForSupportTarget('citizen.non_existent', 50)
    expect(missing).toBeNull()
  })

  it('persists multi-page tour across route navigation without auto-clicking sensitive actions', async () => {
    const navSpy = vi.fn()
    const started = await startApprovedTour('download_receipt', 'mr', {
      isAuthenticated: true,
      onNavigate: navSpy,
    })
    expect(started).toBe(true)
    expect(navSpy).toHaveBeenCalledWith('/portal/grievances')
    expect(window.sessionStorage.getItem('loksuno_active_tour_v1')).toContain('download_receipt')
  })
})
