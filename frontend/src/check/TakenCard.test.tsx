import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { takenProposed } from '../test/fixtures.ts'
import type { TakenEntry } from './events.ts'
import { TakenCard } from './TakenCard.tsx'

function entryOf(differs: boolean, settled: TakenEntry['settled'] = null): TakenEntry {
  return { id: 'k-9', role: 'taken', taken: takenProposed(9, differs).data, settled }
}

const closed = { onConfirm: vi.fn(() => Promise.resolve()), onCorrect: vi.fn(() => Promise.resolve()) }

test('a loan taken as offered shows its figures and confirms with the day it started', async () => {
  const onConfirm = vi.fn(() => Promise.resolve())
  render(<TakenCard entry={entryOf(false)} live {...closed} onConfirm={onConfirm} />)

  expect(screen.getByText(/ההלוואה שלקחת מבנק הפועלים/)).toHaveTextContent('29,000 ₪ ל-36 חודשים')
  expect(screen.queryByText('בהצעה')).not.toBeInTheDocument()
  expect(screen.getByRole('row', { name: /החזר חודשי/ })).toHaveTextContent('890 ₪')
  expect(screen.getByRole('row', { name: /ריבית כוללת/ })).toHaveTextContent('3,040 ₪')
  expect(screen.getByLabelText('תאריך תחילת ההלוואה')).toHaveValue('')
  expect(screen.getByRole('button', { name: 'אישור' })).toBeDisabled()
  expect(screen.getByText('יש לבחור תאריך כדי לאשר.')).toBeInTheDocument()

  fireEvent.change(screen.getByLabelText('תאריך תחילת ההלוואה'), {
    target: { value: '2026-11-01' },
  })
  expect(screen.queryByText('יש לבחור תאריך כדי לאשר.')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))

  expect(onConfirm).toHaveBeenCalledWith('2026-11-01')
})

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
  expect(screen.getByLabelText('תאריך תחילת ההלוואה')).toBeDisabled()
})

test('a settled card asks nothing, and only a discarded one says how it was settled', () => {
  const { rerender } = render(<TakenCard entry={entryOf(false, '2026-11-01')} live {...closed} />)
  expect(screen.queryByText(/אושר/)).not.toBeInTheDocument()
  expect(document.querySelector('.readings-settled')).toBeNull()
  expect(screen.queryByRole('button')).not.toBeInTheDocument()

  rerender(<TakenCard entry={entryOf(false, 'withdrawn')} live {...closed} />)
  expect(screen.getByText('בוטל: ההלוואה לא נרשמה.')).toBeInTheDocument()
})
