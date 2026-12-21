import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { ApiException } from '../api/client.ts'
import {
  CONTINUE,
  OPENING_AMOUNT_INVALID,
  OPENING_CAPITAL_COVERS,
  OPENING_CAPITAL_LABEL,
  OPENING_MODE,
  OPENING_MODE_LABEL,
  OPENING_PRICE_LABEL,
  OPENING_PURPOSE_LABEL,
  OPENING_TITLE,
  OPENING_EXPLANATION,
  openingLoanLine,
  PURPOSE_CHOICES,
  SKIP_TO_FOLDER,
} from './copy.ts'
import { OpeningCard } from './OpeningCard.tsx'

function card(
  onSubmit = vi.fn().mockResolvedValue(true),
  explained = false,
  onSkip = vi.fn().mockResolvedValue(true),
) {
  render(<OpeningCard onSubmit={onSubmit} onSkip={onSkip} explained={explained} />)
  return onSubmit
}

/** The card with this skip and every other argument at its default. */
function cardSkipping(onSkip: () => Promise<boolean>) {
  card(undefined, undefined, vi.fn(onSkip))
}

const goal = (name: string) => screen.getByRole('radio', { name })
const loanBox = () => screen.getByRole('textbox', { name: OPENING_MODE.loan })
const proceed = () => screen.getByRole('button', { name: CONTINUE })

test('only the first check card explains what it settles and what comes next', () => {
  card(undefined, true)
  expect(screen.getByText(OPENING_EXPLANATION)).toBeInTheDocument()
  cleanup()
  card()
  expect(screen.queryByText(OPENING_EXPLANATION)).not.toBeInTheDocument()
})

test('the card opens on its goals; a goal shows the amount panel for good', async () => {
  card()
  expect(screen.getByText(OPENING_TITLE)).toBeTruthy()
  expect(screen.getByRole('group', { name: OPENING_PURPOSE_LABEL })).toBeTruthy()
  for (const purpose of PURPOSE_CHOICES) expect(goal(purpose)).toBeTruthy()
  expect(screen.queryByRole('group', { name: OPENING_MODE_LABEL })).toBeNull()
  expect(screen.queryByRole('textbox')).toBeNull()
  expect(screen.queryByRole('button', { name: CONTINUE })).toBeNull()

  await userEvent.click(goal('רכב'))
  await userEvent.type(loanBox(), '45000')
  await userEvent.click(goal('אחר'))
  expect(loanBox()).toHaveValue('45,000')
  expect(proceed()).toBeTruthy()
  expect(screen.getByRole('group', { name: OPENING_MODE_LABEL })).toBeTruthy()
  expect((goal(OPENING_MODE.loan) as HTMLInputElement).checked).toBe(true)
  expect((goal(OPENING_MODE.price) as HTMLInputElement).checked).toBe(false)
  expect(screen.getAllByRole('textbox')).toHaveLength(1)
  expect(loanBox()).toBeTruthy()
})

test('the mortgage goal is the third goal, and its amount makes a folder that plans it', async () => {
  const onSkip = vi.fn().mockResolvedValue(true)
  const onSubmit = card(undefined, false, onSkip)
  expect(screen.getAllByRole('radio').map((radio) => radio.closest('label')?.textContent)).toEqual(
    ['רכב', 'אחר', 'משכנתא'],
  )
  await userEvent.click(goal('אחר'))
  await userEvent.click(goal('משכנתא'))
  expect(goal('אחר')).not.toBeChecked()
  expect(screen.queryByRole('radio', { name: OPENING_MODE.price })).toBeNull()
  await userEvent.type(loanBox(), '1,200,000')
  await userEvent.click(proceed())
  expect(onSkip).toHaveBeenCalledExactlyOnceWith('1200000')
  expect(onSubmit).not.toHaveBeenCalled()
})

test('the general and mortgage goals explain themselves in a hover tooltip', () => {
  card()
  expect(goal('אחר').closest('label')).toHaveAttribute('title', 'חו"ל, שיפוץ, חתונה וכיו"ב')
  expect(goal('משכנתא').closest('label')).toHaveAttribute(
    'title',
    'תכנון משכנתא חדשה, או בדיקת המסלולים של משכנתא קיימת',
  )
  expect(goal('רכב').closest('label')).not.toHaveAttribute('title')
})

test('a goal and an amount send both once, the amount as a decimal string', async () => {
  const onSubmit = card()
  await userEvent.click(goal('רכב'))
  await userEvent.type(loanBox(), '45,000 ₪')
  await userEvent.click(proceed())
  expect(onSubmit).toHaveBeenCalledOnce()
  expect(onSubmit).toHaveBeenCalledWith('רכב', '45000')
})

test('price and own capital show the loan they come to and send it', async () => {
  const onSubmit = card()
  await userEvent.click(goal('רכב'))
  await userEvent.click(goal(OPENING_MODE.price))
  await userEvent.type(screen.getByRole('textbox', { name: OPENING_PRICE_LABEL }), '55,000')
  await userEvent.type(screen.getByRole('textbox', { name: OPENING_CAPITAL_LABEL }), '10,000')
  expect(screen.getByText(openingLoanLine('45000'))).toBeTruthy()
  expect(screen.getByText('סכום ההלוואה: 45,000 ₪')).toBeTruthy()
  await userEvent.click(proceed())
  expect(onSubmit).toHaveBeenCalledWith('רכב', '45000')
})

test('the button is enabled only for an amount from 10,000 to 10,000,000', async () => {
  const onSubmit = card()
  await userEvent.click(goal('רכב'))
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
  expect(onSubmit).toHaveBeenCalledWith('רכב', '10000')
})

test('an amount out of range is marked once the person leaves its box', async () => {
  card()
  await userEvent.click(goal('רכב'))
  await userEvent.type(loanBox(), '9,999')
  expect(screen.queryByText(OPENING_AMOUNT_INVALID)).toBeNull()
  await userEvent.tab()
  expect(screen.getByText(OPENING_AMOUNT_INVALID)).toBeTruthy()
})

test('own capital at or above the price is marked as typed, the button disabled', async () => {
  const onSubmit = card()
  await userEvent.click(goal('רכב'))
  await userEvent.click(goal(OPENING_MODE.price))
  await userEvent.type(screen.getByRole('textbox', { name: OPENING_PRICE_LABEL }), '55,000')
  const capital = screen.getByRole('textbox', { name: OPENING_CAPITAL_LABEL })
  for (const amount of ['55,000', '60,000']) {
    await userEvent.clear(capital)
    await userEvent.type(capital, amount)
    expect(screen.getByText(OPENING_CAPITAL_COVERS)).toBeTruthy()
    expect(proceed()).toBeDisabled()
  }
  expect(onSubmit).not.toHaveBeenCalled()
})

test('a refused loan shows the card\'s own line, logs the reason and keeps the card', async () => {
  const reason = 'The engine refused the amount: too high; tell the person the range'
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  const onSubmit = vi.fn().mockRejectedValue(new ApiException(422, reason))
  card(onSubmit)
  await userEvent.click(goal('רכב'))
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
  await userEvent.click(goal('רכב'))
  await userEvent.type(loanBox(), '45000')
  await userEvent.click(proceed())
  expect((proceed() as HTMLButtonElement).disabled).toBe(true)
  finish(false)
  await vi.waitFor(() => expect((proceed() as HTMLButtonElement).disabled).toBe(false))
})

test('a sent card stays disabled, so a second press sends nothing', async () => {
  const onSubmit = card()
  await userEvent.click(goal('רכב'))
  await userEvent.type(loanBox(), '45000')
  await userEvent.click(proceed())
  await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledOnce())
  expect((proceed() as HTMLButtonElement).disabled).toBe(true)
  await userEvent.click(proceed())
  expect(onSubmit).toHaveBeenCalledOnce()
})

test('an amount is grouped by thousands as it is typed, and sent as plain digits', async () => {
  const onSubmit = card()
  await userEvent.click(goal('רכב'))
  await userEvent.type(loanBox(), '100000')
  expect(loanBox()).toHaveValue('100,000')

  await userEvent.click(proceed())
  expect(onSubmit).toHaveBeenCalledExactlyOnceWith('רכב', '100000')
})

test('a digit typed in the middle of an amount keeps the caret after it', async () => {
  card()
  await userEvent.click(goal('רכב'))
  await userEvent.type(loanBox(), '1000')
  expect(loanBox()).toHaveValue('1,000')

  await userEvent.type(loanBox(), '5', { initialSelectionStart: 1, initialSelectionEnd: 1 })
  expect(loanBox()).toHaveValue('15,000')
  expect((loanBox() as HTMLInputElement).selectionStart).toBe(2)
})

const skip = () => screen.queryByRole('button', { name: SKIP_TO_FOLDER })

test('the skip shows only beside a mortgage goal', async () => {
  card()
  expect(skip()).toBeNull()
  await userEvent.click(goal('רכב'))
  expect(skip()).toBeNull()
  await userEvent.click(goal('אחר'))
  expect(skip()).toBeNull()
  await userEvent.click(goal('משכנתא'))
  expect(skip()).toBeEnabled()
})

test('the skip needs no amount and is sent once, the card staying disabled', async () => {
  const onSkip = vi.fn().mockResolvedValue(true)
  const onSubmit = vi.fn().mockResolvedValue(true)
  card(onSubmit, false, onSkip)
  await userEvent.click(goal('משכנתא'))
  expect(loanBox()).toHaveValue('')
  await userEvent.click(skip()!)
  expect(onSkip).toHaveBeenCalledExactlyOnceWith(null)
  expect(onSubmit).not.toHaveBeenCalled()
  await vi.waitFor(() => expect(skip()).toBeDisabled())
  await userEvent.click(skip()!)
  expect(onSkip).toHaveBeenCalledOnce()
})

test('a skip that was not sent leaves it enabled again', async () => {
  let finish: (sent: boolean) => void = () => undefined
  cardSkipping(() => new Promise<boolean>((resolve) => (finish = resolve)))
  await userEvent.click(goal('משכנתא'))
  await userEvent.click(skip()!)
  expect(skip()).toBeDisabled()
  finish(false)
  await vi.waitFor(() => expect(skip()).toBeEnabled())
})

test('a refused skip logs the reason and is enabled again, with no line on the card', async () => {
  const reason = 'the check already holds a loan'
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  cardSkipping(() => Promise.reject(new ApiException(409, reason)))
  await userEvent.click(goal('משכנתא'))
  const before = document.body.textContent
  await userEvent.click(skip()!)
  await vi.waitFor(() => expect(skip()).toBeEnabled())
  expect(warn).toHaveBeenCalledWith(expect.stringContaining(reason))
  warn.mockRestore()
  expect(document.body.textContent).toBe(before)
})
