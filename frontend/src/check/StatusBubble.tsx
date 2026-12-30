import { BubbleFoot } from './BubbleFoot.tsx'
import { optionName, paymentOf } from './card.ts'
import { TO_CARD_PANE, statusLines } from './copy.ts'
import type { CheckStatus } from './events.ts'

interface Props {
  status: CheckStatus
  /** When the status was shown; undefined for one stored with no time. */
  at: string | undefined
  /** A line above the status saying why it shows; null for a status the person asked for. */
  title: string | null
  /** The check's loan is a track of a mortgage, which the status names as one. */
  mortgage: boolean
  /** The check is a track loaded in a mortgage folder, which the status invites no offer to. */
  loadedTrack: boolean
  /** The check has a recommendation now, so its card has something to show. */
  cardShown: boolean
  /** Shows the recommendation card's pane on a screen that shows one pane at a time. */
  onShowCardPane: () => void
}

/**
 * Where the check stood when the person asked what to do now, or stands when they come back to
 * it, as an assistant bubble with the lines statusLines words. Under the bubble, a status of a
 * check that had a recommendation leads to the recommendation card, while the check still has
 * one, on the line that says when the status was shown.
 */
export function StatusBubble({
  status,
  at,
  title,
  mortgage,
  loadedTrack,
  cardShown,
  onShowCardPane,
}: Props) {
  const { recommended, rolling } = status
  const recommends = recommended !== null || (rolling !== null && rolling.recommended !== null)
  const lines = statusLines(
    status,
    recommended === null
      ? null
      : {
          ...optionName(recommended),
          ...paymentOf(recommended.option_id, recommended, recommended.loan.tracks[0]),
        },
    mortgage,
    loadedTrack,
  )
  return (
    <>
      <div className="bubble bubble-assistant status">
        {title !== null && <p>{title}</p>}
        {lines.map((line) => (
          <p key={line}>{line}</p>
        ))}
      </div>
      <BubbleFoot at={at} side="assistant">
        {recommends && cardShown && (
          <button
            type="button"
            className="underline-link to-card to-card-pane"
            onClick={onShowCardPane}
          >
            {TO_CARD_PANE}
          </button>
        )}
      </BubbleFoot>
    </>
  )
}
