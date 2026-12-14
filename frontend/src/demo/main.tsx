/** demo.html's entry: installs the demo backend over fetch and EventSource, then renders the real
 * app under the demo's banner and playback bar. A jump in the replay loads the page again at the
 * demo time it names (at, in seconds), keeping the speed and whether the replay was paused. */
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from '../App.tsx'
import '../styles/global.css'
import { createDemoBackend } from './backend.ts'
import { DemoBanner } from './DemoBanner.tsx'
import { DemoControls } from './DemoControls.tsx'
import { fillBox } from './fillBox.ts'
import { PACE } from './pace.ts'
import type { Recording } from './backend.ts'
import recording from './recording.json'

const params = new URLSearchParams(location.search)
const backend = createDemoBackend(
  recording as Recording,
  PACE,
  fillBox,
  Number(params.get('at') ?? 0) * 1000,
)
if (params.get('rate') === '2') backend.clock.setRate(2)
if (params.has('paused')) backend.clock.pause()

function seek(ms: number) {
  const at = new URLSearchParams({ at: String(Math.round(ms / 1000)) })
  if (backend.clock.rate() === 2) at.set('rate', '2')
  if (backend.clock.paused()) at.set('paused', '')
  location.replace(`${location.pathname}?${at.toString()}`)
}
window.fetch = backend.fetch as typeof window.fetch
window.EventSource = backend.EventSource as unknown as typeof window.EventSource

const root = document.getElementById('root')
if (root === null) throw new Error('missing #root element')
createRoot(root).render(
  <StrictMode>
    <DemoBanner replay={backend.finished} />
    <DemoControls
      clock={backend.clock}
      totalMs={backend.totalMs}
      replay={backend.finished}
      seek={seek}
    />
    <App />
  </StrictMode>,
)
