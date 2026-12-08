import { optionName } from './card.ts'
import { TO_CARD_PANE, statusLines } from './copy.ts'
import type { CheckStatus } from './events.ts'

interface Props {
  status: CheckStatus
  /** A line above the status saying why it shows; null for a status the person asked for. */
  title: string | null
  /** The check has a recommendation now, so its card has something to show. */
  cardShown: boolean
  /** Shows the recommendation card's pane on a screen that shows one pane at a time. */
  onShowCardPane: () => void
}

/**
 * Where the check stood when the person asked what to do now, or stands when they come back to
 * it, as an assistant bubble with the lines statusLines words. Under the bubble, a status of a
 * check that had a recommendation leads to the recommendation card, while the check still has
 * one.
 */
export function StatusBubble({ status, title, cardShown, onShowCardPane }: Props) {
  const { recommended } = status
  const lines = statusLines(status, recommended === null ? null : optionName(recommended))
  return (
    <>
      <div className="bubble bubble-assistant status">
        {title !== null && <p>{title}</p>}
        {lines.map((line) => (
          <p key={line}>{line}</p>
        ))}
      </div>
      {recommended !== null && cardShown && (
        <button
          type="button"
          className="underline-link to-card to-card-pane"
          onClick={onShowCardPane}
        >
          {TO_CARD_PANE}
        </button>
      )}
    </>
  )
}
