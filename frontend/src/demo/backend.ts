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
import { answerLine, INPUT_LABEL, questionLabel } from '../check/copy.ts'
import { initialState, reduce } from '../check/events.ts'
import type { ChatEntry } from '../check/events.ts'
import { hasFinancialDetails } from '../check/FinancesPanel.tsx'
import { createDemoClock } from './clock.ts'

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
 * and how long what the person typed stays in its box before their message is sent. */
export interface Pace {
  pauseMs: number
  quietMs: number
  typingMs: number
  typedChars: number
  entryMs: number
}

/** What the person typed before sending a message, and the label of the box it went into. */
export interface Entry {
  box: string
  value: string
}

/** Shows an entry in its box; the returned call empties the box again. */
export type ShowEntry = (entry: Entry) => () => void

/** Fired on window when the visitor does something only a server could carry out. */
export const DEMO_UNAVAILABLE_EVENT = 'loan-analyzer:demo-unavailable'

const DEMO_CHECK_ID = 'demo'
// The check's POST routes the server accepts with 202, as the page posts them; the demo accepts
// each and answers nothing.
const TURN_ROUTES = [
  'messages',
  'market-sample',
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
    started: true,
    has_finances:
      latestOf(events, 'ceiling.set') !== undefined ||
      (finances !== undefined &&
        hasFinancialDetails(finances.data.finances, finances.data.payment_ceiling)),
    awaiting_offers: awaitingOf(events),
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

/**
 * What the person typed for a message, or null for a tap (a skip or a choice), which types nothing,
 * and for an answer to a card or form of its own kind (the term card, the terms card, the offer
 * form, the scenario form), whose line the page words from its boxes or a tap.
 * An answer to any other live question was typed into the question's own box, as its value alone:
 * the money box shows its own ₪. Any other message was typed into the chat box.
 */
function entryOf(text: string, live: Question | null): Entry | null {
  if (live === null) return { box: INPUT_LABEL, value: text }
  if (live.kind !== undefined) return null
  const label = questionLabel(live)
  const prefix = answerLine(label, '')
  if (!text.startsWith(prefix)) return null
  const value = text.slice(prefix.length)
  if (live.choices !== null && live.choices.includes(value)) return null
  const typed = live.field === null || live.field === 'purpose' ? value : value.replace(/ ₪$/, '')
  return { box: label, value: typed }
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

/**
 * The replay as steps: a pause before each event, the full one only when the event adds to the
 * conversation; before a message the person typed, its value in its box for a moment; before a
 * reply, the reply typed out a few characters at a time. Whether an event adds to the
 * conversation is what the page's own reducer makes of it, so the replay and the page agree.
 */
function stepsOf(recording: Recording, pace: Pace): Step[] {
  const steps: Step[] = []
  // The question a message from the person answers: the latest one asked since they last wrote.
  let live: Question | null = null
  let state = initialState
  for (const event of recording.events) {
    const next = reduce(state, event)
    let waitMs = sameEntries(state.messages, next.messages) ? pace.quietMs : pace.pauseMs
    state = next
    if (event.type === 'question.asked') live = event.data.question
    if (event.type === 'message.user') {
      const entry = entryOf(event.data.text, live)
      live = null
      if (entry !== null) {
        steps.push({ waitMs, kind: 'entry', entry }, { waitMs: pace.entryMs, kind: 'clear' })
        waitMs = 0
      }
    }
    if (event.type === 'message.assistant') {
      const { message_id: messageId, text } = event.data
      for (let end = pace.typedChars; end < text.length; end += pace.typedChars) {
        steps.push({ waitMs, kind: 'delta', messageId, text: text.slice(0, end) })
        waitMs = pace.typingMs
      }
    }
    steps.push({ waitMs, kind: 'event', event })
  }
  return steps
}

/**
 * The page's backend for the demo: one recorded check replayed on a clock, served through a fetch
 * and an EventSource that demo/main.tsx installs before the real app renders.
 *
 * - One timeline starts when the backend is created, on a demo clock the visitor can pause and
 *   speed up; totalMs is its length at the recording's pace. A stream that connects later first
 *   gets the events already played, as the server's replay does, then the rest as they play.
 * - A recorded reply is stored whole, so the timeline types it out as cumulative deltas first.
 * - Before a message the person typed, showEntry puts the typed value in its box for a moment.
 * - The checks list answers what the events played so far imply. A recorded clone's source joins
 *   it once the replay passes the clone, whole, with its own stream.
 * - A message sent from the page is accepted and answered by nothing. Every action of the visitor,
 *   accepted or not, fires DEMO_UNAVAILABLE_EVENT; a read the page is not known to make is
 *   refused, so a new call surfaces instead of hanging the demo.
 * - finished resolves when the timeline has played its last event.
 */
export function createDemoBackend(recording: Recording, pace: Pace, showEntry: ShowEntry) {
  const played: StoredEvent[] = []
  const listeners = new Set<(event: CheckEvent) => void>()
  const broadcast = (event: CheckEvent) => {
    for (const listener of listeners) listener(event)
  }

  const clock = createDemoClock()
  const steps = stepsOf(recording, pace)
  const totalMs = steps.reduce((sum, step) => sum + step.waitMs, 0)

  async function play() {
    let clear = () => {}
    for (const step of steps) {
      await clock.wait(step.waitMs)
      if (step.kind === 'entry') clear = showEntry(step.entry)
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
    'GET /api/account-data': () => json({ checks: checks(), market_rates: MARKET_RATES }),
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
