import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { PRIME_AVERAGE_FORM } from './copy.ts'
import type { Question } from '../api/types.ts'
import type { QuestionEntry } from './events.ts'
import { PrimeAverageForm } from './PrimeAverageForm.tsx'

const STORED = {
  kind: 'prime_average',
  margin: '-0.61',
  month: '2026-08-01',
  latest_month: '2026-10-01',
} as const
type Asked = Extract<Question, { kind: 'prime_average' }>
const ENTRY = { id: 'q1', role: 'question', question: STORED } as unknown as QuestionEntry

function show(onAnswer = vi.fn().mockResolvedValue(true), question: Asked = STORED) {
  render(<PrimeAverageForm entry={ENTRY} question={question} live onAnswer={onAnswer} />)
  return onAnswer
}

test('the form starts at the stored margin and month and sends what the admin enters', async () => {
  const onAnswer = show()
  const margin = screen.getByLabelText(PRIME_AVERAGE_FORM.margin)
  const month = screen.getByLabelText(PRIME_AVERAGE_FORM.month)
  expect(margin).toHaveValue('-0.61')
  expect(month).toHaveValue('2026-08')

  await userEvent.clear(margin)
  await userEvent.type(margin, '-0.59')
  await userEvent.clear(month)
  await userEvent.type(month, '2026-09')
  await userEvent.click(screen.getByRole('button', { name: PRIME_AVERAGE_FORM.save }))

  expect(onAnswer).toHaveBeenCalledWith({
    line: 'ממוצע משכנתאות פריים: פריים -0.59% לחודש 09/2026',
    primeAverage: { margin: '-0.59', month: '2026-09-01' },
  })
})

test('a margin that is no number of two decimals is refused and nothing is sent', async () => {
  const onAnswer = show()
  const margin = screen.getByLabelText(PRIME_AVERAGE_FORM.margin)

  await userEvent.clear(margin)
  await userEvent.type(margin, '0.595')
  await userEvent.click(screen.getByRole('button', { name: PRIME_AVERAGE_FORM.save }))

  expect(screen.getByRole('alert')).toHaveTextContent(PRIME_AVERAGE_FORM.marginRefused)
  expect(onAnswer).not.toHaveBeenCalled()
})

test('a month after the latest one the server records is not offered and is not sent', async () => {
  const onAnswer = show()
  const month = screen.getByLabelText(PRIME_AVERAGE_FORM.month)
  expect(month).toHaveAttribute('max', '2026-10')

  await userEvent.clear(month)
  await userEvent.type(month, '2026-11')
  await userEvent.click(screen.getByRole('button', { name: PRIME_AVERAGE_FORM.save }))

  expect(month).toBeInvalid()
  expect(onAnswer).not.toHaveBeenCalled()
})

test('a form the server stored with no latest month shows, and limits no month', () => {
  const { latest_month: _, ...stored } = STORED
  show(undefined, stored)

  const month = screen.getByLabelText(PRIME_AVERAGE_FORM.month)
  expect(month).toHaveValue('2026-08')
  expect(month).not.toHaveAttribute('max')
})

test('with no stored month the form starts at a month the server records', () => {
  show(undefined, { ...STORED, margin: null, month: null, latest_month: '2026-10-01' })

  expect(screen.getByLabelText(PRIME_AVERAGE_FORM.month)).toHaveValue('2026-10')
})
