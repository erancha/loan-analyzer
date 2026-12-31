import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { takenProposed } from '../test/fixtures.ts'
import type { TakenEntry } from './events.ts'
import { TakenCard } from './TakenCard.tsx'

function entryOf(differs: boolean, settled: TakenEntry['settled'] = null): TakenEntry {
  return { id: 'k-9', role: 'taken', taken: takenProposed(9, differs).data, settled }
}

// A test that types days finds each part by its accessible name, which is slow in jsdom, so it
// gets more than the default five seconds.
const TYPED_TIMEOUT_MS = 20_000

// Typing with no wait between keys: a day is eight of them.
const typing = userEvent.setup({ delay: null })

/** Types a day into the card's date box of that label, as day, month and year. */
async function typeDay(label: RegExp, digits: string) {
  const [day] = within(screen.getByRole('group', { name: label })).getAllByRole('spinbutton')
  await typing.click(day)
  await typing.keyboard(digits)
}

const FIRST_PAYMENT = /^תאריך התשלום הראשון/
const PAID_OUT = /^תאריך קבלת הכסף/
const partsOf = (label: RegExp) =>
  within(screen.getByRole('group', { name: label }))
    .getAllByRole('spinbutton')
    .map((part) => part.textContent)

const closed = { onConfirm: vi.fn(() => Promise.resolve()), onCorrect: vi.fn(() => Promise.resolve()) }

test('a loan taken as offered shows its figures and confirms with the day it started', async () => {
  const onConfirm = vi.fn(() => Promise.resolve())
  render(<TakenCard entry={entryOf(false)} live {...closed} onConfirm={onConfirm} />)

  expect(screen.getByText(/ההלוואה שלקחת מבנק הפועלים/)).toHaveTextContent('29,000 ₪ ל-36 חודשים')
  expect(screen.queryByText('בהצעה')).not.toBeInTheDocument()
  expect(screen.getByRole('row', { name: /החזר חודשי/ })).toHaveTextContent('890 ₪')
  expect(screen.getByRole('row', { name: /ריבית כוללת/ })).toHaveTextContent('3,040 ₪')
  // The box asks for the day first, as dates read in Israel.
  expect(partsOf(FIRST_PAYMENT)).toEqual(['dd', 'mm', 'yyyy'])
  expect(screen.getByRole('button', { name: 'אישור' })).toBeDisabled()
  expect(screen.getByText('יש לבחור תאריך כדי לאשר.')).toBeInTheDocument()

  await typeDay(FIRST_PAYMENT, '01112026')
  expect(partsOf(FIRST_PAYMENT)).toEqual(['01', '11', '2026'])
  expect(screen.queryByText('יש לבחור תאריך כדי לאשר.')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))

  expect(onConfirm).toHaveBeenCalledWith('2026-11-01', null)
}, TYPED_TIMEOUT_MS)

test('the day the money was received goes with the confirmation, and must come first', async () => {
  const onConfirm = vi.fn(() => Promise.resolve())
  render(<TakenCard entry={entryOf(false)} live {...closed} onConfirm={onConfirm} />)
  const late = 'תאריך קבלת הכסף צריך להיות לפני התשלום הראשון.'

  await typeDay(FIRST_PAYMENT, '14122026')
  await typeDay(PAID_OUT, '14122026')
  expect(screen.getByText(late)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'אישור' })).toBeDisabled()

  await typeDay(PAID_OUT, '19112026')
  expect(screen.queryByText(late)).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))

  expect(onConfirm).toHaveBeenCalledWith('2026-12-14', '2026-11-19')
}, TYPED_TIMEOUT_MS)

test('a loan approved on other terms sets them beside the offer and marks what changed', () => {
  render(<TakenCard entry={entryOf(true)} live {...closed} />)

  const payment = screen.getByRole('row', { name: /החזר חודשי/ })
  expect(payment).toHaveTextContent('890 ₪')
  expect(payment.querySelector('.taken-changed')).toHaveTextContent('897 ₪')
  expect(screen.getByRole('row', { name: /תנאים/ }).querySelector('.taken-changed')).toHaveTextContent(
    '7.4%',
  )
})

test('the card takes the report back, and takes no answer while the check is busy', async () => {
  const onCorrect = vi.fn(() => Promise.resolve())
  const { rerender } = render(
    <TakenCard entry={entryOf(false)} live {...closed} onCorrect={onCorrect} />,
  )

  await userEvent.click(screen.getByRole('button', { name: 'ביטול' }))
  expect(onCorrect).toHaveBeenCalledOnce()

  rerender(<TakenCard entry={entryOf(false)} live={false} {...closed} />)
  expect(screen.getByRole('button', { name: 'ביטול' })).toBeDisabled()
  for (const label of [FIRST_PAYMENT, PAID_OUT]) {
    const [day] = within(screen.getByRole('group', { name: label })).getAllByRole('spinbutton')
    expect(day).toHaveAttribute('aria-disabled', 'true')
  }
})

test('a settled card asks nothing, and only a discarded one says how it was settled', () => {
  const { rerender } = render(<TakenCard entry={entryOf(false, '2026-11-01')} live {...closed} />)
  expect(screen.queryByText(/אושר/)).not.toBeInTheDocument()
  expect(document.querySelector('.readings-settled')).toBeNull()
  expect(screen.queryByRole('button')).not.toBeInTheDocument()

  rerender(<TakenCard entry={entryOf(false, 'withdrawn')} live {...closed} />)
  expect(screen.getByText('בוטל: ההלוואה לא נרשמה.')).toBeInTheDocument()
})
