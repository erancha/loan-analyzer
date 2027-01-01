import { type FormEvent, type ReactNode, useState } from 'react'
import type {
  Finances,
  FormOffer,
  MarketRates,
  Question,
  QuestionField,
  RollingPlan,
  TermBasis,
  TermRow,
  TermMarket,
} from '../api/types.ts'
import {
  exceeds,
  exceedsInShekels,
  formatAmount,
  formatShekels,
  normaliseMoneyInput,
  wholeShekelsUp,
} from '../money.ts'
import {
  ANSWER,
  CHOOSE_TERM,
  CURRENT_TERM,
  STEADY_PAYMENT,
  TERMS_HEADINGS,
  termsCeilingNote,
  termsTodayNote,
  nearMiss,
  amountText,
  answerLine,
  BALLOON_TERMS_HEADINGS,
  balloonTermsLine,
  ceilingPassedLine,
  CEILING_LABEL,
  CEILING_MIN_DIGITS,
  CLONE_CHOICE,
  confirmedTermLine,
  NOT_A_NUMBER,
  NOT_AN_OFFER,
  PAYMENT_PLANNING,
  GOAL_MAX_LENGTH,
  questionHint,
  questionLabel,
  questionText,
  SKIP,
  skipLine,
  TERM_CARD_SKIP,
  TERM_CARD_SKIP_LABEL,
  STAY_CHOICE,
  LONGEST_TERM,
  termBasisLine,
  termMarketLine,
  termMarketShortLine,
  TERM_BOX_LABEL,
  termBoxPlaceholder,
  termInYearsText,
  termOutOfRange,
  type TermRange,
} from './copy.ts'
import { withValues } from './emphasis.tsx'
import type { QuestionEntry } from './events.ts'
import { FieldHint } from './FieldHint.tsx'
import { GroupedAmountInput } from './GroupedAmountInput.tsx'
import { OfferForm } from './OfferForm.tsx'
import { PrimeAverageForm } from './PrimeAverageForm.tsx'
import { ScenarioForm } from './ScenarioForm.tsx'
import { CalculateBy } from './CalculateBy.tsx'
import { rejectionText } from './rejection.ts'

/**
 * The person's message for the question and what goes with it: finances figures, or a confirmed
 * term with any ceiling typed beside it, saved before the line; or a new ceiling alone from the
 * term card, which the server saves and answers with a term card for it; or the offer form's
 * offer as fields, which the server saves before the turn, so the model never reads the offer
 * back from the line.
 */
export type Answer =
  | { line: string; update: Partial<Finances> | null }
  | { line: string; term: number; ceiling: string | null }
  | { line: string; ceiling: string }
  | { line: string; offer: FormOffer }
  | { line: string; primeAverage: { margin: string; month: string } }

/**
 * The answer that confirms a term, and a new ceiling when one is given: saved by the page, so
 * the model reads them as set.
 */
export function termConfirmation(months: number, ceiling: string | null): Answer {
  return { line: confirmedTermLine(months, ceiling), term: months, ceiling }
}

/** The months in a typed term, "78" or "78 חודשים"; null for any other text. */
export function typedTerm(text: string): number | null {
  const match = /^\s*(\d+)\s*(חודשים)?\s*[.!]?\s*$/.exec(text)
  return match === null ? null : Number(match[1])
}

const FINANCES_FIELDS: ReadonlySet<QuestionField> = new Set(['net_fixed_income', 'fixed_expenses'])

function isFinancesField(field: QuestionField): field is keyof Finances {
  return FINANCES_FIELDS.has(field)
}

/**
 * A question with a field of its own or the model's own sentence: everything but the term card,
 * the terms card, the offer form, the scenario form and the prime average form.
 */
type FieldQuestion = Exclude<
  Question,
  { kind: 'term' | 'terms' | 'offer' | 'scenario' | 'prime_average' }
>

interface Props {
  entry: QuestionEntry
  /** Only a live bubble shows its control; a closed one keeps the question as text. */
  live: boolean
  finances: Finances | null
  /** The payment ceiling the check holds, which the term card starts its box with. */
  ceiling: string | null
  /** How the ceiling was derived from the finances; null for a stated ceiling or none. */
  ceilingFormula: string | null
  /** The market's rates, from which the offer form takes the examples of its rate boxes. */
  marketRates: MarketRates
  /** The terms the check's loan may run: a loan's, or a mortgage track's. */
  termRange: TermRange
  /** The check's confirmed term, which bounds the offer form's grace months; null before one. */
  checkTerm: number | null
  /** A rolling check's plan, which the offer form states a part's amount of; absent for any other
   * check. */
  plan?: RollingPlan
  /** Resolves false when nothing was sent; rejects with an ApiException on a refused save. */
  onAnswer: (answer: Answer) => Promise<boolean>
  onSkip: (line: string) => Promise<boolean>
  /** The offer form's no-offer choice, which points to the chat's examples and offer chips; null
   * when the chat shows no examples chip, and the form then shows its cancel button. */
  onNoOffer: (() => void) | null
  /** The offer form's link to an offer in words, which fills the chat box with a sample. */
  onDescribeOffer: () => void
  /** Told what the offer form holds, as an offer in words; null for a form that holds nothing. */
  onOfferDraft: (words: string | null) => void
  /** Clones the check and sends the copy the request the clone offer answers. */
  onClone: () => Promise<void>
}

/** The text box's starting value, grouped: the new highest payment of a ceiling question asked
 * because the recommendation passed the ceiling, or a finances figure the person already gave. */
function initialDraft(question: FieldQuestion, finances: Finances | null): string {
  if ('above' in question && question.above !== undefined) {
    return formatAmount(question.above.peak_payment)
  }
  const { field } = question
  if (field === null || finances === null || !isFinancesField(field)) return ''
  const stored = finances[field]
  return stored === null ? '' : formatAmount(stored)
}

/** Whether the control has a text box, answered with the confirm button, besides any taps. */
function takesText(question: FieldQuestion): boolean {
  if (question.offer_clone === true) return false
  return question.field !== null || question.choices === null
}

/**
 * Whether the bubble shows a skip. A question with choices of its own (the clone offer, or a
 * free question the model gave choices) leaves the person the chat box for any other
 * answer, and a skip there only makes the model ask again.
 */
function offersSkip(question: FieldQuestion): boolean {
  if (question.offer_clone === true) return false
  return !(question.field === null && question.choices !== null)
}

function MoneyBox(props: {
  label: string
  describedBy: string | undefined
  value: string
  onChange: (text: string) => void
}) {
  return (
    <span className="field-input">
      <GroupedAmountInput
        aria-label={props.label}
        aria-describedby={props.describedBy}
        value={props.value}
        onChange={props.onChange}
      />
      <span className="unit">₪</span>
    </span>
  )
}

/**
 * A question the agent asked, as an assistant bubble: the lead-in, the label and, while live, a
 * control fitted to the question. The term card confirms or changes the calculated term, the
 * terms card chooses among the recommendation's term and the terms beside it, the offer form
 * takes a lender's offer, the scenario form a movement to simulate and the prime average form an
 * admin's figure; every other question is a field's, handled by FieldBubble.
 */
export function QuestionBubble(props: Props) {
  const { question } = props.entry
  if (question.kind === 'term') {
    return (
      <TermBubble
        {...props}
        termMonths={question.term_months}
        firstPayment={question.first_payment}
        basis={question.basis}
        market={question.market}
      />
    )
  }
  if (question.kind === 'terms') {
    return <TermsBubble {...props} question={question} />
  }
  if (question.kind === 'offer') {
    return (
      <OfferForm
        entry={props.entry}
        question={question}
        market={props.marketRates}
        termRange={props.termRange}
        checkTerm={props.checkTerm}
        plan={props.plan}
        onAnswer={props.onAnswer}
        onSkip={props.onSkip}
        onNoOffer={props.onNoOffer}
        onDescribeOffer={props.onDescribeOffer}
        onDraft={props.onOfferDraft}
      />
    )
  }
  if (question.kind === 'scenario') {
    return (
      <ScenarioForm
        entry={props.entry}
        question={question}
        live={props.live}
        onAnswer={props.onAnswer}
        onSkip={props.onSkip}
      />
    )
  }
  if (question.kind === 'prime_average') {
    return (
      <PrimeAverageForm
        entry={props.entry}
        question={question}
        live={props.live}
        onAnswer={props.onAnswer}
      />
    )
  }
  return <FieldBubble {...props} question={question} />
}

/** The ceiling box's text for an amount: whole shekels, grouped; empty for none. */
function ceilingDraft(ceiling: string | null): string {
  return ceiling === null ? '' : formatAmount(ceiling)
}

/** Whether the typed maximum payment is one the term card sends: a number of at least
 * CEILING_MIN_DIGITS whole digits. */
export function ceilingReady(text: string): boolean {
  try {
    const amount = normaliseMoneyInput(text)
    return amount !== null && amount.split('.')[0].length >= CEILING_MIN_DIGITS
  } catch (caught) {
    if (caught instanceof RangeError) return false
    throw caught
  }
}

/**
 * The term card: a calculation of a term with its first payment, the line its basis adds when
 * the stored question carries one, both with their amounts and months in the colour of a value
 * as a reply shows them, and a form that works the term out from one of two figures, chosen
 * first. The maximum payment, chosen at the start and starting at the check's ceiling, confirms
 * the card's term when left as it is and asks for a card worked out from it when changed; the
 * button waits for an amount of CEILING_MIN_DIGITS digits once anything is typed. With the box
 * empty the button turns the form to the term, so a person who names no maximum payment sees the
 * term they are about to confirm. The term, starting at the card's, confirms the term typed. A
 * person who can name neither yet skips the card, which closes it with the term unset, and goes
 * on in the conversation.
 */
/** The term card's line with LONGEST_TERM set apart in colour, while the card's ceiling box is
 * empty. */
function longestTermMarked(note: string): ReactNode {
  const [before, after] = note.split(LONGEST_TERM)
  return (
    <>
      {withValues(before)}
      <span className="longest-term">{LONGEST_TERM}</span>
      {withValues(after)}
    </>
  )
}

function TermBubble({
  entry,
  live,
  ceiling,
  ceilingFormula,
  termRange,
  onAnswer,
  onSkip,
  termMonths,
  firstPayment,
  basis,
  market,
}: Props & {
  termMonths: number
  firstPayment: string
  basis: TermBasis | undefined
  market: TermMarket | undefined
}) {
  // A near miss the card offers becomes the ceiling its confirmation saves, as its line says.
  const accepted = basis?.kind === 'shorter' && nearMiss(basis) ? basis.worst_payment : null
  const startingCeiling = accepted ?? ceiling
  const [byCeiling, setByCeiling] = useState(true)
  const [termDraft, setTermDraft] = useState(String(termMonths))
  const [ceilingText, setCeilingText] = useState(() => ceilingDraft(startingCeiling))
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  /** The answer the form holds, or the text of what is wrong with it. */
  function built(): Answer | string {
    if (!byCeiling) {
      const months = typedTerm(termDraft)
      if (months === null || months < termRange.min || months > termRange.max) {
        return termOutOfRange(termRange)
      }
      return termConfirmation(months, months === termMonths ? accepted : null)
    }
    const typed = normaliseMoneyInput(ceilingText)
    const held =
      startingCeiling === null ? null : normaliseMoneyInput(ceilingDraft(startingCeiling))
    if (typed === null) throw new Error('the confirm button waits for a maximum payment')
    if (typed === held) return termConfirmation(termMonths, accepted)
    return { line: answerLine(CEILING_LABEL, amountText(typed)), ceiling: typed }
  }

  const noCeilingTyped = byCeiling && ceilingText.trim() === ''

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (noCeilingTyped) {
      choose(false)
      return
    }
    let answer: Answer | string
    try {
      answer = built()
    } catch (caught) {
      if (!(caught instanceof RangeError)) throw caught
      answer = NOT_A_NUMBER
    }
    if (typeof answer === 'string') {
      setError(answer)
      return
    }
    setError(null)
    setBusy(true)
    try {
      await onAnswer(answer)
    } catch (caught) {
      setError(rejectionText(caught))
    } finally {
      setBusy(false)
    }
  }

  async function skip() {
    setError(null)
    setBusy(true)
    try {
      await onSkip(TERM_CARD_SKIP)
    } finally {
      setBusy(false)
    }
  }

  const choose = (ceilingChosen: boolean) => {
    setByCeiling(ceilingChosen)
    setError(null)
  }
  const note = basis === undefined ? null : termBasisLine(basis, firstPayment, termRange.max)
  const termId = `${entry.id}-term`
  const ceilingId = `${entry.id}-ceiling`
  return (
    <div className="bubble bubble-assistant bubble-question term-card">
      {entry.leadIn !== null && <p className="question-lead-in">{entry.leadIn}</p>}
      <p className="question-label">{withValues(questionText(entry.question))}</p>
      {live && note !== null && (
        <p className="card-note">
          {note.includes(LONGEST_TERM) && ceilingText.trim() === ''
            ? longestTermMarked(note)
            : withValues(note)}
        </p>
      )}
      {live && (
        <form className="term-form" onSubmit={(event) => void submit(event)}>
          <CalculateBy
            name={`${entry.id}-by`}
            byCeiling={byCeiling}
            disabled={busy}
            onChoose={choose}
          />
          {byCeiling ? (
            <div className="opening-row">
              <label htmlFor={ceilingId}>{CEILING_LABEL}</label>
              <span className="field-input">
                <GroupedAmountInput id={ceilingId} value={ceilingText} onChange={setCeilingText} />
                <span className="unit">₪</span>
                {ceilingFormula !== null && ceilingText === ceilingDraft(ceiling) && (
                  <span className="ceiling-formula">{ceilingFormula}</span>
                )}
              </span>
            </div>
          ) : (
            <div className="opening-row">
              <label htmlFor={termId}>{TERM_BOX_LABEL}</label>
              <span className="field-input">
                <input
                  id={termId}
                  type="text"
                  inputMode="numeric"
                  placeholder={termBoxPlaceholder(termRange)}
                  value={termDraft}
                  onChange={(event) => setTermDraft(event.target.value)}
                />
              </span>
            </div>
          )}
          {error !== null && <p className="field-error">{error}</p>}
          <div className="question-actions">
            <button
              type="submit"
              className="primary"
              disabled={busy || (byCeiling && !noCeilingTyped && !ceilingReady(ceilingText))}
            >
              {ANSWER}
            </button>
            <button
              type="button"
              className="term-skip"
              disabled={busy}
              onClick={() => void skip()}
            >
              {TERM_CARD_SKIP_LABEL}
            </button>
            {market !== undefined && (
              <p className="term-market">
                <strong>{NOT_AN_OFFER}</strong>{' '}
                <span className="term-market-full">{withValues(termMarketLine(market))}</span>
                <span className="term-market-short">
                  {withValues(termMarketShortLine(market))}
                </span>
              </p>
            )}
          </div>
        </form>
      )}
    </div>
  )
}

type TermsQuestion = Extract<Question, { kind: 'terms' }>

/**
 * The terms card: the recommended option at its own term and at the terms shorter or longer, one
 * row each with the payment today and the highest the worst period in history would have raised
 * it to, each marked when it passes the ceiling. Such a term stays a choice: the mark informs the
 * person, who decides. While live, each other term has a button that confirms it, saved by the
 * page like a confirmed term card; a term whose payment today is a near miss above the ceiling
 * is confirmed with that payment, rounded up, as the new ceiling, as the near-miss term card is.
 * The person may also go on in the chat.
 *
 * For a balloon on the whole loan the rows are its terms in years, each with its cost, under the
 * monthly payment, called today's when it can change, and, when all terms share it, the sum due at
 * the end; otherwise each row states its own, and the cost includes indexation. No row is preferred
 * or marked against the ceiling, and choosing one leaves the ceiling as it is.
 */
function TermsBubble({ entry, live, onAnswer, question }: Props & { question: TermsQuestion }) {
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const ceiling = question.payment_ceiling
  const { balloon, rows } = question

  // A shorter term passes the ceiling today only by the near miss the comparison lets in.
  function aboveToday(row: TermRow): boolean {
    return ceiling !== null && exceedsInShekels(row.peak_payment, ceiling)
  }

  function aboveInTheWorstPeriod(row: TermRow): boolean {
    return (
      ceiling !== null && row.worst_payment !== null && exceedsInShekels(row.worst_payment, ceiling)
    )
  }

  async function choose(row: TermRow) {
    const accepted =
      balloon === undefined && aboveToday(row) ? wholeShekelsUp(row.peak_payment) : null
    setError(null)
    setBusy(true)
    try {
      await onAnswer(termConfirmation(row.term_months, accepted))
    } catch (caught) {
      setError(rejectionText(caught))
    } finally {
      setBusy(false)
    }
  }

  /** The last cell of a live row: the current term's label, or the button that chooses it. */
  function choiceCell(row: TermRow, current: boolean) {
    return (
      <td>
        {current ? (
          <span className="terms-current-label">{CURRENT_TERM}</span>
        ) : (
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() => void choose(row)}
          >
            {CHOOSE_TERM}
          </button>
        )}
      </td>
    )
  }

  function comparedTerms() {
    return (
      <>
        <table className="terms-table">
          <thead>
            <tr>
              <th scope="col">{TERMS_HEADINGS.term}</th>
              <th scope="col">{TERMS_HEADINGS.today}</th>
              <th scope="col">{TERMS_HEADINGS.worst}</th>
              {live && <td />}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={row.term_months} className={index === 0 ? 'terms-current' : undefined}>
                <th scope="row">{row.term_months}</th>
                <td>
                  <span className={aboveToday(row) ? 'chip chip-amber' : undefined}>
                    {formatShekels(row.first_payment)}
                  </span>
                </td>
                <td>
                  {row.worst_payment === null ? (
                    STEADY_PAYMENT
                  ) : (
                    <span className={aboveInTheWorstPeriod(row) ? 'chip chip-amber' : undefined}>
                      {formatShekels(row.worst_payment)}
                    </span>
                  )}
                </td>
                {live && choiceCell(row, index === 0)}
              </tr>
            ))}
          </tbody>
        </table>
        {ceiling !== null && rows.some(aboveToday) && (
          <p className="card-note">{withValues(termsTodayNote(ceiling))}</p>
        )}
        {ceiling !== null && rows.some(aboveInTheWorstPeriod) && (
          <p className="card-note">{withValues(termsCeilingNote(ceiling))}</p>
        )}
      </>
    )
  }

  // Every row of a whole balloon carries interest and balloon_due, and starts at the same payment.
  function balloonTerms(compared: NonNullable<TermsQuestion['balloon']>) {
    const due = rows[0].balloon_due!
    const same = (first: string, second: string) =>
      !exceeds(first, second) && !exceeds(second, first)
    const sharedDue = rows.every((row) => same(row.balloon_due!, due))
    const line = balloonTermsLine(
      formatShekels(rows[0].first_payment),
      compared.payment_changes,
      sharedDue ? formatShekels(due) : null,
    )
    return (
      <>
        <p className="card-note">{withValues(line)}</p>
        <table className="terms-table">
          <thead>
            <tr>
              <th scope="col">{BALLOON_TERMS_HEADINGS.term}</th>
              <th scope="col">
                {BALLOON_TERMS_HEADINGS[sharedDue ? 'interest' : 'interestLinked']}
              </th>
              {!sharedDue && <th scope="col">{BALLOON_TERMS_HEADINGS.balloonDue}</th>}
              {live && <td />}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const current = row.term_months === compared.current_term_months
              return (
                <tr key={row.term_months} className={current ? 'terms-current' : undefined}>
                  <th scope="row">{termInYearsText(row.term_months)}</th>
                  <td>{formatShekels(row.interest!)}</td>
                  {!sharedDue && <td>{formatShekels(row.balloon_due!)}</td>}
                  {live && choiceCell(row, current)}
                </tr>
              )
            })}
          </tbody>
        </table>
      </>
    )
  }

  return (
    <div className="bubble bubble-assistant bubble-question">
      {entry.leadIn !== null && <p className="question-lead-in">{entry.leadIn}</p>}
      <p className="question-label">{withValues(questionText(question))}</p>
      {balloon === undefined ? comparedTerms() : balloonTerms(balloon)}
      {error !== null && <p className="field-error">{error}</p>}
    </div>
  )
}

/**
 * A field's question or the model's own: the label and, while live, a control fitted to the
 * field, a confirm button for typed answers and, where offersSkip allows, a skip. It builds the
 * answer and hands it to its owner, which saves and sends it. The clone offer's two choices
 * clone the check, or send the other choice to this one.
 */
function FieldBubble({
  entry,
  live,
  finances,
  onAnswer,
  onSkip,
  onClone,
  question,
}: Props & { question: FieldQuestion }) {
  const label = questionLabel(question)
  const hint = questionHint(question)
  const hintId = `${entry.id}-hint`
  const describedBy = hint === null ? undefined : hintId
  const [draft, setDraft] = useState(() => initialDraft(question, finances))
  const leadIn =
    'above' in question && question.above !== undefined
      ? ceilingPassedLine(question.above)
      : entry.leadIn
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const reply = (value: string, update: Partial<Finances> | null = null): Answer => ({
    line: answerLine(label, value),
    update,
  })

  async function answer(build: () => Answer | null) {
    try {
      const built = build()
      if (built === null) return
      setError(null)
      setBusy(true)
      await onAnswer(built)
    } catch (caught) {
      setError(rejectionText(caught))
    } finally {
      setBusy(false)
    }
  }

  async function skip() {
    await settle(() => onSkip(skipLine(label)))
  }

  function typedAnswer(field: QuestionField | null): Answer | null {
    if (field === null || field === 'purpose') {
      const text = draft.trim()
      return text === '' ? null : reply(text)
    }
    const amount = normaliseMoneyInput(draft)
    if (amount === null) return null
    return reply(amountText(amount), isFinancesField(field) ? { [field]: amount } : null)
  }

  function tap(value: string) {
    void answer(() => reply(value))
  }

  function choiceButtons(choices: string[]) {
    return choices.map((choice) => (
      <button key={choice} type="button" disabled={busy} onClick={() => tap(choice)}>
        {choice}
      </button>
    ))
  }

  async function settle(send: () => Promise<unknown>) {
    setBusy(true)
    try {
      await send()
    } finally {
      setBusy(false)
    }
  }

  function control() {
    if (question.offer_clone === true) {
      const clone = () => void settle(onClone)
      const stay = () => void settle(() => onSkip(STAY_CHOICE))
      return (
        <>
          <button type="button" className="primary" disabled={busy} onClick={stay}>
            {STAY_CHOICE}
          </button>
          <button type="button" disabled={busy} onClick={clone}>
            {CLONE_CHOICE}
          </button>
        </>
      )
    }
    const { field } = question
    if (field === null) {
      return question.choices === null ? (
        <input
          type="text"
          aria-label={label}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
      ) : (
        choiceButtons(question.choices)
      )
    }
    if (field === 'purpose') {
      return (
        <input
          type="text"
          aria-label={label}
          aria-describedby={describedBy}
          maxLength={GOAL_MAX_LENGTH}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
      )
    }
    return <MoneyBox label={label} describedBy={describedBy} value={draft} onChange={setDraft} />
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const { field } = question
    void answer(() => typedAnswer(field))
  }

  return (
    <div className="bubble bubble-assistant bubble-question">
      {leadIn !== null && <p className="question-lead-in">{leadIn}</p>}
      <p className="question-label">
        {questionText(question)}
        {live && hint !== null && <FieldHint id={hintId} text={hint} />}
      </p>
      {live && (
        <form onSubmit={submit}>
          <div className="question-control">{control()}</div>
          {error !== null && <p className="field-error">{error}</p>}
          <div className="question-actions">
            {takesText(question) && (
              <button type="submit" className="primary" disabled={busy}>
                {ANSWER}
              </button>
            )}
            {offersSkip(question) && (
              <button type="button" disabled={busy} onClick={() => void skip()}>
                {SKIP}
              </button>
            )}
            {question.field === 'payment_ceiling' && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void settle(() => onSkip(PAYMENT_PLANNING))}
              >
                {PAYMENT_PLANNING}
              </button>
            )}
          </div>
        </form>
      )}
    </div>
  )
}
