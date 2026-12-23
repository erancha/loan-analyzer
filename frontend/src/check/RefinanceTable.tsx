import { useId } from 'react'
import type { RefinanceRow, RefinanceShown } from '../api/types.ts'
import { formatMonth, formatShekels } from '../money.ts'
import { nameNumber } from '../shell/copy.ts'
import {
  AGAINST_MARKET,
  REFINANCE_HEADINGS,
  REFINANCE_NOT_LOWER,
  REFINANCE_WORDING,
  refinanceAverageHint,
  refinanceNotCompared,
} from './copy.ts'
import { RATE_CLASS } from './rateLevel.ts'

/** The id of a refinancing table on the page, which a later request for the same one leads to. */
export function refinanceTableId(entryId: string): string {
  return `refinance-${entryId}`
}

/**
 * A track's cells after its name and rate: its average, its payment today, and for a track above
 * the average its payment there and the difference in its total; a track whose rate the average
 * would not lower says so instead, and a track with no comparison says why across them all. A
 * refinancing marks what the average would lower, the payment there and the difference; a bank's
 * offer marks its own payment and the difference, as its rate is marked, and leaves the average's
 * payment plain.
 */
function TrackCells({ row, offer }: { row: RefinanceRow; offer: boolean }) {
  const [today, atAverage] = offer ? [RATE_CLASS.high, undefined] : [undefined, 'scenario-lower']
  const prime = row.rate_kind === 'prime'
  if (row.not_compared !== null) {
    return <td colSpan={4}>{refinanceNotCompared(row.not_compared, prime)}</td>
  }
  if (row.average === null || row.average_month === null || row.against === null) {
    throw new Error(`refinance row ${row.name} is compared but has no average`)
  }
  return (
    <>
      <td title={refinanceAverageHint(formatMonth(row.average_month), prime)}>{row.average}%</td>
      {row.against === 'above' ? (
        <>
          <td className={today}>{formatShekels(row.first_payment)}</td>
          <td className={atAverage}>{formatShekels(row.first_payment_at_average!)}</td>
          <td className={offer ? today : atAverage}>{formatShekels(row.difference!)}</td>
        </>
      ) : (
        <>
          <td>{formatShekels(row.first_payment)}</td>
          <td colSpan={2}>{REFINANCE_NOT_LOWER[row.against]}</td>
        </>
      )}
    </>
  )
}

interface Props {
  /** The id of the table's entry in the conversation. */
  entryId: string
  refinance: RefinanceShown
}

/**
 * A mortgage folder's named tracks priced at the bank average of their kind, as a table in the
 * conversation: a row per track with its rate beside the average, its monthly payment today and at
 * the average, and the difference in its total paid, then the whole mortgage's payments and the sum
 * of the differences. A track's row is headed by the number its name ends with, under the column's
 * heading, with the full name as its hint. A note under the title says the figures are an estimate
 * before the cost of refinancing; a bank's offer is titled and noted as an offer. On a narrow
 * screen the track column's heading is left to screen readers, and a table still too wide scrolls
 * sideways, as a scenario's does.
 */
export function RefinanceTable({ entryId, refinance }: Props) {
  const titleId = useId()
  const { totals } = refinance
  const offer = refinance.offer === true
  const wording = REFINANCE_WORDING[offer ? 'offer' : 'held']
  // An offer that costs more than the averages marks its totals as it marks its rows.
  const costlier = offer && totals.difference !== null ? RATE_CLASS.high : undefined
  return (
    <div id={refinanceTableId(entryId)} className="bubble bubble-assistant scenario">
      <p id={titleId} className="scenario-title">
        {wording.title}
      </p>
      <p className="refinance-basis">{wording.basis}</p>
      <table className="totals refinance-table" aria-labelledby={titleId}>
        <thead>
          <tr>
            <th scope="col" rowSpan={2}>
              <span className="refinance-track-heading">{REFINANCE_HEADINGS.track}</span>
            </th>
            <th scope="colgroup" colSpan={2}>
              {REFINANCE_HEADINGS.rate}
            </th>
            <th scope="colgroup" colSpan={2}>
              {REFINANCE_HEADINGS.payment}
            </th>
            <th scope="col" rowSpan={2} className="refinance-difference-heading">
              {REFINANCE_HEADINGS.difference}
            </th>
          </tr>
          <tr>
            <th scope="col">{wording.today}</th>
            <th scope="col">{REFINANCE_HEADINGS.average}</th>
            <th scope="col">{wording.today}</th>
            <th scope="col">{REFINANCE_HEADINGS.atAverage}</th>
          </tr>
        </thead>
        <tbody>
          {refinance.rows.map((row) => (
            <tr key={row.name}>
              <th scope="row" title={row.name}>
                {nameNumber(row.name) || row.name}
              </th>
              {row.against === 'above' ? (
                <td className={RATE_CLASS.high} title={AGAINST_MARKET.above}>
                  {row.rate_today}%
                </td>
              ) : (
                <td>{row.rate_today}%</td>
              )}
              <TrackCells row={row} offer={offer} />
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row" colSpan={3}>
              {REFINANCE_HEADINGS.total}
            </th>
            <td className={costlier}>{formatShekels(totals.first_payment)}</td>
            <td>{formatShekels(totals.first_payment_at_average)}</td>
            <td className={costlier}>
              {totals.difference === null ? '' : formatShekels(totals.difference)}
            </td>
          </tr>
        </tfoot>
      </table>
    </div>
  )
}
