import type { BorrowingSummary } from '../api/kinds.ts'
import { BubbleFoot } from './BubbleFoot.tsx'
import { optionName, paymentOf, takenLines } from './card.ts'
import { CheckThumb } from './CheckThumb.tsx'
import { TAKEN_ASK_CHIP, TO_CARD_PANE, statusLines } from './copy.ts'
import { withValues } from './emphasis.tsx'
import type { CheckStatus } from './events.ts'
import { TakenChip } from './OptionCardView.tsx'

interface Props {
  status: CheckStatus
  /** When the status was shown; undefined for one stored with no time. */
  at: string | undefined
  /** A line above the status saying why it shows; null for a status the person asked for. */
  title: string | null
  /** The check as the checks list holds it, which the status then opens with in place of naming
   * the loan in words; null for a status that names the loan itself. */
  listed: BorrowingSummary | null
  /** The check's loan is a track of a mortgage, which the status names as one. */
  mortgage: boolean
  /** The check is a track loaded in a mortgage folder, which the status invites no offer to. */
  loadedTrack: boolean
  /** The check has a recommendation now, so its card has something to show. */
  cardShown: boolean
  /** Shows the recommendation card's pane on a screen that shows one pane at a time. */
  onShowCardPane: () => void
  /** Shows the checks list's pane on a screen that shows one pane at a time. */
  onShowListPane: () => void
  /** Puts the report of a taken loan in the chat box, unsent; null for a status that does not ask
   * whether the loan was taken. */
  onAskTaken: (() => void) | null
}

/**
 * Where the check stood when the person asked what to do now, or stands when they come back to
 * it, as an assistant bubble with the lines statusLines words, their amounts and months coloured
 * as a reply's are, after the check's thumbnail when the status has one. Under the bubble, a status of a check that had a recommendation leads to
 * the recommendation card, while the check still has one, on the line that says when the status
 * was shown. A status that asks whether the loan was taken ends with the chip that asks it, and
 * a status of a check whose person confirmed the loan they took opens with that loan's mark.
 */
export function StatusBubble({
  status,
  at,
  title,
  listed,
  mortgage,
  loadedTrack,
  cardShown,
  onShowCardPane,
  onShowListPane,
  onAskTaken,
}: Props) {
  const { recommended, rolling } = status
  const recommends = recommended !== null || (rolling !== null && rolling.recommended !== null)
  const taken = status.taken === null ? null : takenLines(status.taken, new Date())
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
    listed === null,
    taken,
  )
  return (
    <>
      <div className="bubble bubble-assistant status">
        {title !== null && <p>{title}</p>}
        {listed !== null && <CheckThumb check={listed} onShowList={onShowListPane} />}
        {taken !== null && (
          <p>
            <TakenChip ended={taken.ended} />
          </p>
        )}
        {lines.map((line) => (
          <p key={line}>{withValues(line)}</p>
        ))}
        {onAskTaken !== null && (
          <button type="button" className="sample-chip" onClick={onAskTaken}>
            {TAKEN_ASK_CHIP}
          </button>
        )}
      </div>
      <BubbleFoot at={at} side="assistant">
        {recommends && cardShown && status.taken === null && (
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
