import { type FormEvent, type ReactNode, useState } from 'react'
import type {
  AwaitingOffer,
  MarketRates,
  OfferDropped,
  Part,
  Reading,
  ReadingKind,
} from '../api/types.ts'
import {
  ANSWER,
  COPY_QUESTION,
  COVERS_SAME_TERMS,
  droppedText,
  equivalentRateText,
  FOLD_QUESTION,
  gapText,
  heldOfferText,
  identificationText,
  askedText,
  lenderGapQuestion,
  lenderQuestion,
  LENDER_QUESTION_LEAD,
  MOST_LIKELY,
  rateFlagText,
  NOT_COVERED,
  READING_BEHAVIOUR,
  READING_MISSING,
  readingPaymentText,
  readingsTitle,
  READINGS_CLOSING,
  readingChoiceText,
  SEND_BY_WHATSAPP,
  settledReadingText,
  SHOW_WHOLE_QUESTION,
  wordsSuggestText,
} from './copy.ts'
import { exceeds } from '../money.ts'
import { withValues } from './emphasis.tsx'
import { lenderGap, type ReadingsEntry } from './events.ts'
import { highest, RATE_CLASS, rateLevel, type RateLevel } from './rateLevel.ts'
import { PartLine } from './PartLine.tsx'
import { rejectionText } from './rejection.ts'
import { Icon } from '../shell/Icon.tsx'

interface Props {
  entry: ReadingsEntry
  /** The part of a rolling check the offer is for; null in any other check. */
  part: Part | null
  market: MarketRates
  /** The loan amount the quote is measured against: the check's loan, or a rolling check's part.
   * null only before the check has a loan, when no card waits. */
  loanAmount: string | null
  /** The check's confirmed term, or its rolling plan's months; null before one is set. */
  termMonths: number | null
  /** False while a turn runs or the check is archived. */
  live: boolean
  onConfirm: (reading: Reading) => Promise<void>
  /** The lender's answer to an offer whose quote does not cover the check, with the reading it
   * covers it by; null when it does not. */
  onAnswerAmount: (covers: boolean, reading: Reading | null) => Promise<void>
}

/** Opens WhatsApp with the text typed, for the person to pick the lender's chat. */
function whatsAppLink(text: string): string {
  return `https://wa.me/?text=${encodeURIComponent(text)}`
}

function readingOf(readings: Reading[], kind: ReadingKind): Reading {
  const reading = readings.find((r) => r.kind === kind)
  if (reading === undefined) throw new Error(`the offer has no ${kind} reading`)
  return reading
}

/** The one reading a quoted payment identified. */
function identifiedReading(offer: AwaitingOffer): Reading {
  const [reading, ...more] = offer.readings
  if (reading === undefined || more.length > 0) {
    throw new Error(`identified offer ${offer.awaiting_id} holds ${offer.readings.length} readings`)
  }
  return reading
}

/** How an identified offer reads: by the payment it quoted, or, quoting none, by the reading it
 * was saved with before the check's loan or term moved past its quote, with a balloon's payment. */
function awaitingIdentifiedText(offer: AwaitingOffer, part: Part | null): string {
  const reading = identifiedReading(offer)
  if (offer.monthly_payment !== null) {
    return identificationText(reading, offer.prime, offer.rate_as_of, offer.monthly_payment)
  }
  const held = heldOfferText(reading, offer.prime, offer.rate_as_of)
  return part === 'balloon' ? `${held} ${readingPaymentText(reading)}.` : held
}

/** A reading as the card offers it to choose; a balloon's also states its payment, unless the
 * offer states one. */
function choiceText(offer: AwaitingOffer, reading: Reading, part: Part | null): string {
  const text = readingChoiceText(reading, offer.payment_rate)
  return part === 'balloon' && offer.monthly_payment === null
    ? `${text} · ${readingPaymentText(reading)}`
    : text
}

function levelOf(market: MarketRates, rate: string): RateLevel {
  return rateLevel(rate, market.average, exceeds(rate, market.above_from))
}

/** The flag of the highest rate the card shows, the payment's rate or a reading's; null while
 * every rate is usual. */
function rateFlag(offer: AwaitingOffer, market: MarketRates): ReactNode {
  const rates = [offer.payment_rate, ...offer.readings.map((reading) => reading.total_rate)].filter(
    (rate) => rate !== null,
  )
  const level = highest(rates.map((rate) => levelOf(market, rate)))
  const top = rates.reduce((a, b) => (exceeds(b, a) ? b : a))
  const flag = rateFlagText(level, top, market.average)
  if (flag === null) return null
  return <span className={`rate-flag ${RATE_CLASS[level]}`}> {flag}.</span>
}

function DroppedLine({ dropped }: { dropped: OfferDropped }) {
  return <p className="readings-settled">{withValues(droppedText(dropped))}</p>
}

/** The card of an offer that left the check with no waiting card of its own, saying why. */
export function DroppedCard({ dropped }: { dropped: OfferDropped }) {
  return (
    <div className="bubble bubble-assistant readings-card">
      <DroppedLine dropped={dropped} />
    </div>
  )
}

/**
 * The card of an offer that waits on its lender: what its payment is worth as a rate, each rate
 * above the bank average in that level's colour with one flag saying so in words, what the
 * lender's words suggest, the question to put to the lender, and the readings the answer may
 * confirm, the likely one chosen. An offer whose quote does not cover the check's loan amount or
 * term also asks the lender to cover it on the same terms, answered yes or no; one whose reading
 * is identified shows that reading in place of the choices. Answering hands the chosen reading
 * to the page; a settled card shows the reading the offer was saved by, which may be one it
 * never offered, and a dropped card says why the offer left the check, each in place of the
 * questions. The other tracks of the same offer, awaiting the same answer, show on the same
 * card, and its answer settles them all. In a rolling check the card opens with the part the offer
 * is for. On a phone the question shows folded to two lines, with
 * a button that opens it and folds it back.
 */
export function ReadingsCard({
  entry,
  part,
  market,
  loanAmount,
  termMonths,
  live,
  onConfirm,
  onAnswerAmount,
}: Props) {
  const { offer, settled, dropped } = entry
  // The checks list's link scrolls to this id, so only the offer's newest card carries it.
  const anchor = entry.retired ? undefined : `awaiting-${offer.awaiting_id}`
  const [chosen, setChosen] = useState<ReadingKind | null>(offer.likely)
  const [error, setError] = useState<string | null>(null)
  const [questionOpen, setQuestionOpen] = useState(false)
  // True while the readings flash, once per confirmation with none chosen.
  const [choicesFlash, setChoicesFlash] = useState(false)
  // True from a click until its request ends; an answer that went through keeps the card locked
  // until offer.settled or offer.dropped replaces its questions, so a second click sends nothing.
  const [busy, setBusy] = useState(false)
  // A later emit of the offer replaces it in place, and its readings or likely reading may differ,
  // so the choice starts over from the new offer's likely reading.
  const [choiceOffer, setChoiceOffer] = useState(offer)
  if (choiceOffer !== offer) {
    setChoiceOffer(offer)
    setChosen(offer.likely)
    setError(null)
  }

  if (dropped !== null) {
    return (
      <div id={anchor} className="bubble bubble-assistant readings-card">
        <DroppedLine dropped={dropped} />
      </div>
    )
  }
  const partLine = part !== null && <PartLine part={part} amount={offer.amount} />
  if (settled !== null) {
    return (
      <div id={anchor} className="bubble bubble-assistant readings-card">
        {partLine}
        {offer.payment_rate !== null && !offer.identified && (
          <p>{withValues(equivalentRateText(offer.payment_rate))}</p>
        )}
        {[settled, ...entry.tracksSettled].map((reading) => (
          <p key={reading.kind} className="readings-settled">
            {withValues(settledReadingText(reading))}
          </p>
        ))}
      </div>
    )
  }

  if (loanAmount === null) throw new Error(`awaiting offer ${offer.awaiting_id} on a check with no loan`)
  const gap = lenderGap(offer, loanAmount, termMonths)
  const short = gap.amount || gap.term
  // An identified offer's type is known, so only what its quote does not cover is put to the
  // lender; once the check's loan and term change to ones the quote covers, the card asks nothing.
  const typeQuestion = offer.identified ? null : lenderQuestion(offer.monthly_payment, offer.readings)
  // The gap leads: a lender who does not cover the check makes the type's answer moot.
  const question = [
    short ? lenderGapQuestion(askedText(gap, loanAmount, termMonths)) : null,
    typeQuestion,
  ]
    .filter((asked) => asked !== null)
    .join(' ')
  const suggests = wordsSuggestText(offer.likely, offer.type_words, offer.lender)
  const flag = rateFlag(offer, market)
  const locked = !live || busy

  async function answer(send: () => Promise<void>) {
    setError(null)
    setBusy(true)
    try {
      await send()
    } catch (caught) {
      setError(rejectionText(caught))
      setBusy(false)
    }
  }

  function chosenReading(): Reading | null {
    if (offer.identified) return identifiedReading(offer)
    if (chosen === null) {
      setError(READING_MISSING)
      setChoicesFlash(true)
      return null
    }
    return readingOf(offer.readings, chosen)
  }

  function confirm(event: FormEvent) {
    event.preventDefault()
    const reading = chosenReading()
    if (reading === null) return
    void answer(() => (short ? onAnswerAmount(true, reading) : onConfirm(reading)))
  }

  return (
    <div id={anchor} className="bubble bubble-assistant readings-card">
      {partLine}
      {offer.identified ? (
        <>
          <p>
            {withValues(awaitingIdentifiedText(offer, part))}
            {flag}
          </p>
          {entry.tracks.map((track) => (
            <p key={track.awaiting_id}>{withValues(awaitingIdentifiedText(track, part))}</p>
          ))}
        </>
      ) : (
        <>
          {offer.payment_rate === null ? (
            flag !== null && <p>{flag}</p>
          ) : (
            <p>
              {withValues(
                equivalentRateText(offer.payment_rate),
                RATE_CLASS[levelOf(market, offer.payment_rate)],
              )}
              {flag}
            </p>
          )}
          {suggests !== null && <p>{suggests}</p>}
        </>
      )}
      {short && <p>{withValues(gapText(gap, offer, loanAmount, termMonths))}</p>}
      <form onSubmit={confirm}>
        {question !== '' && (
          <div className="readings-ask">
            <div className="readings-ask-caption">
              <span>
                {LENDER_QUESTION_LEAD} <strong>{offer.lender}</strong>:
              </span>
              <span className="readings-ask-actions">
                <button
                  type="button"
                  className="link-button"
                  aria-label={COPY_QUESTION}
                  title={COPY_QUESTION}
                  onClick={() => void navigator.clipboard.writeText(question)}
                >
                  <Icon name="copy" />
                </button>
                <a
                  className="readings-ask-whatsapp"
                  href={whatsAppLink(question)}
                  target="_blank"
                  rel="noreferrer"
                  aria-label={SEND_BY_WHATSAPP}
                  title={SEND_BY_WHATSAPP}
                >
                  <Icon name="whatsapp" />
                </a>
              </span>
            </div>
            <blockquote className="readings-quote">
              <p className={questionOpen ? undefined : 'readings-question-folded'}>{question}</p>
            </blockquote>
            <button
              type="button"
              className="readings-question-more"
              aria-expanded={questionOpen}
              onClick={() => setQuestionOpen((open) => !open)}
            >
              {questionOpen ? FOLD_QUESTION : SHOW_WHOLE_QUESTION}
            </button>
          </div>
        )}
        {!offer.identified && (
          <fieldset
            className={choicesFlash ? 'readings-choices readings-flash' : 'readings-choices'}
            disabled={locked}
            onAnimationEnd={() => setChoicesFlash(false)}
          >
            <legend>{readingsTitle(offer.lender)}</legend>
            {offer.readings.map((reading) => (
              <label
                key={reading.kind}
                className={reading.kind === offer.likely ? 'reading reading-likely' : 'reading'}
              >
                <input
                  type="radio"
                  name={`reading-${offer.awaiting_id}`}
                  checked={chosen === reading.kind}
                  onChange={() => setChosen(reading.kind)}
                />
                <span>
                  {withValues(
                    choiceText(offer, reading, part),
                    RATE_CLASS[levelOf(market, reading.total_rate)],
                  )}
                </span>{' '}
                <small>— {READING_BEHAVIOUR[reading.kind]}</small>
                {reading.kind === offer.likely && (
                  <span className="reading-tag">{MOST_LIKELY}</span>
                )}
              </label>
            ))}
          </fieldset>
        )}
        {error !== null && <p className="field-error">{error}</p>}
        <div className="question-actions">
          <button
            type="submit"
            // Until a reading is chosen the answer looks disabled, yet a click still says why.
            className={[
              'primary',
              ...(!offer.identified && chosen === null ? ['looks-disabled'] : []),
            ].join(' ')}
            disabled={locked}
          >
            {short ? COVERS_SAME_TERMS : ANSWER}
          </button>
          {short && (
            <button
              type="button"
              disabled={locked}
              onClick={() => void answer(() => onAnswerAmount(false, null))}
            >
              {NOT_COVERED}
            </button>
          )}
        </div>
        <p className="readings-hint">{READINGS_CLOSING}</p>
      </form>
    </div>
  )
}
