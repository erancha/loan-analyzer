import { type FormEvent, useId, useState } from 'react'
import { exceeds, normaliseMoneyInput, subtractAmounts } from '../money.ts'
import {
  CONTINUE,
  LOAN_MAX_AMOUNT,
  LOAN_MIN_AMOUNT,
  OPENING_AMOUNT_INVALID,
  OPENING_CAPITAL_COVERS,
  OPENING_CAPITAL_LABEL,
  OPENING_EXPLANATION,
  OPENING_MODE,
  OPENING_MODE_LABEL,
  MORTGAGE_PURPOSE,
  OPENING_PRICE_LABEL,
  OPENING_PURPOSE_LABEL,
  OPENING_TITLE,
  openingLoanLine,
  SKIP_TO_FOLDER,
  OPENING_PURPOSE_CHOICES,
  OPENING_PURPOSE_HINTS,
} from './copy.ts'
import { GroupedAmountInput } from './GroupedAmountInput.tsx'
import { ApiException } from '../api/client.ts'
import { isRefusal } from './rejection.ts'

type Mode = keyof typeof OPENING_MODE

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
   * Makes the check a mortgage folder, whose plan form opens with amount when one is given;
   * resolves and disables the card as onSubmit does. Rejects with a 409 ApiException when the
   * check is no longer new, as another tab may have made it.
   */
  onSkip: (amount: string | null) => Promise<boolean>
  /** The account's first check, whose card says what it settles and what the check does next. */
  explained: boolean
}

/**
 * The card a new check opens with, in two panels: the loan's goal, one of which is a mortgage and
 * some of which explain themselves in a hover tooltip, and its amount, typed directly or worked out
 * from the purchase price less the person's own capital, a choice a mortgage is not given. The
 * amount panel and the button show once a goal is chosen, and stay, since a chosen goal can change
 * but not be unset.
 * The button is enabled only while the amount is valid: own capital that covers the price is
 * marked as it is typed, and an amount out of range once the person leaves its boxes. A valid
 * card is sent once, with the amount as a decimal string, except a mortgage's: its amount makes
 * the check a mortgage folder, whose form plans a new mortgage of that amount. Beside a mortgage
 * goal a skip button, enabled with no amount, makes the check a mortgage folder too, where the
 * person pastes the tracks of a whole mortgage or plans one.
 */
export function OpeningCard({ onSubmit, onSkip, explained }: Props) {
  const id = useId()
  const [purpose, setPurpose] = useState<string | null>(null)
  const [chosenMode, setMode] = useState<Mode>('loan')
  const mortgage = purpose === MORTGAGE_PURPOSE
  // A track of a mortgage is given by its amount alone: a price less own capital describes a
  // purchase a consumer loan pays for.
  const mode = mortgage ? 'loan' : chosenMode
  const [loanText, setLoanText] = useState('')
  const [priceText, setPriceText] = useState('')
  const [capitalText, setCapitalText] = useState('')
  // An amount out of range is marked once the person leaves its boxes, not while they type it.
  const [left, setLeft] = useState(false)
  const [rejection, setRejection] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const price = typedAmount(priceText)
  const capital = typedAmount(capitalText)
  const covers = mode === 'price' && price !== null && capital !== null && !exceeds(price, capital)
  const priced = mode === 'price' && price !== null && capital !== null && !covers
  const amount =
    mode === 'loan' ? typedAmount(loanText) : priced ? subtractAmounts(price, capital) : null
  const amountValid = amount !== null && inLoanRange(amount)
  const outOfRange = amount !== null && !amountValid

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (purpose === null || amount === null || !amountValid) {
      throw new Error('the button is enabled only once the goal and a valid amount are given')
    }
    if (mortgage) {
      await makeFolder(amount)
      return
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

  async function makeFolder(planAmount: string | null) {
    setRejection(null)
    setBusy(true)
    try {
      if (!(await onSkip(planAmount))) setBusy(false)
    } catch (caught) {
      setBusy(false)
      if (!(caught instanceof ApiException && caught.status === 409)) throw caught
      console.warn(`the mortgage folder was refused: ${caught.message}`)
    }
  }

  const loanId = `${id}-loan`
  const priceId = `${id}-price`
  const capitalId = `${id}-capital`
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
          <div className="opening-panel" onBlur={() => setLeft(true)}>
            {!mortgage && (
              <fieldset className="opening-row">
                <legend>{OPENING_MODE_LABEL}</legend>
                <span className="opening-choices">
                  {(Object.keys(OPENING_MODE) as Mode[]).map((choice) => (
                    <label key={choice} className="opening-choice">
                      <input
                        type="radio"
                        name={`${id}-mode`}
                        checked={mode === choice}
                        onChange={() => setMode(choice)}
                      />
                      {OPENING_MODE[choice]}
                    </label>
                  ))}
                </span>
              </fieldset>
            )}

            {mode === 'loan' ? (
              <div className="opening-row">
                <label htmlFor={loanId}>{OPENING_MODE.loan}</label>
                <span className="field-input">
                  <GroupedAmountInput id={loanId} value={loanText} onChange={setLoanText} />
                  <span className="unit">₪</span>
                </span>
              </div>
            ) : (
              <>
                <div className="opening-row">
                  <label htmlFor={priceId}>{OPENING_PRICE_LABEL}</label>
                  <span className="field-input">
                    <GroupedAmountInput id={priceId} value={priceText} onChange={setPriceText} />
                    <span className="unit">₪</span>
                  </span>
                </div>
                <div className="opening-row">
                  <label htmlFor={capitalId}>{OPENING_CAPITAL_LABEL}</label>
                  <span className="field-input">
                    <GroupedAmountInput
                      id={capitalId}
                      value={capitalText}
                      onChange={setCapitalText}
                    />
                    <span className="unit">₪</span>
                  </span>
                </div>
                {amount !== null && <p className="opening-hint">{openingLoanLine(amount)}</p>}
              </>
            )}
            {covers && <p className="field-error">{OPENING_CAPITAL_COVERS}</p>}
            {left && outOfRange && <p className="field-error">{OPENING_AMOUNT_INVALID}</p>}
            {rejection !== null && <p className="field-error">{rejection}</p>}
          </div>

          <div className="question-actions">
            <button type="submit" className="primary" disabled={busy || !amountValid}>
              {CONTINUE}
            </button>
            {mortgage && (
              <button type="button" disabled={busy} onClick={() => void makeFolder(null)}>
                {SKIP_TO_FOLDER}
              </button>
            )}
          </div>
        </>
      )}
    </form>
  )
}
