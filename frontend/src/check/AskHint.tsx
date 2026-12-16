import { type ReactNode, useEffect, useRef, useState } from 'react'

interface Props {
  /** The words on the page the question is about. */
  children: ReactNode
  /** What the link in the tooltip says. */
  link: string
  /** Sends the question to the conversation; null while the check takes no request. */
  onAsk: (() => void) | null
}

/** How long the tooltip stays after the pointer leaves, so the pointer can cross to its link. */
const CLOSE_DELAY_MS = 300

/**
 * Words of a card that offer a question about themselves: a tooltip under them holds one link,
 * which asks the question in the conversation. The tooltip opens on hover, on keyboard focus and
 * on a tap, and closes on Escape or once the pointer and the focus have both left.
 */
export function AskHint({ children, link, onAsk }: Props) {
  const [open, setOpen] = useState(false)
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
      <button type="button" className="ask-words" aria-expanded={open} onClick={show}>
        {children}
      </button>
      {open && (
        <span role="tooltip" className="ask-tip">
          <button
            type="button"
            className="underline-link"
            disabled={onAsk === null}
            onClick={
              onAsk === null
                ? undefined
                : () => {
                    setOpen(false)
                    onAsk()
                  }
            }
          >
            {link}
          </button>
        </span>
      )}
    </span>
  )
}
