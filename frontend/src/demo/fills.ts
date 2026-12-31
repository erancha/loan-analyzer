/**
 * What the person did on the page before each send of a recorded check, worked out from the events
 * the send stored: fillOf names the boxes typed, the choices ticked and the buttons pressed, in
 * order, for the opening card, the offer form, the term card, an awaiting offer's card, the card of
 * a reported loan, a question's own box, a chip and the chat box, and for a mortgage folder made
 * from the opening card and planned on its form; fillsOf gives a whole recording's, a send after a
 * send.
 */
import type {
  AwaitingOffer,
  MortgagePlanned,
  OptionSaved,
  Question,
  Track,
} from '../api/types.ts'
import {
  ANSWER,
  answerLine,
  CEILING_LABEL,
  cloneLine,
  CONTINUE,
  FOLDER_PLAN_LINK,
  INPUT_LABEL,
  MORTGAGE_PLAN_FORM,
  MORTGAGE_PURPOSE,
  OFFER_ADD_TRACK,
  OFFER_LENDER_LABEL,
  OFFER_MONTHS_LABEL,
  OFFER_SAMPLE,
  type OfferKind,
  offerKindBox,
  offerRateBox,
  OPENING_AMOUNT_LABEL,
  OPENING_GOAL_LABEL,
  OPENING_TYPE_CHOICES,
  REGULAR_TYPE,
  questionLabel,
  STAY_CHOICE,
  TAKEN_START_QUESTION,
  TERM_BOX_LABEL,
} from '../check/copy.ts'
import { initialState, reduce } from '../check/events.ts'
import { isoDay } from '../check/taken.ts'
import type { CheckState } from '../check/events.ts'
import { awaitingLink, TABS } from '../shell/copy.ts'
import { formatDate } from '../money.ts'
import type { Action, Sends, StoredEvent } from './backend.ts'

/** When the replay started, which dates what the recording holds no time for. */
export const STARTED_AT = new Date().toISOString()

// The events whose time the page reads, to date the note each one leaves in a folder's
// conversation or a track's.
const DATED = ['mortgage.folder', 'mortgage_tracks.added', 'track.loaded']

/** A recording's events, those of DATED given a time, the replay's start unless another is
 * named, since a recording holds none; a loan the recording's person took starts on the 10th
 * that follows that day. */
export function datedNow(events: StoredEvent[], at = STARTED_AT): StoredEvent[] {
  return startedOn(events, at).map((event) =>
    DATED.includes(event.type) ? { ...event, at } : event,
  )
}

/**
 * The events with a recorded taken loan starting on the 10th that follows the day of at, the
 * next month's on a 10th itself, in the report, its confirmation and every line that states the
 * day; a month a line names as MM/YYYY, as the reply about prime moving names each move's, moves
 * by as many months as the start did. The page counts a taken loan's payments from the day it starts to today, so a loan that
 * started by the day of the recording would stand further along at every later replay than the
 * recorded reply says; one that starts after the replay's day has the whole term left at each.
 */
const TAKEN_START_DAY = 10

function startedOn(events: StoredEvent[], at: string): StoredEvent[] {
  const confirmed = events.find((event) => event.type === 'taken.confirmed')
  if (confirmed === undefined) return events
  const recorded = confirmed.data.started_on
  const moment = new Date(at)
  const day = isoDay(
    new Date(
      moment.getFullYear(),
      moment.getMonth() + (moment.getDate() < TAKEN_START_DAY ? 0 : 1),
      TAKEN_START_DAY,
    ),
  )
  const later = monthIndex(day) - monthIndex(recorded)
  const restated = (text: string) =>
    text
      .replaceAll(formatDate(recorded), formatDate(day))
      .replace(/\b(\d{2})\/(\d{4})\b/g, (_, month: string, year: string) => {
        const index = Number(year) * 12 + Number(month) - 1 + later
        return `${String((index % 12) + 1).padStart(2, '0')}/${Math.floor(index / 12)}`
      })
  return events.map((event): StoredEvent => {
    if (event.type === 'taken.confirmed') {
      return { ...event, data: { ...event.data, started_on: day } }
    }
    if (event.type === 'taken.proposed' && event.data.started_on === recorded) {
      return { ...event, data: { ...event.data, started_on: day } }
    }
    if (event.type === 'message.user') {
      return { ...event, data: { text: restated(event.data.text) } }
    }
    if (event.type === 'message.assistant') {
      return { ...event, data: { ...event.data, text: restated(event.data.text) } }
    }
    return event
  })
}

/** A day's month, counted from year 0, to tell how many months one day's is after another's. */
function monthIndex(isoDay: string): number {
  return Number(isoDay.slice(0, 4)) * 12 + Number(isoDay.slice(5, 7))
}

/** What a chat message's send presses: the form around the chat box. */
export const CHAT_SENDS = '.chat-input'

/**
 * What the person does on the page before one send, in order, whether the last box empties once
 * it is sent, as the chat box and a question's own box do (a card or form closes instead), and
 * where the button that sent it is.
 */
export interface Fill {
  entries: Action[]
  emptied: boolean
  // The button that sent it; null when the recording does not tell which of a card's buttons
  // the person pressed, or when the last entry presses it.
  sent: Sends | null
}

/**
 * What the person typed for a message, or null for a tap (a skip or a choice), which types nothing,
 * and for an answer to a card or form of its own kind, which the fills below cover. An answer to
 * any other live question was typed into the question's own box, as its value alone: the money
 * box shows its own ₪. Any other message was typed into the chat box: one with no question to
 * answer, one written while the term card waits, and one that answers the update-or-clone
 * question other than by its buttons.
 */
function typedEntry(text: string, live: Question | null): Action | null {
  if (live === null || live.kind === 'term') return { box: INPUT_LABEL, value: text }
  if (live.kind !== undefined) return null
  // The question whether to update the check or clone it has buttons and no box: an answer that
  // is neither button's line was typed into the chat box.
  if (live.offer_clone === true) {
    const tapped = text === STAY_CHOICE || text.startsWith(cloneLine(''))
    return tapped ? null : { box: INPUT_LABEL, value: text }
  }
  const label = questionLabel(live)
  const prefix = answerLine(label, '')
  if (!text.startsWith(prefix)) return null
  const value = text.slice(prefix.length)
  if (live.choices !== null && live.choices.includes(value)) return null
  const typed = live.field === null || live.field === 'purpose' ? value : value.replace(/ ₪$/, '')
  return { box: label, value: typed }
}

/** A saved track as the offer form's row holds it: its kind and the percentage typed. */
function rowOf(track: Track): { kind: OfferKind; rate: string; linked: boolean } {
  if (track.rate_kind === 'fixed') {
    if (track.annual_rate === null) throw new Error('a fixed track is saved with its rate')
    return { kind: 'fixed', rate: String(track.annual_rate), linked: track.cpi_linked }
  }
  if (track.prime_spread === null) throw new Error('a prime track is saved with its margin')
  const margin = String(track.prime_spread)
  return margin.startsWith('-')
    ? { kind: 'prime_minus', rate: margin.slice(1), linked: false }
    : { kind: 'prime_plus', rate: margin, linked: false }
}

/** The offer form filled as the person filled it for the options its answer saved, one per
 * track: the lender, each track's kind, rate and linkage, a row added for each after the first,
 * and the longest period. */
function offerFormEntries(saved: OptionSaved[]): Action[] {
  const [first] = saved
  if (first === undefined) throw new Error('an offer form answer saves its tracks as options')
  if (first.lender === null || first.max_term_months === null) {
    throw new Error('an offer from the form is saved with its lender and longest period')
  }
  const entries: Action[] = [{ box: OFFER_LENDER_LABEL, value: first.lender }]
  saved.forEach((option, index) => {
    const row = rowOf(option.loan.tracks[0])
    if (index > 0) entries.push({ press: OFFER_ADD_TRACK, within: '.offer-form' })
    entries.push(
      { choose: offerKindBox(index + 1), value: row.kind },
      { box: offerRateBox(index + 1), value: row.rate },
    )
    if (row.linked) entries.push({ tick: 0, within: '.offer-track' })
  })
  entries.push({ box: OFFER_MONTHS_LABEL, value: String(first.max_term_months) })
  return entries
}

/** The offer an answer on a card settles or drops, which waits on that card until then. */
function awaitingOf(state: CheckState, id: string): AwaitingOffer {
  const offer = state.awaiting.get(id)
  if (offer === undefined) throw new Error(`offer ${id} is answered while it waits on no card`)
  return offer
}

/**
 * How the person reaches an awaiting offer's card. A card the conversation ends with is in view
 * already. Any other is reached as the card's own note tells them to: the checks list (its own
 * tab on a phone); the yellow count beside the check, which opens the list of offers awaiting
 * their lenders unless an earlier answer left it open; and the offer's link in that list, which
 * brings its card into view.
 */
function openAwaitingEntries(state: CheckState, offer: AwaitingOffer): Action[] {
  if (state.messages.at(-1)?.id === `r-${offer.awaiting_id}`) return []
  const side = TABS.find((tab) => tab.pane === 'side')
  if (side === undefined) throw new Error('the tab bar has no checks list tab')
  return [
    { press: side.label, within: '.tab-bar' },
    { expand: String(state.awaiting.size), within: '.checks-list' },
    { press: awaitingLink(offer.lender, offer.monthly_payment), within: '.check-awaiting-list' },
  ]
}

/**
 * A folder's plan form filled as the person filled it for the plan its turn stored. The person
 * opens the form from the folder's note and goes on step by step, each closed by its button: the
 * amount; the largest monthly payment, or the term when the plan was given one; and a bank's
 * offer, ticked open, with the bank's name and a rate per track. The part at prime is left as the
 * form opens it, since the plan's event does not hold it.
 */
function planFormEntries(planned: MortgagePlanned): Action[] {
  const next: Action = { press: CONTINUE, within: '.plan-form' }
  const entries: Action[] = [
    { press: FOLDER_PLAN_LINK, within: '.folder-note' },
    { box: MORTGAGE_PLAN_FORM.amount, value: planned.amount },
    next,
  ]
  if (planned.payment_ceiling !== null) {
    entries.push({ box: CEILING_LABEL, value: planned.payment_ceiling })
  } else {
    entries.push(
      { tick: 1, within: '.plan-form .calculate-by' },
      { box: TERM_BOX_LABEL, value: String(planned.term_months) },
    )
  }
  entries.push(next)
  if (planned.offer !== undefined) {
    const { lender, fixed_rate, prime_margin, linked_rate } = planned.offer
    entries.push(
      { tick: 0, within: '.plan-offer-toggle' },
      { box: MORTGAGE_PLAN_FORM.offer.lender, value: lender },
      { box: MORTGAGE_PLAN_FORM.offer.fixed, value: fixed_rate },
      { box: MORTGAGE_PLAN_FORM.offer.primeMargin, value: prime_margin },
      { box: MORTGAGE_PLAN_FORM.offer.linked, value: linked_rate },
    )
  }
  return entries
}

/**
 * What the person filled in before one send: batch is what the recording holds from the send's
 * first event up to the turn it starts, turn what the recording holds of that turn, state the
 * check before the send, live the question it may answer.
 * Null for a send that fills nothing: a tap, a chip. An answer on an awaiting offer's card first
 * brings the card into view from the checks list.
 */
export function fillOf(
  batch: StoredEvent[],
  turn: StoredEvent[],
  state: CheckState,
  live: Question | null,
): Fill | null {
  const [first] = batch
  if (first.type === 'mortgage.folder') {
    const goal: Action = {
      tick: OPENING_TYPE_CHOICES.indexOf(MORTGAGE_PURPOSE),
      within: '.opening-card',
    }
    return { entries: [goal], emptied: false, sent: { sends: '.opening-card' } }
  }
  const planned = turn.find((event) => event.type === 'mortgage.planned')
  if (planned !== undefined) {
    return {
      entries: planFormEntries(planned.data),
      emptied: false,
      sent: { sends: '.plan-form' },
    }
  }
  if (first.type === 'loan.set' && state.messages.length === 0) {
    const { purpose, amount } = first.data
    const entries: Action[] = [
      { tick: OPENING_TYPE_CHOICES.indexOf(REGULAR_TYPE), within: '.opening-card' },
      { box: OPENING_AMOUNT_LABEL, value: amount },
    ]
    if (purpose !== null) entries.push({ box: OPENING_GOAL_LABEL, value: purpose })
    return { entries, emptied: false, sent: { sends: '.opening-card' } }
  }
  const settled = batch.find((event) => event.type === 'offer.settled')
  if (settled !== undefined) {
    const id = settled.data.awaiting_id
    const offer = awaitingOf(state, id)
    const entries = openAwaitingEntries(state, offer)
    const reading = offer.readings.findIndex((choice) => choice.kind === settled.data.kind)
    // An identified offer's card has no choices, and a reading it never offered has none to tick.
    if (!offer.identified && reading !== -1) {
      entries.push({ tick: reading, within: `#awaiting-${id}` })
    }
    return { entries, emptied: false, sent: { sends: `#awaiting-${id}` } }
  }
  const dropped = batch.find((event) => event.type === 'offer.dropped')
  // A grace period that reaches the term drops an offer with no answer of the person's on a card.
  if (dropped !== undefined && dropped.data.grace_months === undefined) {
    const offer = awaitingOf(state, dropped.data.awaiting_id)
    return { entries: openAwaitingEntries(state, offer), emptied: false, sent: null }
  }
  const taken = batch.find((event) => event.type === 'taken.confirmed')
  if (taken !== undefined) {
    const card = state.messages.findLast((entry) => entry.role === 'taken')
    if (card === undefined) throw new Error('a loan is confirmed on the card that reported it')
    // The card opens with the day the person stated with the report, when they stated one.
    const { started_on } = taken.data
    const entries: Action[] =
      card.taken.started_on === started_on ? [] : [{ box: TAKEN_START_QUESTION, value: started_on }]
    return { entries, emptied: false, sent: { sends: '.taken-card' } }
  }
  const message = batch.find((event) => event.type === 'message.user')
  if (message === undefined) return null
  if (live?.kind === 'offer') {
    const saved = batch.flatMap((event) => (event.type === 'option.saved' ? [event.data] : []))
    // The form's other buttons (no offer yet, cancel) save nothing.
    if (saved.length === 0) return null
    return { entries: offerFormEntries(saved), emptied: false, sent: { sends: '.offer-form' } }
  }
  const { text } = message.data
  if (live === null && text === OFFER_SAMPLE.text) {
    const sent = { sends: '.chat-samples', button: OFFER_SAMPLE.label }
    return { entries: [], emptied: false, sent }
  }
  if (live?.kind === 'term') {
    const card = { emptied: false, sent: { sends: '.term-form' } }
    const prefix = answerLine(CEILING_LABEL, '')
    if (text.startsWith(prefix)) {
      const ceiling = text.slice(prefix.length).replace(/[^\d.]/g, '')
      return { entries: [{ box: CEILING_LABEL, value: ceiling }], ...card }
    }
    // The term the card offers, confirmed as it stands: the card's button alone.
    if (text.startsWith(answerLine(ANSWER, ''))) return { entries: [], ...card }
  }
  const entry = typedEntry(text, live)
  if (entry === null) return null
  const sends = 'box' in entry && entry.box === INPUT_LABEL ? CHAT_SENDS : '.bubble-question'
  return { entries: [entry], emptied: true, sent: { sends } }
}

/** Whether the next event the recording holds is the person's next send: a turn has ended, or
 * the check became a mortgage folder, which starts no turn. */
export function endsSend(event: StoredEvent): boolean {
  return (
    event.type === 'mortgage.folder' ||
    (event.type === 'turn.status' && event.data.status === 'idle')
  )
}

function startsTurn(event: StoredEvent): boolean {
  return event.type === 'turn.status' && event.data.status === 'running'
}

/** What one send of the person holds: the events from index up to the next turn's start, or
 * through the event that ends the send where no turn starts. */
function batchAt(events: StoredEvent[], index: number): StoredEvent[] {
  if (endsSend(events[index])) return [events[index]]
  const end = events.findIndex((event, at) => at > index && startsTurn(event))
  return events.slice(index, end === -1 ? undefined : end)
}

/** The turn a send at index starts: the events from its start through its end; none for a send
 * that starts no turn. */
function turnAt(events: StoredEvent[], index: number): StoredEvent[] {
  if (endsSend(events[index])) return []
  const start = events.findIndex((event, at) => at > index && startsTurn(event))
  if (start === -1) return []
  const end = events.findIndex((event, at) => at > start && endsSend(event))
  return events.slice(start, end === -1 ? undefined : end + 1)
}

/**
 * A recorded check's fills, one per send of the person in order: a send is what the recording
 * holds between one turn's end and the next turn's start, and the first one opens the check; a
 * send that makes the check a mortgage folder starts no turn, and the next send follows it.
 */
export function fillsOf(recorded: StoredEvent[]): (Fill | null)[] {
  const events = datedNow(recorded)
  const fills: (Fill | null)[] = []
  // The question a message from the person answers: the latest one asked since they last wrote.
  let live: Question | null = null
  let state = initialState
  let sending = true
  events.forEach((event, index) => {
    if (sending) {
      fills.push(fillOf(batchAt(events, index), turnAt(events, index), state, live))
    }
    state = reduce(state, event)
    if (event.type === 'question.asked') live = event.data.question
    if (event.type === 'message.user') live = null
    sending = endsSend(event)
  })
  return fills
}
