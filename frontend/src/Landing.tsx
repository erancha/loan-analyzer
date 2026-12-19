import { useState } from 'react'
import type { ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { withBold } from './check/emphasis.tsx'
import {
  APP_TAGLINE,
  APP_TITLE,
  DEMO_HINT,
  DEMO_LINK,
  DEMO_MARK,
  DEMO_PATH,
  INVITE_LINK,
  INVITE_MARK,
  LANDING_DETAILS,
  LANDING_LEAD,
  LANDING_NEW,
  LANDING_SOURCES_DETAIL,
  LANDING_STEPS,
  LESS,
  MORE,
  SOURCE_LINK,
  versionLine,
} from './copy.ts'
import { isFirstVisit } from './firstVisit.ts'
import { whatsAppInviteUrl } from './invite.ts'

const SOURCE_URL = 'https://github.com/erancha/loan-analyzer'
const SOURCES_DETAIL_ID = 'offer-sources'

/** A step's tail, with its link words opening the details at the sources detail. */
function StepTail({ text, link, onLink }: { text: string; link: string; onLink: () => void }) {
  const parts = text.split(link)
  if (parts.length !== 2) throw new Error(`step link "${link}" must occur once in "${text}"`)
  return (
    <>
      {parts[0]}
      <a
        href={`#${SOURCES_DETAIL_ID}`}
        onClick={(event) => {
          event.preventDefault()
          onLink()
        }}
      >
        {link}
      </a>
      {parts[1]}
    </>
  )
}

/** An emoji before a link's words, kept out of the link's accessible name and its underline. */
function LinkMark({ mark }: { mark: string }) {
  return (
    <span className="link-mark" aria-hidden="true">
      {mark}
    </span>
  )
}

/**
 * The link to the demo. It sits inside the card, on the line under the sign-in button, so a
 * phone's first screen shows it, and it flashes on every load of the page.
 */
export function DemoLink() {
  return (
    // The demo is this site's own page: its tab keeps the tie to this one, so the demo's link
    // into the analyzer can return here.
    <a
      href={DEMO_PATH}
      className="demo-link landing-flash"
      target="_blank"
      rel="opener"
      title={DEMO_HINT}
    >
      <LinkMark mark={DEMO_MARK} />
      {DEMO_LINK}
    </a>
  )
}

/**
 * The screens before sign-in: one card in the middle of the page, under the tab's icon, the
 * product name, the tagline and the line naming the running build. Signed out, the card pitches
 * the product over the sign-in button, with a line on what is new and a toggle that adds the
 * details, and links under the card invite a friend, then open the source; the other states show
 * only their own line.
 */
export function Landing({ pitch = false, children }: { pitch?: boolean; children: ReactNode }) {
  const [expanded, setExpanded] = useState(false)
  // A step's link opens the details and scrolls to the sources detail. The render is flushed
  // first, since the detail is in the page only while the details are open.
  const showSources = () => {
    flushSync(() => setExpanded(true))
    const sources = document.getElementById(SOURCES_DETAIL_ID)!
    sources.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
  // Opening the sign-in explanation folds the details back, so one subject is open at a time.
  const foldOnExplain = (event: { target: EventTarget }) => {
    const toggle = (event.target as Element).closest('.sign-in-why')
    if (toggle?.getAttribute('aria-expanded') === 'false') setExpanded(false)
  }
  return (
    <main className={isFirstVisit() ? 'landing landing-first-visit' : 'landing'}>
      <div className="landing-card" onClick={foldOnExplain}>
        <h1 className="app-heading">
          {/* The same file as the tab's icon, so the two cannot drift apart; decorative. */}
          <img className="app-icon" src="/favicon.svg" alt="" /> {APP_TITLE}
        </h1>
        {/* Siblings of the heading, so the heading's accessible name stays the bare title. */}
        <p className="app-tagline landing-flash">{APP_TAGLINE}</p>
        <p className="app-version">{versionLine(__APP_VERSION__, __APP_COMMIT_DATE__)}</p>
        {pitch && (
          <>
            <p className="landing-pitch">{withBold(LANDING_LEAD)}</p>
            <ol className="landing-steps">
              {LANDING_STEPS.map((step) => (
                <li key={step.title}>
                  <span>
                    <strong>{step.title}</strong>
                    {step.tail !== undefined && (
                      <>
                        {' '}
                        <StepTail
                          text={step.tail.text}
                          link={step.tail.link}
                          onLink={showSources}
                        />
                      </>
                    )}
                    : {withBold(step.text)}
                  </span>
                </li>
              ))}
            </ol>
            <p className="landing-new">{withBold(LANDING_NEW)}</p>
            {expanded && (
              <ul className="landing-details">
                {LANDING_DETAILS.map((detail) => (
                  <li key={detail}>
                    {detail === LANDING_SOURCES_DETAIL ? (
                      <span id={SOURCES_DETAIL_ID} className="landing-flash">
                        {withBold(detail)}
                      </span>
                    ) : (
                      withBold(detail)
                    )}
                  </li>
                ))}
              </ul>
            )}
            <button
              type="button"
              className="landing-more"
              aria-expanded={expanded}
              onClick={() => setExpanded(!expanded)}
            >
              {expanded ? LESS : MORE}
            </button>
          </>
        )}
        {children}
      </div>
      {pitch && (
        <footer className="landing-links">
          <a href={whatsAppInviteUrl()} target="_blank" rel="noreferrer">
            <LinkMark mark={INVITE_MARK} />
            {INVITE_LINK}
          </a>
          <a href={SOURCE_URL} target="_blank" rel="noreferrer">
            {SOURCE_LINK}
          </a>
        </footer>
      )}
    </main>
  )
}
