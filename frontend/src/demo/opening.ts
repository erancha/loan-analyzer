/**
 * The demo's opening on a first visit, which the visitor only watches: the landing page for
 * OPENING_MS; a tap on why to sign in with Google, whose explanation then stays open for
 * WHY_OPEN_MS, so the visitor learns it is there; the sign of a tap on the Google sign-in button;
 * then signIn, which shows the signed-in app the replay runs in. Nothing leaves for Google.
 */
import { showTap } from './fillBox.ts'

export const OPENING_MS = 1000
/** How long the tap's sign on the toggle shows before the explanation opens. */
export const WHY_TAP_MS = 500
/** How long the explanation stays in view, enough to see it is there, not to read it. */
export const WHY_OPEN_MS = 1000

const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** Plays the opening; tapMs is how long the tap's sign shows before the sign-in it marks. */
export async function playOpening(signIn: () => void, tapMs: number): Promise<void> {
  await delay(OPENING_MS)
  const why = document.querySelector<HTMLElement>('.sign-in-why')
  if (why === null) throw new Error('the landing page shows no toggle of why to sign in')
  showTap(why)
  await delay(WHY_TAP_MS)
  why.click()
  await delay(WHY_OPEN_MS)
  const button = document.querySelector('.sign-in-button')
  if (button === null) throw new Error('the landing page shows no sign-in button')
  showTap(button)
  await delay(tapMs)
  signIn()
}
