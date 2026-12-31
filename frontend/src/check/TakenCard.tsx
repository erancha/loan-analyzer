import { useState } from 'react'
import type { OptionData } from '../api/types.ts'
import { decimalText, formatShekels } from '../money.ts'
import { hasTotal, interestOf, lastingPayment, optionName } from './card.ts'
import {
  ANSWER,
  NO_FIGURE,
  TAKEN_CORRECT,
  TAKEN_DIFFERS_LEAD,
  TAKEN_HEADINGS,
  TAKEN_PAID_OUT_HINT,
  TAKEN_PAID_OUT_LATE,
  TAKEN_PAID_OUT_QUESTION,
  TAKEN_START_NEEDED,
  TAKEN_START_QUESTION,
  TAKEN_WITHDRAWN,
  takenLead,
} from './copy.ts'
import { DateBox } from './DateBox.tsx'
import { withValues } from './emphasis.tsx'
import type { TakenEntry } from './events.ts'

/** The rows of the card's table for one loan: its track, its payment and its interest. */
function rowsOf(option: OptionData): Record<'track' | 'payment' | 'interest', string> {
  return {
    track: optionName(option).track,
    payment: formatShekels(lastingPayment(option.figures)),
    interest: hasTotal(option) ? formatShekels(interestOf(option)) : NO_FIGURE,
  }
}

const ROWS = ['track', 'payment', 'interest'] as const

interface Props {
  entry: TakenEntry
  /** False while a turn runs or once the check is archived: the card takes no answer then. */
  live: boolean
  /** Confirms the loan with the day of its first payment and, when the person gave it, the day
   * its money was received, each an ISO date. */
  onConfirm: (startedOn: string, paidOutOn: string | null) => Promise<void>
  /** Takes the report back, so the person states it again. */
  onCorrect: () => Promise<void>
}

/**
 * The loan the person reports taking, shown to confirm: its lender, amount and term, then its
 * track, monthly payment and interest, beside the offer's where the lender approved other terms,
 * with each changed figure marked. While it waits it asks for two days, in the order they fall.
 * The first box takes the day the money was received, which the person may leave empty and which
 * must come before the first payment's. The second takes the day of the loan's first payment and
 * holds the day the person stated or none, since no day is a fair guess; a line says a day is
 * needed until one is typed, which confirms the loan. It offers to discard the report; a
 * discarded card says so, and a confirmed one only loses its boxes and buttons.
 */
export function TakenCard({ entry, live, onConfirm, onCorrect }: Props) {
  const { offer, approved, differs, started_on } = entry.taken
  const [startedOn, setStartedOn] = useState(started_on ?? '')
  const [paidOutOn, setPaidOutOn] = useState('')
  const [busy, setBusy] = useState(false)
  // ISO dates compare as text.
  const paidOutLate = paidOutOn !== '' && startedOn !== '' && paidOutOn >= startedOn
  if (approved.lender === null) throw new Error('a reported loan names its lender')
  const track = approved.loan.tracks[0]
  const stated = rowsOf(offer)
  const agreed = rowsOf(approved)
  const interestHeading = track.cpi_linked
    ? TAKEN_HEADINGS.linkedInterest
    : TAKEN_HEADINGS.interest

  async function run(request: () => Promise<void>) {
    setBusy(true)
    try {
      await request()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="bubble bubble-assistant readings-card taken-card">
      <p>
        {withValues(
          takenLead(
            approved.lender,
            formatShekels(decimalText(track.principal)),
            track.term_months,
          ),
        )}
      </p>
      {differs && <p>{TAKEN_DIFFERS_LEAD}</p>}
      <table className="totals">
        {differs && (
          <thead>
            <tr>
              <td />
              <th scope="col">{TAKEN_HEADINGS.offer}</th>
              <th scope="col">{TAKEN_HEADINGS.approved}</th>
            </tr>
          </thead>
        )}
        <tbody>
          {ROWS.map((row) => (
            <tr key={row}>
              <th scope="row">{row === 'interest' ? interestHeading : TAKEN_HEADINGS[row]}</th>
              {differs && <td>{withValues(stated[row])}</td>}
              <td className={differs && stated[row] !== agreed[row] ? 'taken-changed' : undefined}>
                {withValues(agreed[row])}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {entry.settled === null ? (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            void run(() => onConfirm(startedOn, paidOutOn === '' ? null : paidOutOn))
          }}
        >
          <div className="field taken-start">
            <DateBox
              label={TAKEN_PAID_OUT_QUESTION}
              value={paidOutOn}
              disabled={!live || busy}
              onChange={setPaidOutOn}
            />
            <p className="taken-start-needed">
              {paidOutLate ? TAKEN_PAID_OUT_LATE : TAKEN_PAID_OUT_HINT}
            </p>
          </div>
          <div className="field taken-start">
            <DateBox
              label={TAKEN_START_QUESTION}
              value={startedOn}
              disabled={!live || busy}
              onChange={setStartedOn}
            />
            {startedOn === '' && <p className="taken-start-needed">{TAKEN_START_NEEDED}</p>}
          </div>
          <div className="question-actions">
            <button
              type="submit"
              className="primary"
              disabled={!live || busy || startedOn === '' || paidOutLate}
            >
              {ANSWER}
            </button>
            <button type="button" disabled={!live || busy} onClick={() => void run(onCorrect)}>
              {TAKEN_CORRECT}
            </button>
          </div>
        </form>
      ) : (
        // A confirmed card says nothing more: the person's line under it states the day.
        entry.settled === 'withdrawn' && <p className="readings-settled">{TAKEN_WITHDRAWN}</p>
      )}
    </div>
  )
}
