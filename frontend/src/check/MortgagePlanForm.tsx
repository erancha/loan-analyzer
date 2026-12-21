import { type FormEvent, useId, useState } from 'react'
import type { MortgagePlan } from '../api/checks.ts'
import { CalculateBy } from './CalculateBy.tsx'
import {
  CEILING_LABEL,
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
  /** Resolves true once the plan is sent; rejects with a 422 for a plan the server refuses. */
  onSubmit: (plan: MortgagePlan) => Promise<boolean>
}

const TERMS = termRange(true)
// A percent of two decimals at most; its range is checked apart, as a number.
const SHARE = /^\d{1,2}(\.\d{1,2})?$/

/** The typed prime share as the server takes it; null for any text that is no percent from 0 to
 * MAX_PRIME_SHARE. */
function typedShare(text: string): string | null {
  const share = text.trim()
  return SHARE.test(share) && Number(share) <= Number(MAX_PRIME_SHARE) ? share : null
}

/**
 * The form an empty mortgage folder opens to plan a new mortgage: its amount, the largest part of
 * it at a prime rate, and the term or the largest monthly payment that decides the term. Its
 * fields sit in two panels, the amount and the way the term is decided, as the new-loan card's do,
 * so the two forms look alike.
 */
export function MortgagePlanForm({ hidden, live, initialAmount, onSubmit }: Props) {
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
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const amount = typedAmount(amountText)
  const amountValid = amount !== null && inLoanRange(amount)
  const disabled = busy || !live

  /** The plan the form holds, or the text of what is wrong with it. */
  function built(): MortgagePlan | string {
    if (amount === null) throw new Error('the button is enabled only once an amount is given')
    const share = typedShare(shareText)
    if (share === null) return MORTGAGE_PLAN_FORM.primeShareInvalid
    if (byCeiling) {
      const limit = typedAmount(ceilingText)
      if (limit === null) throw new Error('the button waits for a maximum payment')
      return { amount, prime_share: share, payment_limit: limit }
    }
    const months = typedTerm(termText)
    if (months === null || months < TERMS.min || months > TERMS.max) return termOutOfRange(TERMS)
    return { amount, prime_share: share, term_months: months }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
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
  return (
    <form
      className="term-form plan-form"
      hidden={hidden}
      noValidate
      onSubmit={(event) => void submit(event)}
    >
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
      {error !== null && <p className="field-error">{error}</p>}
      <div className="question-actions">
        <button
          type="submit"
          className="primary"
          disabled={disabled || !amountValid || (byCeiling && !ceilingReady(ceilingText))}
        >
          {MORTGAGE_PLAN_FORM.submit}
        </button>
      </div>
    </form>
  )
}
