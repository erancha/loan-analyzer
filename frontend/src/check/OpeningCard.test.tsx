import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { ApiException } from '../api/client.ts'
import {
  CONTINUE,
  OPENING_AMOUNT_INVALID,
  OPENING_AMOUNT_LABEL,
  GOAL_MAX_LENGTH,
  OPENING_GOAL_HINT,
  OPENING_GOAL_LABEL,
  OPENING_TYPE_LABEL,
  OPENING_TITLE,
  OPENING_EXPLANATION,
  OPENING_TYPE_CHOICES,
} from './copy.ts'
import { OpeningCard } from './OpeningCard.tsx'

function card(
  onSubmit = vi.fn().mockResolvedValue(true),
  explained = false,
  onFolder = vi.fn().mockResolvedValue(true),
) {
  render(<OpeningCard onSubmit={onSubmit} onFolder={onFolder} explained={explained} />)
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

test('the card opens on its loan types; a type shows the amount panel for good', async () => {
  card()
  expect(screen.getByText(OPENING_TITLE)).toBeTruthy()
  expect(screen.getByRole('group', { name: OPENING_TYPE_LABEL })).toBeTruthy()
  expect(screen.getAllByRole('radio').map((radio) => radio.closest('label')?.textContent)).toEqual(
    ['רגילה', 'משכנתא'],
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
  expect(screen.getAllByRole('button')).toHaveLength(1)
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
    'הלוואה אחת לכל מטרה: רכב, שיפוץ, חתונה וכיו"ב.',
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
