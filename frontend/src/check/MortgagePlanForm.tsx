import { type FormEvent, Fragment, useId, useState } from 'react'
import type { MortgagePlan } from '../api/checks.ts'
import type { MortgageOffer, MortgagePlanRates } from '../api/types.ts'
import { CalculateBy } from './CalculateBy.tsx'
import {
  CEILING_LABEL,
  CONTINUE,
  DEFAULT_PRIME_SHARE,
  MAX_PRIME_SHARE,
  MORTGAGE_PLAN_FORM,
  OPENING_AMOUNT_INVALID,
  TERM_BOX_LABEL,
  termBoxPlaceholder,
  termOutOfRange,
  termRange,
} from './copy.ts'
import { groupTypedAmount } from '../money.ts'
import { GroupedAmountInput } from './GroupedAmountInput.tsx'
import { typedRate } from './OfferForm.tsx'
import { inLoanRange, typedAmount } from './OpeningCard.tsx'
import { ceilingReady, typedTerm } from './QuestionBubble.tsx'
import { isRefusal } from './rejection.ts'

interface Props {
  /** True while the person looks at another way to start; the fields keep what was typed. */
  hidden: boolean
  /** False while a turn runs or the check is archived. */
  live: boolean
  /** The amount the form opens with; null opens it blank. */
  initialAmount: string | null
  /** The market's averages, which the empty rate boxes of a bank's offer hint at. */
  averages: MortgagePlanRates
  /** Resolves true once the plan is sent; rejects with a 422 for a plan the server refuses. */
  onSubmit: (plan: MortgagePlan) => Promise<boolean>
}

const TERMS = termRange(true)

/** The form's steps: the amount, what decides the term, and a bank's offer. */
type Step = 1 | 2 | 3
// A percent of two decimals at most; its range is checked apart, as a number.
const SHARE = /^\d{1,2}(\.\d{1,2})?$/

/** The typed prime share as the server takes it; null for any text that is no percent from 0 to
 * MAX_PRIME_SHARE. */
function typedShare(text: string): string | null {
  const share = text.trim()
  return SHARE.test(share) && Number(share) <= Number(MAX_PRIME_SHARE) ? share : null
}

// The engine prices a rate of two decimals at most.
const TWO_DECIMALS = /^\d+(\.\d{1,2})?$/

/** An offered fixed rate as the server takes it; null for one the engine does not price. */
function typedFixed(text: string): string | null {
  const rate = typedRate('fixed', text)
  return rate !== null && TWO_DECIMALS.test(rate) ? rate : null
}

/** An offered margin over prime as the server takes it, "-0.29" for one typed with either minus
 * sign; null for one the engine does not price. */
function typedMargin(text: string): string | null {
  const unsigned = text.replace(/^\s*[-−]/, '')
  const below = unsigned !== text
  const margin = typedRate(below ? 'prime_minus' : 'prime_plus', unsigned)
  if (margin === null || !TWO_DECIMALS.test(margin)) return null
  return below && Number(margin) !== 0 ? `-${margin}` : margin
}

/** The offer panel's boxes as typed. */
interface OfferText {
  lender: string
  fixed: string
  margin: string
  linked: string
}

const EMPTY_OFFER: OfferText = { lender: '', fixed: '', margin: '', linked: '' }

/** The offer the panel holds, or the text of what is wrong with it. */
function builtOffer(text: OfferText): MortgageOffer | string {
  const fixed = typedFixed(text.fixed)
  const linked = typedFixed(text.linked)
  if (fixed === null || linked === null) return MORTGAGE_PLAN_FORM.offer.rateInvalid
  const margin = typedMargin(text.margin)
  if (margin === null) return MORTGAGE_PLAN_FORM.offer.marginInvalid
  return {
    lender: text.lender.trim(),
    fixed_rate: fixed,
    prime_margin: margin,
    linked_rate: linked,
  }
}

/**
 * The form an empty mortgage folder opens to plan a new mortgage, in three steps: the amount and
 * the largest part of it at a prime rate; the term or the largest monthly payment that decides
 * the term; and a bank's offer, closed until ticked, the bank's name and a rate per track, each
 * box opened empty, a rate's box hinting at its market average; with no offer the tracks are
 * priced at the averages. With the offer ticked the plan button reads "שמירה" and waits for every
 * box. The steps' panels are the new-loan card's,
 * so the two forms look alike. A step's "המשך" (or Enter) checks it and folds it into one line
 * with a chevron, which opens it again; the plan button shows only with the last step open.
 */
export function MortgagePlanForm({ hidden, live, initialAmount, averages, onSubmit }: Props) {
  const id = useId()
  const [amountText, setAmountText] = useState(
    initialAmount === null ? '' : groupTypedAmount(initialAmount),
  )
  const [shareText, setShareText] = useState(DEFAULT_PRIME_SHARE)
  const [byCeiling, setByCeiling] = useState(true)
  const [ceilingText, setCeilingText] = useState('')
  const [termText, setTermText] = useState('')
  // An amount out of range is marked once the person leaves its box, not while they type it.
  const [amountLeft, setAmountLeft] = useState(false)
  const [offerOpen, setOfferOpen] = useState(false)
  const [offerText, setOfferText] = useState(EMPTY_OFFER)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // The step shown open, and the furthest step reached; the steps reached before the open one
  // show folded, and the last shows only while open.
  const [open, setOpen] = useState<Step>(1)
  const [reached, setReached] = useState<Step>(1)
  const amount = typedAmount(amountText)
  const amountValid = amount !== null && inLoanRange(amount)
  const disabled = busy || !live
  const ready: Record<Step, boolean> = {
    1: amountValid,
    2: byCeiling ? ceilingReady(ceilingText) : typedTerm(termText) !== null,
    3: true,
  }

  /** The open step's mistake, or null once it may fold. */
  function stepError(step: Step): string | null {
    if (step === 1) {
      return typedShare(shareText) === null ? MORTGAGE_PLAN_FORM.primeShareInvalid : null
    }
    if (step === 2 && !byCeiling) {
      const months = typedTerm(termText)
      if (months === null || months < TERMS.min || months > TERMS.max) return termOutOfRange(TERMS)
    }
    return null
  }

  /** Folds the open step and opens the one the person was at, or the next. */
  function moveOn() {
    const mistake = stepError(open)
    setError(mistake)
    if (mistake !== null) return
    const next = (reached > open ? reached : open + 1) as Step
    setReached(next)
    setOpen(next)
  }

  /** The line the folded step shows. */
  function foldedLine(step: Step): string {
    if (step === 1) {
      if (amount === null) throw new Error('a step folds only once its amount is given')
      return MORTGAGE_PLAN_FORM.folded.amount(groupTypedAmount(amount), shareText.trim())
    }
    if (byCeiling) return MORTGAGE_PLAN_FORM.folded.ceiling(ceilingText)
    const months = typedTerm(termText)
    if (months === null) throw new Error('a step folds only once its term is given')
    return MORTGAGE_PLAN_FORM.folded.months(months)
  }

  /** The plan the form holds, or the text of what is wrong with it. */
  function built(): MortgagePlan | string {
    if (amount === null) throw new Error('the button is enabled only once an amount is given')
    const share = typedShare(shareText)
    if (share === null) return MORTGAGE_PLAN_FORM.primeShareInvalid
    let offered: { offer?: MortgageOffer } = {}
    if (offerOpen) {
      const offer = builtOffer(offerText)
      if (typeof offer === 'string') return offer
      offered = { offer }
    }
    if (byCeiling) {
      const limit = typedAmount(ceilingText)
      if (limit === null) throw new Error('the button waits for a maximum payment')
      return { amount, prime_share: share, payment_limit: limit, ...offered }
    }
    const months = typedTerm(termText)
    if (months === null || months < TERMS.min || months > TERMS.max) return termOutOfRange(TERMS)
    return { amount, prime_share: share, term_months: months, ...offered }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (open !== 3) {
      moveOn()
      return
    }
    const plan = built()
    if (typeof plan === 'string') {
      setError(plan)
      return
    }
    setError(null)
    setBusy(true)
    try {
      await onSubmit(plan)
    } catch (caught) {
      if (!isRefusal(caught)) throw caught
      console.warn(`the mortgage plan was refused: ${caught.message}`)
      setError(MORTGAGE_PLAN_FORM.refused)
    } finally {
      setBusy(false)
    }
  }

  const choose = (ceilingChosen: boolean) => {
    setByCeiling(ceilingChosen)
    setError(null)
  }
  const amountId = `${id}-amount`
  const shareId = `${id}-share`
  const shareHintId = `${id}-share-hint`
  const ceilingId = `${id}-ceiling`
  const termId = `${id}-term`
  // An average margin is entered by an admin, so there may be none to hint at.
  const offerBox = (field: keyof OfferText, label: string, signed: boolean, average?: string) => {
    const boxId = `${id}-offer-${field}`
    const rate = field !== 'lender'
    return (
      <div className="opening-row">
        <label htmlFor={boxId}>{label}</label>
        <span className="field-input">
          <input
            id={boxId}
            type="text"
            inputMode={rate ? 'decimal' : undefined}
            // A margin's minus sign stays before its digits.
            dir={signed ? 'ltr' : undefined}
            className={signed ? 'signed-rate' : undefined}
            placeholder={average}
            value={offerText[field]}
            disabled={disabled}
            onChange={(event) => {
              const value = event.target.value
              setOfferText((text) => ({ ...text, [field]: value }))
            }}
          />
          {rate && <span className="unit">%</span>}
        </span>
      </div>
    )
  }
  const panels = {
    amount: (
      <div className="opening-panel">
        <div className="opening-row">
          <label htmlFor={amountId}>{MORTGAGE_PLAN_FORM.amount}</label>
          <span className="field-input">
            <GroupedAmountInput
              id={amountId}
              value={amountText}
              disabled={disabled}
              onChange={setAmountText}
              onBlur={() => setAmountLeft(true)}
            />
            <span className="unit">₪</span>
          </span>
        </div>
        {amountLeft && amount !== null && !amountValid && (
          <p className="field-error">{OPENING_AMOUNT_INVALID}</p>
        )}
        <div className="opening-row">
          <label htmlFor={shareId}>{MORTGAGE_PLAN_FORM.primeShare}</label>
          <span className="field-input">
            <input
              id={shareId}
              type="text"
              inputMode="decimal"
              aria-describedby={shareHintId}
              value={shareText}
              disabled={disabled}
              onChange={(event) => setShareText(event.target.value)}
            />
            <span className="unit">%</span>
          </span>
        </div>
        <p id={shareHintId} className="opening-hint">
          {MORTGAGE_PLAN_FORM.primeShareHint}
        </p>
      </div>
    ),
    term: (
      <div className="opening-panel">
        <CalculateBy
          name={`${id}-by`}
          byCeiling={byCeiling}
          disabled={disabled}
          onChoose={choose}
        />
        {byCeiling ? (
          <div className="opening-row">
            <label htmlFor={ceilingId}>{CEILING_LABEL}</label>
            <span className="field-input">
              <GroupedAmountInput
                id={ceilingId}
                value={ceilingText}
                disabled={disabled}
                onChange={setCeilingText}
              />
              <span className="unit">₪</span>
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
                placeholder={termBoxPlaceholder(TERMS)}
                value={termText}
                disabled={disabled}
                onChange={(event) => setTermText(event.target.value)}
              />
            </span>
          </div>
        )}
      </div>
    ),
    offer: (
      <div className="opening-panel">
        <label className="plan-offer-toggle">
          <input
            type="checkbox"
            checked={offerOpen}
            disabled={disabled}
            onChange={(event) => {
              setOfferOpen(event.target.checked)
              setError(null)
            }}
          />
          {MORTGAGE_PLAN_FORM.offer.toggle}
        </label>
        {offerOpen ? (
          <>
            {offerBox('lender', MORTGAGE_PLAN_FORM.offer.lender, false)}
            {offerBox('fixed', MORTGAGE_PLAN_FORM.offer.fixed, false, averages.fixed_rate)}
            {offerBox(
              'margin',
              MORTGAGE_PLAN_FORM.offer.primeMargin,
              true,
              averages.prime_margin ?? undefined,
            )}
            {offerBox('linked', MORTGAGE_PLAN_FORM.offer.linked, false, averages.linked_rate)}
          </>
        ) : (
          <p className="opening-hint">{MORTGAGE_PLAN_FORM.offer.closedHint}</p>
        )}
      </div>
    ),
  }
  return (
    <form
      className="term-form plan-form"
      hidden={hidden}
      noValidate
      onSubmit={(event) => void submit(event)}
    >
      {([1, 2] as const).map((step) =>
        step !== open && step <= reached ? (
          <button
            key={step}
            type="button"
            className="plan-step-folded"
            aria-expanded={false}
            disabled={disabled}
            onClick={() => {
              setError(null)
              setOpen(step)
            }}
          >
            {foldedLine(step)}
            <span className="plan-step-chevron" aria-hidden="true" />
          </button>
        ) : step === open ? (
          <Fragment key={step}>
            {step === 1 ? panels.amount : panels.term}
            {error !== null && <p className="field-error">{error}</p>}
            <div className="question-actions">
              <button type="submit" disabled={disabled || !ready[step]}>
                {CONTINUE}
              </button>
            </div>
          </Fragment>
        ) : null,
      )}
      {open === 3 && (
        <>
          {panels.offer}
          {error !== null && <p className="field-error">{error}</p>}
          <div className="question-actions">
            <button
              type="submit"
              className="primary"
              disabled={
                disabled ||
                !amountValid ||
                (byCeiling && !ceilingReady(ceilingText)) ||
                (offerOpen && Object.values(offerText).some((text) => text.trim() === ''))
              }
            >
              {offerOpen ? MORTGAGE_PLAN_FORM.offer.submit : MORTGAGE_PLAN_FORM.submit}
            </button>
          </div>
        </>
      )}
    </form>
  )
}
