import type { ReactNode } from 'react'

import { formatTimestamp } from '../money.ts'

interface Props {
  /** When the entry was said; undefined for an entry stored with no time. */
  at: string | undefined
  side: 'user' | 'assistant'
  /** The link the entry leads on with, centred on the line the time ends. */
  children?: ReactNode
}

/**
 * The line under an entry: when it was said, on the entry's side, and the entry's link on the
 * same line, so the time always stands right under its bubble.
 */
export function BubbleFoot({ at, side, children }: Props) {
  return (
    <div className="bubble-foot">
      {children}
      {at !== undefined && (
        <time className={`bubble-time bubble-time-${side}`} dateTime={at}>
          {formatTimestamp(at)}
        </time>
      )}
    </div>
  )
}
