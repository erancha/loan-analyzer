/**
 * Where a taken loan stands on a day: the page's count of the monthly payments that fell due,
 * the same count the agent's domain makes (payments_made in domain/models.py), and what follows
 * from it.
 *
 * - paymentsMade: the payments due by a day
 * - standingOf: the months left, the balance left and the day of the next payment
 * - loanEnded: whether a count of months left means every payment fell due
 * - lastPaymentOn: the day of the loan's last payment
 * - isoDay: a moment's day on the device, as an ISO date
 * - localDay: an ISO date as that day on the device
 */
import type { TakenConfirmed } from '../api/types.ts'
import { decimalText } from '../money.ts'

interface Day {
  year: number
  month: number
  day: number
}

function dayOf(iso: string): Day {
  const [year, month, day] = iso.split('-').map(Number)
  return { year, month, day }
}

/** A moment's day on the device, which is the person's today. */
function deviceDay(at: Date): Day {
  return { year: at.getFullYear(), month: at.getMonth() + 1, day: at.getDate() }
}

/** How many monthly payments of a loan fell due by today: the first on the day the loan
 * started, which is the day the person gave for it, then one on that day of every month, up to
 * the loan's term. */
export function paymentsMade(startedOn: string, today: Date, termMonths: number): number {
  const start = dayOf(startedOn)
  const now = deviceDay(today)
  const months =
    (now.year - start.year) * 12 + now.month - start.month - (now.day < start.day ? 1 : 0)
  return Math.max(0, Math.min(months + 1, termMonths))
}

const twoDigits = (part: number) => String(part).padStart(2, '0')

/** An ISO date as the start of that day on the device. */
export function localDay(iso: string): Date {
  const { year, month, day } = dayOf(iso)
  return new Date(year, month - 1, day)
}

/** A moment's day on the device as an ISO date, which a date box holds and ISO dates compare
 * with as text. */
export function isoDay(at: Date): string {
  const { year, month, day } = deviceDay(at)
  return [String(year), twoDigits(month), twoDigits(day)].join('-')
}

/** The day of the month a number of months after a day, as an ISO date; a day its month lacks
 * falls on the month's last. */
function monthsAfter(start: Day, months: number): string {
  const first = new Date(Date.UTC(start.year, start.month - 1 + months, 1))
  const lastDay = new Date(
    Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0),
  ).getUTCDate()
  return [
    String(first.getUTCFullYear()),
    twoDigits(first.getUTCMonth() + 1),
    twoDigits(Math.min(start.day, lastDay)),
  ].join('-')
}

/** The day of the loan's last payment, as an ISO date. */
export function lastPaymentOn(taken: TakenConfirmed): string {
  return monthsAfter(dayOf(taken.started_on), taken.loan.loan.tracks[0].term_months - 1)
}

/** Whether a taken loan with this many months left ended: every payment of it fell due. */
export function loanEnded(monthsLeft: number): boolean {
  return monthsLeft === 0
}

export interface TakenStanding {
  monthsLeft: number
  /** The whole principal before the first payment. */
  balance: string
  /** Null once every payment fell due. */
  nextPaymentOn: string | null
}

export function standingOf(taken: TakenConfirmed, today: Date): TakenStanding {
  const track = taken.loan.loan.tracks[0]
  const paid = paymentsMade(taken.started_on, today, track.term_months)
  return {
    monthsLeft: track.term_months - paid,
    balance: paid === 0 ? decimalText(track.principal) : taken.balances[paid - 1],
    nextPaymentOn:
      paid === track.term_months ? null : monthsAfter(dayOf(taken.started_on), paid),
  }
}
