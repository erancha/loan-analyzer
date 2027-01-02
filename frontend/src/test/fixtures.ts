/**
 * The reference case as check events. Only `optionPrime36`, `optionFixed36` and
 * `recommendationPrime` carry figures from an engine run; the other options are hand-made.
 */
import type { CheckStatus } from '../check/events.ts'
import { sumAmounts } from '../money.ts'
import type {
  CheckSummary,
  FolderSummary,
  LoanCheckSummary,
  NewCheckSummary,
  TrackCheckSummary,
  MarketRates,
  MortgagePlanRates,
  AwaitingOffer,
  ChartShown,
  RefinanceShown,
  ScenarioShown,
  ScheduleShown,
  CheckEvent,
  Finances,
  LoanRequest,
  LoanSimulation,
  OfferIdentified,
  OptionPrice,
  OptionSaved,
  Question,
  OptionData,
  Reading,
  ReadingKind,
  RecommendationPresented,
  RollingCheckSummary,
  RollingPlan,
  Track,
  TrackSimulation,
  TrackSkipped,
} from '../api/types.ts'

type EventOf<Type extends CheckEvent['type']> = Extract<CheckEvent, { type: Type }>

export function withSeq<E extends CheckEvent>(event: E, seq: number): E {
  return { ...event, seq }
}

export function userMessage(seq: number, text: string): EventOf<'message.user'> {
  return { type: 'message.user', data: { text }, seq }
}

export function assistantMessage(
  seq: number,
  message_id: string,
  text: string,
): EventOf<'message.assistant'> {
  return { type: 'message.assistant', data: { message_id, text }, seq }
}

export function delta(message_id: string, text: string): EventOf<'message.delta'> {
  return { type: 'message.delta', data: { message_id, text }, seq: null }
}

export function turnStatus(seq: number, status: 'idle' | 'running'): EventOf<'turn.status'> {
  return { type: 'turn.status', data: { status }, seq }
}

export function turnFailed(seq: number, message: string): EventOf<'turn.failed'> {
  return { type: 'turn.failed', data: { message }, seq }
}

export function questionAsked(
  seq: number,
  question: Question,
  lead_in: string | null = null,
): EventOf<'question.asked'> {
  return { type: 'question.asked', data: { question, lead_in }, seq }
}

export const cpiChart: ChartShown = {
  series: 'cpi',
  as_of: '2026-09-01',
  points: [
    { month: '2026-07-01', value: '0.3' },
    { month: '2026-08-01', value: '0.7' },
    { month: '2026-09-01', value: '-0.5' },
  ],
}

export function chartShown(seq: number, chart: ChartShown = cpiChart): EventOf<'chart.shown'> {
  return { type: 'chart.shown', data: chart, seq }
}

export const loan: LoanRequest = {
  purpose: 'רכב',
  amount: '29000',
  mortgage: false,
}

export const finances: Finances = {
  net_fixed_income: '9300',
  fixed_expenses: '4500',
}

export const loanSet: EventOf<'loan.set'> = {
  type: 'loan.set',
  data: loan,
  seq: 3,
}

export const termSet: EventOf<'term.set'> = {
  type: 'term.set',
  data: { term_months: 36 },
  seq: 3,
}

export const ceilingSet: EventOf<'ceiling.set'> = {
  type: 'ceiling.set',
  data: { payment_ceiling: '1900', ceiling_source: 'stated' },
  seq: 3,
}

export const financesUpdated: EventOf<'finances.updated'> = {
  type: 'finances.updated',
  data: { finances, missing: [], payment_ceiling: '1900', ceiling_source: 'finances' },
  seq: 2,
}

const RATES_AS_OF = '2026-10-28'
const CPI_AS_OF = '2026-09-01'

interface OptionSpec {
  option_id: string
  source: OptionSaved['source']
  lender: string | null
  offer_date: string | null
  max_term_months?: number
  track: Track
  simulation: Omit<TrackSimulation, 'schedule' | 'balloon_due'> & {
    balloon_due?: string | null
  }
  price?: OptionPrice
  payment_after_grace?: string
  seq: number
}

function savedOption(spec: OptionSpec): EventOf<'option.saved'> {
  const track: TrackSimulation = {
    balloon_due: null,
    ...spec.simulation,
    schedule: [],
  }
  const result: LoanSimulation = {
    tracks: [track],
    first_payment: track.first_payment,
    max_base_payment: track.max_base_payment,
    total_paid: track.total_paid,
    rate_as_of: RATES_AS_OF,
    cpi_as_of: CPI_AS_OF,
  }
  const data: OptionSaved = {
    option_id: spec.option_id,
    loan: { tracks: [spec.track] },
    source: spec.source,
    lender: spec.lender,
    offer_date: spec.offer_date,
    max_term_months: spec.max_term_months ?? null,
    figures: {
      first_payment: track.first_payment,
      peak_payment: track.max_base_payment,
      worst_peak_payment: track.worst?.max_payment ?? null,
      worst_start: track.worst?.start ?? null,
      worst_end: track.worst?.end ?? null,
      balloon_due: track.balloon_due,
      total_paid: track.total_paid,
      rate_as_of: RATES_AS_OF,
      cpi_as_of: CPI_AS_OF,
      price: spec.price ?? null,
      ...(spec.payment_after_grace === undefined
        ? {}
        : { payment_after_grace: spec.payment_after_grace }),
    },
    result,
  }
  return { type: 'option.saved', data, seq: spec.seq }
}

export const primeTrack: Track = {
  principal: '29000.00',
  term_months: 36,
  rate_kind: 'prime',
  annual_rate: null,
  prime_spread: '-0.5',
  cpi_linked: false,
  method: 'spitzer',
}

export const optionPrime36 = savedOption({
  option_id: 'prime-36',
  source: 'example',
  lender: null,
  offer_date: null,
  track: primeTrack,
  seq: 4,
  simulation: {
    first_payment: '904.08',
    max_base_payment: '904.08',
    total_paid: '32546.86',
    worst: {
      start: '2022-04-01',
      end: '2025-03-01',
      max_payment: '955.37',
      balloon_due: null,
      total_paid: '34025.57',
    },
    max_payment_range: { low: '861.20', high: '955.37' },
    total_paid_range: { low: '32432.14', high: '34025.57' },
    windows: 85,
  },
})

const fixedTrack: Track = {
  principal: '29000.00',
  term_months: 36,
  rate_kind: 'fixed',
  annual_rate: '6.9',
  prime_spread: null,
  cpi_linked: false,
  method: 'spitzer',
}

export const optionFixed36 = savedOption({
  option_id: 'fixed-36',
  source: 'example',
  lender: null,
  offer_date: null,
  track: fixedTrack,
  seq: 5,
  simulation: {
    first_payment: '907.42',
    max_base_payment: '907.42',
    total_paid: '32667.03',
    worst: null,
    max_payment_range: null,
    total_paid_range: null,
    windows: 0,
  },
})

export const optionOfferFixed = savedOption({
  option_id: 'offer-hapoalim',
  source: 'offer',
  lender: 'בנק הפועלים',
  offer_date: '2026-11-02',
  track: fixedTrack,
  seq: 7,
  price: {
    rate_today: '6.9',
    against_market: 'below',
    market_rate: '7.9',
    market_rate_month: '2026-08-01',
  },
  simulation: {
    first_payment: '890.00',
    max_base_payment: '890.00',
    total_paid: '32040.00',
    worst: null,
    max_payment_range: null,
    total_paid_range: null,
    windows: 0,
  },
})

/** A balloon of a part of the loan, whose monthly payments repay the rest. */
export const optionPartialBalloon = savedOption({
  option_id: 'balloon-36',
  source: 'example',
  lender: null,
  offer_date: null,
  track: { ...primeTrack, method: 'balloon', balloon_amount: '10000' },
  seq: 8,
  simulation: {
    first_payment: '640.50',
    max_base_payment: '640.50',
    balloon_due: '10000',
    total_paid: '33058.00',
    worst: {
      start: '2022-04-01',
      end: '2025-03-01',
      max_payment: '688.30',
      balloon_due: '10000',
      total_paid: '34780.00',
    },
    max_payment_range: { low: '610.40', high: '688.30' },
    total_paid_range: { low: '32910.00', high: '34780.00' },
    windows: 85,
  },
})

/** A balloon on the whole loan: each month pays the interest alone. Figures are hand-made. */
export const optionInterestOnly = savedOption({
  option_id: 'interest-only-36',
  source: 'example',
  lender: null,
  offer_date: null,
  track: { ...fixedTrack, method: 'balloon', balloon_amount: '29000' },
  seq: 9,
  simulation: {
    first_payment: '102.71',
    max_base_payment: '102.71',
    balloon_due: '29000.00',
    total_paid: '32697.56',
    worst: null,
    max_payment_range: null,
    total_paid_range: null,
    windows: 0,
  },
})

/** A fixed loan that pays interest alone for its first 12 months. Figures are hand-made. */
export const optionGrace = savedOption({
  option_id: 'grace-36',
  source: 'example',
  lender: null,
  offer_date: null,
  track: { ...fixedTrack, grace_months: 12 },
  seq: 10,
  payment_after_grace: '2348.50',
  simulation: {
    first_payment: '166.75',
    max_base_payment: '2348.50',
    total_paid: '33300.00',
    worst: null,
    max_payment_range: null,
    total_paid_range: null,
    windows: 0,
  },
})

export const recommendationPrime: EventOf<'recommendation.presented'> = {
  type: 'recommendation.presented',
  seq: 6,
  data: {
    loan_amount: '29000.00',
    payment_ceiling: '1900.00',
    ceiling_source: 'stated',
    checked: true,
    preferred: optionPrime36.data,
    alternative: optionFixed36.data,
    reasoning: 'ריבית פריים עם מרווח שלילי זולה יותר, והתשלום הגרוע ביותר נשאר מתחת לתקרה.',
  } satisfies RecommendationPresented,
}

/** The card's decision sentence for `recommendationPrime`; its last month follows the date the
 * test runs on. */
export const REFERENCE_DECISION =
  /^הלוואה של 29,000 ₪ ל-36 חודשים \(עד \d{2}\/\d{4}\)\.$/

/** 150,000 ₪ financed for 48 months by a regular loan and a balloon, with 50,000 ₪ of the
 * person's own. */
export const rollingPlan: RollingPlan = {
  price: '150000',
  own_capital: '50000',
  sale_price: '90000',
  months: 48,
  regular: '60000',
  balloon: '40000',
  borrowed: '100000',
}

/** The plan as the agent sends it, with a goal and without what the two loans borrow together. */
export const rollingSet: EventOf<'rolling.set'> = {
  type: 'rolling.set',
  data: {
    price: '150000',
    own_capital: '50000',
    sale_price: '90000',
    months: 48,
    purpose: 'קונה',
    regular: '60000',
    balloon: '40000',
  },
  seq: 1,
}

const NO_WORST_PERIOD = {
  worst: null,
  max_payment_range: null,
  total_paid_range: null,
  windows: 0,
}

/** A real offer for rollingPlan's regular part. Together with optionBalloon it is paid at
 * 1,581.76 ₪ a month and 115,924.48 ₪ in total. Figures are hand-made. */
export const optionRegular = savedOption({
  option_id: 'rolling-regular',
  source: 'offer',
  lender: 'קרן ההשתלמות',
  offer_date: null,
  track: { ...fixedTrack, principal: '60000', term_months: 48, annual_rate: '5' },
  seq: 2,
  simulation: {
    first_payment: '1381.76',
    max_base_payment: '1381.76',
    total_paid: '66324.48',
    ...NO_WORST_PERIOD,
  },
})

/** A real offer for rollingPlan's balloon part. */
export const optionBalloon = savedOption({
  option_id: 'rolling-balloon',
  source: 'offer',
  lender: 'חברת מימון',
  offer_date: null,
  track: {
    ...fixedTrack,
    principal: '40000',
    term_months: 48,
    annual_rate: '6',
    method: 'balloon',
    balloon_amount: '40000',
  },
  seq: 3,
  simulation: {
    first_payment: '200.00',
    max_base_payment: '200.00',
    balloon_due: '40000.00',
    total_paid: '49600.00',
    ...NO_WORST_PERIOD,
  },
})

/** One more option of a rolling check's part: another offer, or the part's example. */
function besideOption(
  option: EventOf<'option.saved'>,
  id: string,
  seq: number,
  lender: string | null,
  payment: string,
  total: string,
): EventOf<'option.saved'> {
  const { data } = option
  return {
    ...option,
    seq,
    data: {
      ...data,
      option_id: id,
      source: lender === null ? 'example' : 'offer',
      lender,
      figures: {
        ...data.figures,
        first_payment: payment,
        peak_payment: payment,
        total_paid: total,
      },
    },
  }
}

/** A dearer offer for each part, the alternatives to optionRegular and optionBalloon. */
export const optionRegularDearer = besideOption(
  optionRegular, 'rolling-regular-2', 5, 'בנק לאומי', '1423.00', '68304.00',
)
export const optionBalloonDearer = besideOption(
  optionBalloon, 'rolling-balloon-2', 6, 'סוכנות הרכב', '233.33', '51200.00',
)
/** The parts' examples; the balloon's beside optionRegular is paid at 1,599.09 ₪ a month. */
export const exampleRegular = besideOption(
  optionRegular, 'example-regular', 7, null, '1460.00', '70080.00',
)
export const exampleBalloon = besideOption(
  optionBalloon, 'example-balloon', 8, null, '217.33', '50432.00',
)

/** The recommendation of the two offers, checked against no ceiling. */
export const rollingRecommended: EventOf<'rolling.recommended'> = {
  type: 'rolling.recommended',
  data: {
    regular: { preferred: 'rolling-regular', alternative: null },
    balloon: { preferred: 'rolling-balloon', alternative: null },
    payment_ceiling: null,
    payment_together: '1581.76',
    example_parts: [],
    reasoning: 'בכל חלק, המסלול הזול ביותר בסך הכול מבין המסלולים שנבדקו.',
  },
  seq: 4,
}

export function examplesRemoved(
  seq: number,
  option_ids: string[],
  recommendation_removed: boolean,
): EventOf<'examples.removed'> {
  return { type: 'examples.removed', data: { option_ids, recommendation_removed }, seq }
}

export function optionsRemoved(
  ...removal: Parameters<typeof examplesRemoved>
): EventOf<'options.removed'> {
  return { ...examplesRemoved(...removal), type: 'options.removed' }
}

export function checkArchived(seq: number): EventOf<'check.archived'> {
  return {
    type: 'check.archived',
    data: { archived_at: '2026-11-14T09:30:00+00:00' },
    seq,
  }
}

const AVIS_TRACK: Track = {
  principal: '45000',
  term_months: 60,
  rate_kind: 'fixed',
  annual_rate: '10.58',
  prime_spread: null,
  cpi_linked: false,
  method: 'spitzer',
}

/** An offer of 45,000 over 60 months known by its payment alone, so the readings are the fixed
 * rate that gives 969, the matching prime margin and the same rate linked to the index. */
export const awaitingAvis: AwaitingOffer = {
  awaiting_id: 'a-1',
  lender: 'סוכנות אוויס רכבים',
  amount: '45000',
  term_months: 60,
  monthly_payment: '969',
  payment_rate: '10.58',
  type_words: [],
  readings: [
    {
      kind: 'fixed_unlinked',
      track: AVIS_TRACK,
      first_payment: '969',
      total_rate: '10.58',
      approximate: false,
    },
    {
      kind: 'prime_margin',
      track: { ...AVIS_TRACK, rate_kind: 'prime', annual_rate: null, prime_spread: '5.83' },
      first_payment: '969',
      total_rate: '10.58',
      approximate: false,
    },
    {
      kind: 'fixed_linked',
      track: { ...AVIS_TRACK, cpi_linked: true },
      first_payment: '969',
      total_rate: '10.58',
      approximate: true,
    },
  ],
  likely: null,
  identified: false,
  prime: '4.75',
  rate_as_of: '2026-11-15',
}

/** An offer of prime + 6.45 quoted on 20,000 that the check prices on its 45,000 loan. */
export const identifiedMax: OfferIdentified = {
  option_id: 'offer-max',
  lender: 'מקס',
  reading: {
    kind: 'prime_margin',
    track: { ...AVIS_TRACK, rate_kind: 'prime', annual_rate: null, prime_spread: '6.45' },
    first_payment: '934',
    total_rate: '11.2',
    approximate: false,
  },
  prime: '4.75',
  rate_as_of: '2026-11-15',
  monthly_payment: '934',
  quoted_amount: '20000',
  loan_amount: '45000',
}

/** Max's prime + 6.45 at 934 a month, identified on its 20,000 and awaiting Max's answer on a
 * check whose loan is larger. */
export const awaitingMaxShort: AwaitingOffer = {
  awaiting_id: 'a-max',
  lender: 'מקס',
  amount: '20000',
  term_months: 24,
  monthly_payment: '934',
  payment_rate: '11.17',
  type_words: ['prime'],
  readings: [identifiedMax.reading],
  likely: null,
  identified: true,
  prime: '4.75',
  rate_as_of: '2026-11-15',
}

/** A dealer's balloon offer at 6%, quoted on 30,000 for up to 60 months: short of the 40,000 that
 * rollingPlan's balloon part borrows, so it awaits the dealer's answer. */
export const awaitingBalloonShort: AwaitingOffer = {
  awaiting_id: 'a-balloon',
  lender: 'סוכנות הרכב',
  amount: '30000',
  term_months: 48,
  max_term_months: 60,
  monthly_payment: null,
  payment_rate: null,
  type_words: [],
  readings: [
    {
      kind: 'fixed_unlinked',
      track: {
        ...AVIS_TRACK,
        principal: '30000',
        term_months: 48,
        annual_rate: '6',
        method: 'balloon',
        balloon_amount: '30000',
      },
      first_payment: '150',
      total_rate: '6',
      approximate: false,
    },
  ],
  likely: null,
  identified: true,
  prime: '4.75',
  rate_as_of: '2026-11-15',
}

/** A balloon of 40,000 ₪ typed as "6%", with neither its type nor its payment. */
export const typedBalloon: AwaitingOffer = {
  ...awaitingBalloonShort,
  awaiting_id: 'a-typed-balloon',
  amount: '40000',
  max_term_months: null,
  readings: [
    {
      kind: 'prime_margin',
      track: {
        ...AVIS_TRACK,
        principal: '40000',
        term_months: 48,
        rate_kind: 'prime',
        annual_rate: null,
        prime_spread: '6',
        method: 'balloon',
        balloon_amount: '40000',
      },
      first_payment: '358.33',
      total_rate: '10.75',
      approximate: false,
    },
    {
      kind: 'fixed_unlinked',
      track: {
        ...AVIS_TRACK,
        principal: '40000',
        term_months: 48,
        annual_rate: '6',
        method: 'balloon',
        balloon_amount: '40000',
      },
      first_payment: '200.00',
      total_rate: '6',
      approximate: false,
    },
  ],
  identified: false,
}

export function offerDropped(
  seq: number,
  offer: AwaitingOffer,
  loanAmount: string,
): EventOf<'offer.dropped'> {
  return {
    type: 'offer.dropped',
    data: {
      awaiting_id: offer.awaiting_id,
      lender: offer.lender,
      quoted_amount: offer.amount,
      loan_amount: loanAmount,
    },
    seq,
  }
}

/** The offer leaves the check whose new term, termMonths, its grace period reaches. */
export function graceDropped(
  seq: number,
  offer: AwaitingOffer,
  graceMonths: number,
  termMonths: number,
): EventOf<'offer.dropped'> {
  const dropped = offerDropped(seq, offer, offer.amount)
  return {
    ...dropped,
    data: { ...dropped.data, term_months: termMonths, grace_months: graceMonths },
  }
}

export function offerAwaiting(seq: number, offer: AwaitingOffer): EventOf<'offer.awaiting'> {
  return { type: 'offer.awaiting', data: offer, seq }
}

export function offerIdentified(seq: number, offer: OfferIdentified): EventOf<'offer.identified'> {
  return { type: 'offer.identified', data: offer, seq }
}

export function offerUnrecognized(
  seq: number,
  lender: string | null,
): EventOf<'offer.unrecognized'> {
  return { type: 'offer.unrecognized', data: { lender }, seq }
}

export function offerSettled(
  seq: number,
  awaiting_id: string,
  reading: Reading,
): EventOf<'offer.settled'> {
  return { type: 'offer.settled', data: { awaiting_id, kind: reading.kind, reading }, seq }
}

/** The reading of the given kind on Avis's card. */
export function avisReading(kind: ReadingKind): Reading {
  const reading = awaitingAvis.readings.find((r) => r.kind === kind)
  if (reading === undefined) throw new Error(`Avis's card has no ${kind} reading`)
  return reading
}

/** Two offers in a scenario of the index rising 5% a year with prime unchanged: Bank Hapoalim's
 * fixed-rate offer, which the scenario moves, and a second lender's prime offer, which it does
 * not. */
export const scenarioCpi5: ScenarioShown = {
  scenario: {
    cpi_per_year: '5',
    prime_per_year: '0',
    cpi_like_last_years: null,
    prime_like_last_years: null,
  },
  named: ['cpi_per_year'],
  rows: [
    {
      option_id: 'offer-hapoalim',
      source: 'offer',
      lender: 'בנק הפועלים',
      offer_date: '2026-11-02',
      loan: optionOfferFixed.data.loan,
      scenario: { first_payment: '1800.00', max_payment: '2210.40', total_paid: '121004.50' },
      today: { max_payment: '1985.20', total_paid: '113424.00' },
    },
    {
      option_id: 'prime-36',
      source: 'offer',
      lender: 'פריסבי',
      offer_date: '2026-11-02',
      loan: optionPrime36.data.loan,
      scenario: { first_payment: '1899.00', max_payment: '1899.00', total_paid: '113916.00' },
      today: { max_payment: '1899.00', total_paid: '113916.00' },
    },
  ],
}

export function scenarioRecalled(
  seq: number,
  scenario: ScenarioShown = scenarioCpi5,
): EventOf<'scenario.recalled'> {
  const { scenario: movements, named } = scenario
  return { type: 'scenario.recalled', data: { scenario: movements, named }, seq }
}

export function scenarioShown(
  seq: number,
  scenario: ScenarioShown = scenarioCpi5,
): EventOf<'scenario.shown'> {
  return { type: 'scenario.shown', data: scenario, seq }
}

/** A folder's three tracks against the market's average: a fixed one above it and repriced, a
 * prime one with no margin entered, and a linked one similar to its average. */
export const refinanceThree: RefinanceShown = {
  rows: [
    {
      name: 'מסלול 1',
      rate_kind: 'fixed',
      rate_today: '4.2',
      average: '3.9',
      average_month: '2026-11-01',
      against: 'above',
      first_payment: '1971',
      first_payment_at_average: '1935',
      difference: '6087',
      not_compared: null,
    },
    {
      name: 'מסלול 2',
      rate_kind: 'prime',
      rate_today: '4.5',
      average: null,
      average_month: null,
      against: null,
      first_payment: '1200',
      first_payment_at_average: null,
      difference: null,
      not_compared: 'no_average',
    },
    {
      name: 'מסלול 3',
      rate_kind: 'fixed',
      rate_today: '3.1',
      average: '3.2',
      average_month: '2026-11-01',
      against: 'similar',
      first_payment: '1222',
      first_payment_at_average: null,
      difference: null,
      not_compared: null,
    },
  ],
  totals: { first_payment: '4393', first_payment_at_average: '4357', difference: '6087' },
}

export function refinanceShown(
  seq: number,
  refinance: RefinanceShown = refinanceThree,
): EventOf<'refinance.shown'> {
  return { type: 'refinance.shown', data: refinance, seq }
}

export function refinanceRecalled(seq: number): EventOf<'refinance.recalled'> {
  return { type: 'refinance.recalled', data: {}, seq }
}

/** Three hand-made months of a schedule of the option, with neither fee unless changed; the last
 * month's principal is negative, as a linked month whose balance grew shows one. */
export function scheduleOf(
  option: EventOf<'option.saved'> = optionPrime36,
  changes: Partial<Pick<ScheduleShown, 'one_time_fee' | 'monthly_fee'>> = {},
): ScheduleShown {
  const { result: _result, ...named } = option.data
  return {
    ...named,
    rows: [
      { month: 1, payment: '904.08', interest: '187.71', principal: '716.37', balance: '28283.63' },
      { month: 2, payment: '904.08', interest: '183.07', principal: '721.01', balance: '27562.62' },
      { month: 3, payment: '904.08', interest: '0', principal: '-12.5', balance: '27575.12' },
    ],
    one_time_fee: '0',
    monthly_fee: '0',
    totals: { payment: '32546.86', interest: '3546.86', principal: '29000.00' },
    ...changes,
  }
}

export function scheduleShown(
  seq: number,
  schedule: ScheduleShown = scheduleOf(),
): EventOf<'schedule.shown'> {
  return { type: 'schedule.shown', data: schedule, seq }
}

/** The status of a check of loanSet's loan at termSet's term, with no real offer, that
 * recommends the prime example. */
export const statusPrime: CheckStatus = {
  loan_amount: loan.amount,
  term_months: termSet.data.term_months,
  payment_ceiling: null,
  term_card_open: false,
  real_offers: 0,
  awaiting_offers: 0,
  recommended: {
    option_id: optionPrime36.data.option_id,
    source: optionPrime36.data.source,
    lender: optionPrime36.data.lender,
    offer_date: optionPrime36.data.offer_date,
    loan: optionPrime36.data.loan,
    first_payment: optionPrime36.data.figures.first_payment,
  },
  rolling: null,
  taken: null,
}

export function statusShown(seq: number): EventOf<'status.shown'> {
  return { type: 'status.shown', data: {}, seq }
}

/** A bank average above the rates of the tests' offers, so no card carries a flag. */
export const MARKET_RATES: MarketRates = {
  average: '12',
  above_from: '12.25',
  fixed_example: '12',
  prime_margin_example: '6',
}

/** The market's averages a mortgage plan's offer starts at, today's on 2026-12-22. */
export const PLAN_AVERAGES: MortgagePlanRates = {
  fixed_rate: '4.62',
  linked_rate: '3.29',
  prime_margin: '-0.59',
}

/** Three tracks of an existing mortgage loaded into checks of their own, and a fourth skipped for
 * its missing end date. */
export function tracksAdded(
  seq: number,
  at = '2026-12-18T09:30:00+00:00',
): EventOf<'mortgage_tracks.added'> {
  const created = [1, 2, 3].map((position) => ({
    check_id: `track-${position}`,
    position,
    name: `מסלול ${position}`,
    amount: '100000',
    term_months: 120,
  }))
  const skipped: TrackSkipped[] = [{ position: 4, name: null, reason: 'missing', missing: ['end'] }]
  return { type: 'mortgage_tracks.added', data: { created, skipped }, seq, at }
}

/** The opening of a check loaded from a track of 617,517 ₪ at a fixed 3.99%, unlinked. */
export const trackLoaded: EventOf<'track.loaded'> = {
  type: 'track.loaded',
  data: {
    name: 'מסלול 9',
    amount: '617517',
    term_months: 144,
    rate_kind: 'fixed',
    rate_today: '3.99',
    cpi_linked: false,
    next_change_month: null,
    lender: 'בנק לאומי',
    payment: null,
  },
  seq: 1,
  at: '2026-12-18T09:30:00+00:00',
}

/** A new check made a mortgage folder with the opening card's skip. */
export const mortgageFolder: EventOf<'mortgage.folder'> = {
  type: 'mortgage.folder',
  data: {},
  seq: 1,
  at: '2026-12-19T09:30:00+00:00',
}

type Fields<Listed> = Partial<Omit<Listed, 'kind' | 'id' | 'created_at'>>

/** A check the person opened as the checks list holds it: a loan's check when fields give a
 * loan, and a new check when they give none. A new check holds none of a loan's parts, so
 * fields that give one of them without a loan are a mistake of the test. */
export function listedCheck(
  id: string,
  created_at: string,
  fields: Fields<LoanCheckSummary> = {},
): NewCheckSummary | LoanCheckSummary {
  const { loan, archived = false, messages = null, has_finances = false, ...ofLoan } = fields
  const listed = { id, created_at, archived, messages, has_finances }
  if (loan === undefined) {
    if (Object.keys(ofLoan).length > 0) {
      throw new Error(`a check with no loan holds no ${Object.keys(ofLoan).join(', ')}`)
    }
    return { ...listed, kind: 'new' }
  }
  return {
    ...listed,
    kind: 'loan',
    loan,
    term_months: null,
    recommendation: null,
    taken: null,
    recommends_examples_only: false,
    compares_options: false,
    awaiting_offers: [],
    ...ofLoan,
  }
}

/** A rolling check of rollingPlan as the checks list holds it, with no goal and no offer. */
export function listedRolling(
  id: string,
  created_at: string,
  fields: Fields<RollingCheckSummary> = {},
): RollingCheckSummary {
  return {
    id,
    created_at,
    kind: 'rolling',
    archived: false,
    messages: { first_at: created_at, last_at: created_at },
    plan: rollingPlan,
    purpose: null,
    recommendation: null,
    compares_options: false,
    has_finances: false,
    awaiting_offers: [],
    ...fields,
  }
}

/** A mortgage folder as the checks list holds it, with no track. */
export function listedFolder(
  id: string,
  created_at: string,
  fields: Fields<FolderSummary> = {},
): FolderSummary {
  return {
    id,
    created_at,
    kind: 'folder',
    archived: false,
    messages: null,
    lender: null,
    totals: null,
    ...fields,
  }
}

/** The check of a track loaded in the folder folderId, as the checks list holds it. */
export function listedTrack(
  id: string,
  created_at: string,
  folderId: string,
  fields: Fields<TrackCheckSummary> & Pick<TrackCheckSummary, 'loan' | 'track'>,
): TrackCheckSummary {
  return {
    id,
    created_at,
    kind: 'track',
    folder_id: folderId,
    archived: false,
    messages: null,
    has_finances: false,
    term_months: null,
    recommendation: null,
    taken: null,
    recommends_examples_only: false,
    compares_options: false,
    recommends_plan_only: false,
    awaiting_offers: [],
    ...fields,
  }
}

/** checks with each folder totalling its priced tracks among them, as the API totals the tracks
 * listed with a folder; a folder with none keeps no totals. */
export function totalled(checks: CheckSummary[]): CheckSummary[] {
  return checks.map((check) => {
    if (check.kind !== 'folder') return check
    const tracks = checks.flatMap((each) =>
      each.kind === 'track' && each.folder_id === check.id && each.track !== null
        ? [{ amount: each.loan.amount, ...each.track }]
        : [],
    )
    if (tracks.length === 0) return check
    return {
      ...check,
      totals: {
        balance: sumAmounts(tracks.map((track) => track.amount)),
        first_payment: sumAmounts(tracks.map((track) => track.first_payment)),
        total_paid: sumAmounts(tracks.map((track) => track.total_paid)),
      },
    }
  })
}

/** The loan the bank approved on optionOfferFixed at a higher rate, in an option's shape. */
const approvedDearer: OptionData = {
  ...optionData(optionOfferFixed),
  offer_date: null,
  loan: { tracks: [{ ...optionOfferFixed.data.loan.tracks[0], annual_rate: '7.4' }] },
  figures: { ...optionOfferFixed.data.figures, first_payment: '896.50', total_paid: '32274.00' },
}

function optionData({ data }: EventOf<'option.saved'>): OptionData {
  const { option_id, loan, source, lender, offer_date, max_term_months, figures } = data
  return { option_id, loan, source, lender, offer_date, max_term_months, figures }
}

/** A report of taking optionOfferFixed: as the bank offered it, or approved at a higher rate. */
export function takenProposed(seq: number, differs: boolean): EventOf<'taken.proposed'> {
  const offer = optionData(optionOfferFixed)
  return {
    type: 'taken.proposed',
    data: { offer, approved: differs ? approvedDearer : offer, differs, started_on: null },
    seq,
    at: '2026-11-10T09:30:00+00:00',
  }
}

/** The report confirmed: 36 payments, each leaving 800 less, down to nothing. */
export function takenConfirmed(
  seq: number,
  startedOn: string,
  differs = false,
): EventOf<'taken.confirmed'> {
  return {
    type: 'taken.confirmed',
    data: {
      offer_id: optionOfferFixed.data.option_id,
      loan: differs ? approvedDearer : optionData(optionOfferFixed),
      differs,
      started_on: startedOn,
      balances: Array.from({ length: 36 }, (_, paid) => `${(35 - paid) * 800}.00`),
    },
    seq,
    at: '2026-11-10T09:31:00+00:00',
  }
}

export function takenWithdrawn(seq: number): EventOf<'taken.withdrawn'> {
  return { type: 'taken.withdrawn', data: {}, seq, at: '2026-11-10T09:32:00+00:00' }
}
