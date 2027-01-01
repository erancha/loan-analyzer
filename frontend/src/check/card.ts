/**
 * Maps a check's stored engine results to the recommendation card the page renders.
 *
 * Every number on the card is read from an option's stored figures and simulation, from the
 * recommendation's loan amount or from the check's ceiling; none comes from the model's text. A
 * real offer also shows its price: the interest it costs at today's terms and its rate today
 * against the market.
 *
 * - buildCard: the card's model from the check's state
 * - buildRollingCard: the card of a rolling check, its plan and its offers part by part
 * - recommendedOffers: the offers a rolling check's recommendation names
 * - lastingPayment: the payment an option is tested and compared by
 * - paymentOf: an option's lasting payment and, for a grace option, its grace payment
 * - optionName: an option's track and lender, as its card and the conversation's tables name it
 * - comparesOptions: whether the card ranks more than one option, the rule behind the card's
 *   labels; the demo answers the checks list's chip by it, where the server applies its own
 */
import type {
  OptionData,
  TakenConfirmed,
  OptionFigures,
  AwaitingOffer,
  OptionSaved,
  Part,
  RollingPlan,
  Track,
} from '../api/types.ts'
import {
  decimalText,
  exceeds,
  exceedsByPercent,
  exceedsInShekels,
  formatAmount,
  formatDate,
  formatMonth,
  formatShekelRange,
  formatShekels,
  formatYearRange,
  isZero,
  MINUS,
  subtractAmounts,
  sumAmounts,
} from '../money.ts'
import {
  CEILING_LABEL,
  CEILING_NOT_SET,
  CEILING_SOURCE,
  CHIP_INTEREST_ONLY,
  CHIP_METHOD,
  NO_WORST_CASE_FOR_MORTGAGE,
  CPI_LINKED,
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
  takenDecision,
  takenDiffers,
  takenStanding,
  awaitingNote,
  balloonLine,
  chipText,
  dataDatesLine,
  historyLine,
  gapAwaitingNote,
  graceNoteText,
  decisionText,
  historyBasis,
  interestLine,
  largeGapHint,
  notableGapHint,
  offerLender,
  partHeading,
  rateAgainstMarketLine,
  rateOverIndexLine,
  rateTodayLine,
  rollingDecisionText,
  rollingNextStep,
  rollingPlanText,
  rollingTogetherText,
  termText,
  untilChangeLine,
} from './copy.ts'
import { lastPaymentOn, loanEnded, standingOf } from './taken.ts'
import { isMortgage, lenderGap, loanAskedOf, storedOption, type CheckState } from './events.ts'
import { awaitingPart, isInterestOnly, PARTS, partOf } from './part.ts'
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
  /** The loan the person confirmed taking, which the card then shows in place of the comparison;
   * null while the check compares offers. */
  taken: TakenCard | null
}

/** The card of a check whose person confirmed the loan they took: the loan as approved and where
 * it stands today, and the check's other offers, which stay as they were and can no longer be
 * taken. */
export interface TakenCard {
  decision: string
  /** Where the loan stands today; null once every payment fell due, which the mark says. */
  standing: string | null
  option: OptionCard
  /** What the offer stated, when the loan was approved on other terms; null otherwise. */
  differs: string | null
  /** Whether every payment of the loan fell due. */
  ended: boolean
  notChosen: OptionCard[]
}

/** One of a rolling check's two loans on its card, with the offers for it. */
export interface RollingGroup {
  part: Part
  heading: string
  /** The preferred offer, the alternative, then the rest from the cheapest; the part's example
   * while it has no offer. */
  options: OptionCard[]
  /** One note per offer for the part that awaits its lender's answer. */
  awaiting: string[]
}

/** The card of a rolling check, a loan card's pieces around one plan of two loans. */
export interface RollingCard {
  decision: {
    title: string
    plan: string
    /** The two parts' monthly payments as one sum, an example's payment standing in for a part
     * with no offer; null while a part has neither. */
    together: string | null
    /** The ceiling is tested against that sum. */
    check: CardModel['check']
    checkNote: string | null
    ceiling: NonNullable<CardModel['ceiling']>
  }
  groups: RollingGroup[]
  reasoning: string | null
  /** What to ask lenders for, while every option shown is an example; null otherwise. */
  nextStep: string | null
  /** The figures behind the options, with the total of the two preferred offers together, null
   * until each part has one; the whole is null while the card shows no option. */
  fold: (NonNullable<CardModel['fold']> & { together: string | null }) | null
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

function worstOf(option: OptionData, track: Track): OptionCard['worst'] {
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
export function hasTotal(option: OptionData): boolean {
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
  return {
    ...pricedCard(option, label, isPreferred, ceiling),
    totalRange: hasTotal(option) ? totalRangeOf(option) : null,
  }
}

/** An option's card from its data alone, which holds everything but the range of its totals over
 * past periods. */
function pricedCard(
  option: OptionData,
  label: OptionCard['label'],
  isPreferred: boolean,
  ceiling: string | null,
): Omit<OptionCard, 'totalRange'> {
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
      ceiling !== null && exceedsInShekels(lasting, ceiling)
        ? aboveCeilingText(lasting, ceiling)
        : null,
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
    untilChange,
    price: priceOf(option, track, total),
  }
}

/** An offer's interest as its card states it: what it pays in total beyond its principal. */
export function interestOf(option: OptionData): string {
  const principal = decimalText(option.loan.tracks[0].principal)
  return subtractAmounts(option.figures.total_paid, principal)
}

function priceOf(option: OptionData, track: Track, total: boolean): OptionCard['price'] {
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

/** The longest term among the options whose range replays history: a mortgage track is priced
 * on today's terms alone, so it counts as no term. */
function longestReplayedTerm(shown: OptionSaved[]): number {
  const replayed = shown.flatMap((o) => o.loan.tracks).filter((track) => track.mortgage !== true)
  return Math.max(0, ...replayed.map((track) => track.term_months))
}

function assumptionsOf(dated: OptionSaved, shown: OptionSaved[]): string[] {
  const lines = [
    dataDatesLine(formatDate(dated.figures.rate_as_of), formatMonth(dated.figures.cpi_as_of)),
  ]
  if (shown.some((o) => o.source === 'example')) lines.push(PUBLISHED_RATE_LINE)
  lines.push(historyLine(longestReplayedTerm(shown)))
  return lines
}

function othersTitle(state: CheckState, ids: string[]): string {
  if (state.recommendation === null) return OTHERS_TITLE.checked
  return ids.every((id) => state.optionsSinceRecommendation.includes(id))
    ? OTHERS_TITLE.newSinceRecommendation
    : OTHERS_TITLE.further
}

/** Tests a payment against the ceiling the check holds now, in whole shekels. testedAgainst is the
 * ceiling the recommendation was made with, null for none. */
function checkOf(
  state: CheckState,
  payment: string,
  testedAgainst: string | null,
): Pick<CardModel, 'check' | 'checkNote'> {
  if (state.ceiling !== null && exceedsInShekels(payment, state.ceiling.amount)) {
    return { check: 'above', checkNote: aboveCeilingText(payment, state.ceiling.amount) }
  }
  if (testedAgainst !== null) return { check: 'fits', checkNote: null }
  // A mortgage track's payment is weighed against a limit on its folder's card.
  return { check: 'unchecked', checkNote: isMortgage(state) ? null : UNCHECKED_NOTE }
}

/** The check's ceiling with where it came from, or that none is set yet. */
function ceilingLine(ceiling: CheckState['ceiling']): NonNullable<CardModel['ceiling']> {
  if (ceiling === null) return { label: CEILING_LABEL, amount: CEILING_NOT_SET, source: null }
  return {
    label: CEILING_LABEL,
    amount: formatShekels(ceiling.amount),
    source: CEILING_SOURCE[ceiling.source],
  }
}

/** The card's note of an offer that awaits its lender's answer. */
function awaitingNoteOf(state: CheckState, offer: AwaitingOffer): string {
  const { amount, termMonths } = loanAskedOf(state, offer)
  if (amount === null) return awaitingNote(offer.lender)
  const gap = lenderGap(offer, amount, termMonths)
  return gap.amount || gap.term ? gapAwaitingNote(offer.lender, gap) : awaitingNote(offer.lender)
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

/** The loan the person took in words, on a day: what was borrowed, from whom and for how long,
 * where it stands, and whether every payment fell due. */
export function takenLines(
  taken: TakenConfirmed,
  today: Date,
): Pick<TakenCard, 'decision' | 'standing' | 'ended'> {
  const approved = taken.loan
  const track = approved.loan.tracks[0]
  if (approved.lender === null) throw new Error('a taken loan names its lender')
  const standing = standingOf(taken, today)
  return {
    decision: takenDecision(
      formatShekels(decimalText(track.principal)),
      approved.lender,
      formatDate(taken.started_on),
      track.term_months,
      formatMonth(lastPaymentOn(taken)),
    ),
    standing:
      standing.nextPaymentOn === null
        ? null
        : takenStanding(
            formatShekels(standing.balance),
            standing.monthsLeft,
            formatDate(standing.nextPaymentOn),
            track.rate_kind === 'prime' || track.cpi_linked,
          ),
    ended: loanEnded(standing.monthsLeft),
  }
}

function takenCard(state: CheckState, taken: TakenConfirmed, today: Date): TakenCard {
  const approved = taken.loan
  const offer = storedOption(state, taken.offer_id)
  const others = otherOptionsOf(state, [taken.offer_id])
  return {
    ...takenLines(taken, today),
    option: { ...pricedCard(approved, null, true, null), totalRange: null },
    differs: taken.differs
      ? takenDiffers(
          trackText(offer.loan.tracks[0], true),
          formatShekels(lastingPayment(offer.figures)),
        )
      : null,
    notChosen: others.map((o) => optionCard(o, null, false, null)),
  }
}

export function buildCard(state: CheckState): CardModel {
  return {
    ...comparisonCard(state),
    taken: state.taken === null ? null : takenCard(state, state.taken, new Date()),
  }
}

function comparisonCard(state: CheckState): Omit<CardModel, 'taken'> {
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

  const awaiting = [...state.awaiting.values()].map((offer) => awaitingNoteOf(state, offer))
  const ceiling =
    state.ceiling === null && isMortgage(state) ? null : ceilingLine(state.ceiling)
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
    ...checkOf(state, preferred.figures.peak_payment, recommendation.payment_ceiling),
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

/** The offers a rolling check's recommendation names, each part's preferred one before its
 * alternative; empty while nothing is recommended. */
export function recommendedOffers(state: CheckState): OptionSaved[] {
  const recommendation = state.rollingRecommendation
  if (recommendation === null) return []
  return PARTS.flatMap((part) => {
    const { preferred_option_id, alternative_option_id } = recommendation[part]
    return [preferred_option_id, alternative_option_id]
      .filter((id) => id !== null)
      .map((id) => storedOption(state, id))
  })
}

/** Whether the option is priced on its part of the plan as the plan stands: the part's amount, for
 * the plan's months. */
function forThePlan(option: OptionSaved, plan: RollingPlan): boolean {
  const [track] = option.loan.tracks
  const principal = decimalText(track.principal)
  const asked = plan[partOf(option)]
  return (
    track.term_months === plan.months && !exceeds(principal, asked) && !exceeds(asked, principal)
  )
}

/** The options the card shows for a part: the two the recommendation names, then the others of the
 * plan's amount and months from the cheapest. */
function partOptions(state: CheckState, plan: RollingPlan, part: Part): OptionSaved[] {
  const named = recommendedOffers(state).filter((option) => partOf(option) === part)
  const others = [...state.options.values()].filter(
    (option) => partOf(option) === part && forThePlan(option, plan) && !named.includes(option),
  )
  return [...named, ...cheapestFirst(others)]
}

/** The two parts' monthly payments together and the parts whose payment there is an example's, as
 * the recommendation states them; before any offer, of the two examples. Null while a part has
 * neither an offer nor an example. */
function paymentTogether(
  state: CheckState,
  shown: OptionSaved[],
): { payment: string; exampleParts: readonly Part[] } | null {
  const recommendation = state.rollingRecommendation
  if (recommendation !== null) {
    const { payment_together: payment, example_parts: exampleParts } = recommendation
    return { payment, exampleParts }
  }
  const allExamples = shown.every((option) => option.source === 'example')
  if (!allExamples || shown.length !== PARTS.length) return null
  return {
    payment: sumAmounts(shown.map((option) => option.figures.peak_payment)),
    exampleParts: PARTS,
  }
}

/** Tests the two payments together against the ceiling. A sum of two can pass it by agorot that
 * the card's whole shekels do not show, which is not marked as above. Before any offer nothing is
 * recommended, so no note says that a recommendation was not checked. */
function rollingCheckOf(
  state: CheckState,
  payment: string | null,
): Pick<CardModel, 'check' | 'checkNote'> {
  if (payment === null) return { check: 'unchecked', checkNote: null }
  const recommendation = state.rollingRecommendation
  if (recommendation !== null) {
    return checkOf(state, payment, recommendation.payment_ceiling)
  }
  const checked = checkOf(state, payment, null)
  return checked.check === 'above' ? checked : { check: 'unchecked', checkNote: null }
}

/** The total of the two preferred offers; null until each part has one. */
function preferredTotal(state: CheckState): string | null {
  const recommendation = state.rollingRecommendation
  if (recommendation === null) return null
  const { regular, balloon } = recommendation
  if (regular.preferred_option_id === null || balloon.preferred_option_id === null) return null
  const preferred = [regular.preferred_option_id, balloon.preferred_option_id]
  return formatShekels(
    sumAmounts(preferred.map((id) => storedOption(state, id).figures.total_paid)),
  )
}

/**
 * The card of a rolling check. The offers of a part are ranked among themselves, so labels and gap
 * marks compare one part's options only; the ceiling is a limit on the two payments together, so
 * no option is marked against it alone.
 */
export function buildRollingCard(state: CheckState): RollingCard {
  const { rolling: plan, rollingRecommendation: recommendation } = state
  if (plan === null) throw new Error('a rolling card needs the plan of its check')
  const parts = PARTS.map((part) => ({ part, options: partOptions(state, plan, part) }))
  const shown = parts.flatMap(({ options }) => options)
  const together = paymentTogether(state, shown)

  const groups = parts.map(({ part, options }) => {
    const { preferred_option_id: preferred, alternative_option_id: alternative } =
      recommendation === null
        ? { preferred_option_id: null, alternative_option_id: null }
        : recommendation[part]
    const labelOf = (id: string) =>
      id === preferred ? LABEL_PREFERRED : id === alternative ? LABEL_ALTERNATIVE : null
    return {
      part,
      heading: partHeading(plan, part),
      options: options.map((option) => {
        const id = option.option_id
        // A label ranks a part's options against each other, so a single one has none.
        return optionCard(option, options.length > 1 ? labelOf(id) : null, id === preferred, null)
      }),
      awaiting: [...state.awaiting.values()]
        .filter((offer) => awaitingPart(offer) === part)
        .map((offer) => awaitingNoteOf(state, offer)),
    }
  })
  const examplesOnly = shown.length > 0 && shown.every((option) => option.source === 'example')
  return {
    decision: {
      title: rollingDecisionText(plan, new Date()),
      plan: rollingPlanText(plan),
      together:
        together === null ? null : rollingTogetherText(together.payment, together.exampleParts),
      ...rollingCheckOf(state, together === null ? null : together.payment),
      ceiling: ceilingLine(state.ceiling),
    },
    groups,
    reasoning: recommendation === null ? null : recommendation.reasoning,
    nextStep: examplesOnly ? rollingNextStep(plan) : null,
    fold:
      shown.length === 0
        ? null
        : {
            assumptions: assumptionsOf(shown[0], shown),
            gaps: Object.fromEntries(
              parts.flatMap(({ options }) => Object.entries(totalGapsOf(options))),
            ),
            together: preferredTotal(state),
          },
  }
}
