/** The agent API's JSON shapes. Every money field is a decimal string, never a number. */

/**
 * Where the person stands against the message cap, which counts only the messages the model
 * answers; a send code answers costs none.
 */
export interface MessageStatus {
  limit: number
  left: number
  /** ISO time the next message frees; null while none is used. */
  next_free: string | null
}

export interface User {
  id: string
  email: string | null
  name: string | null
  /** Null on the demo page, which has no cap. */
  messages: MessageStatus | null
}

/** What the person wants to borrow; the purpose is absent when they named none. mortgage marks
 * a track of a mortgage, which may run longer than a loan and shows no worst period. */
export interface LoanRequest {
  purpose: string | null
  amount: string
  mortgage: boolean
}

/** The two monthly figures of the help path; null until the person gives them. */
export interface Finances {
  net_fixed_income: string | null
  fixed_expenses: string | null
}

export type CeilingSource = 'stated' | 'finances'

/**
 * Engine Track arguments as the agent sent them: numbers or strings. A fee field is absent when the
 * model left it out; the engine then defaults it to 0.
 */
export interface Track {
  principal: string | number
  term_months: number
  rate_kind: 'fixed' | 'prime'
  annual_rate: string | number | null
  prime_spread: string | number | null
  cpi_linked: boolean
  method: 'spitzer' | 'equal_principal' | 'balloon'
  balloon_amount?: string | number
  /** Months at the start in which only the interest is paid. */
  grace_months?: number
  one_time_fee?: string | number
  monthly_fee?: string | number
  /** True on a track of a mortgage check; absent on a loan's track the agent left unmarked. */
  mortgage?: boolean
}

/** The average rate a term card's payment was worked out at: on consumer loans, or with
 * mortgage on a mortgage's fixed unlinked tracks. */
export interface TermMarket {
  rate: string
  month: string
  mortgage?: boolean
}

/** A loan's rate today against the Bank of Israel average rate of its kind: on new unlinked
 * consumer loans, or for a mortgage's fixed track on new housing loans at a fixed rate linked
 * as the track is. */
export interface OptionPrice {
  /** Annual percent charged in the first month; on top of the CPI for a CPI-linked loan. */
  rate_today: string
  /** Similar within the engine's band of percentage points; null for a consumer loan linked to
   * the CPI, whose rate is not comparable with the unlinked average, and without an average. */
  against_market: 'above' | 'similar' | 'below' | null
  /** Null, with its month, for a mortgage's prime track, whose average is not published. */
  market_rate: string | null
  market_rate_month: string | null
}

export interface OptionFigures {
  first_payment: string
  peak_payment: string
  worst_peak_payment: string | null
  worst_start: string | null
  worst_end: string | null
  balloon_due: string | null
  total_paid: string
  rate_as_of: string
  cpi_as_of: string
  /** Absent from an option.saved event stored before the engine reported the rates, and null
   * for an option saved then; the card then shows no rate line. */
  price?: OptionPrice | null
  /** A fixed mortgage track's figures up to the month its rate changes to one not known today;
   * null for any other track, and absent from an option.saved event stored before the engine
   * reported them. */
  until_change?: UntilChange | null
  /** The payment of the month after the grace period; null for an option with none, and absent
   * from an option.saved event stored before the engine reported it. */
  payment_after_grace?: string | null
}

/** What a track pays at today's rate up to its rate change: the months, their payments' total
 * and the balance left then. */
export interface UntilChange {
  months: number
  paid: string
  balance: string
}

export interface OptionData {
  option_id: string
  /** The engine's Loan arguments as the agent sent them, not a normalised record. */
  loan: { tracks: Track[] }
  source: 'example' | 'offer'
  lender: string | null
  offer_date: string | null
  /** The longest term a real offer allows, when it leaves the term open. */
  max_term_months: number | null
  figures: OptionFigures
}

export interface TrackSimulation {
  first_payment: string
  max_base_payment: string
  balloon_due: string | null
  total_paid: string
  worst: {
    start: string
    end: string
    max_payment: string
    balloon_due: string | null
    total_paid: string
  } | null
  max_payment_range: { low: string; high: string } | null
  total_paid_range: { low: string; high: string } | null
  windows: number
  schedule: unknown[]
}

export interface LoanSimulation {
  tracks: TrackSimulation[]
  first_payment: string
  max_base_payment: string
  total_paid: string
  rate_as_of: string
  cpi_as_of: string
}

export type OptionSaved = OptionData & {
  result: LoanSimulation
  /** The amount the lender quoted, only for an offer of a rolling check that borrows another. */
  quoted_amount?: string
}

/** Options that leave the check, and whether its recommendation leaves with them: the examples a
 * saved real offer removes (`examples.removed`), with a recommendation that named one; or
 * (`options.removed`), on a new loan amount or term, every option of another amount and the
 * recommendation of another amount or term (a new term sends no option), and, on a corrected
 * offer, the offer it replaces with a recommendation that named it; or, with no id, the
 * recommendation of a rolling check alone, which any option saved after it withdraws. */
export interface OptionsRemoved {
  option_ids: string[]
  recommendation_removed: boolean
}

export interface OptionView {
  id: string
  source: OptionData['source']
  lender: string | null
  offer_date: string | null
  /** The longest term a real offer allows, when it leaves the term open. */
  max_term_months: number | null
  loan: OptionData['loan']
  figures: OptionFigures
  created_at: string
}

export interface RecommendationSummary {
  preferred_option_id: string
  alternative_option_id: string | null
  loan_amount: string
  /** Null when the recommendation was made without a ceiling. */
  payment_ceiling: string | null
  /** The recommendation was checked against the payment ceiling. */
  checked: boolean
  created_at: string
}

export interface RecommendationView extends RecommendationSummary {
  reasoning: string
}

/** An offer the person described whose loan type is still unclear, as the checks list shows it. */
export interface AwaitingSummary {
  id: string
  lender: string
  monthly_payment: string | null
}

/** The two loans of a rolling check: the balloon is repaid whole from the car's sale, the regular
 * loan repays the value the car loses. */
export type Part = 'regular' | 'balloon'

/** The plan of a rolling check: a purchase financed by its two loans, which run for the same
 * months. sale_price is the price the person expects to sell the purchase for when they end. */
export interface RollingPlan {
  price: string
  own_capital: string
  sale_price: string
  months: number
  /** The amount of the regular loan. */
  regular: string
  /** The amount of the balloon loan. */
  balloon: string
  /** What the two loans borrow together. */
  borrowed: string
}

/** The plan as `rolling.set` carries it, with the check's goal and without the sum borrowed. */
export type RollingSet = Omit<RollingPlan, 'borrowed'> & { purpose: string | null }

/** The four amounts of a rolling check as its opening card sends them; the agent derives the two
 * loans. */
export type RollingAmounts = Pick<RollingPlan, 'price' | 'own_capital' | 'sale_price'> & {
  years: number
}

/** The offers a rolling recommendation names for one part. */
export interface PartChoice {
  /** Null while the part has no real offer. */
  preferred_option_id: string | null
  alternative_option_id: string | null
}

/** What a rolling check recommends, an offer per part, tested against the ceiling together. */
export interface RollingRecommendation extends Record<Part, PartChoice> {
  /** The highest monthly payments of the two parts, summed. */
  payment_together: string
  payment_ceiling: string | null
  /** The two payments together were checked against the payment ceiling. */
  checked: boolean
  /** They pass it in whole shekels; false without a ceiling. */
  above_ceiling: boolean
  /** The parts with no real offer, whose payment in the sum is an example's. */
  example_parts: Part[]
  reasoning: string
}

/** The recommendation as `rolling.recommended` carries it: offers by option id, and the ceiling
 * test left to the reader. */
export type RollingRecommended = Record<
  Part,
  { preferred: string | null; alternative: string | null }
> &
  Pick<
    RollingRecommendation,
    'payment_together' | 'payment_ceiling' | 'example_parts' | 'reasoning'
  >

/** What the checks list holds of a check of any kind. */
interface Listed {
  id: string
  created_at: string
  /** Closed by the person; the check is read-only until restored. */
  archived: boolean
  /** When the person first wrote to the check and when its latest message came, theirs or the
   * assistant's; null until the person writes, while the check shows only the opening card. */
  messages: { first_at: string; last_at: string } | null
}

/** A check with no loan yet, which is no folder either. */
export interface NewCheckSummary extends Listed {
  kind: 'new'
  /** The check holds a payment ceiling or the person told a finances figure: something its
   * finances line shows. */
  has_finances: boolean
}

/** What the checks list holds of the loan a check's person confirmed taking. */
export interface TakenSummary {
  lender: string
  started_on: string
  term_months: number
}

/** What the checks list holds of a check with a loan. */
interface ListedLoan extends Listed {
  loan: LoanRequest
  /** The term the person confirmed, in months; null until then. */
  term_months: number | null
  recommendation: RecommendationSummary | null
  /** The loan the person confirmed taking; null while the check compares offers. */
  taken: TakenSummary | null
  /** Every option the recommendation names is an example nobody can take. */
  recommends_examples_only: boolean
  /** The recommendation's card shows more than one option, so it ranks them; one option alone
   * is evaluated, not recommended. False without a recommendation. */
  compares_options: boolean
  /** The check holds a payment ceiling or the person told a finances figure: something its
   * finances line shows. */
  has_finances: boolean
  /** Offers waiting on the lender's answer, oldest first. */
  awaiting_offers: AwaitingSummary[]
}

/** A check of a loan the person opened. */
export interface LoanCheckSummary extends ListedLoan {
  kind: 'loan'
}

/** The check of a track loaded in a mortgage folder, which the list nests under it. */
export interface TrackCheckSummary extends ListedLoan {
  kind: 'track'
  folder_id: string
  /** The track's line under its folder; null when its stored figures hold no price. */
  track: ListedTrack | null
  /** The recommendation names only the track itself, which a plan priced at the market's
   * averages: no bank offered it, so the list marks no offer as evaluated. */
  recommends_plan_only: boolean
}

/** The check of one purchase financed by a regular loan and a balloon. */
export interface RollingCheckSummary extends Listed {
  kind: 'rolling'
  plan: RollingPlan
  /** The check's goal; null when the person named none. */
  purpose: string | null
  /** Null until a part has a real offer. */
  recommendation: Omit<RollingRecommendation, 'reasoning'> | null
  /** A part has more than one offer, so the recommendation ranks them. */
  compares_options: boolean
  /** The check holds a payment ceiling or the person told a finances figure: something its
   * finances line shows. */
  has_finances: boolean
  /** Offers waiting on the lender's answer, oldest first, each with the part it is for. */
  awaiting_offers: (AwaitingSummary & { part: Part })[]
}

/** What a folder's tracks owe, pay in their first month and repay together with their interest,
 * each the sum of the tracks' exact amounts. */
export interface PlanTotals {
  balance: string
  first_payment: string
  total_paid: string
}

/** A mortgage folder: it holds no loan, and its tracks are checks of their own. */
export interface FolderSummary extends Listed {
  kind: 'folder'
  /** The one bank the folder's tracks come from, which titles it; null until a loaded track
   * names one. */
  lender: string | null
  /** Over the folder's tracks listed with it, the open ones of a live folder and the archived
   * ones of an archived folder; null for a folder with none. */
  totals: PlanTotals | null
}

/** A check in the checks list, in the shape of its kind, which kind names. */
export type CheckSummary =
  | NewCheckSummary
  | LoanCheckSummary
  | TrackCheckSummary
  | RollingCheckSummary
  | FolderSummary

/** A loaded mortgage track as its line under its folder shows it. */
export interface ListedTrack {
  /** The track's name as the bank gives it; null when the person's text left it out. */
  name: string | null
  /** Where the track stands among its folder's; a folder's positions may skip. */
  position: number
  /** changing for a rate fixed until a change month within the track's term. */
  rate_kind: 'fixed' | 'prime' | 'changing'
  rate_today: string
  cpi_linked: boolean
  /** The first month's payment. */
  first_payment: string
  /** Everything the track repays over its months, interest included. */
  total_paid: string
}

/** What a single check's answer holds of a check of any kind. */
interface Viewed {
  id: string
  created_at: string
  archived: boolean
}

export interface NewCheckView extends Viewed {
  kind: 'new'
  payment_ceiling: string | null
  ceiling_source: CeilingSource | null
  finances: Finances
}

export interface LoanCheckView extends Viewed {
  kind: 'loan' | 'track'
  loan: LoanRequest
  term_months: number | null
  payment_ceiling: string | null
  ceiling_source: CeilingSource | null
  finances: Finances
  /** Oldest first. */
  options: OptionView[]
  recommendation: RecommendationView | null
}

/** A rolling check, with the options of both its parts, examples included, oldest first. */
export interface RollingCheckView
  extends Viewed,
    Pick<RollingCheckSummary, 'kind' | 'plan' | 'purpose' | 'awaiting_offers'> {
  payment_ceiling: string | null
  ceiling_source: CeilingSource | null
  finances: Finances
  options: OptionView[]
  recommendation: RollingRecommendation | null
}

/** A mortgage folder, which holds no loan. */
export interface FolderView extends Viewed {
  kind: 'folder'
  /** The one bank the folder's tracks come from; null until a loaded track names one. */
  lender: string | null
}

/** One check, in the shape of its kind, which kind names. */
export type CheckView = NewCheckView | LoanCheckView | RollingCheckView | FolderView

export interface RecommendationPresented {
  loan_amount: string
  payment_ceiling: string | null
  ceiling_source: CeilingSource | null
  checked: boolean
  preferred: OptionData
  alternative: OptionData | null
  reasoning: string
}

/** The loan, finances or ceiling field the page asks for. */
export type QuestionField =
  | 'purpose'
  | 'amount'
  | 'own_capital'
  | 'net_fixed_income'
  | 'fixed_expenses'
  | 'payment_ceiling'

/**
 * How the term card's term was chosen: the shortest term whose highest payment in today's
 * calculation fits an assumed amount or the check's ceiling, with fits false when even the
 * longest term does not; or a shorter term the recommendation suggests, at which its preferred
 * option still fits the ceiling (amount), with the term it shortens, the payment there
 * (worst_payment, the key stored cards carry for it), any small excess over the ceiling and what
 * it saves in total; or the term the person typed.
 */
export type TermBasis =
  | { kind: 'first_payment_target' | 'ceiling'; amount: string; fits: boolean }
  | {
      kind: 'shorter'
      amount: string
      from_term_months: number
      worst_payment: string
      /** How far that payment passes the ceiling, a near miss; null or absent when it fits. */
      above?: string | null
      saving: string
    }
  | {
      kind: 'typed'
      /** Whether the check held a payment ceiling when the card was shown; absent on a card
       * stored before it was sent. */
      ceiling_set?: boolean
    }

/**
 * One term of the terms card, priced on the recommended option: the payment today, its highest at
 * today's rates, the highest the worst period in history would have raised it to (null for a
 * payment that never changes) and the total paid.
 */
export interface TermRow {
  term_months: number
  first_payment: string
  peak_payment: string
  worst_payment: string | null
  total_paid: string
  /** Of a balloon on the whole loan: the interest paid over the term, fees excluded. */
  interest?: string
  /** Of a balloon on the whole loan: the sum due at the term's end. */
  balloon_due?: string
}

/**
 * A field the page asks for, free text with optional choices, the offer to clone the check, which
 * the page words itself, the term to confirm with the first payment it gives, the recommended
 * option priced at its term and at the next terms shorter or longer, a lender's offer to fill
 * in, with what the person already said about it, a movement to simulate, or, for an admin, the
 * average margin on mortgage prime tracks to enter. A stored question of the first two kinds may
 * carry no `offer_clone`: the log keeps each question as the app version that asked it wrote it.
 */
export type Question =
  | {
      kind?: undefined
      field: QuestionField
      text: null
      choices: null
      offer_clone?: false
      /** On the ceiling question asked after the person's change to the loan left the
       * recommendation above the ceiling: that ceiling, and the new highest payment rounded up to
       * the shekel, which the box starts at. */
      above?: { ceiling: string; peak_payment: string }
    }
  | { kind?: undefined; field: null; text: string; choices: string[] | null; offer_clone?: false }
  | { kind?: undefined; field: null; text: null; choices: null; offer_clone: true }
  | {
      kind: 'term'
      term_months: number
      first_payment: string
      /** Absent from a term card stored before the basis was sent; the card then states none. */
      basis?: TermBasis
      /** The Bank of Israel's average rate the card was worked out at, and its month; absent
       * from the card of a suggested shorter term, which is priced on the recommended option,
       * and from a term card stored before it was sent. */
      market?: TermMarket
    }
  | {
      kind: 'terms'
      direction: 'shorter' | 'longer'
      /** The recommended option's lender; null for an example. */
      lender: string | null
      source: OptionData['source']
      payment_ceiling: string | null
      /** The option's own term first, then the terms in the direction asked; with balloon, in
       * ascending order of term. */
      rows: TermRow[]
      /** Present when the option is a balloon on the whole loan, whose rows are its years. */
      balloon?: { current_term_months: number; payment_changes: boolean }
    }
  | {
      kind: 'offer'
      lender: string | null
      tracks: OfferTrackDraft[]
      max_term_months: number | null
    }
  /** The form that simulates a movement not yet simulated on the check's offers. */
  | { kind: 'scenario'; movement: ScenarioMovement }
  /** The form an admin enters the average margin on mortgage prime tracks in. `margin`, in
   * percentage points over prime, and `month`, its first day, are the stored ones; both null
   * when none is stored. `latest_month` is the first day of the latest month the server records
   * a margin for, the month of the latest Bank of Israel rate; a form the server stored without
   * it limits no month. */
  | {
      kind: 'prime_average'
      margin: string | null
      month: string | null
      latest_month?: string
    }

/** A movement a scenario simulates: prime's yearly rise, or the CPI's. */
export type ScenarioMovement = 'prime' | 'cpi'

/**
 * A track of an offer as far as the person described it. `rate` is the annual percent of a fixed
 * track or the signed margin over prime of a prime track, as a decimal string; null when unsaid.
 */
export interface OfferTrackDraft {
  rate_kind: 'fixed' | 'prime'
  rate: string | null
  cpi_linked: boolean
}

/** The repayment methods the offer form offers: equal payments, equal principal, or a balloon
 * on the whole loan. */
export type FormMethod = Track['method']

/** An offer the person filled in on the offer form, every rate given; `method` repays every
 * track, and `grace_months` is each one's interest-only start, 0 for none. */
export interface FormOffer {
  lender: string
  tracks: (OfferTrackDraft & { rate: string })[]
  max_term_months: number
  method: FormMethod
  grace_months: number
}

/** A track of an existing mortgage loaded into a check of its own; position is its 1-based place
 * in the person's description. */
export interface TrackCreated {
  check_id: string
  position: number
  name: string | null
  amount: string
  term_months: number
}

/** A figure a described track lacked, which kept it from being loaded. */
export type MissingFigure = 'rate' | 'amount_left' | 'end' | 'next_change_month'

/** A described track not loaded: a figure missing (named in `missing`), a track already ended,
 * an amount, a rate, a term or a change month the analyzer does not price, or a check that failed
 * while it was built (`failed`). */
export interface TrackSkipped {
  position: number
  name: string | null
  reason: 'missing' | 'ended' | 'amount' | 'rate' | 'term' | 'change' | 'failed'
  missing: MissingFigure[]
}

/** The checks the tracks of the person's existing mortgage were loaded into, in the order
 * described, and the tracks not loaded. */
export interface MortgageTracksAdded {
  created: TrackCreated[]
  skipped: TrackSkipped[]
}

/** One track read from an uploaded payoff statement. Amounts and rates are decimal strings; a
 * prime track's rate is its margin over prime, negative under it. */
export interface StatementTrack {
  /** The track's name by the bank's own number, null when the statement prints none. */
  name: string | null
  rate_kind: 'fixed' | 'prime' | 'changing'
  rate: string
  cpi_linked: boolean
  /** The principal still owed, without linkage. */
  amount: string
  months: number
  /** The month of the last payment, YYYY-MM. */
  end: string
  linkage: string | null
  next_payment: string | null
  /** For a changing track, the first month of a payment at a new rate, YYYY-MM. */
  next_change: string | null
  /** What paying the track off costs, as the statement prints it. This field and the four after
   * it are absent in events stored before the card checked each track's payment. */
  payoff?: string | null
  /** Whether the person changed a figure of the track on the card. */
  edited?: boolean
  /** The first payment the engine prices the track at; null for a track with a problem. */
  computed_payment?: string | null
  /** Whether computed_payment is far from next_payment, a sign a figure was read wrong. */
  differs?: boolean
  /** Why the track cannot load as it stands; null when it can. */
  problem?: TrackSkipped['reason'] | 'refused' | null
}

/** A statement's track as its card sends it back once the person corrected the tracks: the
 * track's own fields without the months left, which end gives. */
export type StatementCorrection = Pick<
  StatementTrack,
  | 'name'
  | 'rate_kind'
  | 'rate'
  | 'cpi_linked'
  | 'amount'
  | 'end'
  | 'linkage'
  | 'next_payment'
  | 'next_change'
> & { payoff: string | null; edited: boolean }

/** A payoff statement the person uploaded, as read: it waits for their confirmation before its
 * tracks load. missed names the totals the statement prints that its tracks do not add up to. */
export interface StatementRead {
  /** True for the tracks as the person corrected them, which take the place of the statement
   * shown before; absent in events stored before the card took corrections. */
  revised?: boolean
  bank: string | null
  /** The statement's date, YYYY-MM-DD. */
  issued: string | null
  total_payoff: string | null
  total_payment: string | null
  fees: string | null
  missed: ('payoff' | 'payment')[]
  tracks: StatementTrack[]
}

/** The plan a mortgage folder's form asked for, stored once its tracks load: the amount, the term
 * the plan ran at, the payment ceiling asked for (null when a term was given) and the tracks'
 * first payments together. Amounts are decimal strings. */
export interface MortgagePlanned {
  amount: string
  term_months: number
  payment_ceiling: string | null
  first_payment: string
  /** The bank's offer the plan was priced at; absent for a plan at the market's averages, and in
   * events stored before plans took offers. */
  offer?: MortgageOffer
}

/** Terms of a mortgage's tracks that its folder's chat changed together. */
export interface MortgageTermsChanged {
  changed: { check_id: string; name: string; term_months: number; first_payment: string }[]
  /** The first payments of all the folder's tracks together after the change. */
  first_payment: string
  /** The mortgage's ceiling the change was held against; null when it had none. */
  payment_ceiling: string | null
}

/** A bank's offer for a planned mortgage: its name and a rate per track, annual percent, the prime
 * track's as a margin over prime, negative under it. */
export interface MortgageOffer {
  lender: string
  fixed_rate: string
  prime_margin: string
  linked_rate: string
}

/** The opening event of a check loaded from a track of an existing mortgage. A `changing` track
 * holds a fixed rate until `next_change_month`, then one not known today. `payment` holds the
 * bank's next payment beside code's first one when the two differ; null otherwise. */
export interface TrackLoaded {
  name: string | null
  amount: string
  term_months: number
  rate_kind: 'fixed' | 'prime' | 'changing'
  rate_today: string
  cpi_linked: boolean
  next_change_month: string | null
  lender: string
  payment: { bank: string; computed: string } | null
  /** The check the person pasted the track into; absent on tracks loaded before it was kept. */
  source_check_id?: string
}

/** Hands the source check's conversation over to its copy. */
export interface CheckCloned {
  clone_id: string
}

/** Ends the log of a check the person archived. */
export interface CheckArchived {
  archived_at: string
}

/** The two caps behind a ceiling derived from the finances; the ceiling is the lower of them. */
export interface CeilingBasis {
  income_percent: string
  ceiling_by_income_share: string
  disposable_percent: string
  ceiling_by_disposable_income: string
}

/** The check's finances after a save, what is still missing and the ceiling that follows. */
export interface FinancesUpdated {
  finances: Finances
  missing: string[]
  payment_ceiling: string | null
  ceiling_source: CeilingSource | null
  /** Set when this save derived the ceiling; absent from events stored before it was sent. */
  ceiling_basis?: CeilingBasis | null
}

/** How an offer's interest could be priced, in the order a card lists the readings. */
export type ReadingKind = 'prime_margin' | 'prime_total' | 'fixed_unlinked' | 'fixed_linked'

/** A word of the lender's that hints at the loan type. */
export type TypeWord = 'prime' | 'fixed' | 'linked'

/** One way to read an offer: the engine track it prices as, its first payment and the annual
 * percent charged today. `approximate` marks a rate derived from the payment alone. */
export interface Reading {
  kind: ReadingKind
  track: Track
  first_payment: string
  total_rate: string
  approximate: boolean
}

/** What an offer's rates are set against, the same for every check of one kind: the Bank of
 * Israel's latest average rate, in annual percent, on new unlinked consumer loans or on new
 * housing loans at a fixed unlinked rate, with the rate over which the engine calls a rate above
 * it, not similar to it. */
export interface MarketRates {
  average: string
  above_from: string
  /** What an empty rate box of the offer form shows, for fixed interest and for a margin
   * over prime: the average, and the average less today's prime, each rounded down to half a
   * percent. */
  fixed_example: string
  prime_margin_example: string
}

export type MarketRatesByKind = Pick<
  AccountData,
  'market_rates' | 'mortgage_market_rates' | 'mortgage_plan_rates'
>

/** What the page loads for a signed-in person. */
export interface AccountData {
  /** The live checks, newest first. */
  checks: CheckSummary[]
  /** How many archived checks the person holds; getArchivedChecks brings them. */
  archived_count: number
  /** For a consumer loan's check. */
  market_rates: MarketRates
  /** For a mortgage track's check. */
  mortgage_market_rates: MarketRates
  /** The averages a bank's offer on a folder's plan form starts at. */
  mortgage_plan_rates: MortgagePlanRates
  /** The person's finances, the same in each of their checks. */
  finances: Finances
}

/** The market's averages for a planned mortgage's three tracks, annual percent: the fixed
 * unlinked rate, the CPI-linked rate on top of the CPI, and the entered average margin over prime,
 * null while none is entered. */
export interface MortgagePlanRates {
  fixed_rate: string
  linked_rate: string
  prime_margin: string | null
}

/** An offer whose loan type is unclear, with the readings the person can confirm one of. */
export interface AwaitingOffer {
  awaiting_id: string
  lender: string
  amount: string
  term_months: number
  /** The longest term of an open-term quote; null for a fixed term. Optional because stored
   * events of offers that awaited on the loan amount alone do not hold it. */
  max_term_months?: number | null
  monthly_payment: string | null
  /** The fixed rate that gives `monthly_payment`; null when no payment was given. */
  payment_rate: string | null
  type_words: TypeWord[]
  readings: Reading[]
  likely: ReadingKind | null
  /** It holds one reading, which its quoted payment identified, or which it was saved with
   * before the check's loan grew past the amount quoted (then it quotes no payment); only an
   * offer whose quote does not cover the check's loan amount or term awaits with an identified
   * reading, for the lender's answer on lending them. */
  identified: boolean
  prime: string
  rate_as_of: string
}

/** An offer the agent priced from a reading it identified without asking. */
export interface OfferIdentified {
  option_id: string
  lender: string
  reading: Reading
  prime: string
  rate_as_of: string
  monthly_payment: string
  quoted_amount: string
  loan_amount: string
}

export interface OfferUnrecognized {
  lender: string | null
}

/** An awaiting offer became a saved offer, with the reading it was saved by, which its card may
 * not hold when a later detail identified the offer. */
export interface OfferSettled {
  awaiting_id: string
  kind: ReadingKind
  reading: Reading
}

/** An offer left the check: one awaiting its lender, who does not lend the loan amount for the
 * check's term on the same terms, or one, saved or awaiting, whose grace period is at least the
 * check's new term. */
export interface OfferDropped {
  awaiting_id: string
  lender: string
  quoted_amount: string
  loan_amount: string
  /** The check's term; null on a check with no term. Optional because stored events of
   * questions on the loan amount alone do not hold it. */
  term_months?: number | null
  /** The offer's grace period, only when it is the reason the offer left. */
  grace_months?: number
}

export type TurnStatus = 'running' | 'idle'

export const CHECK_EVENT_TYPES = [
  'message.user',
  'message.delta',
  'message.retracted',
  'turn.step',
  'message.assistant',
  'loan.set',
  'term.set',
  'ceiling.set',
  'finances.updated',
  'option.saved',
  'examples.removed',
  'options.removed',
  'recommendation.presented',
  'turn.status',
  'turn.failed',
  'question.asked',
  'chart.shown',
  'status.shown',
  'scenario.shown',
  'scenario.recalled',
  'refinance.shown',
  'refinance.recalled',
  'schedule.shown',
  'taken.proposed',
  'taken.confirmed',
  'taken.withdrawn',
  'check.archived',
  'check.restored',
  'check.cloned',
  'mortgage_tracks.added',
  'track.loaded',
  'mortgage.folder',
  'statement.read',
  'mortgage.planned',
  'mortgage.terms_changed',
  'offer.awaiting',
  'offer.identified',
  'offer.unrecognized',
  'offer.settled',
  'offer.dropped',
  'rolling.collecting',
  'rolling.set',
  'rolling.recommended',
] as const

type EventTypeName = (typeof CHECK_EVENT_TYPES)[number]

interface Sequenced<Type extends EventTypeName, Data> {
  type: Type
  data: Data
  seq: number | null
  /** When the server stored the event, an ISO time; the demo's recording holds none. */
  at?: string
}

/** A model call of the running turn: its number within the turn, and the tools it chose to run
 * next, by name; none while the call is still thinking. */
export interface TurnStep {
  step: number
  tools: string[]
}

/** The live events, published to open pages and never stored, so they carry no sequence number;
 * a `message.delta`'s text is cumulative. */
export const LIVE_EVENT_TYPES = ['message.delta', 'message.retracted', 'turn.step'] as const

/** A market series to draw: the prime in annual percent, or the CPI's monthly change in percent;
 * values are decimal strings, oldest month first. */
export interface ChartShown {
  series: 'prime' | 'cpi'
  as_of: string
  points: { month: string; value: string }[]
}

/** Every saved option priced on a future the person named, beside its total in today's
 * calculation; the scenario holds both values, the engine's default filling the one not named. */
export interface ScenarioShown {
  /** Each movement as its yearly figure; a movement taken from the last years also names them. */
  scenario: {
    cpi_per_year: string
    prime_per_year: string
    cpi_like_last_years: number | null
    prime_like_last_years: number | null
  }
  /** The values the person named; the other kept the engine's default. */
  named: ('cpi_per_year' | 'prime_per_year' | 'cpi_like_last_years' | 'prime_like_last_years')[]
  rows: (Pick<OptionData, 'option_id' | 'source' | 'lender' | 'offer_date' | 'loan'> & {
    scenario: { first_payment: string; max_payment: string; total_paid: string }
    today: { max_payment: string; total_paid: string }
  })[]
}

/** One month of an option's repayment schedule, money as decimal strings to the agora. The
 * principal is how far the balance fell, so it is negative in a month a linked balance grew; the
 * interest holds the rest of the payment but a monthly fee, the CPI's rise included. */
export interface ScheduleRow {
  month: number
  payment: string
  interest: string
  principal: string
  balance: string
}

/** An option's month-by-month repayment schedule on today's assumptions, from the simulation its
 * total was saved with; the totals are the option's own figures, so the payments total equals
 * the total the person clicked, which the rows, each rounded to the agora, may miss by agorot. */
export type ScheduleShown = OptionData & {
  rows: ScheduleRow[]
  one_time_fee: string
  monthly_fee: string
  totals: { payment: string; interest: string; principal: string }
}

/** One named track of a mortgage folder against the bank average of its kind: average is null,
 * with its month and verdict, when not_compared says why the track has none. A track above the
 * average has its first payment at that average and the difference in its total paid, which for
 * a track whose rate changes covers the months up to the change; any other has neither. Every
 * amount is in whole shekels. */
export interface RefinanceRow {
  name: string
  rate_kind: 'fixed' | 'prime'
  rate_today: string
  average: string | null
  /** The first day of the average's month, "2026-11-01". */
  average_month: string | null
  against: 'above' | 'similar' | 'below' | null
  first_payment: string
  first_payment_at_average: string | null
  difference: string | null
  not_compared: 'rate_changes' | 'no_average' | null
  /** The first day of the month a track's rate changes, when its difference covers only the
   * months up to that change; absent for any other track. */
  rate_changes_month?: string
}

/** A mortgage folder's named tracks priced at the market's average, as a table: a row per track
 * in the folder's order, and the first payment of all its open tracks today and with the tracks
 * above the average at it, with the sum of the differences, null when none is above. */
export interface RefinanceShown {
  rows: RefinanceRow[]
  totals: { first_payment: string; first_payment_at_average: string; difference: string | null }
  /** Set in a folder planned from a bank's offer, whose rates the table sets against the
   * averages; absent otherwise. */
  offer?: true
}

/** A scenario asked for again while its table, still in the conversation, holds the same rows:
 * the scenario and the values named, by which the page finds that table. */
export type ScenarioRecalled = Pick<ScenarioShown, 'scenario' | 'named'>

/** The loan the person reports taking on one of the check's offers, shown to confirm: the offer as
 * its lender quoted it, and the loan as approved, which is the offer's own data unless `differs`.
 * started_on is the day the person stated, when they stated one. */
export interface TakenProposed {
  offer: OptionData
  approved: OptionData
  differs: boolean
  started_on: string | null
}

/** The loan the person confirmed taking: the offer it was taken on, the loan as approved in an
 * option's shape, the day the person gave for its start, which is the day of its first payment,
 * and the balance left after each monthly payment, on the figures the loan was priced with.
 * paid_out_on is the day the money was received, held by a loan confirmed with it alone: such a
 * loan is priced from that day, so its figures are other than its offer's. */
export interface TakenConfirmed {
  offer_id: string
  loan: OptionData
  differs: boolean
  started_on: string
  paid_out_on?: string
  balances: string[]
}

export type CheckEvent =
  | Sequenced<'message.user', { text: string }>
  | { type: 'message.delta'; data: { message_id: string; text: string }; seq: null }
  /** Live only: a streamed reply the page drops, since the assistant rewrites it. */
  | { type: 'message.retracted'; data: { message_id: string }; seq: null }
  | { type: 'turn.step'; data: TurnStep; seq: null }
  | Sequenced<'message.assistant', { message_id: string; text: string }>
  | Sequenced<'loan.set', LoanRequest>
  | Sequenced<'term.set', { term_months: number }>
  | Sequenced<'ceiling.set', { payment_ceiling: string; ceiling_source: CeilingSource }>
  | Sequenced<'finances.updated', FinancesUpdated>
  | Sequenced<'option.saved', OptionSaved>
  | Sequenced<'examples.removed', OptionsRemoved>
  | Sequenced<'options.removed', OptionsRemoved>
  | Sequenced<'recommendation.presented', RecommendationPresented>
  | Sequenced<'turn.status', { status: TurnStatus }>
  | Sequenced<'turn.failed', { message: string }>
  | Sequenced<'question.asked', { question: Question; lead_in: string | null }>
  | Sequenced<'chart.shown', ChartShown>
  | Sequenced<'scenario.shown', ScenarioShown>
  | Sequenced<'scenario.recalled', ScenarioRecalled>
  | Sequenced<'refinance.shown', RefinanceShown>
  | Sequenced<'refinance.recalled', Record<string, never>>
  | Sequenced<'schedule.shown', ScheduleShown>
  | Sequenced<'taken.proposed', TakenProposed>
  | Sequenced<'taken.confirmed', TakenConfirmed>
  | Sequenced<'taken.withdrawn', Record<string, never>>
  | Sequenced<'check.archived', CheckArchived>
  | Sequenced<'check.cloned', CheckCloned>
  | Sequenced<'mortgage_tracks.added', MortgageTracksAdded>
  | Sequenced<'track.loaded', TrackLoaded>
  | Sequenced<'mortgage.folder', Record<string, never>>
  | Sequenced<'mortgage.planned', MortgagePlanned>
  | Sequenced<'mortgage.terms_changed', MortgageTermsChanged>
  | Sequenced<'statement.read', StatementRead>
  | Sequenced<'check.restored', Record<string, never>>
  | Sequenced<'status.shown', Record<string, never>>
  | Sequenced<'offer.awaiting', AwaitingOffer>
  | Sequenced<'offer.identified', OfferIdentified>
  | Sequenced<'offer.unrecognized', OfferUnrecognized>
  | Sequenced<'offer.settled', OfferSettled>
  | Sequenced<'offer.dropped', OfferDropped>
  | Sequenced<'rolling.collecting', Record<string, never>>
  | Sequenced<'rolling.set', RollingSet>
  | Sequenced<'rolling.recommended', RollingRecommended>

type SameEventTypes = [CheckEvent['type']] extends [EventTypeName]
  ? [EventTypeName] extends [CheckEvent['type']]
    ? true
    : never
  : never
// Compile-time check that CHECK_EVENT_TYPES and CheckEvent name the same types.
export const EVENT_TYPES_MATCH_UNION: SameEventTypes = true
