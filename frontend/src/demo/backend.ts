import type {
  AwaitingSummary,
  CheckEvent,
  CheckView,
  MarketRates,
  MortgagePlanRates,
  OptionSaved,
  CheckSummary,
  ListedTrack,
  TakenConfirmed,
  TakenSummary,
  TrackCheckSummary,
  RecommendationPresented,
  User,
} from '../api/types.ts'
import { buildCard, comparesOptions, hasTotal, interestOf } from '../check/card.ts'
import { listedTitle, REPLY_HEADINGS } from '../check/copy.ts'
import { initialState, reduce } from '../check/events.ts'
import type { ChatEntry, CheckState } from '../check/events.ts'
import { hasFinancialDetails } from '../check/FinancesPanel.tsx'
import { exceeds, subtractAmounts, sumAmounts, wholeShekels } from '../money.ts'
import { nameNumber, TABS } from '../shell/copy.ts'
import { createDemoClock } from './clock.ts'
import { replayActs } from './fillBox.ts'
import { datedNow, endsSend, type Fill, fillsOf, STARTED_AT } from './fills.ts'

/**
 * Every event the server stores for a check; deltas and retractions are live only, so a recording
 * has none.
 */
export type StoredEvent = Exclude<CheckEvent, { type: 'message.delta' | 'message.retracted' }>

/** A track loaded in a recorded mortgage folder: the id of its check, and its stored events. */
export interface RecordedTrack {
  id: string
  events: StoredEvent[]
}

/**
 * One check's stored events in seq order, as sql-helper.sh --demo-check writes them. A recorded
 * clone names its source: the source's events are the clone's copied ones, up to and including
 * the event at sharedThroughSeq, followed by the note that it was cloned. A recorded mortgage
 * folder holds the tracks loaded in it, oldest first; a recording made before folders were
 * recorded has no tracks. It may also hold an earlier folder, finished, with its own tracks: the
 * same mortgage planned another way, which the demo lists from its start.
 */
export interface Recording {
  events: StoredEvent[]
  source: { sharedThroughSeq: number } | null
  tracks?: RecordedTrack[]
  earlier?: { events: StoredEvent[]; tracks: RecordedTrack[] } | null
}

/** How the replay paces a recording: the pause before an event the conversation shows, and the
 * shorter one before an event only the card or the page's state takes in; how a reply is typed;
 * how the person fills a form or box, key by key and field by field; how long what they filled
 * stays before it is sent, and how long a send that fills nothing (a tap, a card's no) waits. */
export interface Pace {
  pauseMs: number
  quietMs: number
  typingMs: number
  typedChars: number
  /** Between two keys the person types. */
  keyMs: number
  /** Between two keys of a box the visitor started, driving. */
  fastKeyMs: number
  /** Before each box, choice or button after the first of one send. */
  fieldMs: number
  /** From the last key or choice to the send. */
  entryMs: number
  sendMs: number
  /** From the sign of a tap to the tap itself, so the eye is there when it lands. */
  tapMs: number
  /** How long a circle around a figure holds the replay. */
  emphasisMs: number
}

/**
 * One thing the person does on the page before sending: types into the box of that label (its
 * aria-label, or the text of its label element), the value it holds so far; chooses an option of
 * the list of that label; ticks the radio or checkbox at that index in the latest element
 * matching within; presses the latest button of that text in the latest element matching within;
 * or, found the same way, opens what a toggle button shows, unless it is open already.
 */
export type Action =
  | { box: string; value: string }
  | { choose: string; value: string }
  | { tick: number; within: string }
  | { press: string; within: string }
  | { expand: string; within: string }

/** The button that sends from the latest element matching the selector: its submit button, or
 * the button of that text where a plain button sends, as a chip does. */
export interface Sends {
  sends: string
  button?: string
}

/**
 * What the replay shows on the page: an action of the person, or, a moment ahead of one, the sign
 * of a tap on the control it is about to press, or on the button that sends a form, which the
 * replay never presses: it plays what the send brought.
 */
export type Entry = Action | { points: Exclude<Action, { box: string }> | Sends }

/** Does an entry on the page; the returned call empties a typed box again. */
export type ShowEntry = (entry: Entry) => () => void

/** Who moves the replay past what the person filled in and sent: the visitor's own gestures, or
 * the demo clock alone. */
export type Mode = 'drive' | 'watch'

/** Resolves once the visitor makes the gesture on the control of an action or a send; first says
 * it is the first gesture of the whole replay. */
export type AwaitGesture = (target: Action | Sends, first: boolean) => Promise<void>

/**
 * A figure the replay circles once a turn brought it: the totals that stand far above the
 * cheapest, or the recommended offer's interest a shorter term lowered, by amount whole shekels.
 */
export type Emphasis = { mark: 'gap' } | { mark: 'saving'; amount: string }

/** Circles the figure of an emphasis on the page; the returned call removes the circle. */
export type ShowEmphasis = (emphasis: Emphasis) => () => void

/** What the replay asks of the page beyond its entries. */
export interface DemoPage {
  mode: Mode
  awaitGesture: AwaitGesture
  showEmphasis: ShowEmphasis
}

/** Fired on window when the visitor does something only a server could carry out. */
export const DEMO_UNAVAILABLE_EVENT = 'loan-analyzer:demo-unavailable'

const DEMO_CHECK_ID = 'demo'
// The check's POST routes the server accepts with 202, as the page posts them; the demo accepts
// each and answers nothing.
const TURN_ROUTES = [
  'messages',
  'market-sample',
  'methods-question',
  'offer-sample',
  'schedule',
  'opening',
  'folder',
  'mortgage-plan',
  'term-confirmation',
  'term-ceiling',
  'unanswered',
  'taken',
]
const SOURCE_CHECK_ID = 'demo-source'
const EARLIER_CHECK_ID = 'demo-earlier'
// The earlier folder was planned the day before, so the list puts it under the replayed check.
const EARLIER_AT = new Date(Date.parse(STARTED_AT) - 24 * 60 * 60 * 1000).toISOString()
/** The bank average the recording was priced with. */
const MARKET_RATES: MarketRates = {
  average: '7.9',
  above_from: '8.15',
  fixed_example: '7.5',
  prime_margin_example: '1.5',
}
/** The averages the mortgage recording was priced with: a fixed unlinked track's, and what the
 * plan form's empty rate boxes hint at. */
const MORTGAGE_MARKET_RATES: MarketRates = {
  average: '4.62',
  above_from: '4.87',
  fixed_example: '4.5',
  prime_margin_example: '0.5',
}
const MORTGAGE_PLAN_RATES: MortgagePlanRates = {
  fixed_rate: '4.62',
  linked_rate: '3.29',
  prime_margin: '-0.59',
}
const DEMO_USER: User = { id: 'demo', email: 'demo@example.com', name: 'הדגמה', messages: null }
// The checks list's created_at, which the list shows; the replay starts the check now, and a clone
// is listed a moment after its source, so the list puts it first, as it does the newest check.
const CLONED_AT = new Date(Date.parse(STARTED_AT) + 1000).toISOString()

/** A stored event's seq, which only a live delta lacks. */
function seqOf(event: StoredEvent): number {
  if (event.seq === null) throw new Error(`a stored ${event.type} event has no seq`)
  return event.seq
}

/** The recorded clone's source: its shared events and the note that it was cloned to the demo. */
function sourceEvents(recording: Recording): StoredEvent[] | null {
  if (recording.source === null) return null
  const { sharedThroughSeq } = recording.source
  const shared = recording.events.filter((event) => seqOf(event) <= sharedThroughSeq)
  const last = shared.at(-1)
  if (last === undefined || seqOf(last) !== sharedThroughSeq) {
    throw new Error(`the recording has no event ${sharedThroughSeq} for its source to end at`)
  }
  return [
    ...shared,
    { type: 'check.cloned', data: { clone_id: DEMO_CHECK_ID }, seq: sharedThroughSeq + 1 },
  ]
}

function latestOf<Type extends StoredEvent['type']>(events: StoredEvent[], type: Type) {
  return events.findLast(
    (event): event is Extract<StoredEvent, { type: Type }> => event.type === type,
  )
}

/** A confirmed taken loan as the checks list holds it. */
function takenSummaryOf(taken: TakenConfirmed): TakenSummary {
  const { lender, loan } = taken.loan
  if (lender === null) throw new Error('a taken loan names its lender')
  return { lender, started_on: taken.started_on, term_months: loan.tracks[0].term_months }
}

/** The offers still awaiting their lender, each in the place its first emit gave it. */
function awaitingOf(events: StoredEvent[]): AwaitingSummary[] {
  // Key: awaiting id. A Map keeps an id's first insertion place when it is set again.
  const awaiting = new Map<string, AwaitingSummary>()
  for (const event of events) {
    if (event.type === 'offer.awaiting') {
      const { awaiting_id: id, lender, monthly_payment } = event.data
      awaiting.set(id, { id, lender, monthly_payment })
    }
    if (event.type === 'offer.settled' || event.type === 'offer.dropped') {
      awaiting.delete(event.data.awaiting_id)
    }
  }
  return [...awaiting.values()]
}

/** A check as the checks list shows it, from the events it holds so far: a folder once it is
 * marked one, a loan's check once it holds a loan, and a new check until then. */
function summaryOf(id: string, createdAt: string, events: StoredEvent[]): CheckSummary {
  const listed = {
    id,
    created_at: createdAt,
    archived: false,
    // The recording holds no times, so a started check dates its messages by its creation.
    messages: events.some((event) => event.type === 'message.user')
      ? { first_at: createdAt, last_at: createdAt }
      : null,
  }
  if (events.some((event) => event.type === 'mortgage.folder')) {
    return { ...listed, kind: 'folder', lender: null, totals: null }
  }
  const loan = latestOf(events, 'loan.set')
  const finances = latestOf(events, 'finances.updated')
  const has_finances =
    latestOf(events, 'ceiling.set') !== undefined ||
    (finances !== undefined &&
      hasFinancialDetails(finances.data.finances, finances.data.payment_ceiling))
  if (loan === undefined) return { ...listed, kind: 'new', has_finances }
  const recommendation = latestOf(events, 'recommendation.presented')
  const term = latestOf(events, 'term.set')
  const taken = events.reduce(reduce, initialState).taken
  return {
    ...listed,
    kind: 'loan',
    loan: loan.data,
    recommendation:
      recommendation === undefined
        ? null
        : {
            preferred_option_id: recommendation.data.preferred.option_id,
            alternative_option_id:
              recommendation.data.alternative === null
                ? null
                : recommendation.data.alternative.option_id,
            loan_amount: recommendation.data.loan_amount,
            payment_ceiling: recommendation.data.payment_ceiling,
            checked: recommendation.data.checked,
            created_at: createdAt,
          },
    taken: taken === null ? null : takenSummaryOf(taken),
    recommends_examples_only: recommendation !== undefined && examplesOnly(recommendation.data),
    compares_options:
      recommendation !== undefined && comparesOptions(events.reduce(reduce, initialState)),
    term_months: term === undefined ? null : term.data.term_months,
    has_finances,
    awaiting_offers: awaitingOf(events),
  }
}

/** A recorded track as the checks list shows it under its folder at position, made at createdAt:
 * its line's figures are those its check opened with and its one option was priced at.
 * atAverages says the folder's plan was priced at the market's averages, with no bank's offer. */
function trackSummaryOf(
  track: RecordedTrack,
  position: number,
  folderId: string,
  createdAt: string,
  atAverages: boolean,
): TrackCheckSummary & { track: ListedTrack } {
  const loaded = latestOf(track.events, 'track.loaded')
  const priced = latestOf(track.events, 'recommendation.presented')?.data.preferred
  const listed = summaryOf(track.id, createdAt, track.events)
  if (loaded === undefined || priced === undefined || priced === null || listed.kind !== 'loan') {
    throw new Error(`the recorded track ${track.id} lacks its loan, loading or priced option`)
  }
  const { name, rate_kind, rate_today, cpi_linked } = loaded.data
  const { first_payment, total_paid } = priced.figures
  return {
    ...listed,
    kind: 'track',
    folder_id: folderId,
    track: { name, position, rate_kind, rate_today, cpi_linked, first_payment, total_paid },
    // A recorded track holds its own loan as its one option.
    recommends_plan_only: atAverages,
  }
}

/** A recorded folder's tracks, dated at, each naming the folder's id in the demo as the check it
 * was loaded in, where the recording names the folder's own id. */
function tracksOf(recorded: RecordedTrack[], folderId: string, at: string): RecordedTrack[] {
  return recorded.map(({ id, events }) => ({
    id,
    events: datedNow(events, at).map((event) =>
      event.type === 'track.loaded'
        ? { ...event, data: { ...event.data, source_check_id: folderId } }
        : event,
    ),
  }))
}

/** Each recorded track's position in its folder, from 1, as the agent places a load's tracks: by
 * the number its name ends with, a track with none after them, equal ones in the order given. */
function positionsOf(tracks: RecordedTrack[]): number[] {
  const numbers = tracks.map((track) => {
    const name = latestOf(track.events, 'track.loaded')?.data.name ?? null
    const number = name === null ? '' : nameNumber(name)
    return number === '' ? Infinity : Number(number)
  })
  const placed = numbers.map((_, index) => index).sort((a, b) => numbers[a] - numbers[b])
  return numbers.map((_, index) => placed.indexOf(index) + 1)
}

/** A folder with its tracks loaded as the checks list shows it, titled by their bank and
 * totalling them as the agent does, then the tracks. */
function folderListed(
  id: string,
  createdAt: string,
  events: StoredEvent[],
  tracks: RecordedTrack[],
): CheckSummary[] {
  const folder = summaryOf(id, createdAt, events)
  if (folder.kind !== 'folder') throw new Error(`the recorded check ${id} is no folder`)
  const lender = latestOf(tracks[0].events, 'track.loaded')?.data.lender ?? null
  const positions = positionsOf(tracks)
  const planned = latestOf(events, 'mortgage.planned')
  const atAverages = planned !== undefined && planned.data.offer === undefined
  const listed = tracks.map((track, index) =>
    trackSummaryOf(track, positions[index], id, createdAt, atAverages),
  )
  const totals = {
    balance: sumAmounts(listed.map(({ loan }) => loan.amount)),
    first_payment: sumAmounts(listed.map(({ track }) => track.first_payment)),
    total_paid: sumAmounts(listed.map(({ track }) => track.total_paid)),
  }
  return [{ ...folder, lender, totals }, ...listed]
}

type Listener = (frame: MessageEvent<string>) => void

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

/** The list marks a check whose recommendation names only examples, which nobody can take. */
function examplesOnly({ preferred, alternative }: RecommendationPresented): boolean {
  return [preferred, alternative].every((option) => option === null || option.source === 'example')
}

/** One step of the replay: the demo time it waits, then what it changes on the page. */
type Step = { waitMs: number } & (
  | { kind: 'entry'; entry: Entry }
  | { kind: 'gate'; target: Action | Sends }
  | { kind: 'clear' }
  | { kind: 'delta'; messageId: string; text: string }
  | { kind: 'event'; event: StoredEvent }
  | { kind: 'emphasis'; emphasis: Emphasis; holdMs: number }
  // Changes nothing: the wait alone lets the page show what the step before it opened.
  | { kind: 'settle' }
)

/** The replay as steps, and the index of the step each send of the person begins at. */
interface StepsOf {
  steps: Step[]
  sendStarts: number[]
}

/** The demo time a step takes: its wait, and the hold of a circle it shows. */
function durationOf(step: Step): number {
  return step.waitMs + (step.kind === 'emphasis' ? step.holdMs : 0)
}

/** Whether the card's figures mark a total as far above the cheapest. */
function hasLargeGap(state: CheckState): boolean {
  if (state.recommendation === null) return false
  const fold = buildCard(state).fold
  return fold !== null && Object.values(fold.gaps).some((gap) => gap?.level === 'large')
}

/** The recommended offer of a check that has one and whose card states its interest. */
function recommendedOf(state: CheckState): OptionSaved | null {
  if (state.recommendation === null) return null
  const option = state.options.get(state.recommendation.preferred.option_id)
  if (option === undefined) throw new Error('the recommendation names an offer the check lacks')
  return option.source === 'example' || !hasTotal(option) ? null : option
}

/** The tab button of a pane, pressed to bring the pane into view on a phone. */
function tabPress(pane: (typeof TABS)[number]['pane']): Action {
  const tab = TABS.find((each) => each.pane === pane)
  if (tab === undefined) throw new Error(`the tab bar has no ${pane} tab`)
  return { press: tab.label, within: '.tab-bar' }
}

/** Whether two message lists hold the same entries, which a reducer may copy without change. */
function sameEntries(before: ChatEntry[], after: ChatEntry[]): boolean {
  return before.length === after.length && before.every((entry, index) => entry === after[index])
}

/** A box's value as steps, typed key by key: the first key after firstWaitMs, the rest keyMs
 * apart. */
function typedSteps(entry: { box: string; value: string }, firstWaitMs: number, keyMs: number) {
  const keys = [...entry.value]
  return keys.map((_key, at): Step => {
    const value = keys.slice(0, at + 1).join('')
    const waitMs = at === 0 ? firstWaitMs : keyMs
    return { waitMs, kind: 'entry', entry: { box: entry.box, value } }
  })
}

/**
 * A fill as steps. Watching: each box typed key by key, each tap after its sign, a pause before
 * each field after the first. Driving: each box and each tap waits for the visitor's gesture on
 * its control, then happens at once, a box typed at the fast pace.
 */
function fillSteps(
  fill: Pick<Fill, 'entries'>,
  firstWaitMs: number,
  pace: Pace,
  mode: Mode,
): Step[] {
  const steps: Step[] = []
  let waitMs = firstWaitMs
  for (const entry of fill.entries) {
    if (mode === 'drive') {
      steps.push({ waitMs, kind: 'gate', target: entry })
      if ('box' in entry) steps.push(...typedSteps(entry, 0, pace.fastKeyMs))
      else steps.push({ waitMs: 0, kind: 'entry', entry })
      waitMs = 0
    } else {
      if ('box' in entry) {
        steps.push(...typedSteps(entry, waitMs, pace.keyMs))
      } else {
        steps.push({ waitMs, kind: 'entry', entry: { points: entry } })
        steps.push({ waitMs: pace.tapMs, kind: 'entry', entry })
      }
      waitMs = pace.fieldMs
    }
  }
  return steps
}

/**
 * The replay as steps: a pause before each event, the full one only when the event adds to the
 * conversation; before a reply, the reply typed out a few characters at a time. Before each send
 * of the person (what the recording holds between one turn's end and the next turn's start), what
 * they filled in, typed key by key, stays a moment before it is sent; a send that fills nothing
 * waits a moment too. Each tap, and each send whose button is known, follows the sign of a tap
 * on its control by a moment. Once the last event has played, the recommended offer is opened
 * from its reply. Whether an event adds to the conversation is what the page's own reducer makes
 * of it, so the replay and the page agree. Driving, a fill's boxes and taps and its send each wait
 * for the visitor's gesture where watching waits a moment. closing is what the person does once the
 * last turn has ended, each list a step of its own: a look at another check, which the page shows
 * for a pause before the next step or the replay's end.
 */
function stepsOf(events: StoredEvent[], pace: Pace, mode: Mode, closing: Action[][]): StepsOf {
  const steps: Step[] = []
  const sendStarts: number[] = []
  const fills = fillsOf(events)
  let state = initialState
  // Whether the next event is the first the person sends since the last turn ended.
  let sending = true
  let sends = 0
  // Whether the gap was circled, and whether a circle was just shown on the card; the next fill
  // then starts back on the conversation's tab.
  let gapShown = false
  let backToChat = false
  // The recommended offer and its interest when a shorter term was set, until the next
  // recommendation; then the saving, until the turn ends.
  let shortened: OptionSaved | null = null
  let saving: Emphasis | null = null
  const emphasis = (shown: Emphasis): Step => ({
    waitMs: pace.pauseMs,
    kind: 'emphasis',
    emphasis: shown,
    holdMs: pace.emphasisMs,
  })
  const last = events.at(-1)
  events.forEach((event) => {
    const next = reduce(state, event)
    let waitMs = sameEntries(state.messages, next.messages) ? pace.quietMs : pace.pauseMs
    if (sending) {
      sendStarts.push(steps.length)
      let fill = fills[sends]
      sends += 1
      // Driving, the gesture's own wait reaches the control through its tab.
      if (backToChat && fill !== null && mode === 'watch') {
        fill = { ...fill, entries: [tabPress('chat'), ...fill.entries] }
      }
      backToChat = false
      if (fill === null) {
        waitMs += pace.sendMs
      } else {
        // The empty form shows for the full pause before the person starts on it.
        steps.push(...fillSteps(fill, pace.pauseMs, pace, mode))
        const filled = fill.entries.length > 0
        waitMs = pace.entryMs
        if (fill.sent !== null && mode === 'drive') {
          steps.push({ waitMs: filled ? 0 : pace.pauseMs, kind: 'gate', target: fill.sent })
          waitMs = 0
        } else if (fill.sent !== null) {
          // A send with nothing filled in before it shows its form for the full pause first.
          const signMs = filled ? waitMs : pace.pauseMs
          steps.push({ waitMs: signMs, kind: 'entry', entry: { points: fill.sent } })
          waitMs = pace.tapMs
        }
        if (fill.emptied) {
          steps.push({ waitMs, kind: 'clear' })
          waitMs = 0
        }
      }
    }
    if (event.type === 'term.set' && state.termMonths !== null) {
      shortened = event.data.term_months < state.termMonths ? recommendedOf(state) : null
    }
    if (event.type === 'recommendation.presented' && shortened !== null) {
      const after = recommendedOf(next)
      if (after !== null && after.option_id === shortened.option_id) {
        const [before, now] = [interestOf(shortened), interestOf(after)].map(wholeShekels)
        if (exceeds(before, now)) saving = { mark: 'saving', amount: subtractAmounts(before, now) }
      }
      shortened = null
    }
    state = next
    sending = endsSend(event)
    if (event.type === 'message.assistant') {
      const { message_id: messageId, text } = event.data
      for (let end = pace.typedChars; end < text.length; end += pace.typedChars) {
        steps.push({ waitMs, kind: 'delta', messageId, text: text.slice(0, end) })
        waitMs = pace.typingMs
      }
    }
    steps.push({ waitMs, kind: 'event', event })
    if (sending && !gapShown && hasLargeGap(state)) {
      steps.push(emphasis({ mark: 'gap' }))
      gapShown = true
      backToChat = true
    }
    // The last turn's saving comes once its offer is open, after the closing press.
    if (sending && saving !== null && event !== last) {
      steps.push(emphasis(saving))
      saving = null
      backToChat = true
    }
  })
  // The replay ends where a person would look next: the recommended offer, opened from the
  // heading of the reply that names it, which on a phone switches to the recommendation's tab.
  if (state.recommendation !== null) {
    const heading = REPLY_HEADINGS[comparesOptions(state) ? 0 : 1]
    const entry = { press: heading, within: '.chat-log' }
    steps.push({ waitMs: pace.pauseMs, kind: 'entry', entry: { points: entry } })
    steps.push({ waitMs: pace.tapMs, kind: 'entry', entry })
  }
  if (saving !== null) steps.push(emphasis(saving))
  for (const entries of closing) {
    sendStarts.push(steps.length)
    steps.push(...fillSteps({ entries }, pace.pauseMs, pace, mode))
    steps.push({ waitMs: pace.pauseMs, kind: 'settle' })
  }
  return { steps, sendStarts }
}

/**
 * Where a replay that starts at startMs of demo time picks up: after the last step due before it,
 * backed up to the start of a fill it would land inside, so a form is filled from its first
 * field; and the demo time of that place.
 */
function resumePoint(steps: Step[], startMs: number): { index: number; atMs: number } {
  let index = 0
  let atMs = 0
  while (index < steps.length && atMs + durationOf(steps[index]) < startMs) {
    atMs += durationOf(steps[index])
    index += 1
  }
  const filling = (step: Step) => ['entry', 'gate', 'clear'].includes(step.kind)
  while (index > 0 && filling(steps[index - 1])) {
    index -= 1
    atMs -= durationOf(steps[index])
  }
  return { index, atMs }
}

// How many times faster the last step plays when the visitor skips it for the end.
const RUSH = 20

/**
 * The page's backend for the demo: one recorded check replayed on a clock, served through a fetch
 * and an EventSource that demo/main.tsx installs before the real app renders.
 *
 * - One timeline starts when the backend is created, on a demo clock the visitor can pause and
 *   speed up; totalMs is its length at the recording's pace. It starts at a demo time, or at the
 *   start of a step (one send of the person, counted from 1), with the events due by then already
 *   played; the step after the last plays the last step RUSH times faster, its gestures made for
 *   the visitor and no tap marked, so the end comes at once with the screen the last step leaves.
 *   stepStarts gives each step's demo time, and step which one is playing. A stream that connects
 *   later first gets the events already played, as the server's replay does, then the rest as
 *   they play.
 * - A recorded reply is stored whole, so the timeline types it out as cumulative deltas first.
 * - Before each send of the person, showEntry fills in the form or box it came from, key by key,
 *   with the sign of a tap ahead of each tap.
 * - The checks list answers what the events played so far imply. A recorded clone's source joins
 *   it once the replay passes the clone, whole, with its own stream. A recorded folder's tracks
 *   join it once the replay has loaded them, each whole, with its own stream. A recorded earlier
 *   folder is in it from the start with its tracks, each whole, with its own stream, and the
 *   replay's last step opens it from the list.
 * - A message sent from the page is accepted and answered by nothing. Every action of the visitor,
 *   accepted or not, fires DEMO_UNAVAILABLE_EVENT, and a send one of the replay's own presses
 *   makes (the opening card's, which carries a mortgage's amount to the plan form) does not; a
 *   read the page is not known to make is refused, so a new call surfaces instead of hanging the
 *   demo.
 * - Driving, the timeline stops before each box, tap and send of the person until the visitor
 *   makes that gesture (page.awaitGesture); progress counts the gestures made of all it asks.
 * - After the turn that first marks a total as far above the cheapest, and after the turn whose
 *   shorter term lowered the recommended offer's interest, page.showEmphasis circles the figure
 *   and the timeline holds for emphasisMs.
 * - A demo that opens signed out answers that nobody is signed in until signIn, so the page
 *   shows its landing first; sends counts the replay's steps: the person's sends in the
 *   recording, and the opening of an earlier folder.
 * - finished resolves when the timeline has played its last event.
 */
export function createDemoBackend(
  recording: Recording,
  pace: Pace,
  showEntry: ShowEntry,
  start: number | { step: number } = 0,
  page: DemoPage = {
    mode: 'watch',
    awaitGesture: () => Promise.resolve(),
    showEmphasis: () => () => {},
  },
  opening: { signedIn: boolean } = { signedIn: true },
) {
  const listeners = new Set<(event: CheckEvent) => void>()
  const broadcast = (event: CheckEvent) => {
    for (const listener of listeners) listener(event)
  }

  const events = datedNow(recording.events)
  const tracks = tracksOf(recording.tracks ?? [], DEMO_CHECK_ID, STARTED_AT)
  const earlier =
    recording.earlier === undefined || recording.earlier === null
      ? null
      : {
          events: datedNow(recording.earlier.events, EARLIER_AT),
          tracks: tracksOf(recording.earlier.tracks, EARLIER_CHECK_ID, EARLIER_AT),
        }
  const earlierListed =
    earlier === null
      ? []
      : folderListed(EARLIER_CHECK_ID, EARLIER_AT, earlier.events, earlier.tracks)
  // The earlier folder's row in the checks list, which on a phone is on the list's own tab, then
  // the planned folder's, the list's first, so the replay ends on the folder it planned; then the
  // list's tab again, since opening a folder leaves a phone on the chat, away from the two rows
  // the end panel compares.
  const closing: Action[][] =
    earlier === null
      ? []
      : [
          [tabPress('side'), { press: listedTitle(earlierListed[0]), within: '.checks-list' }],
          [
            tabPress('side'),
            {
              press: listedTitle(folderListed(DEMO_CHECK_ID, STARTED_AT, events, tracks)[0]),
              within: '.checks-list .check-entry:first-child',
            },
            tabPress('side'),
          ],
        ]
  const { steps, sendStarts } = stepsOf(events, pace, page.mode, closing)
  const msAt = (index: number) =>
    steps.slice(0, index).reduce((sum, step) => sum + durationOf(step), 0)
  const sends = sendStarts.length
  let signedIn = opening.signedIn
  const isGate = (step: Step) => step.kind === 'gate'
  const gates = steps.filter(isGate).length
  const totalMs = msAt(steps.length)
  // The step after the last is the last step rushed to the end.
  const rushing = typeof start !== 'number' && start.step === sendStarts.length + 1
  // A step starts exactly where its send begins; a demo time, after the last step due before it.
  const resume =
    typeof start === 'number'
      ? resumePoint(steps, start)
      : stepStart(rushing ? sendStarts.length : start.step)
  function stepStart(step: number): { index: number; atMs: number } {
    if (step < 1 || step > sendStarts.length) throw new Error(`the replay has no step ${step}`)
    return { index: sendStarts[step - 1], atMs: msAt(sendStarts[step - 1]) }
  }
  const wait = (ms: number) => clock.wait(rushing ? ms / RUSH : ms)
  let passed = steps.slice(0, resume.index).filter(isGate).length
  // The index of the step playing, or waiting on the visitor.
  let at = resume.index
  const played = steps
    .slice(0, resume.index)
    .flatMap((step) => (step.kind === 'event' ? [step.event] : []))
  const clock = createDemoClock(resume.atMs)

  async function play() {
    let clear = () => {}
    // Driving, a circle stays until the next step asks for the visitor's gesture.
    let uncircle = () => {}
    for (const [offset, step] of steps.slice(resume.index).entries()) {
      at = resume.index + offset
      await wait(step.waitMs)
      // Rushed, a tap's sign would outlast the step and stay over the end panel.
      if (step.kind === 'entry' && !(rushing && 'points' in step.entry)) {
        const undo = showEntry(step.entry)
        // The sign on the send button comes between the last key and the send, and empties nothing.
        if (!('points' in step.entry)) clear = undo
      }
      if (step.kind === 'gate') {
        uncircle()
        uncircle = () => {}
        if (!rushing) await page.awaitGesture(step.target, passed === 0)
        passed += 1
      }
      if (step.kind === 'emphasis') {
        const remove = page.showEmphasis(step.emphasis)
        await wait(step.holdMs)
        // A circle the replay ends on stays, with nothing after it to move on to.
        if (page.mode === 'drive') uncircle = remove
        else if (at < steps.length - 1) remove()
      }
      if (step.kind === 'clear') clear()
      if (step.kind === 'delta') {
        const data = { message_id: step.messageId, text: step.text }
        broadcast({ type: 'message.delta', data, seq: null })
      }
      if (step.kind === 'event') {
        played.push(step.event)
        broadcast(step.event)
      }
    }
  }
  const finished = play()

  const source = sourceEvents(recording)

  /** The list: the replayed check, its source once the replay has passed the clone, and a
   * folder's tracks once the replay has loaded them, when the folder takes their bank's name;
   * then the earlier folder with its tracks. */
  function checks(): CheckSummary[] {
    return [...replayed(), ...earlierListed]
  }

  function replayed(): CheckSummary[] {
    const last = played.at(-1)
    const shared = recording.source?.sharedThroughSeq
    if (played.some((event) => event.type === 'mortgage_tracks.added')) {
      return folderListed(DEMO_CHECK_ID, STARTED_AT, played, tracks)
    }
    if (source === null || last === undefined || shared === undefined || seqOf(last) <= shared) {
      return [summaryOf(DEMO_CHECK_ID, STARTED_AT, played)]
    }
    return [
      summaryOf(DEMO_CHECK_ID, CLONED_AT, played),
      summaryOf(SOURCE_CHECK_ID, STARTED_AT, source),
    ]
  }

  /** A folder as its track's opening note reads it, to title its link back to the folder. */
  function folderView(folder: CheckSummary): CheckView {
    if (folder.kind !== 'folder') throw new Error(`the check ${folder.id} is no folder`)
    const { id, created_at, archived, lender } = folder
    return { id, created_at, archived, kind: 'folder', lender }
  }

  const accepted = () => new Response(null, { status: 202 })
  const routes: Record<string, () => Response> = {
    'GET /api/auth/me': () => (signedIn ? json(DEMO_USER) : json({ detail: 'Not signed in' }, 401)),
    'GET /api/account-data': () =>
      json({
        checks: checks(),
        archived_count: 0,
        market_rates: MARKET_RATES,
        mortgage_market_rates: MORTGAGE_MARKET_RATES,
        mortgage_plan_rates: MORTGAGE_PLAN_RATES,
        finances: { net_fixed_income: null, fixed_expenses: null },
      }),
    ...Object.fromEntries(
      TURN_ROUTES.map((route) => [`POST /api/checks/${DEMO_CHECK_ID}/${route}`, accepted]),
    ),
    // Only a track reads a check's view, its folder's, so a recording with no track serves none.
    ...(tracks.length > 0 && {
      [`GET /api/checks/${DEMO_CHECK_ID}`]: () => json(folderView(replayed()[0])),
    }),
    ...(earlier !== null && {
      [`GET /api/checks/${EARLIER_CHECK_ID}`]: () => json(folderView(earlierListed[0])),
    }),
  }
  // A reading confirmed, or the lender's answer on the amount, on any awaiting offer's card.
  const READING = new RegExp(`^PUT /api/checks/${DEMO_CHECK_ID}/awaiting-offers/[^/]+(/amount)?$`)

  /**
   * The page only reads on its own, so every request but a GET is the visitor's action, which no
   * server is there to carry out: the demo says so. An action it has no answer for never settles,
   * so the page shows neither a result nor a failure of its own beside the notice.
   */
  async function fetch(path: string, init?: RequestInit): Promise<Response> {
    const method = init?.method ?? 'GET'
    const key = `${method} ${path}`
    if (method !== 'GET' && !replayActs()) window.dispatchEvent(new Event(DEMO_UNAVAILABLE_EVENT))
    if (READING.test(key)) return new Response(null, { status: 204 })
    const route = routes[key]
    if (route !== undefined) return route()
    if (method === 'GET') throw new Error(`the demo serves no ${key}`)
    return new Promise<Response>(() => {})
  }

  /** The check's event stream as the page's useCheckEvents hook reads it. */
  class DemoEventSource {
    static readonly CLOSED = 2
    readyState = 1
    onerror: (() => void) | null = null
    private readonly typed = new Map<string, Listener[]>()
    private readonly forward = (event: CheckEvent) => {
      // A frame carries its event's time inside its data, as the server's does.
      const at = 'at' in event ? event.at : undefined
      const data = at === undefined ? event.data : { ...event.data, at }
      const frame = new MessageEvent(event.type, {
        data: JSON.stringify(data),
        lastEventId: event.seq === null ? '' : String(event.seq),
      })
      for (const listener of this.typed.get(event.type) ?? []) listener(frame)
    }

    constructor(url: string) {
      // The hook adds its listeners right after constructing the source, so the catch-up waits a
      // microtask for them, as a real stream's first frame arrives after its connection opens.
      // The clone's source is finished, so its stream is its whole history and nothing live.
      if (source !== null && url === `/api/checks/${SOURCE_CHECK_ID}/events`) {
        queueMicrotask(() => {
          if (this.readyState === DemoEventSource.CLOSED) return
          for (const event of source) this.forward(event)
        })
        return
      }
      // A folder's track is loaded whole in one turn of the folder's, and the earlier folder is
      // finished with its tracks, so each one's stream is its history too.
      const whole = [
        ...tracks,
        ...(earlier === null ? [] : [{ id: EARLIER_CHECK_ID, events: earlier.events }]),
        ...(earlier?.tracks ?? []),
      ].find(({ id }) => url === `/api/checks/${id}/events`)
      if (whole !== undefined) {
        queueMicrotask(() => {
          if (this.readyState === DemoEventSource.CLOSED) return
          for (const event of whole.events) this.forward(event)
        })
        return
      }
      if (url !== `/api/checks/${DEMO_CHECK_ID}/events`) {
        throw new Error(`the demo streams no ${url}`)
      }
      queueMicrotask(() => {
        if (this.readyState === DemoEventSource.CLOSED) return
        for (const event of played) this.forward(event)
        listeners.add(this.forward)
      })
    }

    addEventListener(type: string, listener: Listener) {
      this.typed.set(type, [...(this.typed.get(type) ?? []), listener])
    }

    removeEventListener(type: string, listener: Listener) {
      this.typed.set(
        type,
        (this.typed.get(type) ?? []).filter((kept) => kept !== listener),
      )
    }

    close() {
      this.readyState = DemoEventSource.CLOSED
      listeners.delete(this.forward)
    }
  }

  const progress = () => ({ done: passed, total: gates })
  const stepNow = () => ({
    current: Math.max(1, sendStarts.filter((index) => index <= at).length),
    total: sendStarts.length,
  })
  const signIn = () => {
    signedIn = true
  }
  return {
    fetch,
    EventSource: DemoEventSource,
    finished,
    clock,
    totalMs,
    progress,
    step: stepNow,
    stepStarts: sendStarts.map(msAt),
    sends,
    signIn,
  }
}
