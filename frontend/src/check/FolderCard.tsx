import { useId, useState } from 'react'
import type { MortgagePlanned, PlanTotals, TrackCheckSummary } from '../api/types.ts'
import { exceeds, formatShekels } from '../money.ts'
import {
  FOLDER_TRACKS_TITLE,
  FOLDER_TRACKS_TOTAL,
  folderTracksColumns,
  openTrack,
  trackAmount,
  trackNumber,
} from '../shell/copy.ts'
import { trackCells } from '../shell/trackCells.tsx'
import {
  aboveCeilingText,
  CEILING_TERM_HINT,
  ceilingTermText,
  DECISION_TITLE,
  folderCeilingText,
  mortgageAmountText,
  mortgageCeilingDecisionText,
  mortgageDecisionText,
} from './copy.ts'
import { withValues } from './emphasis.tsx'
import { FieldHint } from './FieldHint.tsx'

interface Props {
  /** What the folder's plan form asked for; null for a folder with no plan. */
  plan: MortgagePlanned | null
  /** The folder's tracks, by their numbers. */
  tracks: TrackCheckSummary[]
  /** What the tracks owe, pay a month and repay together; null for a folder with no track. */
  totals: PlanTotals | null
  /** The mortgage's payment ceiling as the person stated it in the folder's chat, which takes the
   * place of the plan form's; null when they stated none there. */
  ceiling: string | null
  /** The folder's chat changed the term of a track, so the plan form's term no longer describes
   * the tracks. */
  termsChanged: boolean
  /** Opens a track's own check. */
  onOpenTrack: (id: string) => void
}

/** Whether a folder's card has anything to show: a plan or a track. */
export function folderCardShows(
  plan: MortgagePlanned | null,
  tracks: TrackCheckSummary[],
): boolean {
  return plan !== null || tracks.length > 0
}

/**
 * A mortgage folder's card: what the mortgage looks for, in the decision section a loan's card
 * opens with, then a table of its tracks. A plan made for a term states the amount over that
 * term. A plan made for a largest first payment states the amount at that payment, then the term
 * it gave, with a red line between them when the tracks' first payments together pass it; an i
 * beside the term says why the first payment is the one held against the ceiling. Once the
 * folder's chat stated a ceiling or changed a track's term, the section states what holds now
 * (StandingDecision). A folder with neither a plan nor tracks shows nothing.
 */
export function FolderCard({ plan, tracks, totals, ceiling, termsChanged, onOpenTrack }: Props) {
  if (!folderCardShows(plan, tracks)) return null
  const asPlanned = plan !== null && ceiling === null && !termsChanged
  return (
    <div className="card">
      {asPlanned ? (
        <PlanDecision plan={plan} />
      ) : (
        <StandingDecision
          amount={plan === null ? null : plan.amount}
          ceiling={ceiling ?? plan?.payment_ceiling ?? null}
          totals={totals}
        />
      )}
      {totals !== null && (
        <TracksTable
          tracks={tracks}
          totals={totals}
          offer={plan?.offer !== undefined}
          onOpenTrack={onOpenTrack}
        />
      )}
    </div>
  )
}

function PlanDecision({ plan }: { plan: MortgagePlanned }) {
  const amount = formatShekels(plan.amount)
  const [today] = useState(() => new Date())
  const ceiling = plan.payment_ceiling
  const hintId = useId()
  return (
    <section className="decision">
      <h3 className="decision-title">{DECISION_TITLE}</h3>
      {ceiling === null ? (
        <p>{withValues(mortgageDecisionText(amount, plan.term_months, today))}</p>
      ) : (
        <>
          <p>{withValues(mortgageCeilingDecisionText(amount, formatShekels(ceiling)))}</p>
          {exceeds(plan.first_payment, ceiling) && (
            <p className="check-note ceiling-alert">
              {aboveCeilingText(plan.first_payment, ceiling)}
            </p>
          )}
          <p className="ceiling-line">
            {withValues(ceilingTermText(plan.term_months, today))}{' '}
            <FieldHint id={hintId} text={CEILING_TERM_HINT} />
          </p>
        </>
      )}
    </section>
  )
}

/**
 * What a mortgage looks for after its folder's chat changed it, or with no plan form: the amount
 * a plan form gave, and the payment ceiling, the one stated in the chat or else the form's, with
 * a red line when the tracks' first payments together pass it now. It states no term, since each
 * track has its own. Nothing shows with neither an amount nor a ceiling.
 */
function StandingDecision({
  amount,
  ceiling,
  totals,
}: Pick<Props, 'totals'> & { amount: string | null; ceiling: string | null }) {
  const hintId = useId()
  if (amount === null && ceiling === null) return null
  const stated = ceiling === null ? null : formatShekels(ceiling)
  const text =
    amount === null
      ? folderCeilingText(stated as string)
      : stated === null
        ? mortgageAmountText(formatShekels(amount))
        : mortgageCeilingDecisionText(formatShekels(amount), stated)
  return (
    <section className="decision">
      <h3 className="decision-title">{DECISION_TITLE}</h3>
      <p className="ceiling-line">
        {withValues(text)}
        {ceiling !== null && (
          <>
            {' '}
            <FieldHint id={hintId} text={CEILING_TERM_HINT} />
          </>
        )}
      </p>
      {ceiling !== null && totals !== null && exceeds(totals.first_payment, ceiling) && (
        <p className="check-note ceiling-alert">
          {aboveCeilingText(totals.first_payment, ceiling)}
        </p>
      )}
    </section>
  )
}

/**
 * The folder's tracks, a row each: the figures the checks list lines up under the folder, with each
 * track's first payment and everything it repays, interest included, after them, and a totals
 * row of what they owe, pay a month and repay together; a bank's offer heads their amounts as amounts. The number cell is a
 * button, so a keyboard reaches the track; a click anywhere on the row opens it too.
 */
function TracksTable({
  tracks,
  totals,
  offer,
  onOpenTrack,
}: Pick<Props, 'tracks' | 'onOpenTrack'> & { totals: PlanTotals; offer: boolean }) {
  const total = (sum: string) => withValues(trackAmount(sum))
  return (
    <section className="folder-tracks">
      <table className="folder-tracks-table">
        <caption className="decision-title">{FOLDER_TRACKS_TITLE}</caption>
        <thead>
          <tr>
            {folderTracksColumns(offer).map((column) => (
              <th key={column} scope="col">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {tracks.map((check) => {
            const number = check.track === null ? '' : trackNumber(check.track)
            const open = () => onOpenTrack(check.id)
            return (
              <tr key={check.id} onClick={open}>
                {trackCells(check).map(({ key, title, content }) => (
                  <td key={key} title={title}>
                    {key === 'number' ? (
                      <button
                        type="button"
                        aria-label={openTrack(number === '' ? (check.track?.name ?? '') : number)}
                        onClick={(event) => {
                          event.stopPropagation()
                          open()
                        }}
                      >
                        {content}
                      </button>
                    ) : (
                      content
                    )}
                  </td>
                ))}
                <td>
                  {check.track !== null && withValues(trackAmount(check.track.first_payment))}
                </td>
                <td>{check.track !== null && withValues(trackAmount(check.track.total_paid))}</td>
              </tr>
            )
          })}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row" colSpan={3}>
              {FOLDER_TRACKS_TOTAL}
            </th>
            <td>{total(totals.balance)}</td>
            <td />
            <td>{total(totals.first_payment)}</td>
            <td>{total(totals.total_paid)}</td>
          </tr>
        </tfoot>
      </table>
    </section>
  )
}
