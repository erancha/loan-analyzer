import { type ReactNode, useEffect, useId, useRef, useState } from 'react'

interface AskProps {
  /** The words on the page the question is about. */
  children: ReactNode
  /** What the link in the tooltip says. */
  link: string
  /** Sends the question to the conversation; null while the check takes no request. */
  onAsk: (() => void) | null
}

/** How long the tooltip stays after the pointer leaves, so the pointer can cross to its link. */
const CLOSE_DELAY_MS = 300

interface TipProps {
  /** The words on the page the tooltip is about. */
  children: ReactNode
  /** The tooltip's content; close shuts it. */
  tip: (close: () => void) => ReactNode
}

/**
 * Words of a card with a tooltip under them, marked by a dotted line. The tooltip opens on hover,
 * on keyboard focus and on a tap, and closes on Escape or once the pointer and the focus have both
 * left.
 */
function WordsTip({ children, tip }: TipProps) {
  const [open, setOpen] = useState(false)
  const tipId = useId()
  const closing = useRef<number | undefined>(undefined)
  const stay = () => window.clearTimeout(closing.current)
  useEffect(() => stay, [])

  function show() {
    stay()
    setOpen(true)
  }

  return (
    <span
      className="ask"
      onMouseEnter={show}
      onMouseLeave={() => {
        stay()
        closing.current = window.setTimeout(() => setOpen(false), CLOSE_DELAY_MS)
      }}
      onFocus={show}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false)
      }}
      onKeyDown={(event) => event.key === 'Escape' && setOpen(false)}
    >
      <button
        type="button"
        className="ask-words"
        aria-expanded={open}
        aria-describedby={open ? tipId : undefined}
        onClick={show}
      >
        {children}
      </button>
      {open && (
        <span role="tooltip" id={tipId} className="ask-tip">
          {tip(() => setOpen(false))}
        </span>
      )}
    </span>
  )
}

/** Words of a card that offer a question about themselves: their tooltip holds one link, which
 * asks the question in the conversation. */
export function AskHint({ children, link, onAsk }: AskProps) {
  return (
    <WordsTip
      tip={(close) => (
        <button
          type="button"
          className="underline-link"
          disabled={onAsk === null}
          onClick={
            onAsk === null
              ? undefined
              : () => {
                  close()
                  onAsk()
                }
          }
        >
          {link}
        </button>
      )}
    >
      {children}
    </WordsTip>
  )
}

/** Words of a card that a sentence explains, shown as their tooltip. */
export function WordsHint({ children, text }: { children: ReactNode; text: ReactNode }) {
  return <WordsTip tip={() => text}>{children}</WordsTip>
}
