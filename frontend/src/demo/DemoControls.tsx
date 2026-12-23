import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { createPortal } from 'react-dom'
import {
  DEMO_AHEAD,
  DEMO_BACK,
  DEMO_JUMP_SECONDS,
  DEMO_JUMP_SIGNS,
  DEMO_PAUSE,
  DEMO_PAUSE_HINT,
  DEMO_PROGRESS,
  DEMO_RESTART,
  DEMO_RESUME,
  DEMO_SPEED,
  DEMO_SPEED_HINTS,
  DEMO_START,
  DEMO_STEP_AHEAD,
  DEMO_STEP_BACK,
  DEMO_STEP_OF,
  DEMO_TO_END,
} from '../copy.ts'
import type { Mode } from './backend.ts'
import { EnterLink } from './DemoBanner.tsx'
import { showTap } from './fillBox.ts'
import { waitingSign } from './gate.ts'
import type { DemoClock, Rate } from './clock.ts'

/** What the start panel offers to replay. */
export type Demo = 'loan' | 'mortgage'
const DEMOS: Demo[] = ['loan', 'mortgage']
const MODES: Mode[] = ['drive', 'watch']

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

/** A share in whole percent, and the class of its quarter's colour: q1 below 25, q4 from 75. */
function progressOf(done: number, total: number): { percent: number; quarter: string } {
  const percent = total === 0 ? 0 : Math.min(100, Math.floor((done / total) * 100))
  return { percent, quarter: `demo-progress-q${Math.min(4, Math.floor(percent / 25) + 1)}` }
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
function useTapToPause(clock: DemoClock, off: boolean): Sign | null {
  const [sign, setSign] = useState<Sign | null>(null)
  useEffect(() => {
    if (off) return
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
  }, [clock, off])
  return sign
}

// How long a start panel a choice of the visitor loaded waits before it signs its start button.
const START_NUDGE_AFTER_MS = 2_000
const START_NUDGE_MS = 5_000

/** Puts the demo's waiting sign on the start button from that long after the panel opened, for
 * START_NUDGE_MS. */
function useStartNudge(afterMs: number) {
  const button = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    let sign: ReturnType<typeof waitingSign> | null = null
    const show = setTimeout(() => {
      if (button.current !== null) sign = waitingSign(button.current, null)
    }, afterMs)
    const hide = setTimeout(() => sign?.remove(), afterMs + START_NUDGE_MS)
    return () => {
      clearTimeout(show)
      clearTimeout(hide)
      sign?.remove()
    }
  }, [afterMs])
  return button
}

const TOUR_EVERY_MS = 1_000
// One beat after the tour's last tap.
const TOUR_MS = (DEMOS.length + MODES.length + 1) * TOUR_EVERY_MS

/**
 * Shows a visitor who has not touched the start panel what it offers: every TOUR_EVERY_MS a tap
 * sign lands on one of its choices, which shows as selected until the next, the other demo and
 * then the loaded one, the other mode and then the loaded one, so the panel ends as it opened.
 * The taps choose nothing, since a real choice loads the demo again; a panel such a choice loaded
 * (not on) shows none. Returns what to show as selected, where each choice registers its button,
 * and what ends the taps.
 */
function useChoiceTour(on: boolean, demo: Demo, mode: Mode) {
  const [shown, setShown] = useState({ demo, mode })
  // Key: a demo or a mode. Value: the button that chooses it.
  const buttons = useRef(new Map<Demo | Mode, HTMLButtonElement>())
  const timers = useRef<ReturnType<typeof setTimeout>[]>([])
  const stop = useCallback(() => {
    timers.current.forEach(clearTimeout)
    timers.current = []
    setShown({ demo, mode })
  }, [demo, mode])
  useEffect(() => {
    if (!on) return
    const stops = [
      ...[...DEMOS.filter((option) => option !== demo), demo].map((option) => ({
        tapped: option,
        shown: { demo: option, mode },
      })),
      ...[...MODES.filter((option) => option !== mode), mode].map((option) => ({
        tapped: option,
        shown: { demo, mode: option },
      })),
    ]
    timers.current = stops.map((next, index) =>
      setTimeout(
        () => {
          const button = buttons.current.get(next.tapped)
          if (button === undefined) throw new Error(`the start panel has no ${next.tapped} choice`)
          setShown(next.shown)
          showTap(button)
        },
        (index + 1) * TOUR_EVERY_MS,
      ),
    )
    return () => timers.current.forEach(clearTimeout)
  }, [on, demo, mode])
  const register = (option: Demo | Mode) => (button: HTMLButtonElement | null) => {
    if (button !== null) buttons.current.set(option, button)
  }
  return { shown, register, stop }
}

/**
 * The panel a first visit opens under the bar while the replay waits: which demo, the car loan
 * or the mortgage, whether the visitor drives or watches, and the button that
 * starts the replay, with a link under it that skips the demo for the analyzer. Watching, it adds
 * a button per speed, which sets the bar's, the replay's length at the chosen speed and how to
 * pause and jump, and the bar's speed control points at it; driving, the number of steps and that
 * the demo waits at each. Above the start button, a phone reads that a computer shows the demo
 * best. The page under it is shaded. On a first appearance (tour), a visitor who has not touched it
 * sees a tap on each choice (useChoiceTour); one who has not started then sees the start button
 * hold the demo's waiting sign for a while (useStartNudge).
 */
function StartPanel({
  demo,
  rate,
  totalMs,
  mode,
  sends,
  onSpeed,
  onDemo,
  onMode,
  onStart,
  toured,
}: {
  demo: Demo
  rate: Rate
  totalMs: number
  mode: Mode
  sends: number
  onSpeed: (rate: Rate) => void
  onDemo: (demo: Demo) => void
  onMode: (mode: Mode) => void
  onStart: () => void
  toured: boolean
}) {
  const startButton = useStartNudge(toured ? TOUR_MS : START_NUDGE_AFTER_MS)
  const tour = useChoiceTour(toured, demo, mode)
  return (
    <>
      {createPortal(<div className="demo-shade" aria-hidden="true" />, document.body)}
      <div
        className="demo-start"
        role="dialog"
        aria-label={DEMO_START.title}
        onPointerDownCapture={tour.stop}
        onKeyDownCapture={tour.stop}
      >
        <p className="demo-start-title">{DEMO_START.title}</p>
        <p className="demo-start-note demo-start-question">{DEMO_START.what}</p>
        <span className="opening-choices" role="group" aria-label={DEMO_START.what}>
          {DEMOS.map((option) => (
            <button
              key={option}
              type="button"
              className="opening-choice"
              aria-pressed={tour.shown.demo === option}
              ref={tour.register(option)}
              onClick={() => onDemo(option)}
            >
              {DEMO_START.demos[option]}
            </button>
          ))}
        </span>
        <p className="demo-start-note demo-start-question">{DEMO_START.how}</p>
        <span className="opening-choices" role="group" aria-label={DEMO_START.how}>
          {MODES.map((option) => (
            <button
              key={option}
              type="button"
              className="opening-choice"
              aria-pressed={tour.shown.mode === option}
              ref={tour.register(option)}
              onClick={() => onMode(option)}
            >
              {DEMO_START.modes[option]}
            </button>
          ))}
        </span>
        {mode === 'watch' && (
          <>
            <p className="demo-start-note demo-start-question">{DEMO_START.speed}</p>
            <span className="opening-choices">
              {RATES.map((option) => (
                <button
                  key={option}
                  type="button"
                  className="opening-choice"
                  aria-pressed={rate === option}
                  onClick={() => onSpeed(option)}
                >
                  {DEMO_SPEED_HINTS[option]}
                </button>
              ))}
            </span>
          </>
        )}
        {mode === 'drive' ? (
          <>
            <p className="demo-start-note">{DEMO_START.steps(sends)}</p>
            <p>{DEMO_START.drives}</p>
          </>
        ) : (
          <>
            <p className="demo-start-note">
              {DEMO_START.length(minutesAndSeconds(totalMs / rate))}
            </p>
            <p>{DEMO_START.pause}</p>
            <p>
              {DEMO_START.jumps.lead} <bdi dir="ltr">{DEMO_JUMP_SIGNS.back}</bdi>{' '}
              {DEMO_START.jumps.join}
              <bdi dir="ltr">{DEMO_JUMP_SIGNS.ahead}</bdi> {DEMO_START.jumps.rest}
            </p>
          </>
        )}
        <p className="demo-start-device">{DEMO_START.device}</p>
        {/* Focused, so the space bar starts the replay as it resumes it later. */}
        <button
          type="button"
          className="demo-start-button"
          ref={startButton}
          autoFocus
          onClick={onStart}
        >
          {DEMO_START.start}
        </button>
        <EnterLink label={DEMO_START.skip} className="demo-start-skip" />
      </div>
    </>
  )
}

/**
 * The demo's playback bar: pause and resume, a restart from the beginning at any point, jumps of
 * DEMO_JUMP_SECONDS back and ahead, a jump to the end, the speed (1× or 2×), and the time played
 * of the whole replay. On a phone, pause, restart and the jump to the end show their signs alone,
 * so the bar keeps to one row. A tap on the conversation and the space bar pause and resume too.
 * Once the replay ends, there is nothing left to hold or skip: pause and the jumps ahead are
 * disabled and taps change nothing. seek starts the replay again at a demo time within it. On a
 * first visit (start) the replay waits, paused, under a start panel, which the first resume
 * closes, from the panel, the bar or the space bar. A full-width progress bar under the buttons
 * fills with the time played, or, driving, with the gestures made, a colour per quarter.
 * Driving, the bar moves by steps, a step being one send of the person: a step back and ahead
 * (goToStep), the step ahead of the last and the jump to the end going to the end panel, and
 * which step the replay is on. The replay waits on the visitor's click at every gesture, at
 * normal speed, so it has no pause, no tap or space bar to pause, no jumps of ten seconds, no
 * speed and no time; the start panel's button alone starts it.
 */
export function DemoControls({
  clock,
  totalMs,
  replay,
  seek,
  start = false,
  tour = false,
  demo = 'loan',
  mode,
  progress,
  sends,
  choose,
  step,
  goToStep,
}: {
  clock: DemoClock
  totalMs: number
  replay: Promise<void>
  seek: (ms: number) => void
  start?: boolean
  /** Whether the start panel shows its choices by taps: on its first appearance, not when a choice
   * the visitor made there loaded it. */
  tour?: boolean
  /** Which demo is replayed, which the start panel shows chosen. */
  demo?: Demo
  mode: Mode
  /** The visitor's gestures made of all the replay asks for, when driving. */
  progress: () => { done: number; total: number }
  /** How many times the person sends in the recording. */
  sends: number
  /** Loads the demo again with the start panel's choice. */
  choose: (choice: { demo: Demo; mode: Mode }) => void
  /** Which step, one send of the person, the driven replay is on, of how many. */
  step: () => { current: number; total: number }
  /** Loads the driven demo again at the start of a step. */
  goToStep: (step: number) => void
}) {
  const bar = useBarUnderHeader()
  const paused = useSyncExternalStore(clock.subscribe, clock.paused)
  const rate = useSyncExternalStore(clock.subscribe, clock.rate)
  const [elapsed, setElapsed] = useState(clock.elapsed())
  const [ended, setEnded] = useState(false)
  const [starting, setStarting] = useState(start)
  if (starting && !paused) setStarting(false)
  // Counts the start panel's speed choices; each one remounts the bar's speed control, which
  // plays its ring again.
  const [rings, setRings] = useState(0)
  useEffect(() => {
    bar.classList.toggle('demo-starting', starting)
  }, [bar, starting])
  useEffect(() => {
    void replay.then(() => setEnded(true))
  }, [replay])
  useEffect(() => {
    const tick = setInterval(() => setElapsed(clock.elapsed()), TICK_MS)
    return () => clearInterval(tick)
  }, [clock])
  // Driving, the replay already waits on the visitor at every step, so there is nothing to hold.
  const sign = useTapToPause(clock, ended || mode === 'drive')
  const played = () => (ended ? totalMs : clock.elapsed())
  const made = progress()
  const at = step()
  // Once the replay ends, a step back shows the last step again from its start.
  const stepBack = ended ? at.total : at.current - 1
  const toEnd = (
    <button
      type="button"
      className="demo-step-ahead"
      aria-label={DEMO_TO_END}
      title={DEMO_TO_END}
      disabled={ended}
      onClick={() => (mode === 'drive' ? goToStep(at.total + 1) : seek(totalMs))}
    >
      <span className="demo-caption">{DEMO_TO_END}</span>
      <span aria-hidden="true">⇤</span>
    </button>
  )
  const shown =
    mode === 'drive'
      ? progressOf(made.done, made.total)
      : progressOf(ended ? totalMs : elapsed, totalMs)
  return createPortal(
    <>
      {sign !== null &&
        createPortal(
          <div className="demo-flash" aria-hidden="true" style={{ left: sign.x, top: sign.y }}>
            {sign.paused ? '⏸' : '▶'}
          </div>,
          document.body,
        )}
      {mode === 'watch' && (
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
      )}
      <button type="button" aria-label={DEMO_RESTART} title={DEMO_RESTART} onClick={() => seek(0)}>
        <span aria-hidden="true">↻</span>
        <span className="demo-caption">{DEMO_RESTART}</span>
      </button>
      {mode === 'drive' && (
        <>
          <button
            type="button"
            aria-label={DEMO_STEP_BACK}
            title={DEMO_STEP_BACK}
            disabled={stepBack < 1}
            onClick={() => goToStep(stepBack)}
          >
            <span aria-hidden="true">→</span>
            <span className="demo-caption">{DEMO_STEP_BACK}</span>
          </button>
          <span className="demo-step">{DEMO_STEP_OF(at.current, at.total)}</span>
          <button
            type="button"
            className="demo-step-ahead"
            aria-label={DEMO_STEP_AHEAD}
            title={DEMO_STEP_AHEAD}
            disabled={ended}
            onClick={() => goToStep(at.current + 1)}
          >
            <span className="demo-caption">{DEMO_STEP_AHEAD}</span>
            <span aria-hidden="true">←</span>
          </button>
          {toEnd}
        </>
      )}
      {mode === 'watch' && (
        <>
          <button
            type="button"
            dir="ltr"
            aria-label={DEMO_BACK}
            title={DEMO_BACK}
            onClick={() => seek(Math.max(0, played() - JUMP_MS))}
          >
            {DEMO_JUMP_SIGNS.back}
          </button>
          <button
            type="button"
            dir="ltr"
            aria-label={DEMO_AHEAD}
            title={DEMO_AHEAD}
            disabled={ended}
            onClick={() => seek(Math.min(totalMs, played() + JUMP_MS))}
          >
            {DEMO_JUMP_SIGNS.ahead}
          </button>
          {toEnd}
        </>
      )}
      {mode === 'watch' && (
        <span
          key={rings}
          role="group"
          aria-label={DEMO_SPEED}
          className={rings > 0 ? 'demo-speed demo-speed-ring' : 'demo-speed'}
        >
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
      )}
      {/* Digits and signs read left to right even on a right-to-left page, here, in the jumps
          and in the speeds. */}
      {mode === 'watch' && (
        <span className="demo-time" dir="ltr">
          {playbackTime(ended ? totalMs : elapsed, totalMs)}
        </span>
      )}
      <div
        className="demo-progress"
        role="progressbar"
        aria-label={DEMO_PROGRESS}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={shown.percent}
      >
        <div
          className={`demo-progress-fill ${shown.quarter}`}
          style={{ width: `${shown.percent}%` }}
        />
      </div>
      {starting && (
        <StartPanel
          toured={tour}
          rate={rate}
          totalMs={totalMs}
          demo={demo}
          mode={mode}
          sends={sends}
          onDemo={(option) => {
            if (option !== demo) choose({ demo: option, mode })
          }}
          onMode={(option) => {
            if (option !== mode) choose({ demo, mode: option })
          }}
          onSpeed={(option) => {
            clock.setRate(option)
            setRings(rings + 1)
          }}
          onStart={() => clock.resume()}
        />
      )}
    </>,
    bar,
  )
}
