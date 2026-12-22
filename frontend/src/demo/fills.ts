/**
 * What the person did on the page before each send of a recorded check, worked out from the
 * events the send stored: fillOf names the boxes typed, the choices ticked and the buttons
 * pressed, in order, for the opening card, the offer form, the term card, an awaiting offer's
 * card, a question's own box, a chip and the chat box; fillsOf gives a whole recording's, a
 * send after a send.
 */
import type { AwaitingOffer, OptionSaved, Question, Track } from '../api/types.ts'
import {
  ANSWER,
  answerLine,
  CEILING_LABEL,
  cloneLine,
  INPUT_LABEL,
  OFFER_ADD_TRACK,
  OFFER_LENDER_LABEL,
  OFFER_MONTHS_LABEL,
  OFFER_SAMPLE,
  OPENING_MODE,
  type OfferKind,
  offerKindBox,
  offerRateBox,
  PURPOSE_CHOICES,
  questionLabel,
  STAY_CHOICE,
} from '../check/copy.ts'
import { initialState, reduce } from '../check/events.ts'
import type { CheckState } from '../check/events.ts'
import { awaitingLink, TABS } from '../shell/copy.ts'
import type { Action, Sends, StoredEvent } from './backend.ts'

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
  // the person pressed.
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
 * What the person filled in before one send: batch is what the recording holds from the send's
 * first event up to the turn it starts, state the check before it, live the question it may
 * answer. Null for a send that fills nothing: a tap, a chip. An answer on an awaiting offer's card
 * first brings the card into view from the checks list.
 */
export function fillOf(
  batch: StoredEvent[],
  state: CheckState,
  live: Question | null,
): Fill | null {
  const [first] = batch
  if (first.type === 'loan.set' && state.messages.length === 0) {
    const { purpose, amount } = first.data
    if (purpose === null) throw new Error('the opening card sends a loan with its goal')
    const entries: Action[] = [
      { tick: PURPOSE_CHOICES.indexOf(purpose), within: '.opening-card' },
      { box: OPENING_MODE.loan, value: amount },
    ]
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
  if (dropped !== undefined) {
    const offer = awaitingOf(state, dropped.data.awaiting_id)
    return { entries: openAwaitingEntries(state, offer), emptied: false, sent: null }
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

/** The events from index up to the next turn's start: what one send of the person holds. */
function batchAt(events: StoredEvent[], index: number): StoredEvent[] {
  const end = events.findIndex(
    (event, at) => at > index && event.type === 'turn.status' && event.data.status === 'running',
  )
  return events.slice(index, end === -1 ? undefined : end)
}

/**
 * A recorded check's fills, one per send of the person in order: a send is what the recording
 * holds between one turn's end and the next turn's start, and the first one opens the check.
 */
export function fillsOf(events: StoredEvent[]): (Fill | null)[] {
  const fills: (Fill | null)[] = []
  // The question a message from the person answers: the latest one asked since they last wrote.
  let live: Question | null = null
  let state = initialState
  let sending = true
  events.forEach((event, index) => {
    if (sending) fills.push(fillOf(batchAt(events, index), state, live))
    state = reduce(state, event)
    if (event.type === 'question.asked') live = event.data.question
    if (event.type === 'message.user') live = null
    sending = event.type === 'turn.status' && event.data.status === 'idle'
  })
  return fills
}
