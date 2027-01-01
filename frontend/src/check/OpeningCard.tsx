import { type FormEvent, type KeyboardEvent, useEffect, useId, useState } from 'react'
import { RollingPlanRefused } from '../api/checks.ts'
import type { RollingAmounts } from '../api/types.ts'
import { exceeds, subtractAmounts, typedAmount } from '../money.ts'
import {
  CONTINUE,
  GOAL_MAX_LENGTH,
  goalCount,
  LARGE_LOAN_AMOUNT,
  LARGE_LOAN_GO_ON,
  LARGE_LOAN_WARNING,
  LOAN_MAX_AMOUNT,
  LOAN_MIN_AMOUNT,
  OPENING_AMOUNT_INVALID,
  OPENING_AMOUNT_LABEL,
  OPENING_EXPLANATION,
  MORTGAGE_PURPOSE,
  OPENING_GOAL_HINT,
  OPENING_GOAL_LABEL,
  OPENING_TITLE,
  OPENING_TYPE_CHOICES,
  OPENING_TYPE_HINTS,
  OPENING_TYPE_LABEL,
  REGULAR_TYPE,
  ROLLING_NOT_BUILT,
  ROLLING_TYPE,
  ROLLING_VALUE_REFUSED,
} from './copy.ts'
import { WordsHint } from './AskHint.tsx'
import { GroupedAmountInput } from './GroupedAmountInput.tsx'
import { ApiException } from '../api/client.ts'
import { isRefusal } from './rejection.ts'
import {
  EMPTY_ROLLING,
  type RollingField,
  RollingPanel,
  RollingPreview,
  type RollingRefusal,
  typedPlan,
} from './RollingPanel.tsx'

/** Whether the analyzer takes a loan, or a mortgage, of amount. */
export function inLoanRange(amount: string): boolean {
  return !exceeds(LOAN_MIN_AMOUNT, amount) && !exceeds(amount, LOAN_MAX_AMOUNT)
}

/** A folder refused since the check is no longer new. */
function isConflict(error: unknown): error is ApiException {
  return error instanceof ApiException && error.status === 409
}

interface Props {
  /**
   * Takes the loan's goal, null when the person typed none, and its amount. Resolves true once
   * the loan is sent, and the card then stays disabled until the conversation
   * replaces it; false when it was not sent, so the person may press again. Rejects with a 422
   * ApiException when the loan is refused. Its detail is the server's English reason for the
   * model, so the card logs it and shows its own line.
   */
  onSubmit: (purpose: string | null, amount: string) => Promise<boolean>
  /**
   * Takes a rolling check's plan and its goal, null when the person typed none; resolves and
   * disables the card as onSubmit does. Rejects with RollingPlanRefused when a figure makes no
   * plan, which the card marks at its box, and with another 422 ApiException when the plan is
   * refused for no figure of it.
   */
  onRolling: (plan: RollingAmounts, purpose: string | null) => Promise<boolean>
  /** Asks to build a rolling plan in the chat; the card stays usable whether or not it was sent. */
  onRollingChat: () => Promise<boolean>
  /** The chat is building a rolling plan, so the card opens on that type and offers it no more. */
  rollingChat: boolean
  /** The type the card opens on, for a check opened from another of that type; null for none. */
  initialType: string | null
  /** The chat beside the card is answering, and the server takes no other request until it ends. */
  turnRunning: boolean
  /**
   * Makes the check a mortgage folder; resolves and disables the card as onSubmit does. Rejects
   * with a 409 ApiException when the check is no longer new, as another tab may have made it.
   */
  onFolder: () => Promise<boolean>
  /** The account's first check, whose card says what it settles and what the check does next. */
  explained: boolean
}

/**
 * The card a new check opens with, in panels: the type of loan, each explained in a hover tooltip,
 * then for a regular loan its amount, typed in one box, and its goal, a few words that only name
 * the check in the checks list and may be left empty. A rolling loan has four boxes in place of the
 * amount (RollingPanel), and a preview of its two loans once the four are valid; the plan may be
 * built in the chat instead, and the card then stays above the conversation until it or the chat
 * settles what the check is. The panels under the type and the button show once a type is chosen,
 * and stay, since a chosen type can change but not be unset. A check opened from a reply of
 * another check starts on that check's type (initialType). The mortgage type has no panel under
 * it: its button makes the check a mortgage folder, where the person loads the mortgage they hold
 * from its payoff statement or plans a new one, and a held mortgage has no amount to ask for. For
 * the other two the button is enabled only while the figures are valid: one out of range is marked
 * once the person leaves its box. A sum borrowed above LARGE_LOAN_AMOUNT shows a warning, and the
 * button then waits for the box that says to go on with that sum. For every type it is disabled
 * while a turn runs. A valid card is sent once, with its amounts as decimal strings.
 */
export function OpeningCard({
  onSubmit,
  onRolling,
  onRollingChat,
  rollingChat,
  initialType,
  turnRunning,
  onFolder,
  explained,
}: Props) {
  const id = useId()
  const [type, setType] = useState<string | null>(rollingChat ? ROLLING_TYPE : initialType)
  const mortgage = type === MORTGAGE_PURPOSE
  const rolling = type === ROLLING_TYPE
  const [loanText, setLoanText] = useState('')
  const [rollingTexts, setRollingTexts] = useState(EMPTY_ROLLING)
  const [rollingRefusal, setRollingRefusal] = useState<RollingRefusal | null>(null)
  const [goalText, setGoalText] = useState('')
  // An amount out of range is marked once the person leaves its box, not while they type it.
  const [left, setLeft] = useState(false)
  const [rejection, setRejection] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const amount = typedAmount(loanText)
  const amountValid = amount !== null && inLoanRange(amount)
  const outOfRange = amount !== null && !amountValid
  const plan = typedPlan(rollingTexts)
  // The sum the check borrows in all, once its figures are valid: a rolling plan's two loans.
  const rollingBorrowed = plan === null ? null : subtractAmounts(plan.price, plan.own_capital)
  const borrowed = rolling ? rollingBorrowed : amountValid ? amount : null
  const large = !mortgage && borrowed !== null && exceeds(borrowed, LARGE_LOAN_AMOUNT)
  // The large sum the person said to go on with; another sum typed after it asks again.
  const [acceptedLarge, setAcceptedLarge] = useState<string | null>(null)
  const goesOn = acceptedLarge === borrowed
  const valid = mortgage || (rolling ? plan !== null : amountValid)
  const ready = valid && (!large || goesOn)

  /** Sends the card, disabled from here on unless it was not sent; a refusal the card expects is
   * logged and handed to onRefused. */
  async function deliver(
    what: string,
    request: () => Promise<boolean>,
    isExpected: (error: unknown) => error is ApiException,
    onRefused: (refusal: ApiException) => void,
  ) {
    setBusy(true)
    try {
      if (!(await request())) setBusy(false)
    } catch (caught) {
      setBusy(false)
      if (!isExpected(caught)) throw caught
      console.warn(`${what} was refused: ${caught.message}`)
      onRefused(caught)
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!ready) throw new Error('the button is enabled only once the figures are valid')
    const typedGoal = goalText.trim()
    const goal = typedGoal === '' ? null : typedGoal
    if (mortgage) {
      setRejection(null)
      await deliver('the mortgage folder', onFolder, isConflict, () => undefined)
    } else if (rolling) {
      if (plan === null) throw new Error('a ready rolling card holds a plan')
      setRollingRefusal(null)
      await deliver('the rolling plan', () => onRolling(plan, goal), isRefusal, (refusal) =>
        setRollingRefusal(
          refusal instanceof RollingPlanRefused
            ? { field: refusal.field, message: ROLLING_VALUE_REFUSED }
            : { field: null, message: ROLLING_NOT_BUILT },
        ),
      )
    } else {
      if (amount === null) throw new Error('a ready loan card holds an amount')
      setRejection(null)
      await deliver('the opening loan', () => onSubmit(goal, amount), isRefusal, () =>
        setRejection(OPENING_AMOUNT_INVALID),
      )
    }
  }

  async function openChat() {
    setBusy(true)
    await onRollingChat()
    setBusy(false)
  }

  function changeRolling(field: RollingField, text: string) {
    setRollingTexts((texts) => ({ ...texts, [field]: text }))
    setRollingRefusal(null)
  }

  /** A form whose button is disabled takes no Enter, so on a card not yet ready Enter in a box
   * goes to the next box, as Tab does. A ready card is sent, as any form is. */
  function nextBoxOnEnter(event: KeyboardEvent<HTMLFormElement>) {
    if (event.key !== 'Enter' || ready || !(event.target instanceof HTMLInputElement)) return
    if (event.target.type !== 'text') return
    event.preventDefault()
    const boxes = [
      ...event.currentTarget.querySelectorAll<HTMLInputElement>('input[type="text"]:enabled'),
    ]
    boxes[boxes.indexOf(event.target) + 1]?.focus()
  }

  const loanId = `${id}-loan`
  // A card that opens on the regular type is ready for its amount, so the box takes the cursor.
  useEffect(() => {
    if (initialType === REGULAR_TYPE) document.getElementById(loanId)?.focus()
  }, [initialType, loanId])
  const goalId = `${id}-goal`
  const goalHintId = `${id}-goal-hint`
  return (
    <form
      className="bubble bubble-assistant bubble-question opening-card"
      noValidate
      onSubmit={(event) => void submit(event)}
      onKeyDown={nextBoxOnEnter}
    >
      <p className="question-label">{OPENING_TITLE}</p>
      {explained && <p className="opening-explanation">{OPENING_EXPLANATION}</p>}

      <div className="opening-panel">
        <fieldset className="opening-row">
          <legend>
            <WordsHint
              text={OPENING_TYPE_CHOICES.map((choice) => (
                <span key={choice} className="opening-types-hint">
                  <strong>{choice}</strong>: {OPENING_TYPE_HINTS[choice]}
                </span>
              ))}
            >
              {OPENING_TYPE_LABEL}
            </WordsHint>
          </legend>
          <span className="opening-choices">
            {OPENING_TYPE_CHOICES.map((choice) => (
              <label key={choice} className="opening-choice" title={OPENING_TYPE_HINTS[choice]}>
                <input
                  type="radio"
                  name={`${id}-type`}
                  checked={type === choice}
                  onChange={() => setType(choice)}
                />
                {choice}
              </label>
            ))}
          </span>
        </fieldset>
      </div>

      {type !== null && (
        <>
          {!mortgage && (
            <>
              {rolling ? (
                <RollingPanel
                  texts={rollingTexts}
                  onChange={changeRolling}
                  refusal={rollingRefusal}
                  disabled={busy}
                  onChat={rollingChat ? null : () => void openChat()}
                />
              ) : (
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
              <div className="opening-panel">
                <div className="opening-row">
                  <label htmlFor={goalId}>{OPENING_GOAL_LABEL}</label>
                  <span className="field-input">
                    <input
                      id={goalId}
                      type="text"
                      maxLength={GOAL_MAX_LENGTH}
                      aria-describedby={goalHintId}
                      disabled={rolling && busy}
                      value={goalText}
                      onChange={(event) => setGoalText(event.target.value)}
                    />
                  </span>
                </div>
                <p className="opening-hint opening-goal-hint">
                  <span id={goalHintId}>{OPENING_GOAL_HINT}</span>
                  <span>{goalCount(goalText.length)}</span>
                </p>
              </div>
              {rolling && plan !== null && <RollingPreview plan={plan} />}
              {large && (
                <div className="opening-panel large-loan">
                  <p>{LARGE_LOAN_WARNING}</p>
                  <label>
                    <input
                      type="checkbox"
                      checked={goesOn}
                      disabled={busy}
                      onChange={(event) => setAcceptedLarge(event.target.checked ? borrowed : null)}
                    />
                    {LARGE_LOAN_GO_ON}
                  </label>
                </div>
              )}
            </>
          )}

          <div className="question-actions">
            <button type="submit" className="primary" disabled={busy || turnRunning || !ready}>
              {CONTINUE}
            </button>
          </div>
        </>
      )}
    </form>
  )
}
