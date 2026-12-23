import { Fragment, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { FOLD_ID } from '../check/RecommendationCard.tsx'
import {
  DEMO_BANNER,
  DEMO_ENDED,
  DEMO_ENTER,
  DEMO_NOTICE_CLOSE,
  DEMO_STEPS_NAMED,
  DEMO_UNAVAILABLE,
} from '../copy.ts'
import { NEW_CHECK } from '../shell/copy.ts'
import { DEMO_UNAVAILABLE_EVENT } from './backend.ts'
import { holdButtons } from './holdButtons.ts'
import type { Demo } from './DemoControls.tsx'

/**
 * Whether the tab the demo was opened from is still open on this site. The landing page's demo
 * link keeps the tie between the two tabs; a tab that moved to another site refuses the read of
 * its address with a SecurityError.
 */
function openedFromAnalyzerTab(): boolean {
  const opener = window.opener as Window | null
  if (opener === null || opener.closed) return false
  try {
    return opener.location.origin === location.origin
  } catch (caught) {
    if (caught instanceof DOMException && caught.name === 'SecurityError') return false
    throw caught
  }
}

/**
 * The link into the analyzer. It closes the demo's tab when the tab it was opened from still
 * shows the analyzer, so the visitor returns there; otherwise, or when the browser refuses the
 * close, it loads the analyzer in the demo's tab.
 */
export function EnterLink({
  label = DEMO_ENTER,
  className,
}: {
  label?: string
  className?: string
}) {
  return (
    <a
      href="/"
      className={className}
      onClick={() => {
        if (openedFromAnalyzerTab()) window.close()
      }}
    >
      {label}
    </a>
  )
}

function CloseButton({ onClose }: { onClose: () => void }) {
  return (
    <button type="button" className="link-button" aria-label={DEMO_NOTICE_CLOSE} onClick={onClose}>
      ✕
    </button>
  )
}

// The page shows one pane at a time below this width (global.css switches its layout there too).
const ONE_PANE = '(max-width: 899px)'

/**
 * Where the end panel goes on a phone, so it covers nothing the replay ended on: right after the
 * checks list, when the replay ended on the list's pane; else right before the recommendation's
 * table of figures, or, on a page with none, before the chat's latest comparison with the
 * averages. Null on a page with none of them.
 */
function resultInPage(): { result: Element; side: 'before' | 'after' } | null {
  const list = document.querySelector('.check-page[data-active-pane="side"] .checks-list')
  if (list !== null) return { result: list, side: 'after' }
  const comparison = [...document.querySelectorAll('.refinance-table')].at(-1)
  const result = document.getElementById(FOLD_ID) ?? comparison?.closest('.bubble') ?? null
  return result === null ? null : { result, side: 'before' }
}

/**
 * Where the end panel goes on a phone: a place in the page beside the result the replay ended on
 * (resultInPage), so the panel covers neither it nor the gain's popup over the recommendation.
 * Null on a computer, whose panel floats at the bottom of the window, and on a
 * page with no such result.
 */
function usePlaceInPage(): HTMLElement | null {
  const [place] = useState(() => {
    if (resultInPage() === null || !window.matchMedia(ONE_PANE).matches) return null
    const made = document.createElement('div')
    made.className = 'demo-ended-place'
    return made
  })
  useLayoutEffect(() => {
    if (place === null) return
    const found = resultInPage()
    if (found === null) throw new Error('the result left before the end panel was placed')
    found.result[found.side](place)
    return () => place.remove()
  }, [place])
  return place
}

// How long the end panel is read before the steps of its claims become links, so a visitor
// reads the summary before leaving it for a step.
export const LESSON_LINKS_AFTER_MS = 5_000

/** The panel the end of the replay brings: the demo is over, what that demo showed with the steps
 * that show each claim, and a button into the analyzer, whose landing page explains the rest. From
 * LESSON_LINKS_AFTER_MS on, a claim's steps restart the replay at the first of them, which plays
 * on to this panel again. On a phone it sits in the page and scrolls into view.
 * It closes to leave the replay's last screen in view. */
function EndedPanel({
  demo,
  onClose,
  goToStep,
}: {
  demo: Demo
  onClose: () => void
  goToStep: (step: number) => void
}) {
  const { lessons, closing } = DEMO_ENDED.demos[demo]
  const titleId = useId()
  const [linked, setLinked] = useState(false)
  useEffect(() => {
    const link = setTimeout(() => setLinked(true), LESSON_LINKS_AFTER_MS)
    return () => clearTimeout(link)
  }, [])
  const place = usePlaceInPage()
  const panel = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (place !== null) panel.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [place])
  const shown = (
    <div ref={panel} className="demo-ended" role="dialog" aria-labelledby={titleId}>
      <CloseButton onClose={onClose} />
      <p id={titleId} className="demo-ended-title">
        {DEMO_ENDED.title}
      </p>
      <p>
        {lessons.map(({ said, steps, then }) => {
          const named = `(${DEMO_STEPS_NAMED(steps)})`
          return (
            <Fragment key={named}>
              {said}{' '}
              {linked ? (
                <button
                  type="button"
                  className="link-button demo-ended-steps"
                  onClick={() => goToStep(steps[0])}
                >
                  {named}
                </button>
              ) : (
                <span className="demo-ended-steps">{named}</span>
              )}
              {then}
            </Fragment>
          )
        })}
        {closing}
      </p>
      <EnterLink label={DEMO_ENDED.enter} className="primary" />
    </div>
  )
  return place === null ? shown : createPortal(shown, place)
}

/**
 * What demo.html shows over the replayed check: the banner that says the page is a recording, and,
 * once the visitor tries an action only a server could carry out, a notice that it is unavailable
 * here, with a link into the analyzer. The notice stays until closed and returns with the next
 * such action. Once the replay ends, a panel says the demo is over and what it showed, with the
 * same link.
 *
 * Until the replay ends, the button that opens a new check is disabled, so a visitor is not led
 * out of the recording midway.
 */
export function DemoBanner({
  demo = 'loan',
  replay,
  goToStep,
}: {
  /** Which demo is replayed, whose lessons the end panel gives. */
  demo?: Demo
  replay: Promise<void>
  goToStep: (step: number) => void
}) {
  const [unavailable, setUnavailable] = useState(false)
  const [ended, setEnded] = useState(false)
  useEffect(() => {
    const release = holdButtons(NEW_CHECK)
    void replay.then(() => {
      release()
      setEnded(true)
    })
    return release
  }, [replay])
  useEffect(() => {
    const show = () => setUnavailable(true)
    window.addEventListener(DEMO_UNAVAILABLE_EVENT, show)
    return () => window.removeEventListener(DEMO_UNAVAILABLE_EVENT, show)
  }, [])
  return (
    <>
      <p className="demo-banner">{DEMO_BANNER}</p>
      {unavailable && (
        <p className="demo-notice" role="status">
          {DEMO_UNAVAILABLE} <EnterLink />.
          <CloseButton onClose={() => setUnavailable(false)} />
        </p>
      )}
      {ended && <EndedPanel demo={demo} onClose={() => setEnded(false)} goToStep={goToStep} />}
    </>
  )
}
