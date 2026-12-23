/** demo.html's entry: loads the chosen demo's recording, installs the demo backend over fetch and
 * EventSource, then renders the real app under the demo's banner and playback bar.
 *
 * - The address names the demo (demo; the car loan unless it says mortgage) and whether the
 *   visitor drives the replay or watches it (mode; driving unless it says watch).
 * - A bare address, the landing page's link, first plays the opening: the landing page, its
 *   explanation of why to sign in with Google opened, a tap on its sign-in button, and the
 *   signed-in app. An address naming a mode or a demo time skips it.
 * - A jump in the replay loads the page again at the demo time it names (at, in seconds), keeping
 *   the demo, the mode, the speed and whether the replay was paused; a driven replay's step jump
 *   names the step instead (step, from 1). A first load, which names no demo time, waits paused
 *   under the bar's start panel, at DEMO_START_RATE until a watching visitor picks a speed; a
 *   demo or a mode picked there loads the page again with it, past the opening and with no taps
 *   on the panel's choices. Driving always plays at DEMO_START_RATE.
 */
import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from '../App.tsx'
import { DEMO_START_RATE } from '../copy.ts'
import '../styles/global.css'
import { createDemoBackend } from './backend.ts'
import type { Mode, Recording } from './backend.ts'
import { DemoBanner } from './DemoBanner.tsx'
import { DemoControls } from './DemoControls.tsx'
import type { Demo } from './DemoControls.tsx'
import { showEmphasis } from './emphasis.ts'
import { fillBox } from './fillBox.ts'
import { awaitGesture } from './gate.ts'
import { playOpening } from './opening.ts'
import { PACE } from './pace.ts'

// Each recording loads only when its demo is chosen.
const RECORDINGS = {
  loan: () => import('./recording.loan.json'),
  mortgage: () => import('./recording.mortgage.json'),
}

const params = new URLSearchParams(location.search)
const demo: Demo = params.get('demo') === 'mortgage' ? 'mortgage' : 'loan'
const mode: Mode = params.get('mode') === 'watch' ? 'watch' : 'drive'
// A jump or a restart names its demo time, a step jump its step; a first visit names neither, and
// waits for its start.
const firstVisit = !params.has('at') && !params.has('step')
// A choice on the start panel names the mode, so only an address that names none opens the
// landing page and shows the panel's choices by taps.
const opening = firstVisit && !params.has('mode')
// The replay opens the check its place shows. A refreshed address still names the check the
// replay had reached, which a replay starting earlier is not on.
if (location.hash !== '') history.replaceState(null, '', location.pathname + location.search)

async function main() {
  const recording = (await RECORDINGS[demo]()).default as Recording
  const backend = createDemoBackend(
    recording,
    PACE,
    fillBox,
    params.has('step')
      ? { step: Number(params.get('step')) }
      : Number(params.get('at') ?? 0) * 1000,
    { mode, awaitGesture, showEmphasis },
    { signedIn: !opening },
  )
  // Driving plays at the recording's own pace: the visitor's clicks set how fast it goes.
  backend.clock.setRate(mode === 'watch' && params.get('rate') === '2' ? 2 : DEMO_START_RATE)
  if (params.has('paused') || firstVisit) backend.clock.pause()
  window.fetch = backend.fetch as typeof window.fetch
  window.EventSource = backend.EventSource as unknown as typeof window.EventSource

  /** The page's address for a demo and mode, with the speed and what else it names. It names no
   * check, so a replay that ended on a folder's track starts again on the folder. */
  const address = (chosen: Mode, named: Record<string, string>, shown: Demo = demo) => {
    const query = new URLSearchParams({ demo: shown, mode: chosen, ...named })
    return `${location.pathname}?${query.toString()}`
  }
  const rate = () => String(backend.clock.rate())
  function seek(ms: number) {
    const named: Record<string, string> = { at: String(Math.round(ms / 1000)), rate: rate() }
    if (backend.clock.paused()) named.paused = ''
    location.replace(address(mode, named))
  }
  const goToStep = (step: number) => location.replace(address(mode, { step: String(step) }))
  const choose = (chosen: { demo: Demo; mode: Mode }) =>
    location.replace(address(chosen.mode, { rate: rate() }, chosen.demo))
  // Played outside React, so Strict Mode's second run of an effect plays it only once.
  const opened = opening ? playOpening(backend.signIn, PACE.tapMs) : Promise.resolve()

  /**
   * The bar and the app: the app mounted again once the opening signs in, so it asks again who is
   * signed in; the bar, with its start panel and the shade under it, only from then on, so the
   * opening shows the landing page as a visitor meets it.
   */
  function Root() {
    const [signedIn, setSignedIn] = useState(!opening)
    useEffect(() => {
      void opened.then(() => setSignedIn(true))
    }, [])
    return (
      <>
        {signedIn && (
          <DemoControls
            clock={backend.clock}
            totalMs={backend.totalMs}
            replay={backend.finished}
            seek={seek}
            start={firstVisit}
            tour={opening}
            demo={demo}
            mode={mode}
            progress={backend.progress}
            sends={backend.sends}
            choose={choose}
            step={backend.step}
            goToStep={goToStep}
          />
        )}
        <App key={String(signedIn)} />
      </>
    )
  }

  const root = document.getElementById('root')
  if (root === null) throw new Error('missing #root element')
  createRoot(root).render(
    <StrictMode>
      <DemoBanner demo={demo} replay={backend.finished} goToStep={goToStep} />
      <Root />
    </StrictMode>,
  )
}

void main()
