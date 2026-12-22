import { useEffect, useId, useState } from 'react'
import {
  DEMO_BANNER,
  DEMO_ENDED,
  DEMO_ENTER,
  DEMO_NOTICE_CLOSE,
  DEMO_UNAVAILABLE,
} from '../copy.ts'
import { NEW_CHECK } from '../shell/copy.ts'
import { DEMO_UNAVAILABLE_EVENT } from './backend.ts'
import { holdButtons } from './holdButtons.ts'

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

/** The panel the end of the replay brings: the demo is over, and a button into the analyzer,
 * whose landing page explains the rest. It closes to leave the replay's last screen in view. */
function EndedPanel({ onClose }: { onClose: () => void }) {
  const titleId = useId()
  return (
    <div className="demo-ended" role="dialog" aria-labelledby={titleId}>
      <CloseButton onClose={onClose} />
      <p id={titleId} className="demo-ended-title">
        {DEMO_ENDED.title}
      </p>
      <EnterLink label={DEMO_ENDED.enter} className="primary" />
    </div>
  )
}

/**
 * What demo.html shows over the replayed check: the banner that says the page is a recording, and,
 * once the visitor tries an action only a server could carry out, a notice that it is unavailable
 * here, with a link into the analyzer. The notice stays until closed and returns with the next
 * such action. Once the replay ends, a panel says the demo is over, with the same link.
 *
 * Until the replay ends, the button that opens a new check is disabled, so a visitor is not led
 * out of the recording midway.
 */
export function DemoBanner({ replay }: { replay: Promise<void> }) {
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
      {ended && <EndedPanel onClose={() => setEnded(false)} />}
    </>
  )
}
