import { type FormEvent, useEffect, useState } from 'react'
import type {
  FormMethod,
  FormOffer,
  MarketRates,
  OfferTrackDraft,
  Part,
  Question,
  RollingPlan,
} from '../api/types.ts'
import {
  CONTINUE,
  FOR_PART,
  FORM_METHODS,
  OFFER_ADD_TRACK,
  OFFER_AMOUNT_LABEL,
  offerAmountText,
  OFFER_EXAMPLE,
  OFFER_FIX_ABOVE,
  FORM_INTRO_LEAD,
  OFFER_IN_WORDS_LINK,
  OFFER_KIND_LABEL,
  OFFER_LENDER_LABEL,
  OFFER_LENDER_MISSING,
  OFFER_LINKED,
  OFFER_MAX_RATE,
  OFFER_MAX_TRACKS,
  OFFER_METHOD_CHOICE,
  OFFER_METHOD_LABEL,
  offerMonthsInvalid,
  OFFER_MONTHS_LABEL,
  OFFER_REMOVE_TRACK,
  OFFER_TRACK_REPEATED,
  type OfferKind,
  type OfferTrack,
  type TermRange,
  offerDraft,
  OFFER_GRACE_LABEL,
  OFFER_GRACE_INVALID,
  offerGracePastTerm,
  OFFER_GRACE_NONE,
  offerKindBox,
  offerLine,
  offerRateBox,
  offerRateInvalid,
  questionText,
  NO_OFFER_YET,
  OFFER_CANCEL,
} from './copy.ts'
import { ChoiceBox } from './ChoiceBox.tsx'
import { withValues } from './emphasis.tsx'
import type { QuestionEntry } from './events.ts'
import type { Answer } from './QuestionBubble.tsx'
import { PARTS } from './part.ts'
import { rejectionText } from './rejection.ts'

/** A track row as typed: the percentage is free text until the form is sent. */
interface Row {
  /** Stable across added and removed rows, so each row keeps its boxes. */
  key: number
  kind: OfferKind
  rate: string
  /** Only a fixed-interest track can be linked to the index; false on a prime row. */
  linked: boolean
}

const EMPTY_ROW = { kind: 'prime_plus', rate: '', linked: false } as const

/**
 * A track the person already described, as a row: a margin under prime shows unsigned, and a
 * prime track is never linked to the index, whatever was passed.
 */
function rowOf(track: OfferTrackDraft): Omit<Row, 'key'> {
  const rate = track.rate ?? ''
  if (track.rate_kind === 'fixed') return { kind: 'fixed', rate, linked: track.cpi_linked }
  return rate.startsWith('-')
    ? { kind: 'prime_minus', rate: rate.slice(1), linked: false }
    : { kind: 'prime_plus', rate, linked: false }
}

/** A row as the server takes a track: a prime minus row is a negative margin over prime. */
function trackOf(track: OfferTrack): FormOffer['tracks'][number] {
  if (track.kind === 'fixed') {
    return { rate_kind: 'fixed', rate: track.rate, cpi_linked: track.linked }
  }
  const rate = track.kind === 'prime_minus' ? `-${track.rate}` : track.rate
  return { rate_kind: 'prime', rate, cpi_linked: false }
}

/**
 * The percentage in a box, "3,5 %" read as "3.5" and a stray separator at either end dropped, as a
 * phone's keyboard leaves one; null when it is no percent the engine prices for the row's kind.
 */
export function typedRate(kind: OfferKind, text: string): string | null {
  const rate = text
    .replace(/[\s%]/g, '')
    .replace(',', '.')
    .replace(/^[.,]+|[.,]+$/g, '')
  return /^\d+(\.\d+)?$/.test(rate) && Number(rate) <= OFFER_MAX_RATE[kind] ? rate : null
}

/**
 * A prime row's box as typed: "-0.5", as offers write a margin under prime, sets the row to prime
 * minus and keeps the box unsigned. A fixed rate keeps its sign, which typedRate refuses.
 */
function typedRow(kind: OfferKind, text: string): Partial<Row> {
  const unsigned = text.replace(/^\s*[-−]/, '')
  return kind === 'fixed' || unsigned === text
    ? { rate: text }
    : { kind: 'prime_minus', rate: unsigned }
}

/**
 * Whether a row offers the same track as an earlier one: the same kind, percentage and linkage,
 * "1.2" and "1.20" being one percentage. A lender's tracks are alternatives, so a repeat adds none.
 */
function repeatsAnEarlierRow(rows: Row[], rates: (string | null)[], index: number): boolean {
  const rate = rates[index]
  if (rate === null) return false
  return rows
    .slice(0, index)
    .some(
      (earlier, at) =>
        earlier.kind === rows[index].kind &&
        earlier.linked === rows[index].linked &&
        rates[at] !== null &&
        Number(rates[at]) === Number(rate),
    )
}

/** The whole number of months in a box; null when it is none an offer can allow. */
function typedMonths(text: string, range: TermRange): number | null {
  const months = text.trim()
  if (!/^\d+$/.test(months)) return null
  const count = Number(months)
  return count >= range.min && count <= range.max ? count : null
}

/**
 * The grace months in a box, an empty one being none; null when it is no whole number of months,
 * or is not below the limit, which is null while nothing bounds it.
 */
function typedGrace(text: string, limit: number | null): number | null {
  const grace = text.trim()
  if (grace === '') return 0
  if (!/^\d+$/.test(grace)) return null
  const count = Number(grace)
  return limit === null || count < limit ? count : null
}

/** What an empty rate box shows: a rate near the market's for the row's kind of interest. */
function rateExample(kind: OfferKind, market: MarketRates): string {
  if (kind === 'fixed') return market.fixed_example
  return kind === 'prime_plus' ? market.prime_margin_example : OFFER_EXAMPLE.underPrime
}

interface Props {
  entry: QuestionEntry
  question: Extract<Question, { kind: 'offer' }>
  /** The rates an empty rate box shows as its example. */
  market: MarketRates
  /** The terms the check's loan may run, which bound the longest term of an offer. */
  termRange: TermRange
  /** The check's confirmed term, which the offer is priced at when its months allow it; null
   * before one is confirmed. */
  checkTerm: number | null
  /** A rolling check's plan, whose two parts the person picks the offer's from; absent for any
   * other check. */
  plan?: RollingPlan
  /** Resolves false when nothing was sent; rejects with an ApiException on a refused send. */
  onAnswer: (answer: Answer) => Promise<boolean>
  /** Answers the form with a line nothing replies to, which closes it. */
  onSkip: (line: string) => Promise<boolean>
  /** Answers the form with the no-offer choice and draws the eye to the chat's examples and offer
   * chips; null when the chat shows no examples chip, and the form then shows its cancel button
   * in the no-offer button's place. */
  onNoOffer: (() => void) | null
  /** Puts a sample offer in words in the chat box, for the person to make their own. */
  onDescribeOffer: () => void
  /** Told what the form holds, as an offer in words, whenever a box changes; null for a form
   * that holds nothing. */
  onDraft: (words: string | null) => void
}

/** The repayment method the form opens with, which a person who never picks one keeps. */
const OPENING_METHOD: FormMethod = 'spitzer'

/** The methods of a rolling check's regular part: its balloon is the other part. */
const REGULAR_METHODS = FORM_METHODS.filter((method) => method !== 'balloon')

/**
 * A lender's offer as a form: who the lender is, one row per track offered (its kind, its
 * percentage and, for fixed interest, whether it is linked to the index), how the loan is repaid
 * (equal payments unless the person picks equal principal or a balloon), an optional grace
 * period of interest alone, which a balloon does not take, and the longest period.
 * The boxes start with what the person already said, and an empty one shows an example. Sending
 * marks every box that is empty or out of range and sends nothing; a valid form goes as one
 * worded message beside the offer's fields, which the server saves the offer from. The line above
 * the boxes says an offer may be described in words in the chat box instead, with a link that
 * puts a sample there; a person with no offer yet has a button that answers the form with that
 * choice and points them to the chat's examples and offer chips, and where the chat shows no
 * examples chip a cancel button closes the form in its place. The form reports what it holds as
 * an offer in words (the repayment method only once the person picked another), which the page
 * shows the person if another message closes the form. In a rolling check a row above the boxes
 * states the amount the offer is priced at, with a box that picks the part it is for, the regular
 * one at first. The regular part's methods leave out the balloon. The balloon part is repaid as a
 * balloon, so its form asks for no method and no grace period.
 */
export function OfferForm({
  entry,
  question,
  market,
  termRange,
  checkTerm,
  plan,
  onAnswer,
  onSkip,
  onNoOffer,
  onDescribeOffer,
  onDraft,
}: Props) {
  const [lender, setLender] = useState(question.lender ?? '')
  const [rows, setRows] = useState<Row[]>(() =>
    (question.tracks.length > 0 ? question.tracks.map(rowOf) : [EMPTY_ROW]).map((row, key) => ({
      ...row,
      key,
    })),
  )
  const [nextKey, setNextKey] = useState(rows.length)
  const [months, setMonths] = useState(
    question.max_term_months === null ? '' : String(question.max_term_months),
  )
  const [part, setPart] = useState<Part>('regular')
  // The method picked in the method box, kept while the balloon part hides the box.
  const [pickedMethod, setPickedMethod] = useState<FormMethod>(OPENING_METHOD)
  const [grace, setGrace] = useState('')
  // The boxes are judged once the person tries to send, not while they are still typing.
  const [tried, setTried] = useState(false)
  const [rejection, setRejection] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const named = lender.trim()
  const rates = rows.map((row) => typedRate(row.kind, row.rate))
  const repeated = rows.map((_row, index) => repeatsAnEarlierRow(rows, rates, index))
  const period = typedMonths(months, termRange)
  // Only a rolling check's form has the part box, so any other keeps the regular part.
  const method: FormMethod = part === 'balloon' ? 'balloon' : pickedMethod
  // A balloon hides the grace box, so whatever the box held counts for nothing.
  const heldGrace = method === 'balloon' ? '' : grace.trim()
  // The offer is priced at the shorter of its months and the check's term, which the grace
  // period must be below.
  const termBounds = checkTerm !== null && (period === null || checkTerm < period)
  const graceMonths = typedGrace(heldGrace, termBounds ? checkTerm : period)
  // Another track is the next step only once the last one has its percentage.
  const lastRowTyped = rows[rows.length - 1].rate.trim() !== ''
  const refused =
    named === '' ||
    rates.includes(null) ||
    repeated.includes(true) ||
    period === null ||
    graceMonths === null
  const draft = offerDraft(
    named,
    rows
      .map((row, index) => ({
        kind: row.kind,
        rate: rates[index] ?? row.rate.trim(),
        linked: row.linked,
      }))
      .filter((track) => track.rate !== ''),
    months.trim(),
    method === OPENING_METHOD ? null : method,
    heldGrace,
  )
  useEffect(() => onDraft(draft), [draft, onDraft])

  function change(key: number, update: Partial<Row>) {
    setRows(rows.map((row) => (row.key === key ? { ...row, ...update } : row)))
  }

  /**
   * A lender's tracks tend to share a kind, so a new row starts as the last row's kind and
   * linkage, with its percentage left to type.
   */
  function addRow() {
    const last = rows[rows.length - 1]
    setRows([...rows, { ...last, rate: '', key: nextKey }])
    setNextKey(nextKey + 1)
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setTried(true)
    const tracks: OfferTrack[] = []
    rows.forEach((row, index) => {
      const rate = rates[index]
      if (rate !== null) tracks.push({ kind: row.kind, rate, linked: row.linked })
    })
    if (refused) return
    setRejection(null)
    setBusy(true)
    try {
      await onAnswer({
        line: offerLine(named, tracks, period, method, graceMonths),
        offer: {
          lender: named,
          tracks: tracks.map(trackOf),
          max_term_months: period,
          method,
          grace_months: graceMonths,
        },
      })
    } catch (caught) {
      setRejection(rejectionText(caught))
    } finally {
      setBusy(false)
    }
  }

  const lenderId = `${entry.id}-lender`
  const monthsId = `${entry.id}-months`
  const methodId = `${entry.id}-method`
  const graceId = `${entry.id}-grace`
  const partId = `${entry.id}-part`
  return (
    <div className="bubble bubble-assistant bubble-question">
      <p className="question-label">{questionText(question)}</p>
      <p className="card-note">
        {FORM_INTRO_LEAD}
        <button type="button" className="link-button offer-words-link" onClick={onDescribeOffer}>
          {OFFER_IN_WORDS_LINK}
        </button>
        .
      </p>
      <form className="offer-form" noValidate onSubmit={(event) => void submit(event)}>
        {plan !== undefined && (
          <span className="field-input">
            <label htmlFor={partId}>{OFFER_AMOUNT_LABEL}</label>
            <span>{withValues(offerAmountText(plan, part))}</span>
            <ChoiceBox
              id={partId}
              value={part}
              choices={PARTS}
              textOf={(choice) => FOR_PART[choice]}
              onChange={setPart}
            />
          </span>
        )}
        <span className="field-input offer-lender">
          <label htmlFor={lenderId}>{OFFER_LENDER_LABEL}</label>
          <input
            id={lenderId}
            type="text"
            placeholder={OFFER_EXAMPLE.lender}
            value={lender}
            onChange={(event) => setLender(event.target.value)}
          />
        </span>
        {tried && named === '' && <p className="field-error">{OFFER_LENDER_MISSING}</p>}

        {rows.map((row, index) => (
          <div key={row.key}>
            <div className="offer-track">
              <select
                aria-label={offerKindBox(index + 1)}
                value={row.kind}
                onChange={(event) => {
                  const kind = event.target.value as OfferKind
                  change(row.key, { kind, linked: kind === 'fixed' && row.linked })
                }}
              >
                {Object.entries(OFFER_KIND_LABEL).map(([kind, label]) => (
                  <option key={kind} value={kind}>
                    {label}
                  </option>
                ))}
              </select>
              <span className="field-input offer-rate">
                <input
                  type="text"
                  inputMode="decimal"
                  dir="ltr"
                  aria-label={offerRateBox(index + 1)}
                  placeholder={rateExample(row.kind, market)}
                  value={row.rate}
                  onChange={(event) => change(row.key, typedRow(row.kind, event.target.value))}
                />
                <span className="unit">%</span>
              </span>
              {row.kind === 'fixed' && (
                <label className="offer-linked">
                  <input
                    type="checkbox"
                    checked={row.linked}
                    onChange={(event) => change(row.key, { linked: event.target.checked })}
                  />
                  {OFFER_LINKED}
                </label>
              )}
              {rows.length > 1 && (
                <button
                  type="button"
                  className="link-button"
                  aria-label={OFFER_REMOVE_TRACK}
                  onClick={() => setRows(rows.filter((other) => other.key !== row.key))}
                >
                  ✕
                </button>
              )}
            </div>
            {tried && rates[index] === null && (
              <p className="field-error">{offerRateInvalid(row.kind)}</p>
            )}
            {tried && repeated[index] && <p className="field-error">{OFFER_TRACK_REPEATED}</p>}
          </div>
        ))}
        {rows.length < OFFER_MAX_TRACKS && (
          <button
            type="button"
            className={`link-button offer-add${lastRowTyped ? '' : ' offer-add-idle'}`}
            onClick={addRow}
          >
            {OFFER_ADD_TRACK}
          </button>
        )}

        {part === 'regular' && (
          <span className="field-input offer-method offer-group">
            <label htmlFor={methodId}>{OFFER_METHOD_LABEL}</label>
            <ChoiceBox
              id={methodId}
              value={method}
              choices={plan === undefined ? FORM_METHODS : REGULAR_METHODS}
              textOf={(choice) => OFFER_METHOD_CHOICE[choice]}
              onChange={setPickedMethod}
            />
          </span>
        )}

        {method !== 'balloon' && (
          <span className="field-input offer-months offer-group">
            <label htmlFor={graceId}>{OFFER_GRACE_LABEL}</label>
            <input
              id={graceId}
              type="text"
              inputMode="numeric"
              dir="ltr"
              placeholder={OFFER_GRACE_NONE}
              value={grace}
              onChange={(event) => setGrace(event.target.value)}
            />
          </span>
        )}
        {tried && graceMonths === null && (
          <p className="field-error">
            {termBounds ? offerGracePastTerm(checkTerm) : OFFER_GRACE_INVALID}
          </p>
        )}

        <span className="field-input offer-months offer-group">
          <label htmlFor={monthsId}>{OFFER_MONTHS_LABEL}</label>
          <input
            id={monthsId}
            type="text"
            inputMode="numeric"
            dir="ltr"
            placeholder={OFFER_EXAMPLE.months}
            value={months}
            onChange={(event) => setMonths(event.target.value)}
          />
        </span>
        {tried && period === null && (
          <p className="field-error">{offerMonthsInvalid(termRange)}</p>
        )}

        {tried && refused && <p className="field-error">{OFFER_FIX_ABOVE}</p>}
        {rejection !== null && <p className="field-error">{rejection}</p>}
        <div className="question-actions">
          <button type="submit" className="primary" disabled={busy}>
            {CONTINUE}
          </button>
          {onNoOffer !== null ? (
            <button type="button" disabled={busy} onClick={onNoOffer}>
              {NO_OFFER_YET}
            </button>
          ) : (
            <button type="button" disabled={busy} onClick={() => void onSkip(OFFER_CANCEL)}>
              {OFFER_CANCEL}
            </button>
          )}
        </div>
      </form>
    </div>
  )
}
