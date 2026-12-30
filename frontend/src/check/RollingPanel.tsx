/**
 * The rolling type's part of the opening card: its four boxes, the limits of the plan they make
 * and the preview of its two loans.
 *
 * - RollingPanel: the boxes, each limit marked under the box it names
 * - typedPlan: the plan the boxes hold, once all four are within the limits
 * - RollingPreview: the two loans of that plan and what the car's sale leaves
 */
import { useId, useState } from 'react'
import type { RollingAmounts } from '../api/types.ts'
import { exceeds, isZero, subtractAmounts, sumAmounts, typedAmount } from '../money.ts'
import {
  FORM_INTRO_LEAD,
  LOAN_MAX_AMOUNT,
  LOAN_MIN_AMOUNT,
  ROLLING_CHAT_LINK,
  ROLLING_LABELS,
  ROLLING_LIMITS,
  ROLLING_MAX_YEARS,
  ROLLING_YEARS_PLACEHOLDER,
  ROLLING_MIN_BORROWED,
  ROLLING_MIN_YEARS,
  rollingPreview,
} from './copy.ts'
import { withValues } from './emphasis.tsx'
import { GroupedAmountInput } from './GroupedAmountInput.tsx'

export type RollingField = keyof RollingAmounts
/** The text each box of the rolling type holds. */
export type RollingTexts = Record<RollingField, string>

/** In the order the card shows them. */
const ROLLING_FIELDS: readonly RollingField[] = ['price', 'own_capital', 'years', 'sale_price']
export const EMPTY_ROLLING: RollingTexts = { price: '', own_capital: '', years: '', sale_price: '' }

/** The agent's refusal of a plan the card took; field is null when it names none of the boxes. */
export interface RollingRefusal {
  field: RollingField | null
  message: string
}

/** A limit the typed figures break: the box it is marked under, and the other box it compares that
 * one with, null when the box is at fault by itself. */
interface RollingFault {
  field: RollingField
  against: RollingField | null
  message: string
}

/** The whole years a box holds, within the limits; null otherwise. */
function typedYears(text: string): number | null {
  if (!/^\d+$/.test(text.trim())) return null
  const years = Number(text)
  return years >= ROLLING_MIN_YEARS && years <= ROLLING_MAX_YEARS ? years : null
}

/** The positive decimal a box holds; null otherwise. */
function positiveAmount(text: string): string | null {
  const amount = typedAmount(text)
  return amount === null || isZero(amount) ? null : amount
}

/**
 * The first limit the typed figures break, null when they break none; a limit on a box still empty
 * is not judged. The limits, their order and the box each one names are those of the agent's
 * RollingPlan, in backend/src/loan_agent/domain/models.py.
 */
function rollingFault(texts: RollingTexts): RollingFault | null {
  const fault = (
    field: RollingField,
    against: RollingField | null,
    limit: keyof typeof ROLLING_LIMITS,
  ): RollingFault => ({ field, against, message: ROLLING_LIMITS[limit] })
  const lessThanAbove = (amount: string, base: string, gap: string) =>
    exceeds(sumAmounts([base, gap]), amount)
  const moreThanAbove = (amount: string, base: string, gap: string) =>
    exceeds(amount, sumAmounts([base, gap]))

  if (texts.years.trim() !== '' && typedYears(texts.years) === null) {
    return fault('years', null, 'years')
  }
  for (const field of ['price', 'own_capital', 'sale_price'] as const) {
    if (texts[field].trim() !== '' && positiveAmount(texts[field]) === null) {
      return fault(field, null, 'notAnAmount')
    }
  }
  const price = positiveAmount(texts.price)
  const own = positiveAmount(texts.own_capital)
  const sale = positiveAmount(texts.sale_price)
  if (price !== null && own !== null && lessThanAbove(price, own, ROLLING_MIN_BORROWED)) {
    return fault('own_capital', 'price', 'borrowsTooLittle')
  }
  if (price !== null && sale !== null && lessThanAbove(price, sale, LOAN_MIN_AMOUNT)) {
    return fault('sale_price', 'price', 'regularTooSmall')
  }
  if (own !== null && sale !== null && lessThanAbove(sale, own, LOAN_MIN_AMOUNT)) {
    return fault('sale_price', 'own_capital', exceeds(sale, own) ? 'balloonTooSmall' : 'noBalloon')
  }
  if (price !== null && sale !== null && moreThanAbove(price, sale, LOAN_MAX_AMOUNT)) {
    return fault('price', 'sale_price', 'regularTooLarge')
  }
  if (own !== null && sale !== null && moreThanAbove(sale, own, LOAN_MAX_AMOUNT)) {
    return fault('sale_price', 'own_capital', 'balloonTooLarge')
  }
  return null
}

/** The plan the boxes hold; null until all four are filled within the limits. */
export function typedPlan(texts: RollingTexts): RollingAmounts | null {
  const price = positiveAmount(texts.price)
  const own_capital = positiveAmount(texts.own_capital)
  const years = typedYears(texts.years)
  const sale_price = positiveAmount(texts.sale_price)
  if (price === null || own_capital === null || years === null || sale_price === null) return null
  return rollingFault(texts) === null ? { price, own_capital, years, sale_price } : null
}

interface RollingPanelProps {
  texts: RollingTexts
  onChange: (field: RollingField, text: string) => void
  /** Why the agent refused the plan last sent; null when it did not. */
  refusal: RollingRefusal | null
  disabled: boolean
  /** Starts building the plan in the chat instead; null once the chat is building it. */
  onChat: (() => void) | null
}

/** The rolling type's four boxes, under a line that leads to the chat instead. A limit is marked
 * once the person has left the boxes it compares, not while they first type them. */
export function RollingPanel({ texts, onChange, refusal, disabled, onChat }: RollingPanelProps) {
  const id = useId()
  // Boxes already filled when the person comes back from another type count as left.
  const [left, setLeft] = useState(ROLLING_FIELDS.filter((field) => texts[field] !== ''))
  const fault = rollingFault(texts)
  const faultMarked =
    fault !== null &&
    left.includes(fault.field) &&
    (fault.against === null || left.includes(fault.against))
  const marked = faultMarked ? fault : refusal
  const errorId = `${id}-error`

  return (
    <div className="opening-panel">
      {onChat !== null && (
        <p className="opening-hint">
          {FORM_INTRO_LEAD}
          <button
            type="button"
            className="link-button opening-chat-link"
            disabled={disabled}
            onClick={onChat}
          >
            {ROLLING_CHAT_LINK}
          </button>
          .
        </p>
      )}
      {ROLLING_FIELDS.map((field) => {
        const invalid = marked?.field === field
        const attributes = {
          id: `${id}-${field}`,
          disabled,
          'aria-invalid': invalid,
          'aria-describedby': invalid ? errorId : undefined,
          onBlur: () =>
            setLeft((fields) => (fields.includes(field) ? fields : [...fields, field])),
        }
        return (
          <div key={field} className="opening-row">
            <label htmlFor={attributes.id}>{ROLLING_LABELS[field]}</label>
            <span className="field-input">
              {field === 'years' ? (
                <input
                  {...attributes}
                  type="text"
                  inputMode="numeric"
                  dir="ltr"
                  className="rolling-years"
                  placeholder={ROLLING_YEARS_PLACEHOLDER}
                  value={texts.years}
                  onChange={(event) => onChange('years', event.target.value)}
                />
              ) : (
                <>
                  <GroupedAmountInput
                    {...attributes}
                    value={texts[field]}
                    onChange={(text) => onChange(field, text)}
                  />
                  <span className="unit">₪</span>
                </>
              )}
            </span>
            {invalid && (
              <p id={errorId} className="field-error">
                {marked.message}
              </p>
            )}
          </div>
        )
      })}
      {marked !== null && marked.field === null && <p className="field-error">{marked.message}</p>}
    </div>
  )
}

/** The two loans of a valid plan and what the sale leaves, stated before the card is sent. */
export function RollingPreview({ plan }: { plan: RollingAmounts }) {
  const lines = rollingPreview(
    plan.years * 12,
    subtractAmounts(plan.price, plan.sale_price),
    subtractAmounts(plan.sale_price, plan.own_capital),
    plan.own_capital,
  )
  return (
    <div className="opening-panel opening-preview">
      <p>{withValues(lines.heading)}</p>
      <p>{withValues(lines.regular)}</p>
      <p>{withValues(lines.balloon)}</p>
      <p>{withValues(lines.outcome)}</p>
    </div>
  )
}
