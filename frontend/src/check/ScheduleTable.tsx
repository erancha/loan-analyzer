import { useId } from 'react'
import type { ScheduleShown } from '../api/types.ts'
import { formatAgorot, formatDate, formatMonth, isZero } from '../money.ts'
import { optionName } from './card.ts'
import {
  dataDatesLine,
  paymentMonthText,
  SCHEDULE_HEADINGS,
  SCHEDULE_FIRST_PAYMENT_NOTE,
  SCHEDULE_UNITS_NOTE,
  scheduleMonthlyFeeNote,
  scheduleTitle,
  scheduleTotal,
} from './copy.ts'
import { INTEREST_VALUE, withValues } from './emphasis.tsx'
import { highlight } from './highlight.ts'
import { ExampleChip, OptionLender } from './OptionCardView.tsx'

/** The id of a schedule table on the page, which a later click on the same total leads to. */
function scheduleTableId(entryId: string): string {
  return `schedule-${entryId}`
}

/**
 * Scrolls a schedule table already in the conversation into view and outlines it for a moment.
 * Runs after the pane that holds it is shown, so on a narrow screen it scrolls a visible pane.
 */
export function revealSchedule(entryId: string) {
  window.setTimeout(() => {
    const table = document.getElementById(scheduleTableId(entryId))
    if (table === null) throw new Error(`no schedule table ${entryId} on the page`)
    table.scrollIntoView({ behavior: 'smooth', block: 'center' })
    highlight(table)
  }, 0)
}

interface Props {
  /** The id of the table's entry in the conversation. */
  entryId: string
  schedule: ScheduleShown
  /** The day of the loan's first payment: the day the person gave for their taken loan, for a
   * schedule of the offer it was taken on, and a month from today for any other, as the card's
   * last month assumes. */
  firstPaymentOn: Date
  onShowOption: (optionId: string) => void
}

function Amount({ value, className }: { value: string; className?: string }) {
  return (
    <td dir="ltr" className={className}>
      {formatAgorot(value)}
    </td>
  )
}

/**
 * An option's month-by-month repayment schedule on today's assumptions, as a table in the
 * conversation: a row per month, numbered and on a wide screen dated by its month, with its
 * payment, interest, principal and the balance left, then
 * the totals, which are the option's own figures, so the payments total is the total the person
 * clicked. A linked track's interest column holds the CPI's rise too, and says so. The figures
 * are to the agora, since in whole shekels the rows would visibly miss their total. A long
 * schedule scrolls inside its own box with its heading and totals in view, so a second option's
 * schedule below it stays in reach.
 */
export function ScheduleTable({ entryId, schedule, firstPaymentOn, onShowOption }: Props) {
  const titleId = useId()
  const { track, lender } = optionName(schedule)
  const isExample = schedule.source === 'example'
  const linked = schedule.loan.tracks[0].cpi_linked
  return (
    <div id={scheduleTableId(entryId)} className="bubble bubble-assistant schedule">
      <p id={titleId} className="scenario-title">
        {withValues(scheduleTitle(track))}
      </p>
      <p className="option-lender">
        {isExample && <ExampleChip />}
        <OptionLender
          lender={lender}
          isExample={isExample}
          onOpen={() => onShowOption(schedule.option_id)}
        />
      </p>
      <div
        className="schedule-scroll"
        role="region"
        aria-labelledby={titleId}
        tabIndex={0}
      >
        <table className="totals schedule-table" aria-labelledby={titleId}>
          <thead>
            <tr>
              <th scope="col">{SCHEDULE_HEADINGS.month}</th>
              <th scope="col">{SCHEDULE_HEADINGS.payment}</th>
              <th scope="col">
                {linked
                  ? SCHEDULE_HEADINGS.interestLinked
                  : SCHEDULE_HEADINGS.interest}
              </th>
              <th scope="col">{SCHEDULE_HEADINGS.principal}</th>
              <th scope="col">{SCHEDULE_HEADINGS.balance}</th>
            </tr>
          </thead>
          <tbody>
            {schedule.rows.map((row) => (
              <tr key={row.month}>
                <th scope="row">
                  {row.month}
                  <span className="schedule-month-date">
                    {paymentMonthText(firstPaymentOn, row.month)}
                  </span>
                </th>
                <Amount value={row.payment} />
                <Amount value={row.interest} />
                <Amount value={row.principal} />
                <Amount value={row.balance} />
              </tr>
            ))}
          </tbody>
          <tfoot>
            {!isZero(schedule.one_time_fee) && (
              <tr>
                <th scope="row">{SCHEDULE_HEADINGS.oneTimeFee}</th>
                <Amount value={schedule.one_time_fee} />
                <td />
                <td />
                <td />
              </tr>
            )}
            <tr>
              <th scope="row">{withValues(scheduleTotal(schedule.rows.length))}</th>
              <Amount value={schedule.totals.payment} className={INTEREST_VALUE} />
              <Amount value={schedule.totals.interest} className={INTEREST_VALUE} />
              <Amount value={schedule.totals.principal} className="reply-value" />
              <td />
            </tr>
          </tfoot>
        </table>
      </div>
      {!isZero(schedule.monthly_fee) && (
        <p className="schedule-note">
          {scheduleMonthlyFeeNote(formatAgorot(schedule.monthly_fee))}
        </p>
      )}
      <p className="schedule-note">{SCHEDULE_FIRST_PAYMENT_NOTE}</p>
      <p className="schedule-note">
        {SCHEDULE_UNITS_NOTE}.{' '}
        {dataDatesLine(
          formatDate(schedule.figures.rate_as_of),
          formatMonth(schedule.figures.cpi_as_of),
        )}
      </p>
    </div>
  )
}
