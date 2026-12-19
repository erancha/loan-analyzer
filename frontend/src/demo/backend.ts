import type {
  AwaitingSummary,
  CheckEvent,
  MarketRates,
  CheckSummary,
  Question,
  RecommendationPresented,
  User,
} from '../api/types.ts'
import { comparesOptions } from '../check/card.ts'
import { REPLY_HEADINGS } from '../check/copy.ts'
import { initialState, reduce } from '../check/events.ts'
import type { ChatEntry } from '../check/events.ts'
import { hasFinancialDetails } from '../check/FinancesPanel.tsx'
import { createDemoClock } from './clock.ts'
import { type Fill, fillOf } from './fills.ts'

/**
 * Every event the server stores for a check; deltas and retractions are live only, so a recording
 * has none.
 */
export type StoredEvent = Exclude<CheckEvent, { type: 'message.delta' | 'message.retracted' }>

/**
 * One check's stored events in seq order, as sql-helper.sh --demo-check writes them. A recorded
 * clone names its source: the source's events are the clone's copied ones, up to and including
 * the event at sharedThroughSeq, followed by the note that it was cloned.
 */
export interface Recording {
  events: StoredEvent[]
  source: { sharedThroughSeq: number } | null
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
  /** Before each box, choice or button after the first of one send. */
  fieldMs: number
  /** From the last key or choice to the send. */
  entryMs: number
  sendMs: number
  /** From the sign of a tap to the tap itself, so the eye is there when it lands. */
  tapMs: number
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

/** The button that sends the form in the latest element matching the selector. */
export interface Sends {
  sends: string
}

/**
 * What the replay shows on the page: an action of the person, or, a moment ahead of one, the sign
 * of a tap on the control it is about to press, or on the button that sends a form, which the
 * replay never presses: it plays what the send brought.
 */
export type Entry = Action | { points: Exclude<Action, { box: string }> | Sends }

/** Does an entry on the page; the returned call empties a typed box again. */
export type ShowEntry = (entry: Entry) => () => void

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
  'term-confirmation',
  'term-ceiling',
  'unanswered',
]
const SOURCE_CHECK_ID = 'demo-source'
/** The bank average the recording was priced with. */
const MARKET_RATES: MarketRates = {
  average: '7.9',
  above_from: '8.15',
  fixed_example: '7.5',
  prime_margin_example: '1.5',
}
const DEMO_USER: User = { id: 'demo', email: 'demo@example.com', name: 'הדגמה', messages: null }
// The checks list's created_at, which the list shows; the replay starts the check now, and a clone
// is listed a moment after its source, so the list puts it first, as it does the newest check.
const STARTED_AT = new Date().toISOString()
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

/** A check as the checks list shows it, from the events it holds so far. */
function summaryOf(id: string, createdAt: string, events: StoredEvent[]): CheckSummary {
  const recommendation = latestOf(events, 'recommendation.presented')
  const loan = latestOf(events, 'loan.set')
  const term = latestOf(events, 'term.set')
  const finances = latestOf(events, 'finances.updated')
  return {
    id,
    created_at: createdAt,
    loan: loan === undefined ? null : loan.data,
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
    recommends_examples_only: recommendation !== undefined && examplesOnly(recommendation.data),
    compares_options:
      recommendation !== undefined && comparesOptions(events.reduce(reduce, initialState)),
    term_months: term === undefined ? null : term.data.term_months,
    archived: false,
    // The recording holds no times, so a started check dates its messages by its creation.
    messages: events.some((event) => event.type === 'message.user')
      ? { first_at: createdAt, last_at: createdAt }
      : null,
    has_finances:
      latestOf(events, 'ceiling.set') !== undefined ||
      (finances !== undefined &&
        hasFinancialDetails(finances.data.finances, finances.data.payment_ceiling)),
    awaiting_offers: awaitingOf(events),
    folder: events.some((event) => event.type === 'mortgage.folder'),
    folder_lender: null,
    folder_id: null,
    track: null,
  }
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
  | { kind: 'clear' }
  | { kind: 'delta'; messageId: string; text: string }
  | { kind: 'event'; event: StoredEvent }
)

/** Whether two message lists hold the same entries, which a reducer may copy without change. */
function sameEntries(before: ChatEntry[], after: ChatEntry[]): boolean {
  return before.length === after.length && before.every((entry, index) => entry === after[index])
}

/** The events from index up to the next turn's start: what one send of the person holds. */
function batchAt(events: StoredEvent[], index: number): StoredEvent[] {
  const end = events.findIndex(
    (event, at) => at > index && event.type === 'turn.status' && event.data.status === 'running',
  )
  return events.slice(index, end === -1 ? undefined : end)
}

/** A fill as steps: each box typed key by key, each tap after its sign, a pause before each field
 * after the first. */
function fillSteps(fill: Fill, firstWaitMs: number, pace: Pace): Step[] {
  const steps: Step[] = []
  let waitMs = firstWaitMs
  for (const entry of fill.entries) {
    if ('box' in entry) {
      const keys = [...entry.value]
      keys.forEach((_key, at) => {
        const value = keys.slice(0, at + 1).join('')
        steps.push({ waitMs, kind: 'entry', entry: { box: entry.box, value } })
        waitMs = pace.keyMs
      })
    } else {
      steps.push({ waitMs, kind: 'entry', entry: { points: entry } })
      steps.push({ waitMs: pace.tapMs, kind: 'entry', entry })
    }
    waitMs = pace.fieldMs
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
 * of it, so the replay and the page agree.
 */
function stepsOf(recording: Recording, pace: Pace): Step[] {
  const steps: Step[] = []
  // The question a message from the person answers: the latest one asked since they last wrote.
  let live: Question | null = null
  let state = initialState
  // Whether the next event is the first the person sends since the last turn ended.
  let sending = true
  recording.events.forEach((event, index) => {
    const next = reduce(state, event)
    let waitMs = sameEntries(state.messages, next.messages) ? pace.quietMs : pace.pauseMs
    if (sending) {
      const fill = fillOf(batchAt(recording.events, index), state, live)
      if (fill === null) {
        waitMs += pace.sendMs
      } else {
        // The empty form shows for the full pause before the person starts on it.
        steps.push(...fillSteps(fill, pace.pauseMs, pace))
        waitMs = pace.entryMs
        if (fill.sent !== null) {
          steps.push({ waitMs, kind: 'entry', entry: { points: { sends: fill.sent } } })
          waitMs = pace.tapMs
        }
        if (fill.emptied) {
          steps.push({ waitMs, kind: 'clear' })
          waitMs = 0
        }
      }
    }
    state = next
    if (event.type === 'question.asked') live = event.data.question
    if (event.type === 'message.user') live = null
    sending = event.type === 'turn.status' && event.data.status === 'idle'
    if (event.type === 'message.assistant') {
      const { message_id: messageId, text } = event.data
      for (let end = pace.typedChars; end < text.length; end += pace.typedChars) {
        steps.push({ waitMs, kind: 'delta', messageId, text: text.slice(0, end) })
        waitMs = pace.typingMs
      }
    }
    steps.push({ waitMs, kind: 'event', event })
  })
  // The replay ends where a person would look next: the recommended offer, opened from the
  // heading of the reply that names it, which on a phone switches to the recommendation's tab.
  if (state.recommendation !== null) {
    const heading = REPLY_HEADINGS[comparesOptions(state) ? 0 : 1]
    const entry = { press: heading, within: '.chat-log' }
    steps.push({ waitMs: pace.pauseMs, kind: 'entry', entry: { points: entry } })
    steps.push({ waitMs: pace.tapMs, kind: 'entry', entry })
  }
  return steps
}

/**
 * Where a replay that starts at startMs of demo time picks up: after the last step due before it,
 * backed up to the start of a fill it would land inside, so a form is filled from its first
 * field; and the demo time of that place.
 */
function resumePoint(steps: Step[], startMs: number): { index: number; atMs: number } {
  let index = 0
  let atMs = 0
  while (index < steps.length && atMs + steps[index].waitMs < startMs) {
    atMs += steps[index].waitMs
    index += 1
  }
  while (index > 0 && (steps[index - 1].kind === 'entry' || steps[index - 1].kind === 'clear')) {
    index -= 1
    atMs -= steps[index].waitMs
  }
  return { index, atMs }
}

/**
 * The page's backend for the demo: one recorded check replayed on a clock, served through a fetch
 * and an EventSource that demo/main.tsx installs before the real app renders.
 *
 * - One timeline starts when the backend is created, on a demo clock the visitor can pause and
 *   speed up; totalMs is its length at the recording's pace. It starts at startMs of demo time,
 *   with the events due by then already played. A stream that connects later first gets the
 *   events already played, as the server's replay does, then the rest as they play.
 * - A recorded reply is stored whole, so the timeline types it out as cumulative deltas first.
 * - Before each send of the person, showEntry fills in the form or box it came from, key by key,
 *   with the sign of a tap ahead of each tap.
 * - The checks list answers what the events played so far imply. A recorded clone's source joins
 *   it once the replay passes the clone, whole, with its own stream.
 * - A message sent from the page is accepted and answered by nothing. Every action of the visitor,
 *   accepted or not, fires DEMO_UNAVAILABLE_EVENT; a read the page is not known to make is
 *   refused, so a new call surfaces instead of hanging the demo.
 * - finished resolves when the timeline has played its last event.
 */
export function createDemoBackend(
  recording: Recording,
  pace: Pace,
  showEntry: ShowEntry,
  startMs = 0,
) {
  const listeners = new Set<(event: CheckEvent) => void>()
  const broadcast = (event: CheckEvent) => {
    for (const listener of listeners) listener(event)
  }

  const steps = stepsOf(recording, pace)
  const totalMs = steps.reduce((sum, step) => sum + step.waitMs, 0)
  const resume = resumePoint(steps, startMs)
  const played = steps
    .slice(0, resume.index)
    .flatMap((step) => (step.kind === 'event' ? [step.event] : []))
  const clock = createDemoClock(resume.atMs)

  async function play() {
    let clear = () => {}
    for (const step of steps.slice(resume.index)) {
      await clock.wait(step.waitMs)
      if (step.kind === 'entry') {
        const undo = showEntry(step.entry)
        // The sign on the send button comes between the last key and the send, and empties nothing.
        if (!('points' in step.entry)) clear = undo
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

  /** The list: the replayed check, and its source once the replay has passed the clone. */
  function checks(): CheckSummary[] {
    const last = played.at(-1)
    const shared = recording.source?.sharedThroughSeq
    if (source === null || last === undefined || shared === undefined || seqOf(last) <= shared) {
      return [summaryOf(DEMO_CHECK_ID, STARTED_AT, played)]
    }
    return [
      summaryOf(DEMO_CHECK_ID, CLONED_AT, played),
      summaryOf(SOURCE_CHECK_ID, STARTED_AT, source),
    ]
  }

  const accepted = () => new Response(null, { status: 202 })
  const routes: Record<string, () => Response> = {
    'GET /api/auth/me': () => json(DEMO_USER),
    'GET /api/account-data': () =>
      json({
        checks: checks(),
        archived_count: 0,
        market_rates: MARKET_RATES,
        // The demo's check is a consumer loan's, so a mortgage's rates are never read.
        mortgage_market_rates: MARKET_RATES,
      }),
    ...Object.fromEntries(
      TURN_ROUTES.map((route) => [`POST /api/checks/${DEMO_CHECK_ID}/${route}`, accepted]),
    ),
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
    if (method !== 'GET') window.dispatchEvent(new Event(DEMO_UNAVAILABLE_EVENT))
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
      const frame = new MessageEvent(event.type, {
        data: JSON.stringify(event.data),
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

  return { fetch, EventSource: DemoEventSource, finished, clock, totalMs }
}
