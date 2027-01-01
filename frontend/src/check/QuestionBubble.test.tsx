import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { ApiException } from '../api/client.ts'
import type { Finances, Question, TermBasis } from '../api/types.ts'
import {
  GOAL_MAX_LENGTH,
  LONGEST_TERM,
  PAYMENT_PLANNING,
  termRange,
  type TermRange,
} from './copy.ts'

import { MARKET_RATES, finances } from '../test/fixtures.ts'
import { wholeText } from '../test/wholeText.ts'
import type { QuestionEntry } from './events.ts'
import { QuestionBubble } from './QuestionBubble.tsx'

const LOAN_TERMS = termRange(false)

function entryFor(question: Question, leadIn: string | null = null): QuestionEntry {
  return { id: 'q-1', role: 'question', question, leadIn, answered: false }
}

const amountQuestion: Question = { field: 'amount', text: null, choices: null }

it('a money answer is saved and sent as a labelled line', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: 'net_fixed_income', text: null, choices: null })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  await user.type(screen.getByRole('textbox', { name: 'הכנסה קבועה' }), '8,000')
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onAnswer).toHaveBeenCalledWith({
    line: 'הכנסה קבועה: 8,000 ₪',
    update: { net_fixed_income: '8000' },
  })
})

it('a money box starts from the stored amount', () => {
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: 'net_fixed_income', text: null, choices: null })}
      live
      finances={finances}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(screen.getByRole('textbox', { name: 'הכנסה קבועה' })).toHaveValue('9,300')
})

it('normalises the typed amount; empty does not answer', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor(amountQuestion)}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onAnswer).not.toHaveBeenCalled()
  expect(screen.getByRole('textbox', { name: 'כמה צריך ללוות?' })).toBeInTheDocument()

  await user.type(screen.getByRole('textbox', { name: 'כמה צריך ללוות?' }), ' 12,500 ₪')
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onAnswer).toHaveBeenCalledWith({
    line: 'כמה צריך ללוות? 12,500 ₪',
    update: null,
  })
})

it('a fixed expenses answer is saved before its line is sent', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: 'fixed_expenses', text: null, choices: null })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  await user.type(screen.getByRole('textbox', { name: 'הוצאות קבועות' }), '4500')
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onAnswer).toHaveBeenCalledWith({
    line: 'הוצאות קבועות: 4,500 ₪',
    update: { fixed_expenses: '4500' },
  })
})

it('a typed goal, held to its length, sends no finances save', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: 'purpose', text: null, choices: null })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  const box = screen.getByRole('textbox', { name: 'מה רוצים לקנות?' })
  expect(box).toHaveAttribute('maxlength', String(GOAL_MAX_LENGTH))
  await user.type(box, 'רכב')
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onAnswer).toHaveBeenCalledWith({ line: 'מה רוצים לקנות? רכב', update: null })
})

it('the goal question has no choices, and may be skipped', async () => {
  const onAnswer = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: 'purpose', text: null, choices: null })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(screen.queryByRole('button', { name: 'רכב' })).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'דילוג' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'אחר' })).not.toBeInTheDocument()
  expect(onAnswer).not.toHaveBeenCalled()
})

it('a loan amount answer is a shekel line without a finances save', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: 'amount', text: null, choices: null })}
      live
      finances={finances}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  await user.type(screen.getByRole('textbox', { name: 'כמה צריך ללוות?' }), '55000')
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onAnswer).toHaveBeenCalledWith({ line: 'כמה צריך ללוות? 55,000 ₪', update: null })
})

it('a free question with choices renders them as buttons', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: null, text: 'חדש או משומש?', choices: ['חדש', 'משומש'] })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(screen.getByText('חדש או משומש?')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'משומש' })).toBeInTheDocument()
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'חדש' }))
  expect(onAnswer).toHaveBeenCalledWith({ line: 'חדש או משומש? חדש', update: null })
})

it('a free question without choices takes typed text', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: null, text: 'מאיזו שנה הרכב?', choices: null })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  await user.type(screen.getByRole('textbox', { name: 'מאיזו שנה הרכב?' }), '2019{Enter}')
  expect(onAnswer).toHaveBeenCalledWith({ line: 'מאיזו שנה הרכב? 2019', update: null })
})

it('a free question with choices has no skip', () => {
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({
        field: null,
        text: 'איזו הלוואה לקחת?',
        choices: ['110,000 ₪', '100,000 ₪'],
      })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(screen.getByRole('button', { name: '110,000 ₪' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'דילוג' })).not.toBeInTheDocument()
})

it('skip sends the skip line', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn()
  const onSkip = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: 'fixed_expenses', text: null, choices: null })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={onSkip}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  await user.click(screen.getByRole('button', { name: 'דילוג' }))
  expect(onSkip).toHaveBeenCalledWith('דילוג על: הוצאות קבועות')
  expect(onAnswer).not.toHaveBeenCalled()
})

it('a refused save stays on the question with its reason', async () => {
  const user = userEvent.setup()
  const onAnswer = vi
    .fn()
    .mockRejectedValue(new ApiException(422, 'amount cannot be negative'))
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor(amountQuestion)}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  await user.type(screen.getByRole('textbox', { name: 'כמה צריך ללוות?' }), '100')
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(
    await screen.findByText('הערך לא התקבל: amount cannot be negative'),
  ).toBeInTheDocument()
  expect(screen.getByRole('textbox', { name: 'כמה צריך ללוות?' })).toBeInTheDocument()
})

it('text that is not a number is refused before anything is sent', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn()
  const logged = vi.spyOn(console, 'error').mockImplementation(() => {})
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor(amountQuestion)}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  await user.type(screen.getByRole('textbox', { name: 'כמה צריך ללוות?' }), 'הרבה')
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(screen.getByText('הערך לא התקבל: אפשר להקליד רק מספר, למשל 12,500')).toBeInTheDocument()
  expect(onAnswer).not.toHaveBeenCalled()
  logged.mockRestore()
})

it('an unsaved answer keeps the question open without a message', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(false)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor(amountQuestion)}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  await user.type(screen.getByRole('textbox', { name: 'כמה צריך ללוות?' }), '100')
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onAnswer).toHaveBeenCalledOnce()
  expect(screen.getByRole('textbox', { name: 'כמה צריך ללוות?' })).toHaveValue('100')
  expect(screen.getByRole('button', { name: 'אישור' })).toBeEnabled()
  expect(document.querySelector('.field-error')).toBeNull()
})

it('a closed bubble shows the question without controls', () => {
  const { container } = render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor(amountQuestion, 'כמעט סיימנו.')}
      live={false}
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(container.firstElementChild).toHaveClass('bubble', 'bubble-assistant', 'bubble-question')
  expect(screen.getByText('כמעט סיימנו.')).toBeInTheDocument()
  expect(screen.getByText('כמה צריך ללוות?')).toBeInTheDocument()
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  expect(screen.queryByRole('button')).not.toBeInTheDocument()
})

it('a live bubble shows the lead-in, the label and its hint', () => {
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor(amountQuestion, 'עוד דבר אחד.')}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(screen.getByText('עוד דבר אחד.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'הסבר' })).toBeInTheDocument()
  expect(screen.getByRole('textbox', { name: 'כמה צריך ללוות?' })).toHaveAccessibleDescription(
    /סכום ההלוואה/,
  )
})

it('a term question shows its proposed term and first payment', () => {
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ kind: 'term', term_months: 60, first_payment: '812.4' })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(screen.getByText(wholeText(TERM_LINE))).toBeInTheDocument()
})

it("the term card's skip sends its own line, leaving the term for later", async () => {
  const onAnswer = vi.fn().mockResolvedValue(true)
  const onSkip = vi.fn().mockResolvedValue(true)
  renderTerm(null, onAnswer, onSkip)
  await userEvent.click(screen.getByRole('button', { name: 'עדיין לא החלטתי' }))
  expect(onSkip).toHaveBeenCalledExactlyOnceWith('אקבע החזר חודשי מרבי בהמשך.')
  expect(onAnswer).not.toHaveBeenCalled()
})

it('the first calculation leads with the payment it assumed, which needs no line under it', () => {
  renderTerm()
  expect(screen.getByText(wholeText(TERM_TITLE))).toBeInTheDocument()
  expect(document.querySelector('.card-note')).toBeNull()
})

it('the term card colours its values as a reply does', () => {
  renderTerm()
  const values = [...document.querySelectorAll('.bubble-question .reply-value')]
  expect(values.map((value) => value.textContent)).toEqual(['1,000 ₪', '60'])
})

it('a typed term leads with the term, a term worked out from a payment with the payment', () => {
  const { rerender } = render(termCard({ kind: 'typed' }))
  expect(screen.getByText(wholeText('60 חודשים · החזר (הנחת עבודה) 812 ₪'))).toBeInTheDocument()
  rerender(termCard({ kind: 'ceiling', amount: '2000', fits: true }))
  expect(screen.getByText(wholeText('החזר חודשי עד 2,000 ₪ · 60 חודשים'))).toBeInTheDocument()
})

it('a live term card says it is a calculation on the Bank of Israel average, not an offer', () => {
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({
        ...termQuestion,
        market: { rate: '7.9', month: '2026-08-01' },
      } as Question)}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  const full = screen.getByText(
    wholeText('חישוב לפי הריבית הממוצעת להלוואות, 7.9% (בנק ישראל, 08/2026)'),
  )
  const line = full.closest('.term-market')
  if (line === null) throw new Error('the note holds its full text')
  expect(line).toHaveTextContent(/^לא הצעה: /)
  // The stylesheet shows one of the two lengths, by the window's width.
  expect(full).toHaveClass('term-market-full')
  const short = within(line as HTMLElement).getByText(
    wholeText('חושב לפי\nממוצע בנק ישראל, 7.9%'),
  )
  expect(short).toHaveClass('term-market-short')
  expect(line.closest('.question-actions')).toContainElement(
    screen.getByRole('button', { name: 'אישור' }),
  )
  expect(line.closest('.bubble')).toHaveClass('term-card')
})

it('a term card stored without its basis shows the title alone', () => {
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ kind: 'term', term_months: 60, first_payment: '812.4' })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(document.querySelector('.card-note')).toBeNull()
})

it('the term card shows how a derived ceiling was reached beside its box', async () => {
  const user = userEvent.setup()
  const formula = '(50% מההפרש בין הכנסה של 10,000 ₪ להוצאות של 6,500 ₪)'
  renderTerm('1750', undefined, undefined, finances, formula)
  expect(screen.getByText(formula)).toBeInTheDocument()

  await user.clear(ceilingBox())
  await user.type(ceilingBox(), '2000')
  expect(screen.queryByText(formula)).toBeNull()
})

const termBasis = { kind: 'first_payment_target', amount: '1000', fits: true } as const
const TERM_LINE = '60 חודשים · החזר מ-812 ₪'
const TERM_TITLE = 'הנחת עבודה ראשונית: החזר חודשי עד 1,000 ₪ · 60 חודשים'
const termQuestion: Question = {
  kind: 'term',
  term_months: 60,
  first_payment: '812.4',
  basis: termBasis,
}

function termCard(basis: TermBasis) {
  return (
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ kind: 'term', term_months: 60, first_payment: '812.4', basis })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />
  )
}

it('marks the longest term in colour while the ceiling box is empty', async () => {
  const { container } = render(
    termCard({ kind: 'first_payment_target', amount: '500', fits: false }),
  )
  expect(container.querySelector('.card-note')).toHaveTextContent(
    `היא ${LONGEST_TERM}, וההחזר בה מתחיל בכ-812 ₪.`,
  )
  expect(container.querySelector('.longest-term')).toHaveTextContent(LONGEST_TERM)
  await userEvent.click(screen.getByRole('radio', { name: 'החזר חודשי מרבי' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'החזר חודשי מרבי' }), '2000')
  expect(container.querySelector('.card-note')).toHaveTextContent(LONGEST_TERM)
  expect(container.querySelector('.longest-term')).toBeNull()
})

function renderTerm(
  ceiling: string | null = null,
  onAnswer = vi.fn().mockResolvedValue(true),
  onSkip = vi.fn().mockResolvedValue(true),
  checkFinances: Finances | null = null,
  formula: string | null = null,
  range: TermRange = LOAN_TERMS,
) {
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={range}
      checkTerm={null}
      entry={entryFor(termQuestion)}
      live
      finances={checkFinances}
      ceiling={ceiling}
      ceilingFormula={formula}
      onAnswer={onAnswer}
      onSkip={onSkip}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  return onAnswer
}

const termBox = () => screen.getByRole('textbox', { name: 'מספר חודשים' })
const ceilingBox = () => screen.getByRole('textbox', { name: 'החזר חודשי מרבי' })
const confirm = (user: ReturnType<typeof userEvent.setup>) =>
  user.click(screen.getByRole('button', { name: 'אישור' }))

const chooseTerm = (user: ReturnType<typeof userEvent.setup>) =>
  user.click(screen.getByRole('radio', { name: 'מספר חודשים' }))

it('the term card opens on the maximum payment, at the check\'s ceiling, with no term box', () => {
  renderTerm('1000.00')
  expect(screen.getByRole('radio', { name: 'החזר חודשי מרבי' })).toBeChecked()
  expect(ceilingBox()).toHaveValue('1,000')
  expect(screen.queryByRole('textbox', { name: 'מספר חודשים' })).toBeNull()
  expect(screen.queryByRole('button', { name: PAYMENT_PLANNING })).toBeNull()
})

it('confirm with no maximum payment turns to the term, which the next confirm sends', async () => {
  const user = userEvent.setup()
  const onAnswer = renderTerm()
  await confirm(user)
  expect(onAnswer).not.toHaveBeenCalled()
  expect(screen.getByRole('radio', { name: 'מספר חודשים' })).toBeChecked()
  expect(termBox()).toHaveValue('60')
  await confirm(user)
  expect(onAnswer).toHaveBeenCalledWith({ line: 'אישור: 60 חודשים', term: 60, ceiling: null })
})

it('confirm waits for a typed maximum payment to reach three digits', async () => {
  const user = userEvent.setup()
  renderTerm()
  const button = screen.getByRole('button', { name: 'אישור' })
  expect(button).toBeEnabled()
  await user.type(ceilingBox(), '95')
  expect(button).toBeDisabled()
  await user.type(ceilingBox(), '0')
  expect(button).toBeEnabled()
})

it('a new maximum payment asks for a card worked out from it', async () => {
  const user = userEvent.setup()
  const onAnswer = renderTerm()
  await user.type(ceilingBox(), '1000')
  await confirm(user)
  expect(onAnswer).toHaveBeenCalledWith({ line: 'החזר חודשי מרבי: 1,000 ₪', ceiling: '1000' })
})

it('the check\'s own ceiling, left as it is, confirms the card\'s term', async () => {
  const user = userEvent.setup()
  const onAnswer = renderTerm('1000.00')
  await confirm(user)
  expect(onAnswer).toHaveBeenCalledWith({ line: 'אישור: 60 חודשים', term: 60, ceiling: null })
})

it('a near-miss card opens on its payment and confirms its term at that ceiling', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(true)
  const basis = {
    kind: 'shorter',
    amount: '1800',
    from_term_months: 30,
    worst_payment: '1805',
    above: '5',
    saving: '820',
  } as const
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ kind: 'term', term_months: 24, first_payment: '1804.53', basis })}
      live
      finances={null}
      ceiling="1800"
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(ceilingBox()).toHaveValue('1,805')
  await confirm(user)
  expect(onAnswer).toHaveBeenCalledWith({
    line: 'אישור: 24 חודשים, החזר חודשי מרבי: 1,805 ₪',
    term: 24,
    ceiling: '1805',
  })
})

it('choosing the term shows its box at the card\'s term in place of the payment', async () => {
  const user = userEvent.setup()
  const onAnswer = renderTerm()
  await chooseTerm(user)
  expect(termBox()).toHaveValue('60')
  expect(screen.queryByRole('textbox', { name: 'החזר חודשי מרבי' })).toBeNull()
  await confirm(user)
  expect(onAnswer).toHaveBeenCalledWith({ line: 'אישור: 60 חודשים', term: 60, ceiling: null })
})

it('another term confirms that term', async () => {
  const user = userEvent.setup()
  const onAnswer = renderTerm()
  await chooseTerm(user)
  await user.clear(termBox())
  await user.type(termBox(), '48')
  await confirm(user)
  expect(onAnswer).toHaveBeenCalledWith({ line: 'אישור: 48 חודשים', term: 48, ceiling: null })
})

it('a term outside 6–120 is refused', async () => {
  const user = userEvent.setup()
  const onAnswer = renderTerm()
  await chooseTerm(user)
  for (const bad of ['5', '121', '12.5', 'abc', '']) {
    await user.clear(termBox())
    if (bad !== '') await user.type(termBox(), bad)
    await confirm(user)
    expect(screen.getByText('אפשר להקליד מספר חודשים שלם בין 6 ל-120')).toBeInTheDocument()
  }
  expect(onAnswer).not.toHaveBeenCalled()
  for (const edge of ['6', '120']) {
    await user.clear(termBox())
    await user.type(termBox(), edge)
    await confirm(user)
  }
  expect(onAnswer).toHaveBeenCalledTimes(2)
})

it('a mortgage track\'s term card confirms 3 months, which a loan\'s refuses', async () => {
  const user = userEvent.setup()
  const onAnswer = renderTerm(null, undefined, undefined, null, null, termRange(true))
  await chooseTerm(user)
  expect(termBox()).toHaveAttribute('placeholder', '1–360')
  await user.clear(termBox())
  await user.type(termBox(), '3')
  await confirm(user)
  expect(onAnswer).toHaveBeenCalledWith({ line: 'אישור: 3 חודשים', term: 3, ceiling: null })
  cleanup()

  const refused = renderTerm()
  await chooseTerm(user)
  await user.clear(termBox())
  await user.type(termBox(), '3')
  await confirm(user)
  expect(screen.getByText('אפשר להקליד מספר חודשים שלם בין 6 ל-120')).toBeInTheDocument()
  expect(refused).not.toHaveBeenCalled()
})

it('the ceiling question offers the payment planning help, תכנון ההחזר', async () => {
  const user = userEvent.setup()
  const onSkip = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: 'payment_ceiling', text: null, choices: null })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={onSkip}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(screen.getByRole('button', { name: 'דילוג' })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'תכנון ההחזר' }))
  expect(onSkip).toHaveBeenCalledWith('תכנון ההחזר')
})

it('a ceiling question for a change above it opens on the new highest payment', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(true)
  const above = { ceiling: '3500', peak_payment: '6637' }
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({
        field: 'payment_ceiling',
        text: null,
        choices: null,
        above,
      })}
      live
      finances={null}
      ceiling="3500"
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(
    screen.getByText(
      'ההחזר החודשי הגבוה ביותר בהמלצה החדשה הוא 6,637 ₪, מעל התקרה שלך של 3,500 ₪.',
    ),
  ).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onAnswer).toHaveBeenCalledWith({
    line: expect.stringContaining('6,637 ₪'),
    update: null,
  })
})

it('an income answer hands its update with its line', async () => {
  const user = userEvent.setup()
  const onAnswer = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: 'net_fixed_income', text: null, choices: null })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  await user.type(screen.getByRole('textbox', { name: 'הכנסה קבועה' }), '9000')
  await user.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onAnswer).toHaveBeenCalledWith({
    line: 'הכנסה קבועה: 9,000 ₪',
    update: { net_fixed_income: '9000' },
  })
})

/** The terms card of a car loan under a ceiling of 2,000: 72 months as recommended, then 66 and
 * 60; only the 60-month worst-period payment passes the ceiling. */
const termsQuestion: Question = {
  kind: 'terms',
  direction: 'shorter',
  lender: 'Bank',
  source: 'offer',
  payment_ceiling: '2000',
  rows: [
    {
      term_months: 72,
      first_payment: '1645.51',
      peak_payment: '1645.51',
      worst_payment: '1799.00',
      total_paid: '118476.95',
    },
    {
      term_months: 66,
      first_payment: '1770.94',
      peak_payment: '1770.94',
      worst_payment: '1936.13',
      total_paid: '116881.98',
    },
    {
      term_months: 60,
      first_payment: '1921.68',
      peak_payment: '1921.68',
      worst_payment: '2100.93',
      total_paid: '115300.61',
    },
  ],
}

/** A balloon of 100,000 at 6% on the whole loan, whose lender allows up to 60 months, its current
 * term. */
const balloonTermsQuestion: Question = {
  kind: 'terms',
  direction: 'shorter',
  lender: 'Bank',
  source: 'offer',
  payment_ceiling: '2000',
  balloon: { current_term_months: 60, payment_changes: false },
  rows: [12, 24, 36, 48, 60].map((term) => ({
    term_months: term,
    first_payment: '500.00',
    peak_payment: '500.00',
    worst_payment: null,
    total_paid: `${100000 + term * 500}.00`,
    interest: `${term * 500}.00`,
    balloon_due: '100000.00',
  })),
}

/** The same balloon on a CPI-linked track, whose payment moves with the index and whose sum due at
 * the end grows with the term. */
const linkedBalloonQuestion: Question = {
  ...balloonTermsQuestion,
  balloon: { current_term_months: 30, payment_changes: true },
  rows: [
    { ...balloonTermsQuestion.rows[0], peak_payment: '510.00', balloon_due: '102000.00' },
    {
      ...balloonTermsQuestion.rows[1],
      term_months: 30,
      peak_payment: '525.00',
      balloon_due: '105100.00',
    },
  ],
}

/** The same balloon on a prime track: the payment can change though today's calculation, which
 * holds prime flat, has it level, and the sum due at the end is one for every term. */
const primeBalloonQuestion: Question = {
  ...balloonTermsQuestion,
  balloon: { current_term_months: 60, payment_changes: true },
  rows: balloonTermsQuestion.rows.map((row) => ({ ...row, worst_payment: '708.33' })),
}

function renderTerms(
  live: boolean,
  onAnswer = vi.fn().mockResolvedValue(true),
  question = termsQuestion,
) {
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor(question)}
      live={live}
      finances={null}
      ceiling="2000"
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  return onAnswer
}

it('the terms card lists each term with its payment today and in the worst period', () => {
  renderTerms(true)
  expect(screen.getByText(wholeText('חישבתי את ההמלצה ל-72, 66 ו-60 חודשים'))).toBeInTheDocument()
  const rows = screen.getAllByRole('row').slice(1).map((row) => row.textContent)
  expect(rows).toEqual([
    '721,646 ₪1,799 ₪התקופה הנוכחית',
    '661,771 ₪1,936 ₪לבחור',
    '601,922 ₪2,101 ₪לבחור',
  ])
})

it('a worst-period payment above the ceiling is marked and stays a choice', () => {
  renderTerms(true)
  expect(screen.getByText('2,101 ₪')).toHaveClass('chip-amber')
  expect(screen.getByText('1,936 ₪')).not.toHaveClass('chip-amber')
  expect(screen.getByText(wholeText(/^מסומן: .*2,000 ₪/))).toHaveClass('card-note')
  expect(screen.getAllByRole('button', { name: 'לבחור' })).toHaveLength(2)
})

it('choosing a term confirms it as the term card does', async () => {
  const onAnswer = renderTerms(true)
  await userEvent.setup().click(screen.getAllByRole('button', { name: 'לבחור' })[1])
  expect(onAnswer).toHaveBeenCalledExactlyOnceWith({
    line: 'אישור: 60 חודשים',
    term: 60,
    ceiling: null,
  })
})

it('choosing a near miss today confirms it with its payment as the ceiling', async () => {
  const onAnswer = vi.fn().mockResolvedValue(true)
  const nearMiss = { ...termsQuestion, payment_ceiling: '1900' } as const
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor(nearMiss)}
      live
      finances={null}
      ceiling="1900"
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(screen.getByText(wholeText(/תעדכן את התקרה להחזר שלה/))).toHaveClass('card-note')
  await userEvent.setup().click(screen.getAllByRole('button', { name: 'לבחור' })[1])
  expect(onAnswer).toHaveBeenCalledExactlyOnceWith({
    line: 'אישור: 60 חודשים, החזר חודשי מרבי: 1,922 ₪',
    term: 60,
    ceiling: '1922',
  })
})

it('a term above the ceiling by less than shows in whole shekels is no near miss', () => {
  // The shortest term's payment is 1,921.68, and its worst past payment 2,100.93.
  const within = { ...termsQuestion, payment_ceiling: '2100.50' } as const
  const { container } = render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor(within)}
      live
      finances={null}
      ceiling="2100.50"
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  expect(container.querySelector('.chip-amber')).toBeNull()
})

it('an answered terms card keeps its table without the buttons', () => {
  renderTerms(false)
  expect(screen.getAllByRole('row')).toHaveLength(4)
  expect(screen.queryByRole('button')).toBeNull()
})

const tableRows = () => screen.getAllByRole('row').map((row) => row.textContent)

const renderBalloonTerms = (live: boolean, question = balloonTermsQuestion) =>
  renderTerms(live, vi.fn().mockResolvedValue(true), question)

it('a whole balloon lists what each year costs in interest, marking the current term', () => {
  renderBalloonTerms(true)
  expect(tableRows()).toEqual([
    'תקופהריבית לכל התקופה',
    'שנה6,000 ₪לבחור',
    'שנתיים12,000 ₪לבחור',
    '3 שנים18,000 ₪לבחור',
    '4 שנים24,000 ₪לבחור',
    '5 שנים30,000 ₪התקופה הנוכחית',
  ])
  const current = screen.getByRole('row', { name: /5 שנים/ })
  expect(current).toHaveClass('terms-current')
  expect(document.querySelectorAll('.terms-current')).toHaveLength(1)
})

it('a whole balloon states its monthly payment and end sum once, above the rows', () => {
  renderBalloonTerms(true)
  expect(
    screen.getByText(wholeText('תשלום חודשי: 500 ₪ · ובסוף התקופה תשלום אחד של 100,000 ₪')),
  ).toHaveClass('card-note')
})

it('an end sum that grows with the term has a column of its own', () => {
  renderBalloonTerms(true, linkedBalloonQuestion)
  expect(screen.getByText(wholeText('החזר היום: 500 ₪'))).toHaveClass('card-note')
  expect(screen.queryByText(/ובסוף התקופה/)).toBeNull()
  expect(tableRows()).toEqual([
    'תקופהריבית והצמדה לכל התקופהתשלום בסוף התקופה',
    'שנה6,000 ₪102,000 ₪לבחור',
    '30 חודשים12,000 ₪105,100 ₪התקופה הנוכחית',
  ])
})

it('a whole balloon whose payment can change states it as today’s', () => {
  renderBalloonTerms(true, primeBalloonQuestion)
  expect(
    screen.getByText(wholeText('החזר היום: 500 ₪ · ובסוף התקופה תשלום אחד של 100,000 ₪')),
  ).toHaveClass('card-note')
  expect(screen.queryByText(/תשלום חודשי/)).toBeNull()
  expect(tableRows()[0]).toBe('תקופהריבית לכל התקופה')
})

it('choosing a year of a whole balloon confirms no ceiling, even below its payment', async () => {
  const onAnswer = vi.fn().mockResolvedValue(true)
  renderTerms(true, onAnswer, { ...balloonTermsQuestion, payment_ceiling: '400' })
  await userEvent.setup().click(screen.getAllByRole('button', { name: 'לבחור' })[1])
  expect(onAnswer).toHaveBeenCalledExactlyOnceWith({
    line: 'אישור: 24 חודשים',
    term: 24,
    ceiling: null,
  })
})

it('an answered whole balloon card keeps its table without the buttons', () => {
  renderBalloonTerms(false)
  expect(screen.getAllByRole('row')).toHaveLength(6)
  expect(screen.getByRole('row', { name: /5 שנים/ })).toHaveClass('terms-current')
  expect(screen.queryByRole('button')).toBeNull()
})

function renderScenarioForm(movement: 'prime' | 'cpi', onAnswer = vi.fn().mockResolvedValue(true)) {
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ kind: 'scenario', movement })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  return onAnswer
}

it('the scenario form sends the yearly rise it is given as a simulation line', async () => {
  const onAnswer = renderScenarioForm('prime')
  const user = userEvent.setup()
  expect(screen.getByText('סימולציה למקרה שהפריים יעלה')).toBeInTheDocument()
  expect(screen.getByText(/הצעות בריבית פריים/)).toBeInTheDocument()

  await user.type(screen.getByRole('textbox', { name: 'עלייה בפריים בכל שנה' }), '1.5')
  await user.click(screen.getByRole('button', { name: 'בדיקה' }))

  expect(onAnswer).toHaveBeenCalledWith({
    line: 'סימולציה: הפריים יעלה 1.5% בשנה',
    update: null,
  })
})

it('the scenario form refuses a rise that is not a number and sends nothing', async () => {
  const onAnswer = renderScenarioForm('cpi')
  const user = userEvent.setup()
  expect(screen.getByText('סימולציה למקרה שהמדד יעלה')).toBeInTheDocument()

  await user.type(screen.getByRole('textbox', { name: 'עלייה במדד בכל שנה' }), 'הרבה')
  await user.click(screen.getByRole('button', { name: 'בדיקה' }))

  expect(onAnswer).not.toHaveBeenCalled()
  expect(screen.getByRole('alert')).toBeInTheDocument()
})


it('a money box groups the amount by thousands as it is typed', async () => {
  const user = userEvent.setup()
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={LOAN_TERMS}
      checkTerm={null}
      entry={entryFor({ field: 'payment_ceiling', text: null, choices: null })}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={vi.fn()}
      onSkip={vi.fn()}
      onNoOffer={null}
      onDescribeOffer={vi.fn()}
      onOfferDraft={vi.fn()}
      onClone={vi.fn()}
    />,
  )
  const box = screen.getByRole('textbox')
  await user.type(box, '1000')
  expect(box).toHaveValue('1,000')
})

it('the term card\'s ceiling box groups the amount by thousands as it is typed', async () => {
  const user = userEvent.setup()
  renderTerm()
  await user.type(ceilingBox(), '2500')
  expect(ceilingBox()).toHaveValue('2,500')
})
