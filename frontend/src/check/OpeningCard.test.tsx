import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { RollingPlanRefused } from '../api/checks.ts'
import { ApiException } from '../api/client.ts'
import {
  CONTINUE,
  OPENING_AMOUNT_INVALID,
  LARGE_LOAN_GO_ON,
  LARGE_LOAN_WARNING,
  OPENING_AMOUNT_LABEL,
  GOAL_MAX_LENGTH,
  OPENING_GOAL_HINT,
  OPENING_GOAL_LABEL,
  OPENING_TYPE_LABEL,
  OPENING_TITLE,
  OPENING_EXPLANATION,
  OPENING_TYPE_CHOICES,
  OPENING_TYPE_HINTS,
  ROLLING_LABELS,
  ROLLING_LIMITS,
  ROLLING_NOT_BUILT,
  ROLLING_VALUE_REFUSED,
} from './copy.ts'
import { OpeningCard } from './OpeningCard.tsx'

function card(
  onSubmit = vi.fn().mockResolvedValue(true),
  explained = false,
  onFolder = vi.fn().mockResolvedValue(true),
  onRolling = vi.fn().mockResolvedValue(true),
  onRollingChat = vi.fn().mockResolvedValue(true),
  rollingChat = false,
  initialType: string | null = null,
) {
  render(
    <OpeningCard
      onSubmit={onSubmit}
      onRolling={onRolling}
      onRollingChat={onRollingChat}
      rollingChat={rollingChat}
      initialType={initialType}
      turnRunning={false}
      onFolder={onFolder}
      explained={explained}
    />,
  )
  return onSubmit
}

/** The card with this way of making a folder and every other argument at its default. */
function cardMakingFolder(onFolder: () => Promise<boolean>) {
  card(undefined, undefined, vi.fn(onFolder))
}

const type = (name: string) => screen.getByRole('radio', { name })
const goalBox = () => screen.getByRole('textbox', { name: OPENING_GOAL_LABEL })
const loanBox = () => screen.getByRole('textbox', { name: OPENING_AMOUNT_LABEL })
const proceed = () => screen.getByRole('button', { name: CONTINUE })

test('only the first check card explains what it settles and what comes next', () => {
  card(undefined, true)
  expect(screen.getByText(OPENING_EXPLANATION)).toBeInTheDocument()
  cleanup()
  card()
  expect(screen.queryByText(OPENING_EXPLANATION)).not.toBeInTheDocument()
})

test("the type label's tooltip explains every type by its own hint", async () => {
  card()
  expect(screen.queryByRole('tooltip')).toBeNull()

  await userEvent.click(screen.getByRole('button', { name: OPENING_TYPE_LABEL }))

  expect(
    [...screen.getByRole('tooltip').children].map((line) => line.textContent),
  ).toEqual(OPENING_TYPE_CHOICES.map((choice) => `${choice}: ${OPENING_TYPE_HINTS[choice]}`))
  expect(
    [...screen.getByRole('tooltip').querySelectorAll('strong')].map((name) => name.textContent),
  ).toEqual(OPENING_TYPE_CHOICES)
})

test('the card opens on its loan types; a type shows the amount panel for good', async () => {
  card()
  expect(screen.getByText(OPENING_TITLE)).toBeTruthy()
  expect(screen.getByRole('group', { name: OPENING_TYPE_LABEL })).toBeTruthy()
  expect(screen.getAllByRole('radio').map((radio) => radio.closest('label')?.textContent)).toEqual(
    ['רגילה', 'מתגלגלת', 'משכנתא'],
  )
  expect(screen.queryByRole('textbox')).toBeNull()
  expect(screen.queryByRole('button', { name: CONTINUE })).toBeNull()

  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '45000')
  await userEvent.click(type('משכנתא'))
  await userEvent.click(type('רגילה'))
  expect(loanBox()).toHaveValue('45,000')
  expect(proceed()).toBeTruthy()
})

test('a regular loan asks for its amount, and for a goal it may leave empty', async () => {
  card()
  await userEvent.click(type('רגילה'))
  expect(screen.getAllByRole('group')).toHaveLength(1)
  expect(screen.getAllByRole('radio')).toHaveLength(OPENING_TYPE_CHOICES.length)
  expect(screen.getAllByRole('textbox')).toEqual([loanBox(), goalBox()])
  expect(goalBox()).toHaveAccessibleDescription(OPENING_GOAL_HINT)
})

test('the goal box counts its characters and takes no more than its limit', async () => {
  card()
  await userEvent.click(type('רגילה'))
  expect(screen.getByText(`0 / ${GOAL_MAX_LENGTH}`)).toBeInTheDocument()
  await userEvent.type(goalBox(), 'שיפוץ')
  expect(screen.getByText(`5 / ${GOAL_MAX_LENGTH}`)).toBeInTheDocument()
  await userEvent.type(goalBox(), ' של הבית כולו')
  expect((goalBox() as HTMLInputElement).value).toHaveLength(GOAL_MAX_LENGTH)
})

test('the mortgage type asks for no amount and no goal, and makes a folder', async () => {
  const onFolder = vi.fn().mockResolvedValue(true)
  const onSubmit = card(undefined, false, onFolder)
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '45000')
  await userEvent.click(type('משכנתא'))
  expect(type('רגילה')).not.toBeChecked()
  expect(screen.queryByRole('textbox')).toBeNull()
  expect(screen.getAllByRole('button').map((button) => button.textContent)).toEqual([
    OPENING_TYPE_LABEL,
    CONTINUE,
  ])
  await userEvent.click(proceed())
  expect(onFolder).toHaveBeenCalledExactlyOnceWith()
  expect(onSubmit).not.toHaveBeenCalled()
  await vi.waitFor(() => expect(proceed()).toBeDisabled())
  await userEvent.click(proceed())
  expect(onFolder).toHaveBeenCalledOnce()
})

test('each loan type explains itself in a hover tooltip', () => {
  card()
  expect(type('רגילה').closest('label')).toHaveAttribute(
    'title',
    'הלוואה אחת, למטרה כלשהי: רכב, שיפוץ, חתונה ועוד, ללא מישכון נכס.',
  )
  expect(type('מתגלגלת').closest('label')).toHaveAttribute(
    'title',
    'החלפת רכב כל כמה שנים: שתי הלוואות - אחת רגילה, ושניה בלון, שנפרעת ממכירת הרכב.',
  )
  expect(type('משכנתא').closest('label')).toHaveAttribute(
    'title',
    'תכנון משכנתא חדשה, או בדיקת המסלולים של משכנתא קיימת.',
  )
})

test('an amount with no goal sends the amount as a decimal string, and no goal', async () => {
  const onSubmit = card()
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '45,000 ₪')
  await userEvent.click(proceed())
  expect(onSubmit).toHaveBeenCalledExactlyOnceWith(null, '45000')
})

test('a typed goal is sent trimmed with the amount', async () => {
  const onSubmit = card()
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '45000')
  await userEvent.type(goalBox(), ' שיפוץ ')
  await userEvent.click(proceed())
  expect(onSubmit).toHaveBeenCalledExactlyOnceWith('שיפוץ', '45000')
})

test('the button is enabled only for an amount from 10,000 to 10,000,000', async () => {
  const onSubmit = card()
  await userEvent.click(type('רגילה'))
  expect(proceed()).toBeDisabled()
  expect(screen.queryByText(OPENING_AMOUNT_INVALID)).toBeNull()

  for (const amount of ['9,999', '10,000,001', 'abc']) {
    await userEvent.clear(loanBox())
    await userEvent.type(loanBox(), amount)
    expect(proceed()).toBeDisabled()
  }
  expect(onSubmit).not.toHaveBeenCalled()

  await userEvent.clear(loanBox())
  await userEvent.type(loanBox(), '10,000')
  expect(proceed()).toBeEnabled()
  await userEvent.click(proceed())
  expect(onSubmit).toHaveBeenCalledWith(null, '10000')
})

test('an amount out of range is marked once the person leaves its box', async () => {
  card()
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '9,999')
  expect(screen.queryByText(OPENING_AMOUNT_INVALID)).toBeNull()
  await userEvent.tab()
  expect(screen.getByText(OPENING_AMOUNT_INVALID)).toBeTruthy()
})

test('a refused loan shows the card\'s own line, logs the reason and keeps the card', async () => {
  const reason = 'The engine refused the amount: too high; tell the person the range'
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  const onSubmit = vi.fn().mockRejectedValue(new ApiException(422, reason))
  card(onSubmit)
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '45000')
  await userEvent.click(proceed())
  expect(await screen.findByText(OPENING_AMOUNT_INVALID)).toBeTruthy()
  expect(document.body.textContent).not.toContain('engine')
  expect(warn).toHaveBeenCalledWith(expect.stringContaining(reason))
  warn.mockRestore()
  expect((proceed() as HTMLButtonElement).disabled).toBe(false)
  expect(loanBox()).toBeTruthy()
})

test('the button is disabled while the card is sent, enabled again if it was not', async () => {
  let finish: (sent: boolean) => void = () => undefined
  const onSubmit = vi.fn(() => new Promise<boolean>((resolve) => (finish = resolve)))
  card(onSubmit)
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '45000')
  await userEvent.click(proceed())
  expect((proceed() as HTMLButtonElement).disabled).toBe(true)
  finish(false)
  await vi.waitFor(() => expect((proceed() as HTMLButtonElement).disabled).toBe(false))
})

test('a sent card stays disabled, so a second press sends nothing', async () => {
  const onSubmit = card()
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '45000')
  await userEvent.click(proceed())
  await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledOnce())
  expect((proceed() as HTMLButtonElement).disabled).toBe(true)
  await userEvent.click(proceed())
  expect(onSubmit).toHaveBeenCalledOnce()
})

test('an amount is grouped by thousands as it is typed, and sent as plain digits', async () => {
  const onSubmit = card()
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '100000')
  expect(loanBox()).toHaveValue('100,000')

  await userEvent.click(proceed())
  expect(onSubmit).toHaveBeenCalledExactlyOnceWith(null, '100000')
})

test('a digit typed in the middle of an amount keeps the caret after it', async () => {
  card()
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '1000')
  expect(loanBox()).toHaveValue('1,000')

  await userEvent.type(loanBox(), '5', { initialSelectionStart: 1, initialSelectionEnd: 1 })
  expect(loanBox()).toHaveValue('15,000')
  expect((loanBox() as HTMLInputElement).selectionStart).toBe(2)
})

test('a folder that was not made leaves the button enabled again', async () => {
  let finish: (sent: boolean) => void = () => undefined
  cardMakingFolder(() => new Promise<boolean>((resolve) => (finish = resolve)))
  await userEvent.click(type('משכנתא'))
  await userEvent.click(proceed())
  expect(proceed()).toBeDisabled()
  finish(false)
  await vi.waitFor(() => expect(proceed()).toBeEnabled())
})

test('a refused folder logs the reason and is enabled again, with no line on the card', async () => {
  const reason = 'the check already holds a loan'
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  cardMakingFolder(() => Promise.reject(new ApiException(409, reason)))
  await userEvent.click(type('משכנתא'))
  const before = document.body.textContent
  await userEvent.click(proceed())
  await vi.waitFor(() => expect(proceed()).toBeEnabled())
  expect(warn).toHaveBeenCalledWith(expect.stringContaining(reason))
  warn.mockRestore()
  expect(document.body.textContent).toBe(before)
})

test('the line of a refused loan leaves with the next attempt, a folder that is refused', async () => {
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  const refused = (status: number) => vi.fn().mockRejectedValue(new ApiException(status, 'no'))
  card(refused(422), false, refused(409))
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '45000')
  await userEvent.click(proceed())
  expect(await screen.findByText(OPENING_AMOUNT_INVALID)).toBeInTheDocument()

  await userEvent.click(type('משכנתא'))
  await userEvent.click(proceed())
  await vi.waitFor(() => expect(proceed()).toBeEnabled())
  await userEvent.click(type('רגילה'))

  expect(screen.queryByText(OPENING_AMOUNT_INVALID)).not.toBeInTheDocument()
  warn.mockRestore()
})

type RollingBox = keyof typeof ROLLING_LABELS
const PLAN: Record<RollingBox, string> = {
  price: '150000',
  own_capital: '50000',
  years: '4',
  sale_price: '90000',
}
const rollingBox = (box: RollingBox) =>
  screen.getByRole('textbox', { name: ROLLING_LABELS[box] })
const preview = () => document.querySelector('.opening-preview')

/** The card with its rolling type chosen and these boxes filled in order, the last one not left. */
async function rollingCard(
  typed: Partial<Record<RollingBox, string>>,
  onRolling = vi.fn().mockResolvedValue(true),
) {
  card(undefined, undefined, undefined, onRolling)
  await userEvent.click(type('מתגלגלת'))
  for (const box of Object.keys(typed) as RollingBox[]) {
    await userEvent.type(rollingBox(box), typed[box]!)
  }
  return onRolling
}

test('Enter in a box of a card not yet ready moves to the next box', async () => {
  await rollingCard({ price: '100000' })
  await userEvent.type(rollingBox('price'), '{Enter}')
  expect(rollingBox('own_capital')).toHaveFocus()
  await userEvent.type(rollingBox('own_capital'), '20000{Enter}')
  expect(rollingBox('years')).toHaveFocus()
})

test('Enter in the last box of a card not yet ready stays there', async () => {
  await rollingCard({})
  await userEvent.type(goalBox(), '{Enter}')
  expect(goalBox()).toHaveFocus()
})

test('Enter in a box of a ready rolling card sends the plan', async () => {
  const onRolling = await rollingCard({
    price: '150000',
    own_capital: '50000',
    years: '4',
    sale_price: '90000',
  })
  await userEvent.type(rollingBox('price'), '{Enter}')
  expect(onRolling).toHaveBeenCalledTimes(1)
})

test('the rolling type asks for four figures and a goal it may leave empty', async () => {
  await rollingCard({})
  expect(screen.getAllByRole('textbox')).toEqual([
    rollingBox('price'),
    rollingBox('own_capital'),
    rollingBox('years'),
    rollingBox('sale_price'),
    goalBox(),
  ])
  expect(screen.getByText(`0 / ${GOAL_MAX_LENGTH}`)).toBeInTheDocument()
  expect(proceed()).toBeDisabled()
  expect(preview()).toBeNull()
})

const chatLink = () => screen.queryByRole('button', { name: "לבנות את התכנית יחד בצ'אט למטה" })

test('the rolling boxes open with a link that builds the plan in the chat', async () => {
  const onRollingChat = vi.fn().mockResolvedValue(true)
  card(undefined, undefined, undefined, undefined, onRollingChat)
  expect(chatLink()).toBeNull()
  await userEvent.click(type('מתגלגלת'))
  expect(chatLink()!.closest('p')).toHaveTextContent(
    "אפשר למלא כאן, או לבנות את התכנית יחד בצ'אט למטה.",
  )
  await userEvent.click(chatLink()!)
  expect(onRollingChat).toHaveBeenCalledOnce()
  // The card stays usable beside the chat.
  expect(rollingBox('price')).toBeEnabled()
})

test('a card beside the chat that builds the plan opens on the rolling type with no link', () => {
  card(undefined, undefined, undefined, undefined, undefined, true)
  expect(type('מתגלגלת')).toBeChecked()
  expect(rollingBox('price')).toBeEnabled()
  expect(chatLink()).toBeNull()
})

test("the rolling type asks its four figures as plain questions", async () => {
  await rollingCard({})
  const labels = screen.getAllByRole('textbox').map((box) => box.closest('.opening-row'))
  expect(labels.slice(0, 4).map((row) => row!.querySelector('label')!.textContent)).toEqual([
    'כמה עולה הרכב המתוכנן לרכישה?',
    'כמה כסף יש לך לשים? (כולל תמורה מרכב נוכחי)',
    'בעוד כמה שנים הרכב מתוכנן להימכר?',
    'בכמה הוא יימכר אז, להערכתך?',
  ])
})

test('the years box says in its empty state that the years may change later', async () => {
  await rollingCard({})
  expect(screen.getByRole('textbox', { name: 'בעוד כמה שנים הרכב מתוכנן להימכר?' })).toHaveAttribute(
    'placeholder',
    'אפשר לשנות בהמשך',
  )
})

test("the goal's hint leaves its limit to the count beside it", () => {
  expect(OPENING_GOAL_HINT).toBe('רק כדי לזהות את הבדיקה ברשימה.')
})

test('a valid rolling plan previews its two loans and what stays in hand, and is sent once', async () => {
  const onRolling = await rollingCard(PLAN)
  expect(rollingBox('price')).toHaveValue('150,000')
  expect([...preview()!.children].map((line) => line.textContent)).toEqual([
    'ייבדקו שתי הלוואות ל-48 חודשים:',
    'רגילה של 60,000 ₪, שמחזירה את ירידת הערך.',
    'בלון של 40,000 ₪, שנפרע ממכירת הרכב.',
    'אחרי המכירה נשארים בידך 50,000 ₪, ההון העצמי איתו התחלת.',
  ])
  await userEvent.click(proceed())
  const plan = { price: '150000', own_capital: '50000', years: 4, sale_price: '90000' }
  expect(onRolling).toHaveBeenCalledExactlyOnceWith(plan, null)
  expect(proceed()).toBeDisabled()
  await userEvent.click(proceed())
  expect(onRolling).toHaveBeenCalledOnce()
})

test("the preview's figures are marked as the app marks figures", async () => {
  await rollingCard(PLAN)
  const values = [...preview()!.querySelectorAll('.reply-value')]
  expect(values.map((value) => value.textContent)).toEqual([
    '48',
    '60,000 ₪',
    '40,000 ₪',
    '50,000 ₪',
  ])
})

test('a rolling plan is sent with its goal, trimmed', async () => {
  const onRolling = await rollingCard(PLAN)
  await userEvent.type(goalBox(), ' קונה ')
  await userEvent.click(proceed())
  expect(onRolling).toHaveBeenCalledExactlyOnceWith(expect.anything(), 'קונה')
})

test("a limit's line speaks in the words of the four questions", () => {
  expect(ROLLING_LIMITS).toMatchObject({
    borrowsTooLittle: 'הסכום שיש לך לשים צריך להיות נמוך ממחיר הרכב ב-20,000 ₪ לפחות',
    regularTooSmall: 'מחיר המכירה צריך להיות נמוך ממחיר הרכב היום ב-10,000 ₪ לפחות',
    noBalloon:
      'מחיר המכירה צריך להיות גבוה מהסכום שיש לך לשים. בלי זה אין בלון, ואפשר לבדוק הלוואה רגילה.',
    balloonTooSmall: 'מחיר המכירה צריך להיות גבוה מהסכום שיש לך לשים ב-10,000 ₪ לפחות',
    regularTooLarge: 'מחיר הרכב יכול להיות גבוה ממחיר המכירה ב-10,000,000 ₪ לכל היותר',
    balloonTooLarge: 'מחיר המכירה יכול להיות גבוה מהסכום שיש לך לשים ב-10,000,000 ₪ לכל היותר',
  })
})

test("the sale price's box has no line under it", async () => {
  await rollingCard({})
  await userEvent.type(rollingBox('years'), '4')
  expect(rollingBox('sale_price')).not.toHaveAccessibleDescription()
})

test('a sale price not above the own capital is marked once its box is left', async () => {
  await rollingCard({ ...PLAN, sale_price: '50000' })
  const line =
    'מחיר המכירה צריך להיות גבוה מהסכום שיש לך לשים. בלי זה אין בלון, ואפשר לבדוק הלוואה רגילה.'
  expect(proceed()).toBeDisabled()
  expect(preview()).toBeNull()
  expect(screen.queryByText(line)).toBeNull()
  await userEvent.tab()
  expect(screen.getByText(line)).toBeInTheDocument()
  expect(rollingBox('sale_price')).toBeInvalid()

  await userEvent.type(rollingBox('sale_price'), '{Backspace>5/}90000')
  expect(screen.queryByText(line)).toBeNull()
  expect(proceed()).toBeEnabled()
})

test.each<[string, Partial<typeof PLAN>, RollingBox, string]>([
  ['no years', { years: '0' }, 'years', ROLLING_LIMITS.years],
  ['8 years', { years: '8' }, 'years', ROLLING_LIMITS.years],
  ['part of a year', { years: '2.5' }, 'years', ROLLING_LIMITS.years],
  ['a price in words', { price: 'abc' }, 'price', ROLLING_LIMITS.notAnAmount],
  ['no own capital', { own_capital: '0' }, 'own_capital', ROLLING_LIMITS.notAnAmount],
  [
    'under 20,000 borrowed, though the sale price is too low as well',
    { own_capital: '130001', sale_price: '130001' },
    'own_capital',
    ROLLING_LIMITS.borrowsTooLittle,
  ],
  [
    'a regular loan under 10,000',
    { sale_price: '140001' },
    'sale_price',
    ROLLING_LIMITS.regularTooSmall,
  ],
  [
    'a sale price above the price',
    { sale_price: '200000' },
    'sale_price',
    ROLLING_LIMITS.regularTooSmall,
  ],
  ['a balloon under 10,000', { sale_price: '59999' }, 'sale_price', ROLLING_LIMITS.balloonTooSmall],
  [
    'a regular loan over 10,000,000',
    { price: '10090001' },
    'price',
    ROLLING_LIMITS.regularTooLarge,
  ],
  [
    'a balloon over 10,000,000',
    { price: '10100000', sale_price: '10050001' },
    'sale_price',
    ROLLING_LIMITS.balloonTooLarge,
  ],
])('%s is marked under its box and keeps the button disabled', async (_, typed, box, line) => {
  await rollingCard({ ...PLAN, ...typed })
  await userEvent.tab()
  expect(rollingBox(box)).toBeInvalid()
  expect(rollingBox(box)).toHaveAccessibleDescription(expect.stringContaining(line))
  expect(document.querySelectorAll('.field-error')).toHaveLength(1)
  expect(proceed()).toBeDisabled()
  expect(preview()).toBeNull()
})

test.each<[string, Partial<typeof PLAN>]>([
  ['two loans of 10,000', { own_capital: '130000', sale_price: '140000' }],
  ['a regular loan of 10,000,000', { price: '10090000' }],
  ['a balloon of 10,000,000', { price: '10100000', sale_price: '10050000' }],
  ['one year', { years: '1' }],
  ['seven years', { years: '7' }],
])('%s is within the limits', async (_, typed) => {
  await rollingCard({ ...PLAN, ...typed })
  const largeSum = screen.queryByRole('checkbox', { name: LARGE_LOAN_GO_ON })
  if (largeSum !== null) await userEvent.click(largeSum)
  expect(proceed()).toBeEnabled()
  expect(preview()).not.toBeNull()
})

test('a limit between two boxes is not marked while the second is first typed', async () => {
  await rollingCard({ sale_price: '90000', price: '1' })
  expect(document.querySelector('.field-error')).toBeNull()
  await userEvent.type(rollingBox('price'), '50000')
  await userEvent.tab()
  expect(document.querySelector('.field-error')).toBeNull()
})

test('the figures typed stay through a change of type', async () => {
  await rollingCard(PLAN)
  await userEvent.click(type('רגילה'))
  expect(loanBox()).toHaveValue('')
  await userEvent.click(type('מתגלגלת'))
  expect(rollingBox('sale_price')).toHaveValue('90,000')
  expect(proceed()).toBeEnabled()
})

test('a plan the agent refuses is marked at the value it names until a value changes', async () => {
  const reason = 'sale_price leaves the balloon loan under 10000'
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  const refusal = new RollingPlanRefused(new ApiException(422, reason), 'sale_price')
  await rollingCard(PLAN, vi.fn().mockRejectedValue(refusal))
  await userEvent.click(proceed())
  expect(await screen.findByText(ROLLING_VALUE_REFUSED)).toBeInTheDocument()
  expect(rollingBox('sale_price')).toBeInvalid()
  expect(rollingBox('price')).toBeValid()
  expect(rollingBox('sale_price')).toHaveValue('90,000')
  expect(document.body).not.toHaveTextContent(reason)
  expect(warn).toHaveBeenCalledWith(expect.stringContaining(reason))
  warn.mockRestore()
  expect(proceed()).toBeEnabled()
  await userEvent.type(rollingBox('sale_price'), '{Backspace}1')
  expect(screen.queryByText(ROLLING_VALUE_REFUSED)).toBeNull()
})

test('a plan refused with no value at fault shows the card\'s own line and keeps it', async () => {
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  const refused = vi.fn().mockRejectedValue(new ApiException(422, 'the engine is unreachable'))
  await rollingCard(PLAN, refused)
  await userEvent.click(proceed())
  expect(await screen.findByText(ROLLING_NOT_BUILT)).toBeInTheDocument()
  expect(document.body).not.toHaveTextContent('engine')
  expect(rollingBox('price')).toHaveValue('150,000')
  expect(proceed()).toBeEnabled()
  warn.mockRestore()
})

test('the rolling boxes and the goal cannot be edited while the plan is sent', async () => {
  let finish: (sent: boolean) => void = () => undefined
  const onRolling = vi.fn(() => new Promise<boolean>((resolve) => (finish = resolve)))
  await rollingCard(PLAN, onRolling)
  const boxes = () => [
    ...(Object.keys(PLAN) as RollingBox[]).map((box) => rollingBox(box)),
    goalBox(),
  ]
  for (const box of boxes()) expect(box).toBeEnabled()

  await userEvent.click(proceed())
  for (const box of boxes()) expect(box).toBeDisabled()

  finish(false)
  await vi.waitFor(() => expect(proceed()).toBeEnabled())
  for (const box of boxes()) expect(box).toBeEnabled()
})

const goOn = () => screen.getByRole('checkbox', { name: LARGE_LOAN_GO_ON })

test('a regular loan above 250,000 is warned of and sent only once the person ticks the box', async () => {
  const onSubmit = card()
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '250,000')
  expect(screen.queryByText(LARGE_LOAN_WARNING)).toBeNull()
  expect(proceed()).toBeEnabled()

  await userEvent.clear(loanBox())
  await userEvent.type(loanBox(), '250,001')
  expect(LARGE_LOAN_WARNING).toBe(
    'גופים מממנים בדרך כלל לא נותנים יותר מ-250,000 ₪ בהלוואה ללא מישכון נכס.',
  )
  expect(screen.getByText(LARGE_LOAN_WARNING)).toBeInTheDocument()
  expect(proceed()).toBeDisabled()

  await userEvent.click(goOn())
  expect(proceed()).toBeEnabled()
  await userEvent.click(proceed())
  expect(onSubmit).toHaveBeenCalledWith(null, '250001')
})

test('a rolling plan that borrows above 250,000 in all is warned of the same way', async () => {
  const onRolling = await rollingCard({ ...PLAN, price: '350,000', sale_price: '200,000' })
  expect(screen.getByText(LARGE_LOAN_WARNING)).toBeInTheDocument()
  expect(proceed()).toBeDisabled()

  await userEvent.click(goOn())
  await userEvent.click(proceed())
  expect(onRolling).toHaveBeenCalledOnce()
})

test('a tick for one large amount does not carry to a larger one typed after it', async () => {
  card()
  await userEvent.click(type('רגילה'))
  await userEvent.type(loanBox(), '300,000')
  await userEvent.click(goOn())
  await userEvent.type(loanBox(), '0')
  expect(goOn()).not.toBeChecked()
  expect(proceed()).toBeDisabled()
})

test('a card opened for a regular loan starts on that type, its amount box holding the cursor', () => {
  card(undefined, undefined, undefined, undefined, undefined, false, 'רגילה')
  expect(type('רגילה')).toBeChecked()
  expect(loanBox()).toHaveFocus()
})

test('a card opened for a rolling loan starts on that type, which the person can still change', async () => {
  card(undefined, undefined, undefined, undefined, undefined, false, 'מתגלגלת')
  expect(type('מתגלגלת')).toBeChecked()
  expect(rollingBox('price')).toBeInTheDocument()
  await userEvent.click(type('רגילה'))
  expect(loanBox()).toBeInTheDocument()
})
