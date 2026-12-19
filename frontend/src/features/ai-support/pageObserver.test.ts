import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { captureSafePageObservation, observeLivePage } from './pageObserver'

describe('A08 Privacy-Safe Live Page Observer', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
    window.history.replaceState({}, '', '/?view=new_grievance')
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('excludes passwords, raw form values, private sections, and companion UI while capturing safe metadata', () => {
    document.body.innerHTML = `
      <main>
        <h1>Submit Grievance</h1>
        <input type="password" value="super-secret-pass" aria-label="Password" />
        <textarea aria-label="Description">My private complaint description 9876543210</textarea>
        <div data-private-content="true">
          <button type="button">Private Row Action</button>
        </div>
        <button type="button" data-support-target="citizen.submit_grievance" disabled>Submit Grievance</button>
        <div data-support-companion-root="true">
          <button type="button">Ask Sahayak</button>
        </div>
      </main>
    `

    const obs = captureSafePageObservation()
    const serialized = JSON.stringify(obs)

    expect(serialized).not.toContain('super-secret-pass')
    expect(serialized).not.toContain('My private complaint description')
    expect(serialized).not.toContain('9876543210')
    expect(serialized).not.toContain('Private Row Action')
    expect(serialized).not.toContain('Ask Sahayak')

    const submitEl = obs.elements.find((e) => e.element_id === 'citizen.submit_grievance')
    expect(submitEl).toBeDefined()
    expect(submitEl?.enabled).toBe(false)

    const descEl = obs.elements.find((e) => e.label === 'Description')
    expect(descEl?.validation_state).toBe('valid')
  })

  it('emits debounced updates on asynchronous DOM mutations', async () => {
    const snapshots: number[] = []
    const stop = observeLivePage((obs) => {
      snapshots.push(obs.elements.length)
    }, 30)

    const btn = document.createElement('button')
    btn.setAttribute('data-support-target', 'citizen.dynamic_async_btn')
    btn.textContent = 'Dynamic Async Action'
    document.body.appendChild(btn)

    await new Promise((r) => setTimeout(r, 80))
    stop()
    expect(snapshots.length).toBeGreaterThanOrEqual(2)
    expect(snapshots[snapshots.length - 1]).toBeGreaterThanOrEqual(1)
  })
})
