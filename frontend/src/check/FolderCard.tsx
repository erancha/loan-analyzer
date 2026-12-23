import { useState } from 'react'
import type { CheckSummary, MortgagePlanned } from '../api/types.ts'
import { exceeds, formatShekels } from '../money.ts'
import {
  FOLDER_TRACKS_TITLE,
  FOLDER_TRACKS_TOTAL,
  folderTracksColumns,
  openTrack,
  trackAmount,
  trackNumber,
  trackSums,
} from '../shell/copy.ts'
import { trackCells } from '../shell/trackCells.tsx'
import {
  aboveCeilingText,
  ceilingTermText,
  DECISION_TITLE,
  mortgageCeilingDecisionText,
  mortgageDecisionText,
} from './copy.ts'
import { withValues } from './emphasis.tsx'

interface Props {
  /** What the folder's plan form asked for; null for a folder with no plan. */
  plan: MortgagePlanned | null
  /** The folder's tracks, by their numbers. */
  tracks: CheckSummary[]
  /** Opens a track's own check. */
  onOpenTrack: (id: string) => void
}

/** Whether a folder's card has anything to show: a plan or a track. */
export function folderCardShows(plan: MortgagePlanned | null, tracks: CheckSummary[]): boolean {
  return plan !== null || tracks.length > 0
}

/**
 * A mortgage folder's card: what its plan form asked for, in the decision section a loan's card
 * opens with, then a table of its tracks. A plan made for a term states the amount over that
 * term. A plan made for a largest first payment states the amount at that payment, then the term
 * it gave, with a red line between them when the tracks' first payments together pass it. A
 * folder with neither a plan nor tracks shows nothing.
 */
export function FolderCard({ plan, tracks, onOpenTrack }: Props) {
  if (!folderCardShows(plan, tracks)) return null
  return (
    <div className="card">
      {plan !== null && <PlanDecision plan={plan} />}
      {tracks.length > 0 && (
        <TracksTable tracks={tracks} offer={plan?.offer !== undefined} onOpenTrack={onOpenTrack} />
      )}
    </div>
  )
}

function PlanDecision({ plan }: { plan: MortgagePlanned }) {
  const amount = formatShekels(plan.amount)
  const [today] = useState(() => new Date())
  const limit = plan.payment_limit
  return (
    <section className="decision">
      <h3 className="decision-title">{DECISION_TITLE}</h3>
      {limit === null ? (
        <p>{withValues(mortgageDecisionText(amount, plan.term_months, today))}</p>
      ) : (
        <>
          <p>{withValues(mortgageCeilingDecisionText(amount, formatShekels(limit)))}</p>
          {exceeds(plan.first_payment, limit) && (
            <p className="check-note ceiling-alert">
              {aboveCeilingText(plan.first_payment, limit)}
            </p>
          )}
          <p className="ceiling-line">{withValues(ceilingTermText(plan.term_months, today))}</p>
        </>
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
function TracksTable({ tracks, offer, onOpenTrack }: Omit<Props, 'plan'> & { offer: boolean }) {
  const { owed, monthly, repaid } = trackSums(tracks)
  const total = (sum: string | null) => sum !== null && withValues(trackAmount(sum))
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
            <td>{total(owed)}</td>
            <td />
            <td>{total(monthly)}</td>
            <td>{total(repaid)}</td>
          </tr>
        </tfoot>
      </table>
    </section>
  )
}
