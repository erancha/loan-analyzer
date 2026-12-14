import { useEffect, useState, useSyncExternalStore } from 'react'
import { createPortal } from 'react-dom'
import {
  DEMO_AHEAD,
  DEMO_BACK,
  DEMO_JUMP_SECONDS,
  DEMO_PAUSE,
  DEMO_PAUSE_HINT,
  DEMO_RESTART,
  DEMO_RESUME,
  DEMO_SPEED,
  DEMO_SPEED_HINTS,
} from '../copy.ts'
import type { DemoClock, Rate } from './clock.ts'

const RATES: Rate[] = [1, 2]
const JUMP_MS = DEMO_JUMP_SECONDS * 1000
// How often the shown time catches up with the clock while it runs.
const TICK_MS = 250
// How long the sign of a tap's pause or resume stays over the conversation.
const SIGN_MS = 600
// What already does something when tapped, so a tap on it is not a pause.
const CONTROLS = 'a, button, input, textarea, select, label, summary, [role="button"]'
// Where a space types or presses, so it is not a pause.
const TYPING = 'input, textarea, select, button, [contenteditable]'

function minutesAndSeconds(ms: number): string {
  const seconds = Math.floor(ms / 1000)
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

/** The demo time played over its total, as a video player shows them: "0:42 / 2:05". */
export function playbackTime(elapsedMs: number, totalMs: number): string {
  return `${minutesAndSeconds(Math.min(elapsedMs, totalMs))} / ${minutesAndSeconds(totalMs)}`
}

/**
 * The bar right under the app's header, the one place the page leaves for it: the shell lays out
 * its header and main as a column, so a bar placed between them takes its own row and covers
 * nothing. The app draws its header after it signs in, so the bar waits for it.
 */
function useBarUnderHeader(): HTMLElement {
  const [bar] = useState(() => {
    const element = document.createElement('div')
    element.className = 'demo-controls'
    return element
  })
  useEffect(() => {
    const place = () => {
      const header = document.querySelector('.shell-header')
      if (header !== null && header.nextElementSibling !== bar) header.after(bar)
    }
    place()
    const observer = new MutationObserver(place)
    observer.observe(document.body, { childList: true, subtree: true })
    return () => {
      observer.disconnect()
      bar.remove()
    }
  }, [bar])
  return bar
}

/** The sign a tap or the space bar leaves for a moment: the state it put the replay in, and the
 * point it shows at, the conversation's middle. */
interface Sign {
  paused: boolean
  x: number
  y: number
}

/**
 * Pause and resume without reaching for the bar, the way a video player takes them: a tap on the
 * conversation's surface, which on a phone is under the visitor's thumb, and on a computer the
 * space bar. A tap on anything that already does something (a button, a link, a box) keeps doing
 * that, and a scroll fires no tap. Each toggle shows a sign for a moment, since the conversation
 * itself does not change when it pauses.
 */
function useTapToPause(clock: DemoClock, ended: boolean): Sign | null {
  const [sign, setSign] = useState<Sign | null>(null)
  useEffect(() => {
    if (ended) return
    let hide: ReturnType<typeof setTimeout> | undefined
    const toggle = () => {
      if (clock.paused()) clock.resume()
      else clock.pause()
      const log = document.querySelector('.chat-log')
      const area =
        log === null
          ? { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight }
          : log.getBoundingClientRect()
      setSign({
        paused: clock.paused(),
        x: area.left + area.width / 2,
        y: area.top + area.height / 2,
      })
      clearTimeout(hide)
      hide = setTimeout(() => setSign(null), SIGN_MS)
    }
    const onClick = (event: MouseEvent) => {
      const target = event.target
      if (!(target instanceof Element) || target.closest('.chat-log') === null) return
      if (target.closest(CONTROLS) !== null) return
      const selection = window.getSelection()
      if (selection !== null && !selection.isCollapsed) return
      toggle()
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== ' ' || event.repeat) return
      if (event.target instanceof Element && event.target.closest(TYPING) !== null) return
      event.preventDefault()
      toggle()
    }
    document.addEventListener('click', onClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('click', onClick)
      document.removeEventListener('keydown', onKey)
      clearTimeout(hide)
    }
  }, [clock, ended])
  return sign
}

/**
 * The demo's playback bar: pause and resume, a restart from the beginning at any point, jumps of
 * DEMO_JUMP_SECONDS back and ahead, the speed (1× or 2×), and the time played of the whole
 * replay. On a phone, pause and restart show their signs alone, so the bar keeps to one row. A tap
 * on the conversation and the space bar pause and resume too. Once the replay ends, there is
 * nothing left to hold: pause is disabled and taps change nothing. seek starts the replay again
 * at a demo time within it.
 */
export function DemoControls({
  clock,
  totalMs,
  replay,
  seek,
}: {
  clock: DemoClock
  totalMs: number
  replay: Promise<void>
  seek: (ms: number) => void
}) {
  const bar = useBarUnderHeader()
  const paused = useSyncExternalStore(clock.subscribe, clock.paused)
  const rate = useSyncExternalStore(clock.subscribe, clock.rate)
  const [elapsed, setElapsed] = useState(clock.elapsed())
  const [ended, setEnded] = useState(false)
  useEffect(() => {
    void replay.then(() => setEnded(true))
  }, [replay])
  useEffect(() => {
    const tick = setInterval(() => setElapsed(clock.elapsed()), TICK_MS)
    return () => clearInterval(tick)
  }, [clock])
  const sign = useTapToPause(clock, ended)
  const played = () => (ended ? totalMs : clock.elapsed())
  return createPortal(
    <>
      {sign !== null &&
        createPortal(
          <div className="demo-flash" aria-hidden="true" style={{ left: sign.x, top: sign.y }}>
            {sign.paused ? '⏸' : '▶'}
          </div>,
          document.body,
        )}
      <button
        type="button"
        aria-label={paused ? DEMO_RESUME : DEMO_PAUSE}
        title={DEMO_PAUSE_HINT}
        disabled={ended}
        onClick={() => (paused ? clock.resume() : clock.pause())}
      >
        <span aria-hidden="true">{paused ? '▶' : '⏸'}</span>
        <span className="demo-caption">{paused ? DEMO_RESUME : DEMO_PAUSE}</span>
      </button>
      <button type="button" aria-label={DEMO_RESTART} title={DEMO_RESTART} onClick={() => seek(0)}>
        <span aria-hidden="true">↻</span>
        <span className="demo-caption">{DEMO_RESTART}</span>
      </button>
      <button
        type="button"
        dir="ltr"
        aria-label={DEMO_BACK}
        title={DEMO_BACK}
        onClick={() => seek(Math.max(0, played() - JUMP_MS))}
      >
        −{DEMO_JUMP_SECONDS}
      </button>
      <button
        type="button"
        dir="ltr"
        aria-label={DEMO_AHEAD}
        title={DEMO_AHEAD}
        disabled={ended}
        onClick={() => seek(Math.min(totalMs, played() + JUMP_MS))}
      >
        +{DEMO_JUMP_SECONDS}
      </button>
      <span role="group" aria-label={DEMO_SPEED} className="demo-speed">
        {RATES.map((option) => (
          <button
            key={option}
            type="button"
            dir="ltr"
            title={DEMO_SPEED_HINTS[option]}
            aria-pressed={rate === option}
            onClick={() => clock.setRate(option)}
          >
            {option}×
          </button>
        ))}
      </span>
      {/* Digits and signs read left to right even on a right-to-left page, here, in the jumps
          and in the speeds. */}
      <span className="demo-time" dir="ltr">
        {playbackTime(ended ? totalMs : elapsed, totalMs)}
      </span>
    </>,
    bar,
  )
}
