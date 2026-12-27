/**
 * Maps a check's stored engine results to the recommendation card the page renders.
 *
 * Every number on the card is read from an option's stored figures and simulation, from the
 * recommendation's loan amount or from the check's ceiling; none comes from the model's text. A
 * real offer also shows its price: the interest it costs at today's terms and its rate today
 * against the market.
 *
 * - buildCard: the card's model from the check's state
 * - lastingPayment: the payment an option is tested and compared by
 * - paymentOf: an option's lasting payment and, for a grace option, its grace payment
 * - optionName: an option's track and lender, as its card and the conversation's tables name it
 * - comparesOptions: whether the card ranks more than one option, the rule behind the card's
 *   labels; the demo answers the checks list's chip by it, where the server applies its own
 */
import type {
  OptionData,
  OptionFigures,
  OptionSaved,
  RecommendationPresented,
  Track,
} from '../api/types.ts'
import {
  decimalText,
  exceeds,
  exceedsByPercent,
  formatAmount,
  formatDate,
  formatMonth,
  formatShekelRange,
  formatShekels,
  formatYearRange,
  isZero,
  MINUS,
  subtractAmounts,
} from '../money.ts'
import {
  CEILING_LABEL,
  CEILING_NOT_SET,
  CEILING_SOURCE,
  CHIP_INTEREST_ONLY,
  CHIP_METHOD,
  NO_WORST_CASE_FOR_MORTGAGE,
  CPI_LINKED,
  HISTORY_LINE,
  LABEL_ALTERNATIVE,
  LABEL_PREFERRED,
  METHOD,
  METHOD_BESIDE_CHIP,
  METHOD_WHOLE_BALLOON,
  OTHERS_TITLE,
  PUBLISHED_RATE_LINE,
  RATE_KIND,
  EXAMPLE_LENDER,
  SPITZER_MOVING,
  UNCHECKED_NOTE,
  aboveCeilingText,
  awaitingNote,
  balloonLine,
  chipText,
  dataDatesLine,
  gapAwaitingNote,
  graceNoteText,
  decisionText,
  historyBasis,
  interestLine,
  largeGapHint,
  notableGapHint,
  offerLender,
  rateAgainstMarketLine,
  rateOverIndexLine,
  rateTodayLine,
  termText,
  untilChangeLine,
} from './copy.ts'
import { isMortgage, lenderGap, type CheckState } from './events.ts'
import { rateLevel, type RateLevel } from './rateLevel.ts'

export interface OptionCard {
  id: string
  label: typeof LABEL_PREFERRED | typeof LABEL_ALTERNATIVE | null
  /** The option the recommendation prefers, which the card frames even when it is the only
   * option and so carries no label. */
  isPreferred: boolean
  track: string
  /** A real offer's lender with its offer date; an example's generic lender. */
  lender: string
  isExample: boolean
  /** The option's lasting payment (lastingPayment). */
  payment: string
  /** A grace option's payment during its grace period, in parentheses beside `payment`;
   * null for any other option. */
  graceNote: string | null
  /** When the option's lasting payment (lastingPayment) passes the check's ceiling: the line
   * that says so with both amounts. */
  aboveCeiling: string | null
  /** The amber chip of the payment's worst period; null for a payment neither the prime rate nor
   * the index moves. bigJump: the worst period's payment is more than BIG_JUMP_PERCENT above
   * the lasting one, so the card shows its amount in bold. */
  worst: { text: string; amount: string; bigJump: boolean } | null
  /** The line that stands in for `worst` on a mortgage track whose payment can move, which is
   * priced with no worst period; null on every other card. */
  noWorstCase: string | null
  /** How the method pays month by month, beside the lender; `falls` marks a payment that falls,
   * which the chip sets apart by its border. `pinned` marks a payment neither the prime rate nor
   * the index moves, known in advance for the whole loan, which the chip marks with a pin; what
   * either can add to any other payment is `worst`. `exact` marks a pinned payment that is the
   * same amount every month, which the chip marks with an equals sign. */
  method: {
    text: string
    /** The method's name as `track` writes it, where the card offers to explain the methods;
     * null for a balloon, which that explanation does not cover. */
    name: string | null
    falls: boolean
    pinned: boolean
    exact: boolean
  }
  balloon: string | null
  /** Null for a track whose rate changes to one not known today, which has no total. */
  totalToday: string | null
  /** The range of totals over past periods, with how many periods it was replayed over. */
  totalRange: { range: string; basis: string } | null
  /** What a track whose rate changes to one not known today pays up to the change, and the
   * balance then, in place of its total; null for any other track. */
  untilChange: string | null
  /**
   * A real offer's price; null for an example. The interest line is null where the total is.
   * The rate line is null for an offer stored before the engine reported the rates. rateLevel is
   * how the rate stands against the bank average; a linked rate, which the engine does not set
   * against it, is marked only from twice the average.
   */
  price: { interest: string | null; rate: string | null; rateLevel: RateLevel } | null
}

export interface CardModel {
  decision: string | null
  /**
   * Whether the recommendation was checked against the payment ceiling: 'fits' when it was made
   * with one, 'above' when the preferred option's highest payment today passes the ceiling the
   * check holds now, 'unchecked' otherwise. The worst period history holds is the options' own
   * subject: each option's chip shows it.
   */
  check: 'unchecked' | 'fits' | 'above'
  /** The line under the decision for every check but 'fits'. */
  checkNote: string | null
  /** The check's ceiling with where it came from, or that none is set yet; null on a mortgage
   * track with no ceiling of its own, whose folder's card holds the mortgage's limit. */
  ceiling: { label: string; amount: string; source: string | null } | null
  /** The preferred option, then the alternative when there is one. */
  recommended: OptionCard[]
  others: { title: string; options: OptionCard[] } | null
  /** One note per offer awaiting its lender's answer; such an offer is not in the comparison. */
  awaiting: string[]
  /** Why the preferred option is recommended, and the figures behind the options. Both are null
   * with no recommendation, and on a mortgage track, where each option's card ends with its
   * total (`totalOnOptions`). */
  reasoning: string | null
  fold: { assumptions: string[]; gaps: Record<string, TotalGap> } | null
  /** Whether each option's card ends with its total today, which opens its schedule. */
  totalOnOptions: boolean
}

/** A prime spread as " + 0.5%" or " − 0.5%"; empty when the spread is absent or zero. */
function spreadText(spread: Track['prime_spread']): string {
  if (spread === null) return ''
  const text = String(spread)
  const negative = text.startsWith('-')
  const magnitude = decimalText(negative ? text.slice(1) : text)
  if (isZero(magnitude)) return ''
  return ` ${negative ? MINUS : '+'} ${magnitude}%`
}

/** A track in words. `besideChip` is for a card, whose chip says how the payment behaves, so the
 * method goes by its name alone there. */
function trackText(track: Track, besideChip = false): string {
  let rate: string
  if (track.rate_kind === 'prime') {
    rate = `${RATE_KIND.prime}${spreadText(track.prime_spread)}`
  } else {
    if (track.annual_rate === null) throw new Error('a fixed track has no annual_rate')
    rate = `${RATE_KIND.fixed} ${decimalText(track.annual_rate)}%`
  }
  const prime = track.rate_kind === 'prime'
  let method: string = (besideChip ? METHOD_BESIDE_CHIP : METHOD)[track.method]
  if (!besideChip && track.method === 'spitzer' && (prime || track.cpi_linked)) {
    method = SPITZER_MOVING[prime && track.cpi_linked ? 'both' : prime ? 'rate' : 'index']
  }
  if (isInterestOnly(track)) method = METHOD_WHOLE_BALLOON
  const parts = [rate, method, termText(track.term_months)]
  if (track.cpi_linked) parts.push(CPI_LINKED)
  return parts.join(', ')
}

/** A worst-period payment more than this share above today's payment is a big jump. */
const BIG_JUMP_PERCENT = 10

/** Whether the balloon is the whole loan, so that each month pays the interest alone. */
function isInterestOnly(track: Track): boolean {
  if (track.method !== 'balloon') return false
  if (track.balloon_amount === undefined) throw new Error('a balloon track has no balloon_amount')
  return !exceeds(decimalText(track.principal), decimalText(track.balloon_amount))
}

type PaymentFigures = Pick<OptionFigures, 'first_payment' | 'payment_after_grace'>

/** The payment an option stands by wherever it is tested or compared: the one after its grace
 * period, or its first payment where it has none. */
export function lastingPayment(figures: PaymentFigures): string {
  const { first_payment: first, payment_after_grace: later } = figures
  return later === undefined || later === null ? first : later
}

/** An option's payment as its card and a status word it: the lasting one and, for a grace
 * option, the one during its grace period in parentheses. */
export function paymentOf(
  optionId: string,
  figures: PaymentFigures,
  track: Track,
): Pick<OptionCard, 'payment' | 'graceNote'> {
  const payment = formatShekels(lastingPayment(figures))
  const later = figures.payment_after_grace
  if (later === undefined || later === null) return { payment, graceNote: null }
  if (track.grace_months === undefined) {
    throw new Error(`option ${optionId} pays after a grace period it does not have`)
  }
  const during = formatShekels(figures.first_payment)
  return { payment, graceNote: graceNoteText(during, track.grace_months) }
}

function methodChip(track: Track): OptionCard['method'] {
  const falls = track.method === 'equal_principal'
  const pinned = track.rate_kind !== 'prime' && !track.cpi_linked
  const grace = track.grace_months !== undefined && track.grace_months > 0
  return {
    text: isInterestOnly(track) ? CHIP_INTEREST_ONLY : CHIP_METHOD[track.method],
    name: track.method === 'balloon' ? null : METHOD_BESIDE_CHIP[track.method],
    falls,
    pinned,
    // A grace period's end raises the payment, and a balloon's last month adds its sum.
    exact: pinned && !falls && !grace && track.method !== 'balloon',
  }
}

function worstOf(option: OptionSaved, track: Track): OptionCard['worst'] {
  const { worst_peak_payment: peak, worst_start: start, worst_end: end } = option.figures
  if (peak === null) return null
  if (start === null || end === null) {
    throw new Error(`option ${option.option_id} has a worst payment but no worst window`)
  }
  if (track.rate_kind !== 'prime' && !track.cpi_linked) {
    throw new Error(`option ${option.option_id} is a fixed unlinked track with a worst window`)
  }
  const amount = formatShekels(peak, { approx: true })
  const text = chipText(amount, formatYearRange(start, end), {
    prime: track.rate_kind === 'prime',
    cpiLinked: track.cpi_linked,
  })
  const bigJump = exceedsByPercent(peak, lastingPayment(option.figures), BIG_JUMP_PERCENT)
  return { text, amount, bigJump }
}

function totalRangeOf(option: OptionSaved): OptionCard['totalRange'] {
  const simulated = option.result.tracks[0]
  if (simulated.total_paid_range === null) return null
  const { low, high } = simulated.total_paid_range
  return { range: formatShekelRange(low, high), basis: historyBasis(simulated.windows) }
}

/**
 * How far a total today stands above the cheapest one in the card's table of figures: 'large'
 * past LARGE_GAP_PERCENT, 'notable' past NOTABLE_GAP_PERCENT, null within it.
 */
export type TotalGap = { level: 'notable' | 'large'; hint: string } | null

const NOTABLE_GAP_PERCENT = 2.5
const LARGE_GAP_PERCENT = 5

/** Whether the option has a total: one whose rate changes to one not known today has none. */
export function hasTotal(option: OptionSaved): boolean {
  const change = option.figures.until_change
  return change === undefined || change === null
}

function gapOf(total: string, cheapest: string): TotalGap {
  if (exceedsByPercent(total, cheapest, LARGE_GAP_PERCENT)) {
    return { level: 'large', hint: largeGapHint(LARGE_GAP_PERCENT) }
  }
  if (exceedsByPercent(total, cheapest, NOTABLE_GAP_PERCENT)) {
    return { level: 'notable', hint: notableGapHint(NOTABLE_GAP_PERCENT, LARGE_GAP_PERCENT) }
  }
  return null
}

/** The gap mark of every shown option with a total, by option id. */
function totalGapsOf(shown: OptionSaved[]): Record<string, TotalGap> {
  const totals = shown.filter(hasTotal).map((o) => [o.option_id, o.figures.total_paid] as const)
  if (totals.length === 0) return {}
  const cheapest = totals.map(([, total]) => total).reduce((low, t) => (exceeds(low, t) ? t : low))
  return Object.fromEntries(totals.map(([id, total]) => [id, gapOf(total, cheapest)]))
}

/** The fields an option is named by, on its card and in a scenario's table. */
type Named = Pick<OptionData, 'source' | 'lender' | 'offer_date' | 'loan'>

/** An option's name as its card shows it: its track and its lender. */
export function optionName(option: Named): { track: string; lender: string } {
  return { track: trackText(option.loan.tracks[0]), lender: lenderOf(option) }
}

function lenderOf(option: Named): string {
  if (option.source === 'example') {
    // A loan's CPI-linked example is the pension fund's; a mortgage's is at the bank average.
    const { cpi_linked: linked, mortgage } = option.loan.tracks[0]
    return linked && mortgage !== true ? EXAMPLE_LENDER.pensionFund : EXAMPLE_LENDER.bankAverage
  }
  const date = option.offer_date === null ? null : formatDate(option.offer_date)
  return offerLender(option.lender, date)
}

function optionCard(
  option: OptionSaved,
  label: OptionCard['label'],
  isPreferred: boolean,
  ceiling: string | null,
): OptionCard {
  const track = option.loan.tracks[0]
  const lasting = lastingPayment(option.figures)
  const change = option.figures.until_change
  // A total that assumes today's rate past a change to an unknown one is no forecast to show.
  const total = hasTotal(option)
  const untilChange =
    change === undefined || change === null
      ? null
      : untilChangeLine(change.months, formatAmount(change.paid), formatAmount(change.balance))
  return {
    id: option.option_id,
    label,
    isPreferred,
    track: trackText(track, true),
    lender: lenderOf(option),
    isExample: option.source === 'example',
    ...paymentOf(option.option_id, option.figures, track),
    aboveCeiling:
      ceiling !== null && exceeds(lasting, ceiling) ? aboveCeilingText(lasting, ceiling) : null,
    worst: worstOf(option, track),
    noWorstCase:
      track.mortgage === true && (track.rate_kind === 'prime' || track.cpi_linked)
        ? NO_WORST_CASE_FOR_MORTGAGE
        : null,
    method: methodChip(track),
    balloon:
      option.figures.balloon_due === null
        ? null
        : balloonLine(formatShekels(option.figures.balloon_due)),
    totalToday: total ? formatShekels(option.figures.total_paid) : null,
    totalRange: total ? totalRangeOf(option) : null,
    untilChange,
    price: priceOf(option, track, total),
  }
}

/** An offer's interest as its card states it: what it pays in total beyond its principal. */
export function interestOf(option: OptionSaved): string {
  const principal = decimalText(option.loan.tracks[0].principal)
  return subtractAmounts(option.figures.total_paid, principal)
}

function priceOf(option: OptionSaved, track: Track, total: boolean): OptionCard['price'] {
  if (option.source === 'example') return null
  const interest = total
    ? interestLine(
        formatShekels(interestOf(option)),
        formatShekels(decimalText(track.principal)),
        track.cpi_linked,
      )
    : null
  const price = option.figures.price
  if (price === undefined || price === null) return { interest, rate: null, rateLevel: 'usual' }
  const rate = decimalText(price.rate_today)
  const { against_market: against, market_rate: average, market_rate_month: month } = price
  const level =
    average === null ? 'usual' : rateLevel(rate, decimalText(average), against === 'above')
  if (against === null) {
    const today = track.cpi_linked ? rateOverIndexLine(rate) : rateTodayLine(rate)
    return { interest, rate: today, rateLevel: level }
  }
  if (average === null || month === null) {
    throw new Error(`a rate ${against} the average carries no average`)
  }
  return {
    interest,
    rateLevel: level,
    rate: rateAgainstMarketLine(rate, against, decimalText(average), formatMonth(month), {
      mortgage: track.mortgage === true,
      prime: track.rate_kind === 'prime',
      cpiLinked: track.cpi_linked,
    }),
  }
}

function storedOption(state: CheckState, id: string): OptionSaved {
  const option = state.options.get(id)
  if (option === undefined) {
    throw new Error(`recommended option ${id} is not among the saved options`)
  }
  return option
}

function assumptionsOf(dated: OptionSaved, shown: OptionSaved[]): string[] {
  const lines = [
    dataDatesLine(formatDate(dated.figures.rate_as_of), formatMonth(dated.figures.cpi_as_of)),
  ]
  if (shown.some((o) => o.source === 'example')) lines.push(PUBLISHED_RATE_LINE)
  lines.push(HISTORY_LINE)
  return lines
}

function othersTitle(state: CheckState, ids: string[]): string {
  if (state.recommendation === null) return OTHERS_TITLE.checked
  return ids.every((id) => state.optionsSinceRecommendation.includes(id))
    ? OTHERS_TITLE.newSinceRecommendation
    : OTHERS_TITLE.further
}

function checkOf(
  state: CheckState,
  recommendation: RecommendationPresented,
  preferred: OptionSaved,
): Pick<CardModel, 'check' | 'checkNote'> {
  const peak = preferred.figures.peak_payment
  if (state.ceiling !== null && exceeds(peak, state.ceiling.amount)) {
    return { check: 'above', checkNote: aboveCeilingText(peak, state.ceiling.amount) }
  }
  if (recommendation.payment_ceiling !== null) return { check: 'fits', checkNote: null }
  // A mortgage track's payment is weighed against a limit on its folder's card.
  return { check: 'unchecked', checkNote: isMortgage(state) ? null : UNCHECKED_NOTE }
}

/** Whether every track of the option runs for the check's confirmed term, or no term is set yet. */
function forTheTerm(option: OptionSaved, state: CheckState): boolean {
  const term = state.termMonths
  return term === null || option.loan.tracks.every((track) => track.term_months === term)
}

/** The options by total cost, lowest first; options of equal cost keep their saved order. */
function cheapestFirst(options: OptionSaved[]): OptionSaved[] {
  return options.toSorted((a, b) => {
    if (exceeds(a.figures.total_paid, b.figures.total_paid)) return 1
    return exceeds(b.figures.total_paid, a.figures.total_paid) ? -1 : 0
  })
}

/** The options the latest recommendation names, the preferred one first, with their labels. */
function namedOptions(
  state: CheckState,
): Array<{ option: OptionSaved; label: OptionCard['label'] }> {
  const recommendation = state.recommendation
  if (recommendation === null) return []
  const named: Array<{ option: OptionSaved; label: OptionCard['label'] }> = [
    { option: storedOption(state, recommendation.preferred.option_id), label: LABEL_PREFERRED },
  ]
  if (recommendation.alternative !== null) {
    named.push({
      option: storedOption(state, recommendation.alternative.option_id),
      label: LABEL_ALTERNATIVE,
    })
  }
  return named
}

/** The options the card shows besides the named ones, cheapest first. */
function otherOptionsOf(state: CheckState, namedIds: string[]): OptionSaved[] {
  // Payments over different terms do not compare, so an option made for another term, before the
  // term changed here or in the check this one was cloned from, drops out.
  return cheapestFirst(
    [...state.options.values()].filter(
      (o) => !namedIds.includes(o.option_id) && forTheTerm(o, state),
    ),
  )
}

/**
 * Whether the card shows more than one option, so a recommendation ranks them; one option alone
 * is evaluated, not recommended.
 */
export function comparesOptions(state: CheckState): boolean {
  const namedIds = namedOptions(state).map(({ option }) => option.option_id)
  return namedIds.length + otherOptionsOf(state, namedIds).length > 1
}

export function buildCard(state: CheckState): CardModel {
  const recommendation = state.recommendation
  const named = namedOptions(state)
  const otherOptions = otherOptionsOf(
    state,
    named.map(({ option }) => option.option_id),
  )
  const shown = [...named.map(({ option }) => option), ...otherOptions]
  const ceilingAmount = state.ceiling?.amount ?? null

  const others =
    otherOptions.length === 0
      ? null
      : {
          title: othersTitle(
            state,
            otherOptions.map((o) => o.option_id),
          ),
          options: otherOptions.map((o) => optionCard(o, null, false, ceilingAmount)),
        }
  // A label ranks the options against each other, so a single option on the card has none.
  const ranked = comparesOptions(state)
  const recommendedCards = named.map(({ option, label }) =>
    optionCard(option, ranked ? label : null, label === LABEL_PREFERRED, ceilingAmount),
  )

  const awaiting = [...state.awaiting.values()].map((offer) => {
    if (state.loan === null) return awaitingNote(offer.lender)
    const gap = lenderGap(offer, state.loan.amount, state.termMonths)
    return gap.amount || gap.term ? gapAwaitingNote(offer.lender, gap) : awaitingNote(offer.lender)
  })
  const ceiling =
    state.ceiling === null
      ? isMortgage(state)
        ? null
        : { label: CEILING_LABEL, amount: CEILING_NOT_SET, source: null }
      : {
          label: CEILING_LABEL,
          amount: formatShekels(state.ceiling.amount),
          source: CEILING_SOURCE[state.ceiling.source],
        }
  if (recommendation === null) {
    return {
      decision: null,
      check: 'unchecked',
      checkNote: null,
      ceiling,
      recommended: [],
      others,
      awaiting,
      reasoning: null,
      fold: null,
      totalOnOptions: isMortgage(state),
    }
  }

  const preferred = named[0].option
  // The header states what is looked for, so its term is the check's; a check with no term yet
  // compares its options at the one they were made for.
  const term =
    state.termMonths === null ? preferred.loan.tracks[0].term_months : state.termMonths
  return {
    decision: decisionText(formatShekels(recommendation.loan_amount), term, new Date()),
    ...checkOf(state, recommendation, preferred),
    ceiling,
    recommended: recommendedCards,
    others,
    awaiting,
    ...(isMortgage(state)
      ? { reasoning: null, fold: null, totalOnOptions: true }
      : {
          reasoning: recommendation.reasoning,
          fold: { assumptions: assumptionsOf(preferred, shown), gaps: totalGapsOf(shown) },
          totalOnOptions: false,
        }),
  }
}
