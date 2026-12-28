import { type FormEvent, useId, useState } from 'react'
import { exceeds, normaliseMoneyInput } from '../money.ts'
import {
  CONTINUE,
  LOAN_MAX_AMOUNT,
  LOAN_MIN_AMOUNT,
  OPENING_AMOUNT_INVALID,
  OPENING_AMOUNT_LABEL,
  OPENING_EXPLANATION,
  MORTGAGE_PURPOSE,
  OPENING_PURPOSE_LABEL,
  OPENING_TITLE,
  OPENING_PURPOSE_CHOICES,
  OPENING_PURPOSE_HINTS,
} from './copy.ts'
import { GroupedAmountInput } from './GroupedAmountInput.tsx'
import { ApiException } from '../api/client.ts'
import { isRefusal } from './rejection.ts'

/** The decimal a box holds; null when it is empty or no number. */
export function typedAmount(text: string): string | null {
  try {
    return normaliseMoneyInput(text)
  } catch (caught) {
    if (caught instanceof RangeError) return null
    throw caught
  }
}

/** Whether the analyzer takes a loan, or a mortgage, of amount. */
export function inLoanRange(amount: string): boolean {
  return !exceeds(LOAN_MIN_AMOUNT, amount) && !exceeds(amount, LOAN_MAX_AMOUNT)
}

interface Props {
  /**
   * Resolves true once the loan is sent, and the card then stays disabled until the conversation
   * replaces it; false when it was not sent, so the person may press again. Rejects with a 422
   * ApiException when the loan is refused. Its detail is the server's English reason for the
   * model, so the card logs it and shows its own line.
   */
  onSubmit: (purpose: string, amount: string) => Promise<boolean>
  /**
   * Makes the check a mortgage folder; resolves and disables the card as onSubmit does. Rejects
   * with a 409 ApiException when the check is no longer new, as another tab may have made it.
   */
  onFolder: () => Promise<boolean>
  /** The account's first check, whose card says what it settles and what the check does next. */
  explained: boolean
}

/**
 * The card a new check opens with, in two panels: the loan's goal, one of which is a mortgage and
 * some of which explain themselves in a hover tooltip, and its amount, typed in one box. The amount
 * panel and the button show once a goal is chosen, and stay, since a chosen goal can change but
 * not be unset.
 * A mortgage goal has no amount panel: its button makes the check a mortgage folder, where the
 * person loads the mortgage they hold from its payoff statement or plans a new one, and a held
 * mortgage has no amount to ask for.
 * For any other goal the button is enabled only while the amount is valid: an amount out of range
 * is marked once the person leaves its box. A valid card is sent once, with the amount as a
 * decimal string.
 */
export function OpeningCard({ onSubmit, onFolder, explained }: Props) {
  const id = useId()
  const [purpose, setPurpose] = useState<string | null>(null)
  const mortgage = purpose === MORTGAGE_PURPOSE
  const [loanText, setLoanText] = useState('')
  // An amount out of range is marked once the person leaves its box, not while they type it.
  const [left, setLeft] = useState(false)
  const [rejection, setRejection] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const amount = typedAmount(loanText)
  const amountValid = amount !== null && inLoanRange(amount)
  const outOfRange = amount !== null && !amountValid

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (mortgage) {
      await makeFolder()
      return
    }
    if (purpose === null || amount === null || !amountValid) {
      throw new Error('the button is enabled only once the goal and a valid amount are given')
    }
    setRejection(null)
    setBusy(true)
    try {
      if (!(await onSubmit(purpose, amount))) setBusy(false)
    } catch (caught) {
      setBusy(false)
      if (!isRefusal(caught)) throw caught
      console.warn(`the opening loan was refused: ${caught.message}`)
      setRejection(OPENING_AMOUNT_INVALID)
    }
  }

  async function makeFolder() {
    setRejection(null)
    setBusy(true)
    try {
      if (!(await onFolder())) setBusy(false)
    } catch (caught) {
      setBusy(false)
      if (!(caught instanceof ApiException && caught.status === 409)) throw caught
      console.warn(`the mortgage folder was refused: ${caught.message}`)
    }
  }

  const loanId = `${id}-loan`
  return (
    <form
      className="bubble bubble-assistant bubble-question opening-card"
      noValidate
      onSubmit={(event) => void submit(event)}
    >
      <p className="question-label">{OPENING_TITLE}</p>
      {explained && <p className="opening-explanation">{OPENING_EXPLANATION}</p>}

      <div className="opening-panel">
        <fieldset className="opening-row">
          <legend>{OPENING_PURPOSE_LABEL}</legend>
          <span className="opening-choices">
            {OPENING_PURPOSE_CHOICES.map((choice) => (
                <label
                  key={choice}
                  className="opening-choice"
                  title={OPENING_PURPOSE_HINTS[choice]}
                >
                  <input
                    type="radio"
                    name={`${id}-purpose`}
                    checked={purpose === choice}
                    onChange={() => setPurpose(choice)}
                  />
                  {choice}
                </label>
            ))}
          </span>
        </fieldset>
      </div>

      {purpose !== null && (
        <>
          {!mortgage && (
            <div className="opening-panel" onBlur={() => setLeft(true)}>
              <div className="opening-row">
                <label htmlFor={loanId}>{OPENING_AMOUNT_LABEL}</label>
                <span className="field-input">
                  <GroupedAmountInput id={loanId} value={loanText} onChange={setLoanText} />
                  <span className="unit">₪</span>
                </span>
              </div>
              {left && outOfRange && <p className="field-error">{OPENING_AMOUNT_INVALID}</p>}
              {rejection !== null && <p className="field-error">{rejection}</p>}
            </div>
          )}

          <div className="question-actions">
            <button
              type="submit"
              className="primary"
              disabled={busy || !(mortgage || amountValid)}
            >
              {CONTINUE}
            </button>
          </div>
        </>
      )}
    </form>
  )
}
