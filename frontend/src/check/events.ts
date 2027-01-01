/**
 * Folds a check's event stream into the page's state.
 *
 * The stream replays stored events and then continues live, and a reconnect replays again, so
 * stored events (with a seq) are applied once. `message.delta` has no seq and carries the whole
 * reply so far; its complete `message.assistant` may arrive later, or already have been applied.
 * `message.retracted`, also without a seq, removes a reply that is still being written, and
 * `turn.step`, live too, names a model call of the running turn and the tools it chose.
 *
 * An offer the person described becomes an entry of the conversation: a readings card while its
 * loan type waits on the lender, or the lender's answer on lending the check's amount or term
 * when the offer was quoted for another, or the reply for an offer identified or not recognized
 * at all.
 *
 * A `schedule.shown` becomes an entry holding an option's repayment schedule as the event
 * stored it, so a later reprice or removal of the option leaves the table as it was shown.
 *
 * Tracks of the person's existing mortgage become notes: `mortgage_tracks.added` in the check they
 * were described in, with the checks created and the tracks skipped, and `track.loaded` at the
 * start of each created check. `mortgage.folder` becomes the note that opens a mortgage folder.
 *
 * A rolling check holds a plan in place of a loan, from `rolling.set`, and an offer recommended for
 * each of its two parts, from `rolling.recommended`.
 *
 * A `status.shown` becomes a status entry that holds the check as the state held it at that
 * event, and the state records where the conversation last resumed after a quiet period, for
 * the status a returning person sees.
 *
 * A `taken.proposed` becomes a card that shows the loan the person reports taking and asks when
 * it started; `taken.confirmed` settles the card and gives the check its taken loan, and
 * `taken.withdrawn` takes both back.
 *
 * - reduce: applies one event to the state; initialState is the state before any
 * - the selectors beside it read the state for the page: the open question, the status of a
 *   returning person, the alert of a recommendation above its ceiling, the terms cards on offer
 */
import type {
  AwaitingOffer,
  ChartShown,
  CheckArchived,
  CeilingBasis,
  CeilingSource,
  CheckEvent,
  Finances,
  LoanRequest,
  MortgagePlanned,
  MortgageTracksAdded,
  OfferDropped,
  OfferIdentified,
  OptionSaved,
  Part,
  Question,
  Reading,
  RecommendationPresented,
  RollingPlan,
  RollingRecommendation,
  RollingRecommended,
  OptionData,
  OptionFigures,
  RefinanceShown,
  StatementRead,
  ScenarioShown,
  TakenConfirmed,
  TakenProposed,
  ScheduleShown,
  TrackLoaded,
  TurnStep,
} from '../api/types.ts'
import { exceeds, exceedsInShekels, sumAmounts } from '../money.ts'
import {
  aboveCeilingText,
  COMPARED_TERM_MIN_MONTHS,
  termRange,
  type LenderGap,
  TAKEN_BACK,
} from './copy.ts'
import { awaitingPart, PARTS, partOf } from './part.ts'

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  complete: boolean
  /** When the message was stored, an ISO time; a reply still streaming has none yet. */
  at?: string
}

/** A question the agent asked; the page renders it as an input until the user answers. */
export interface QuestionEntry {
  id: string
  role: 'question'
  question: Question
  leadIn: string | null
  answered: boolean
  /** When the question was stored, an ISO time. */
  at?: string
}

/** A market chart the agent showed; it sits in the conversation where it was shown. */
export interface ChartEntry {
  id: string
  role: 'chart'
  chart: ChartShown
}

/** Where a check stands: what it holds and the option it recommends. */
export interface CheckStatus {
  /** What the check borrows, a rolling check's two loans together. */
  loan_amount: string
  /** Null until the person confirms a term; a rolling check's is its plan's. */
  term_months: number | null
  /** The ceiling the check holds, in ₪; null while it has none. */
  payment_ceiling: string | null
  /** A term card takes the person's answer under this status. */
  term_card_open: boolean
  real_offers: number
  /** Offers whose loan type or amount still waits on the lender's answer. */
  awaiting_offers: number
  /** The recommended option, by the fields its card names it by, with its first payment and,
   * for a grace option, the payment after the grace period; null while the check has no
   * recommendation, and for a rolling check, which recommends an option per part. */
  recommended:
    | (Pick<OptionData, 'option_id' | 'source' | 'lender' | 'offer_date' | 'loan'> &
        Pick<OptionFigures, 'first_payment' | 'payment_after_grace'>)
    | null
  /** What a rolling check still lacks and recommends, part by part; null for any other check. */
  rolling: RollingStatus | null
  /** The loan the person confirmed taking, which the status then tells in place of the offers,
   * the recommendation and the next step; null while the check holds none. */
  taken: TakenConfirmed | null
}

export interface RollingStatus {
  /** The parts with no real offer and none that waits on its lender. */
  missing: Part[]
  /** The offer preferred for each part that has one, with the two parts' payments together and the
   * parts whose payment in that sum is an example's; null while nothing is recommended. */
  recommended:
    | (Pick<RollingRecommendation, 'payment_together' | 'example_parts'> & {
        offers: { part: Part; lender: string | null }[]
      })
    | null
}

/** Where the check stood when the person asked what to do now; it sits where it was shown. */
export interface StatusEntry {
  id: string
  role: 'status'
  status: CheckStatus
  at?: string
}

/** Every option priced on a future the person named; it sits where the model showed it. */
export interface ScenarioEntry {
  id: string
  role: 'scenario'
  scenario: ScenarioShown
}

/** A mortgage folder's tracks against the market's average; it sits where the model showed it. */
export interface RefinanceEntry {
  id: string
  role: 'refinance'
  refinance: RefinanceShown
}

/** A payoff statement the person uploaded, as read; it sits where the upload's turn ended. */
export interface StatementEntry {
  id: string
  role: 'statement'
  statement: StatementRead
}

export interface ScheduleEntry {
  id: string
  role: 'schedule'
  schedule: ScheduleShown
}

/** The loan the person reports taking, shown to confirm. `settled` is null while the card waits
 * for the day the loan started, that day once the person confirmed, and 'withdrawn' once the
 * report was taken back or replaced by a later one. */
export interface TakenEntry {
  id: string
  role: 'taken'
  taken: TakenProposed
  settled: string | 'withdrawn' | null
  at?: string
}

/**
 * The entry of the latest schedule table of the option that still describes it: the option as
 * the check holds it now, or the loan taken on it, has the loan and figures the table was built
 * from. Null when the conversation holds none, or the option was priced again, taken or removed
 * since.
 */
export function currentSchedule(state: CheckState, optionId: string): string | null {
  const option = state.options.get(optionId)
  if (option === undefined) return null
  const table = state.messages.findLast(
    (entry): entry is ScheduleEntry =>
      entry.role === 'schedule' && entry.schedule.option_id === optionId,
  )
  if (table === undefined) return null
  const { loan, figures } = table.schedule
  const held = state.taken?.offer_id === optionId ? state.taken.loan : option
  const same = sameData(loan, held.loan) && sameData(figures, held.figures)
  return same ? table.id : null
}

/**
 * The entry of the finished reply to the person's latest message that `asks` accepts; null when
 * the conversation holds no such message, or no finished reply right after it.
 */
export function replyTo(state: CheckState, asks: (text: string) => boolean): string | null {
  const asked = state.messages.findLastIndex((entry) => entry.role === 'user' && asks(entry.text))
  if (asked < 0) return null
  const reply = state.messages[asked + 1]
  return reply?.role === 'assistant' && reply.complete ? reply.id : null
}

/** Whether two values parsed from JSON hold the same data, whatever the order of their keys:
 * events built by different code on the server list the same fields in different orders. */
function sameData(a: unknown, b: unknown): boolean {
  if (typeof a !== 'object' || a === null || typeof b !== 'object' || b === null) return a === b
  if (Array.isArray(a) !== Array.isArray(b)) return false
  const aRecord = a as Record<string, unknown>
  const bRecord = b as Record<string, unknown>
  const keys = Object.keys(aRecord)
  return (
    keys.length === Object.keys(bRecord).length &&
    keys.every((key) => key in bRecord && sameData(aRecord[key], bRecord[key]))
  )
}

/** A scenario asked for again while its table still holds the same rows: the way to that table,
 * where the table would have been shown again. */
export interface ScenarioLinkEntry {
  id: string
  role: 'scenario-link'
  /** The id of the table's entry. */
  tableId: string
}

/** A refinancing comparison asked for again while the latest table holds it: the way to that
 * table, where it would have been shown again. */
export interface RefinanceLinkEntry {
  id: string
  role: 'refinance-link'
  /** The id of the table's entry. */
  tableId: string
}

/** The note that closes an archived check's conversation. */
export interface ArchiveEntry {
  id: string
  role: 'archived'
  archive: CheckArchived
}

/** The note that hands a check over to its copy, where the variant goes on. */
export interface CloneEntry {
  id: string
  role: 'cloned'
  cloneId: string
}

/** The checks created for the tracks of the person's existing mortgage, with the tracks not
 * loaded; it sits where the person described them. */
export interface TracksAddedEntry {
  id: string
  role: 'tracksAdded'
  added: MortgageTracksAdded
  at: string
}

/** What a check loaded from a track of an existing mortgage holds; it opens the conversation. */
export interface TrackLoadedEntry {
  id: string
  role: 'trackLoaded'
  track: TrackLoaded
  at: string
}

/** The mark of a mortgage folder; it opens the conversation. */
export interface FolderEntry {
  id: string
  role: 'folder'
  at: string
}

/** An offer whose loan type waits on the lender's answer: the card of its readings. */
export interface ReadingsEntry {
  /** `r-${awaiting_id}`, so a later emit of the same offer finds its card. */
  id: string
  role: 'readings'
  offer: AwaitingOffer
  /** The reading the offer was saved by; null while it still waits. */
  settled: Reading | null
  /** Why the offer left the check: its lender's no, or a grace period that reaches the check's
   * term; null while it has not left. */
  dropped: OfferDropped | null
  /** The other tracks of the same lender's offer awaiting the same answer on the loan amount,
   * which one answer settles with this one; empty for an offer of one track. */
  tracks: AwaitingOffer[]
  /** The readings those tracks were saved by, once the lender said yes. */
  tracksSettled: Reading[]
  /** An answered card of an offer that waits again, as one moved out of a check's new term
   * does: kept as history under an id of its own, while the offer's newer card takes its emits
   * and answers. */
  retired: boolean
  at?: string
}

/** An offer that left the check with a new term while no card of its own waited: the card that
 * says why. */
export interface DroppedEntry {
  id: string
  role: 'dropped'
  dropped: OfferDropped
  at?: string
}

/** An offer whose reading the agent identified and saved, with its short reply. */
export interface IdentifiedEntry {
  id: string
  role: 'identified'
  offer: OfferIdentified
  at?: string
}

/** An offer whose loan type the agent could not tell, with what to ask the lender. */
export interface UnrecognizedEntry {
  id: string
  role: 'unrecognized'
  lender: string | null
  at?: string
}

export type ChatEntry =
  | ChatMessage
  | QuestionEntry
  | ChartEntry
  | StatusEntry
  | ScenarioEntry
  | ScenarioLinkEntry
  | RefinanceEntry
  | StatementEntry
  | RefinanceLinkEntry
  | ScheduleEntry
  | TakenEntry
  | ArchiveEntry
  | CloneEntry
  | TracksAddedEntry
  | TrackLoadedEntry
  | FolderEntry
  | ReadingsEntry
  | DroppedEntry
  | IdentifiedEntry
  | UnrecognizedEntry

/** A user message or a reply; a question and a chart are entries of their own kinds. */
export function isMessage(entry: ChatEntry): entry is ChatMessage {
  return entry.role === 'user' || entry.role === 'assistant'
}

/** False only for a reply still streaming, which its turn's end may drop. */
export function isSettled(entry: ChatEntry): boolean {
  return !isMessage(entry) || entry.complete
}

/**
 * The reply that presented the check's recommendation: the first finished reply after it, before
 * the person wrote again. Null when the check has no recommendation, or its turn ended with no
 * reply.
 */
export function recommendationReplyId(state: CheckState): string | null {
  return state.recommendationAt === null ? null : replyAfter(state, state.recommendationAt)
}

/**
 * The conversation without the statuses a later one replaced: a status asked for again with only
 * the person's messages since it gives way to the new one, so asking several times in a row
 * leaves one status.
 */
export function withoutSupersededStatuses(entries: ChatEntry[]): ChatEntry[] {
  return entries.filter((entry, index) => {
    if (entry.role !== 'status') return true
    const next = entries.slice(index + 1).find((later) => later.role !== 'user')
    return next?.role !== 'status'
  })
}

/**
 * The conversation without the offer forms that are no longer open. A closed form holds nothing
 * the person sent: an offer sent from it is their own line after it, and a form left empty is
 * opened again with the offer chip.
 */
export function withoutClosedOfferForms(
  entries: ChatEntry[],
  live: QuestionEntry | null,
): ChatEntry[] {
  return entries.filter(
    (entry) => entry.role !== 'question' || entry.question.kind !== 'offer' || entry === live,
  )
}

/** The first finished reply after the conversation's first `at` settled entries, before the
 * person wrote again; null when the turn ended with no reply. */
function replyAfter(state: CheckState, at: number): string | null {
  for (const entry of state.messages.slice(at)) {
    if (entry.role === 'user') return null
    if (entry.role === 'assistant') return entry.complete ? entry.id : null
  }
  return null
}

export interface CheckState {
  /** In arrival order; a user message's id is `u-${seq}` and a question's is `q-${seq}`. */
  messages: ChatEntry[]
  /** By option id; the last `option.saved` wins and the first save fixes the position. */
  options: Map<string, OptionSaved>
  /** By awaiting id, in arrival order; an offer leaves once it is saved by a reading, or dropped
   * by its lender's no or by a grace period that reaches the check's term. */
  awaiting: Map<string, AwaitingOffer>
  recommendation: RecommendationPresented | null
  /** A rolling check's recommendation, whose offers are held by id in options: it goes once one of
   * them is removed or the plan changes. Null for any other check, whose recommendation is the
   * field above. */
  rollingRecommendation: RollingRecommendation | null
  /** How many settled entries the conversation held when the recommendation was presented, so
   * the reply that followed it can be found; null while the check has no recommendation. */
  recommendationAt: number | null
  /** Ids of options saved after the latest recommendation, excluding the ones it names. */
  optionsSinceRecommendation: string[]
  /** The loan the person confirmed taking, while the report stands; null while the check
   * compares offers. */
  taken: TakenConfirmed | null
  loan: LoanRequest | null
  /** A rolling check's plan, in place of a loan and a term; null for any other check. */
  rolling: RollingPlan | null
  /** The person asked to build a rolling plan in the chat. It stays true once the check has its
   * plan, a loan or a folder, which end the building. */
  rollingChat: boolean
  /** A mortgage folder, marked by `mortgage.folder`: it never holds a loan. */
  folder: boolean
  /** What a folder's plan form asked for, once its tracks loaded; null for any other check. */
  mortgagePlan: MortgagePlanned | null
  /** When the folder's chat changed terms of its tracks: the stored time of each change, oldest
   * first. */
  termChanges: string[]
  /** The term the person confirmed, in months. */
  termMonths: number | null
  /** The payment ceiling the check holds, with where it came from and, when derived from the
   * finances, the caps it was derived from; null while it has none. */
  ceiling: { amount: string; source: CeilingSource; basis: CeilingBasis | null } | null
  finances: Finances
  turn: 'idle' | 'running'
  /** The running turn's model calls so far, one per step number, each with the tools it chose,
   * from the live `turn.step` events; empty between turns and before the first step arrives. */
  steps: TurnStep[]
  /** When the running turn started, by the server's clock, from its `turn.status`; null between
   * turns and in the demo, whose recording holds no times. */
  turnStartedAt: string | null
  /** How many times a running turn has gone idle in this stream, replay included. */
  turnsEnded: number
  /** The last `turn.failed` message; cleared by the next `message.user`. */
  failure: string | null
  /** Highest stored seq applied. */
  lastSeq: number
  /** When the latest stored event that carries a time was stored; null before any, and in the
   * demo, whose recording holds no times. */
  lastEventAt: string | null
  /** Where the conversation last resumed after a quiet period of RETURN_QUIET_MS: the check's
   * status as it stood, how many settled entries the conversation held, and when the event that
   * ended the period was stored. Null while no such period ended. */
  resumed: { status: CheckStatus; after: number; at: string } | null
}

export const initialState: CheckState = {
  messages: [],
  options: new Map(),
  awaiting: new Map(),
  recommendation: null,
  rollingRecommendation: null,
  recommendationAt: null,
  optionsSinceRecommendation: [],
  taken: null,
  loan: null,
  rolling: null,
  rollingChat: false,
  folder: false,
  mortgagePlan: null,
  termChanges: [],
  termMonths: null,
  ceiling: null,
  finances: { net_fixed_income: null, fixed_expenses: null },
  turn: 'idle',
  steps: [],
  turnStartedAt: null,
  turnsEnded: 0,
  failure: null,
  lastSeq: 0,
  lastEventAt: null,
  resumed: null,
}

function upsertAssistant(
  messages: ChatEntry[],
  id: string,
  text: string,
  complete: boolean,
  at?: string,
): ChatEntry[] {
  const message: ChatMessage = { id, role: 'assistant', text, complete, at }
  return messages.some((m) => m.id === id)
    ? messages.map((m) => (m.id === id ? message : m))
    : [...messages, message]
}

/** The recommendation as the agent serves it with the check, from its event. */
function rollingRecommendationOf(event: RollingRecommended): RollingRecommendation {
  const { regular, balloon, payment_together, payment_ceiling, example_parts, reasoning } = event
  const choice = ({ preferred, alternative }: RollingRecommended['regular']) => ({
    preferred_option_id: preferred,
    alternative_option_id: alternative,
  })
  return {
    regular: choice(regular),
    balloon: choice(balloon),
    payment_together,
    payment_ceiling,
    checked: payment_ceiling !== null,
    above_ceiling:
      payment_ceiling !== null && exceedsInShekels(payment_together, payment_ceiling),
    example_parts,
    reasoning,
  }
}

/** The ids of the options the check's recommendation names, of both parts in a rolling check. */
function recommendedIds(state: CheckState): string[] {
  const { recommendation, rollingRecommendation: rolling } = state
  const ids = [
    recommendation?.preferred.option_id,
    recommendation?.alternative?.option_id,
    rolling?.regular.preferred_option_id,
    rolling?.regular.alternative_option_id,
    rolling?.balloon.preferred_option_id,
    rolling?.balloon.alternative_option_id,
  ]
  return ids.filter((id) => typeof id === 'string')
}

function apply(state: CheckState, event: CheckEvent): CheckState {
  switch (event.type) {
    case 'message.user': {
      const id = `u-${event.seq}`
      const asked = state.messages.findLastIndex((m) => m.role === 'question')
      const messages = state.messages.map((m, i) =>
        i === asked && m.role === 'question' ? { ...m, answered: true } : m,
      )
      return {
        ...state,
        messages: [
          ...messages,
          { id, role: 'user', text: event.data.text, complete: true, at: event.at },
        ],
        failure: null,
      }
    }
    case 'message.delta': {
      const { message_id, text } = event.data
      const stored = state.messages.some(
        (m) => m.id === message_id && isMessage(m) && m.complete,
      )
      if (stored) return state
      return {
        ...state,
        messages: upsertAssistant(state.messages, message_id, text, false),
      }
    }
    case 'turn.step': {
      // A call reports itself when it starts and again with the tools it chose.
      const earlier = state.steps.filter((step) => step.step !== event.data.step)
      return { ...state, steps: [...earlier, event.data] }
    }
    case 'message.retracted':
      return {
        ...state,
        messages: state.messages.filter(
          (m) => !(m.id === event.data.message_id && isMessage(m) && !m.complete),
        ),
      }
    case 'message.assistant':
      return {
        ...state,
        messages: upsertAssistant(
          state.messages,
          event.data.message_id,
          event.data.text,
          true,
          event.at,
        ),
      }
    case 'loan.set':
      return { ...state, loan: event.data }
    case 'rolling.collecting':
      return { ...state, rollingChat: true }
    case 'rolling.set': {
      const { price, own_capital, sale_price, months, regular, balloon } = event.data
      const borrowed = sumAmounts([regular, balloon])
      const rolling = { price, own_capital, sale_price, months, regular, balloon, borrowed }
      // The plan's figures are what the agent recommended on, so it withdraws the recommendation.
      return { ...state, rolling, rollingRecommendation: null, recommendationAt: null }
    }
    case 'term.set':
      return { ...state, termMonths: event.data.term_months }
    case 'ceiling.set':
      return {
        ...state,
        ceiling: {
          amount: event.data.payment_ceiling,
          source: event.data.ceiling_source,
          basis: null,
        },
      }
    case 'finances.updated': {
      const { finances, payment_ceiling, ceiling_source, ceiling_basis } = event.data
      const basis = ceiling_basis === undefined ? null : ceiling_basis
      const ceiling =
        payment_ceiling === null || ceiling_source === null
          ? null
          : { amount: payment_ceiling, source: ceiling_source, basis }
      return { ...state, finances, ceiling }
    }
    case 'option.saved': {
      const id = event.data.option_id
      const isNew =
        !recommendedIds(state).includes(id) && !state.optionsSinceRecommendation.includes(id)
      return {
        ...state,
        options: new Map(state.options).set(id, event.data),
        optionsSinceRecommendation: isNew
          ? [...state.optionsSinceRecommendation, id]
          : state.optionsSinceRecommendation,
      }
    }
    case 'examples.removed':
    case 'options.removed': {
      const { option_ids: removed, recommendation_removed } = event.data
      const options = new Map(state.options)
      for (const id of removed) options.delete(id)
      return {
        ...state,
        options,
        recommendation: recommendation_removed ? null : state.recommendation,
        rollingRecommendation: recommendation_removed ? null : state.rollingRecommendation,
        recommendationAt: recommendation_removed ? null : state.recommendationAt,
        optionsSinceRecommendation: state.optionsSinceRecommendation.filter(
          (id) => !removed.includes(id),
        ),
      }
    }
    case 'recommendation.presented':
      return {
        ...state,
        recommendation: event.data,
        recommendationAt: state.messages.filter(isSettled).length,
        optionsSinceRecommendation: [],
      }
    case 'rolling.recommended':
      return {
        ...state,
        rollingRecommendation: rollingRecommendationOf(event.data),
        recommendationAt: state.messages.filter(isSettled).length,
        optionsSinceRecommendation: [],
      }
    case 'turn.status': {
      if (event.data.status === 'running') {
        const turnStartedAt = event.at === undefined ? null : event.at
        return { ...state, turn: 'running', steps: [], turnStartedAt }
      }
      // A reply still incomplete when its turn ends was never stored, so a reload never shows it.
      const settled = {
        ...state,
        messages: state.messages.filter(isSettled),
      }
      return {
        ...settled,
        turn: 'idle',
        steps: [],
        turnStartedAt: null,
        turnsEnded: state.turn === 'running' ? state.turnsEnded + 1 : state.turnsEnded,
      }
    }
    case 'status.shown':
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `s-${event.seq}`, role: 'status', status: statusOf(state), at: event.at },
        ],
      }
    case 'chart.shown':
      return {
        ...state,
        messages: [...state.messages, { id: `c-${event.seq}`, role: 'chart', chart: event.data }],
      }
    case 'scenario.shown':
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `s-${event.seq}`, role: 'scenario', scenario: event.data },
        ],
      }
    case 'schedule.shown':
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `l-${event.seq}`, role: 'schedule', schedule: event.data },
        ],
      }
    case 'taken.proposed':
      return {
        ...state,
        messages: [
          ...settleTaken(state.messages, 'withdrawn'),
          { id: `k-${event.seq}`, role: 'taken', taken: event.data, settled: null, at: event.at },
        ],
      }
    case 'taken.confirmed':
      return {
        ...state,
        taken: event.data,
        messages: settleTaken(state.messages, event.data.started_on),
      }
    case 'taken.withdrawn':
      // A report discarded before its confirmation closes its card. A confirmed loan taken back
      // leaves its card as confirmed, and the conversation ends on a line that says so, where
      // and when it happened.
      if (state.taken === null) {
        return { ...state, messages: settleTaken(state.messages, 'withdrawn') }
      }
      return {
        ...state,
        taken: null,
        messages: [
          ...state.messages,
          {
            id: `kb-${event.seq}`,
            role: 'assistant',
            text: TAKEN_BACK,
            complete: true,
            at: event.at,
          },
        ],
      }
    case 'scenario.recalled': {
      const title = JSON.stringify([event.data.scenario, event.data.named])
      const table = state.messages.findLast(
        (entry) =>
          entry.role === 'scenario' &&
          JSON.stringify([entry.scenario.scenario, entry.scenario.named]) === title,
      )
      // The agent recalls a scenario only when the check's events hold its table.
      if (table === undefined) throw new Error(`scenario.recalled ${event.seq} names no table`)
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `sl-${event.seq}`, role: 'scenario-link', tableId: table.id },
        ],
      }
    }
    case 'statement.read': {
      if (event.data.revised !== true) {
        return {
          ...state,
          messages: [
            ...state.messages,
            { id: `st-${event.seq}`, role: 'statement', statement: event.data },
          ],
        }
      }
      // The person's corrections take the place of the statement they corrected, where it sits.
      const shown = state.messages.findLastIndex((entry) => entry.role === 'statement')
      if (shown === -1) throw new Error(`statement.read ${event.seq} revises no statement`)
      return {
        ...state,
        messages: state.messages.map((entry, index) =>
          index === shown && entry.role === 'statement'
            ? { ...entry, statement: event.data }
            : entry,
        ),
      }
    }
    case 'refinance.shown':
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `r-${event.seq}`, role: 'refinance', refinance: event.data },
        ],
      }
    case 'refinance.recalled': {
      const table = state.messages.findLast((entry) => entry.role === 'refinance')
      // The agent recalls a comparison only when the check's events hold its table.
      if (table === undefined) throw new Error(`refinance.recalled ${event.seq} names no table`)
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `rl-${event.seq}`, role: 'refinance-link', tableId: table.id },
        ],
      }
    }
    case 'question.asked':
      return {
        ...state,
        messages: [
          ...state.messages,
          {
            id: `q-${event.seq}`,
            role: 'question',
            question: event.data.question,
            leadIn: event.data.lead_in,
            answered: false,
            at: event.at,
          },
        ],
      }
    case 'turn.failed':
      return { ...state, failure: event.data.message }
    case 'check.archived':
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `x-${event.seq}`, role: 'archived', archive: event.data },
        ],
      }
    case 'check.cloned':
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `c-${event.seq}`, role: 'cloned', cloneId: event.data.clone_id },
        ],
      }
    case 'mortgage_tracks.added':
      return {
        ...state,
        messages: [
          ...state.messages,
          {
            id: `ta-${event.seq}`,
            role: 'tracksAdded',
            added: event.data,
            at: storedAt(event),
          },
        ],
      }
    case 'track.loaded':
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `tl-${event.seq}`, role: 'trackLoaded', track: event.data, at: storedAt(event) },
        ],
      }
    case 'mortgage.planned':
      return { ...state, mortgagePlan: event.data }
    case 'mortgage.terms_changed':
      return { ...state, termChanges: [...state.termChanges, storedAt(event)] }
    case 'mortgage.folder':
      return {
        ...state,
        folder: true,
        messages: [
          ...state.messages,
          { id: `mf-${event.seq}`, role: 'folder', at: storedAt(event) },
        ],
      }
    case 'check.restored':
      return { ...state, messages: state.messages.filter((entry) => entry.role !== 'archived') }
    case 'offer.awaiting': {
      const offer = event.data
      const id = `r-${offer.awaiting_id}`
      const holds = (entry: ChatEntry) => entry.id === id || holdsTrack(entry, offer.awaiting_id)
      // An offer answered before waits again: its answered cards stay where they are, as history.
      const earlier: ChatEntry[] = state.awaiting.has(offer.awaiting_id)
        ? state.messages
        : state.messages.map((entry) =>
            holds(entry) && entry.role === 'readings'
              ? { ...entry, id: `${entry.id}-${event.seq}`, retired: true }
              : entry,
          )
      const shown = earlier.some(holds)
      const card = shown ? null : trackCardOf(earlier, offer, state.rolling !== null)
      const messages: ChatEntry[] = shown
        ? earlier.map((entry) =>
            entry.id === id && entry.role === 'readings'
              ? { ...entry, offer }
              : holdsTrack(entry, offer.awaiting_id) && entry.role === 'readings'
                ? {
                    ...entry,
                    tracks: entry.tracks.map((track) =>
                      track.awaiting_id === offer.awaiting_id ? offer : track,
                    ),
                  }
                : entry,
          )
        : card !== null
          ? earlier.map((entry) =>
              entry === card ? { ...card, tracks: [...card.tracks, offer] } : entry,
            )
          : [
              ...earlier,
              {
                id,
                role: 'readings',
                offer,
                settled: null,
                dropped: null,
                tracks: [],
                tracksSettled: [],
                retired: false,
                at: event.at,
              },
            ]
      return {
        ...state,
        messages,
        awaiting: new Map(state.awaiting).set(offer.awaiting_id, offer),
      }
    }
    case 'offer.settled':
      return closeAwaiting(state, event.type, event.data.awaiting_id, {
        settled: event.data.reading,
      })
    case 'offer.dropped':
      return event.data.grace_months === undefined
        ? closeAwaiting(state, event.type, event.data.awaiting_id, { dropped: event.data })
        : dropAtTerm(state, event)
    case 'offer.identified':
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `i-${event.seq}`, role: 'identified', offer: event.data, at: event.at },
        ],
      }
    case 'offer.unrecognized':
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: `n-${event.seq}`, role: 'unrecognized', lender: event.data.lender, at: event.at },
        ],
      }
  }
}

/** The card of a report that still waits for its confirmation, settled as given. */
function settleTaken(messages: ChatEntry[], settled: TakenEntry['settled']): ChatEntry[] {
  return messages.map((entry) =>
    entry.role === 'taken' && entry.settled === null ? { ...entry, settled } : entry,
  )
}

/** An awaiting offer leaves the check, and its card shows how: settled or dropped. */
function closeAwaiting(
  state: CheckState,
  type: 'offer.settled' | 'offer.dropped',
  awaitingId: string,
  closed: Pick<ReadingsEntry, 'settled'> | Pick<ReadingsEntry, 'dropped'>,
): CheckState {
  const id = `r-${awaitingId}`
  if (!state.messages.some((entry) => entry.id === id || holdsTrack(entry, awaitingId))) {
    throw new Error(`${type} for ${awaitingId}, which no offer.awaiting showed`)
  }
  const awaiting = new Map(state.awaiting)
  awaiting.delete(awaitingId)
  return {
    ...state,
    messages: state.messages.map((entry) => {
      if (entry.role !== 'readings') return entry
      if (entry.id === id) return { ...entry, ...closed }
      // A track's answer is its card's, which shows its own; a settled track adds its reading.
      if (holdsTrack(entry, awaitingId) && 'settled' in closed && closed.settled !== null) {
        return { ...entry, tracksSettled: [...entry.tracksSettled, closed.settled] }
      }
      return entry
    }),
    awaiting,
  }
}

/**
 * An offer whose grace period reaches the check's new term leaves the check. A card that waits on
 * its lender for it alone says why. Otherwise a card of its own does, at the conversation's end: a
 * saved offer has no waiting card, and one that other tracks share goes on waiting for them. The
 * tracks of one offer leave together, for one reason that one card states, so a waiting card left
 * with nothing to add to the card before it is removed.
 */
function dropAtTerm(
  state: CheckState,
  event: Extract<CheckEvent, { type: 'offer.dropped' }>,
): CheckState {
  const { data: dropped, seq, at } = event
  const id = dropped.awaiting_id
  const card = state.awaiting.has(id) ? waitingCardOf(state.messages, id) : null
  const last = state.messages.at(-1)
  const stated =
    last?.role === 'dropped' &&
    last.dropped.lender === dropped.lender &&
    last.dropped.grace_months === dropped.grace_months &&
    last.dropped.term_months === dropped.term_months
  const alone = card !== null && card.tracks.length === 0
  if (alone && !stated) return closeAwaiting(state, event.type, id, { dropped })
  const awaiting = new Map(state.awaiting)
  awaiting.delete(id)
  if (alone) return { ...withoutEntry(state, card), awaiting }
  const messages = state.messages.map((entry) => (entry === card ? withoutTrack(card, id) : entry))
  return {
    ...state,
    messages: stated ? messages : [...messages, { id: `d-${seq}`, role: 'dropped', dropped, at }],
    awaiting,
  }
}

/** The state with the entry gone from the conversation, and from the count of the entries that
 * stand before the place it resumed at. */
function withoutEntry(state: CheckState, gone: ChatEntry): CheckState {
  const { messages, resumed } = state
  const before = resumed !== null && messages.filter(isSettled).indexOf(gone) < resumed.after
  return {
    ...state,
    messages: messages.filter((entry) => entry !== gone),
    resumed: before ? { ...resumed, after: resumed.after - 1 } : resumed,
  }
}

/** The card an awaiting offer waits on, as its own or as one of its other tracks. */
function waitingCardOf(messages: ChatEntry[], awaitingId: string): ReadingsEntry {
  const card = messages.find(
    (entry): entry is ReadingsEntry =>
      entry.role === 'readings' &&
      (entry.id === `r-${awaitingId}` || holdsTrack(entry, awaitingId)),
  )
  if (card === undefined) throw new Error(`no card shows the awaiting offer ${awaitingId}`)
  return card
}

/** The card of several tracks with one of them gone; the first of those left leads it. */
function withoutTrack(card: ReadingsEntry, awaitingId: string): ReadingsEntry {
  const [lead, ...tracks] = [card.offer, ...card.tracks].filter(
    (track) => track.awaiting_id !== awaitingId,
  )
  return { ...card, id: `r-${lead.awaiting_id}`, offer: lead, tracks }
}

/** Whether the entry is a card that holds the awaiting offer as one of its other tracks. */
function holdsTrack(entry: ChatEntry, awaitingId: string): boolean {
  return (
    entry.role === 'readings' &&
    !entry.retired &&
    entry.tracks.some((t) => t.awaiting_id === awaitingId)
  )
}

/**
 * The open card the offer joins as another track: one of the same lender, quoted amount and term
 * with its reading known, still awaiting, as the tracks of one offer put to the lender together
 * are; the lender's answer settles them all. In a rolling check an answer is about one part, so
 * offers for its two parts never share a card. null when the offer starts a card of its own.
 */
function trackCardOf(
  messages: ChatEntry[],
  offer: AwaitingOffer,
  rolling: boolean,
): ReadingsEntry | null {
  if (!offer.identified) return null
  const card = messages.find(
    (entry): entry is ReadingsEntry =>
      entry.role === 'readings' &&
      entry.settled === null &&
      entry.dropped === null &&
      entry.offer.identified &&
      entry.offer.lender === offer.lender &&
      entry.offer.amount === offer.amount &&
      entry.offer.term_months === offer.term_months &&
      entry.offer.max_term_months === offer.max_term_months &&
      (!rolling || awaitingPart(entry.offer) === awaitingPart(offer)),
  )
  return card ?? null
}

/** The loan an awaiting offer's quote is measured against: the check's loan and confirmed term, or
 * in a rolling check the amount of the offer's part and the plan's months. Its amount is null
 * before the check has a loan. */
export function loanAskedOf(
  { loan, rolling, termMonths }: Pick<CheckState, 'loan' | 'rolling' | 'termMonths'>,
  offer: AwaitingOffer,
): { amount: string | null; termMonths: number | null } {
  if (rolling !== null) {
    return { amount: rolling[awaitingPart(offer)], termMonths: rolling.months }
  }
  return { amount: loan === null ? null : loan.amount, termMonths }
}

/**
 * What of the check the offer's quote does not cover, so it awaits its lender's answer on lending
 * it on the same terms: an amount below the loan; a fixed term other than the check's, or a
 * longest term below it. A check with no term takes any. loanAskedOf gives the amount and the
 * term to pass.
 */
export function lenderGap(
  offer: AwaitingOffer,
  loanAmount: string,
  termMonths: number | null,
): LenderGap {
  const max = offer.max_term_months
  return {
    amount: exceeds(loanAmount, offer.amount),
    term:
      termMonths !== null && (max == null ? offer.term_months !== termMonths : max < termMonths),
  }
}

/** An archived check takes no more messages. */
export function isArchived(state: Pick<CheckState, 'messages'>): boolean {
  return state.messages.some((entry) => entry.role === 'archived')
}

/** The check holds an option, example or offer, or an offer waiting on the lender's answer. */
export function holdsOption(state: CheckState): boolean {
  return state.options.size > 0 || state.awaiting.size > 0
}

/** What the check's saved options are, a real offer's presence deciding: 'offers' once it holds
 * one, 'examples' while it holds examples alone, null while it holds no option. */
export function optionsKind(state: CheckState): 'offers' | 'examples' | null {
  const options = [...state.options.values()]
  if (options.length === 0) return null
  return options.some((option) => option.source === 'offer') ? 'offers' : 'examples'
}

/** A saved option a recommendation names. */
export function storedOption(state: CheckState, id: string): OptionSaved {
  const option = state.options.get(id)
  if (option === undefined) {
    throw new Error(`recommended option ${id} is not among the saved options`)
  }
  return option
}

/** Whether the check's loan is a track of a mortgage; a check with no loan yet holds none. */
export function isMortgage(state: CheckState): boolean {
  return state.loan !== null && state.loan.mortgage
}

/**
 * Which terms cards the chips offer. None until a recommendation names an option whose term can
 * move: an example, or an offer that leaves its term open. Shorter while a term above the
 * shortest the term searches compare remains; longer below the longest the option's lender allows.
 * The agent refuses, saying why, a card whose every compared shorter term is above the ceiling.
 * None once the person took a loan, whose term no longer moves.
 */
export function termComparisons(state: CheckState): { shorter: boolean; longer: boolean } {
  if (state.recommendation === null || state.taken !== null) {
    return { shorter: false, longer: false }
  }
  const id = state.recommendation.preferred.option_id
  const preferred = state.options.get(id)
  if (preferred === undefined) throw new Error(`the recommendation names option ${id}, not held`)
  if (preferred.source === 'offer' && preferred.max_term_months === null) {
    return { shorter: false, longer: false }
  }
  const [track] = preferred.loan.tracks
  const longest =
    preferred.max_term_months === null
      ? termRange(isMortgage(state)).max
      : preferred.max_term_months
  return {
    shorter: track.term_months > COMPARED_TERM_MIN_MONTHS,
    longer: track.term_months < longest,
  }
}

/** How long a check stays quiet before opening it shows where it stopped. */
const RETURN_QUIET_MS = 6 * 60 * 60 * 1000
/** How long a check stays quiet before the status of a return asks whether the loan was taken:
 * a day, by which a person who was comparing offers may have signed one. */
const TAKEN_ASK_QUIET_MS = 24 * 60 * 60 * 1000
/** How far the device's clock may run ahead of the server's and still count an event stored
 * right after the check was opened as part of the visit. */
const CLOCK_SLACK_MS = 60 * 1000

/** The line the conversation shows where a recommendation above its ceiling was presented, with
 * the entry it sits under. */
export interface CeilingAlert {
  text: string
  /** The last entry before the recommendation; null when the conversation held none. */
  afterId: string | null
}

/** The payment a recommendation was checked by, with its ceiling: the preferred option's highest
 * payment today, or a rolling check's two payments together. */
function paymentChecked(state: CheckState): { payment: string; ceiling: string | null } | null {
  const { recommendation, rollingRecommendation: rolling } = state
  if (rolling !== null) {
    const { payment_together: payment, payment_ceiling: ceiling } = rolling
    return { payment, ceiling }
  }
  if (recommendation === null) return null
  return {
    payment: recommendation.preferred.figures.peak_payment,
    ceiling: recommendation.payment_ceiling,
  }
}

/**
 * The alert for the check's recommendation when the payment it was checked by passes the ceiling
 * it was checked against, from the recommendation's own figures, so it stands whatever the reply
 * says; null otherwise.
 */
export function ceilingAlert(state: CheckState): CeilingAlert | null {
  const { recommendationAt } = state
  const checked = paymentChecked(state)
  if (checked === null || recommendationAt === null) return null
  const { payment, ceiling } = checked
  if (ceiling === null || !exceedsInShekels(payment, ceiling)) return null
  return {
    text: aboveCeilingText(payment, ceiling),
    afterId: settledIdBefore(state, recommendationAt),
  }
}

/** The status of a check where a quiet period ended, with the entry it sits under. */
export interface ReturnStatus {
  status: CheckStatus
  /** When the person opened the check and the status came up. */
  at: string
  /** The last entry before the quiet period ended; null when the conversation held none. */
  afterId: string | null
  /** The status asks whether the loan was taken: the lender of the check's one real offer, null
   * when it holds several; undefined when the status does not ask. */
  takenAsk?: { lender: string | null }
}

/**
 * Whether the status of a return asks if the loan was taken, and of which lender: after a quiet
 * period of TAKEN_ASK_QUIET_MS, in a check of one regular loan that holds a real offer and no
 * report of a taken loan, confirmed or waiting on its card.
 */
function takenAskOf(state: CheckState, quietMs: number): { lender: string | null } | undefined {
  if (quietMs < TAKEN_ASK_QUIET_MS || state.rolling !== null || isMortgage(state)) return undefined
  const reported =
    state.taken !== null ||
    state.messages.some((entry) => entry.role === 'taken' && entry.settled === null)
  const offers = [...state.options.values()].filter((option) => option.source === 'offer')
  if (reported || offers.length === 0) return undefined
  return { lender: offers.length === 1 ? offers[0].lender : null }
}

/** What the check borrows and for how many months: its loan and the term the person confirmed, or
 * its rolling plan's two loans together; null while it holds neither. */
export function borrowingOf(
  state: CheckState,
): { amount: string; termMonths: number | null } | null {
  const { loan, rolling, termMonths } = state
  if (rolling !== null) return { amount: rolling.borrowed, termMonths: rolling.months }
  return loan === null ? null : { amount: loan.amount, termMonths }
}

/** Whether a status may close the conversation as the state holds it: the check has a loan or a
 * rolling plan, is not archived, and does not already end on a status. */
function statusFits(state: CheckState): boolean {
  const borrows = borrowingOf(state) !== null
  return borrows && !isArchived(state) && state.messages.at(-1)?.role !== 'status'
}

/** The id of the last of the conversation's first `count` settled entries. */
function settledIdBefore(state: CheckState, count: number): string | null {
  const before = state.messages.filter(isSettled)[count - 1]
  return before === undefined ? null : before.id
}

/**
 * The status a person who opens the check after a quiet period sees. Until they act, it is the
 * check as it stands, under the conversation: nothing was stored for RETURN_QUIET_MS before
 * openedAt, and no turn runs; it then asks whether the loan was taken where takenAskOf says so.
 * Once an event ends the quiet period during the visit, the status stays where the conversation
 * resumed, as the check stood then, and asks no more. Null otherwise.
 */
export function returnStatus(state: CheckState, openedAt: Date): ReturnStatus | null {
  const { lastEventAt, resumed } = state
  if (lastEventAt === null) return null
  const quietMs = openedAt.getTime() - new Date(lastEventAt).getTime()
  if (quietMs >= RETURN_QUIET_MS) {
    if (state.turn === 'running' || !statusFits(state)) return null
    const takenAsk = takenAskOf(state, quietMs)
    return {
      status: statusOf(state),
      at: openedAt.toISOString(),
      afterId: settledIdBefore(state, state.messages.length),
      ...(takenAsk === undefined ? {} : { takenAsk }),
    }
  }
  if (resumed === null || !storedSince(resumed.at, openedAt)) return null
  return {
    status: resumed.status,
    at: openedAt.toISOString(),
    afterId: settledIdBefore(state, resumed.after),
  }
}

/** Whether an event stored at `at` was stored while the page was open, rather than replayed from
 * before; the page's clock may run up to CLOCK_SLACK_MS ahead of the server's. */
export function storedSince(at: string, openedAt: Date): boolean {
  return new Date(at).getTime() >= openedAt.getTime() - CLOCK_SLACK_MS
}

/** Whether the part of a rolling check has a real offer, or one that waits on its lender. */
function partOffered(state: CheckState, part: Part): boolean {
  return (
    [...state.options.values()].some((o) => o.source === 'offer' && partOf(o) === part) ||
    [...state.awaiting.values()].some((offer) => awaitingPart(offer) === part)
  )
}

function rollingStatusOf(state: CheckState): RollingStatus | null {
  if (state.rolling === null) return null
  const recommendation = state.rollingRecommendation
  return {
    missing: PARTS.filter((part) => !partOffered(state, part)),
    recommended:
      recommendation === null
        ? null
        : {
            offers: PARTS.flatMap((part) => {
              const id = recommendation[part].preferred_option_id
              return id === null ? [] : [{ part, lender: storedOption(state, id).lender }]
            }),
            payment_together: recommendation.payment_together,
            example_parts: recommendation.example_parts,
          },
  }
}

/** The check's status as the state holds it: the one composer behind a status the person asked
 * for and the one a returning person sees. The agent shows a status only once the check has a
 * loan or a rolling plan. */
function statusOf(state: CheckState): CheckStatus {
  const borrowing = borrowingOf(state)
  if (borrowing === null) throw new Error('a status needs the loan or the plan of its check')
  const preferred = state.recommendation === null ? null : state.recommendation.preferred
  return {
    loan_amount: borrowing.amount,
    term_months: borrowing.termMonths,
    payment_ceiling: state.ceiling === null ? null : state.ceiling.amount,
    term_card_open: liveQuestion(state)?.question.kind === 'term',
    real_offers: [...state.options.values()].filter((option) => option.source === 'offer').length,
    awaiting_offers: state.awaiting.size,
    recommended:
      preferred === null
        ? null
        : {
            option_id: preferred.option_id,
            source: preferred.source,
            lender: preferred.lender,
            offer_date: preferred.offer_date,
            loan: preferred.loan,
            first_payment: preferred.figures.first_payment,
            payment_after_grace: preferred.figures.payment_after_grace,
          },
    rolling: rollingStatusOf(state),
    taken: state.taken,
  }
}

// Last, unanswered and idle means no person's message follows the question: the backend stores
// the asking message's text before question.asked and ends the turn right after it.
export function liveQuestion(state: CheckState): QuestionEntry | null {
  const last = state.messages.at(-1)
  return last?.role === 'question' && !last.answered && state.turn === 'idle' ? last : null
}

/** The time the server stored the event at. Only the demo's recording holds events without
 * one, and the demo dates them itself before the page reads them (datedNow in demo/fills.ts). */
function storedAt(event: { type: string; at?: string }): string {
  if (event.at === undefined) throw new Error(`${event.type} event without its stored time`)
  return event.at
}

export function reduce(state: CheckState, event: CheckEvent): CheckState {
  if (event.seq !== null && event.seq <= state.lastSeq) return state
  const next = apply(state, event)
  if (event.seq === null) return next
  if (event.at === undefined) return { ...next, lastSeq: event.seq }
  const endsQuiet =
    state.lastEventAt !== null &&
    new Date(event.at).getTime() - new Date(state.lastEventAt).getTime() >= RETURN_QUIET_MS &&
    statusFits(state)
  const resumed = endsQuiet
    ? { status: statusOf(state), after: state.messages.filter(isSettled).length, at: event.at }
    : next.resumed
  return { ...next, lastSeq: event.seq, lastEventAt: event.at, resumed }
}
