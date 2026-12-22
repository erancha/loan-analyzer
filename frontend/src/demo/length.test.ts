import { expect, test, vi } from 'vitest'
import { DEMO_SECONDS, DEMO_STEPS } from '../copy.ts'
import { createDemoBackend } from './backend.ts'
import type { Recording } from './backend.ts'
import { PACE } from './pace.ts'
import recording from './recording.loan.json'

test("the seconds the demo's link promises are its length at 1×", async () => {
  vi.useFakeTimers()
  try {
    const started = Date.now()
    const backend = createDemoBackend(recording as Recording, PACE, () => () => {})
    await vi.runAllTimersAsync()
    await backend.finished
    // To the nearest ten seconds, so a small change to the recording keeps the link's promise.
    expect(Math.round((Date.now() - started) / 10_000) * 10).toBe(DEMO_SECONDS)
  } finally {
    vi.useRealTimers()
  }
})

test('the steps the demo link promises are the sends of the recording', () => {
  expect(createDemoBackend(recording as Recording, PACE, () => () => {}).sends).toBe(DEMO_STEPS)
})
