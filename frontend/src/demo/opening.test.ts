import { afterEach, expect, test, vi } from 'vitest'
import { OPENING_MS, WHY_OPEN_MS, WHY_TAP_MS, playOpening } from './opening.ts'

afterEach(() => {
  vi.useRealTimers()
  document.body.innerHTML = ''
})

const TAP_MS = 1000

const LANDING =
  '<button type="button" class="sign-in-button">G כניסה</button>' +
  '<button type="button" class="sign-in-why" aria-expanded="false">למה?</button>'

test('the opening shows the landing page, opens why to sign in with Google, then signs in', async () => {
  vi.useFakeTimers()
  document.body.innerHTML = LANDING
  const why = document.querySelector('.sign-in-why') as HTMLElement
  const opened = vi.fn()
  why.addEventListener('click', opened)
  const signIn = vi.fn()
  void playOpening(signIn, TAP_MS)

  await vi.advanceTimersByTimeAsync(OPENING_MS - 1)
  expect(document.querySelector('.demo-tap')).toBeNull()
  await vi.advanceTimersByTimeAsync(1)
  expect(document.querySelector('.demo-tap')).not.toBeNull()
  expect(opened).not.toHaveBeenCalled()
  await vi.advanceTimersByTimeAsync(WHY_TAP_MS)
  expect(opened).toHaveBeenCalledOnce()

  await vi.advanceTimersByTimeAsync(WHY_OPEN_MS + TAP_MS - 1)
  expect(signIn).not.toHaveBeenCalled()
  await vi.advanceTimersByTimeAsync(1)
  expect(signIn).toHaveBeenCalledOnce()
})

test('the opening adds a second and a half to the landing page and the sign-in tap', () => {
  expect(WHY_TAP_MS + WHY_OPEN_MS).toBe(1500)
})

test('an opening whose landing page shows no sign-in button fails', async () => {
  vi.useFakeTimers()
  document.body.innerHTML = '<button type="button" class="sign-in-why">למה?</button>'
  const opening = playOpening(() => {}, TAP_MS)
  const failed = expect(opening).rejects.toThrow('sign-in button')
  await vi.advanceTimersByTimeAsync(OPENING_MS + WHY_TAP_MS + WHY_OPEN_MS)
  await failed
})

test('an opening whose landing page shows no reason to sign in with Google fails', async () => {
  vi.useFakeTimers()
  document.body.innerHTML = '<button type="button" class="sign-in-button">G כניסה</button>'
  const opening = playOpening(() => {}, TAP_MS)
  const failed = expect(opening).rejects.toThrow('why to sign in')
  await vi.advanceTimersByTimeAsync(OPENING_MS)
  await failed
})
