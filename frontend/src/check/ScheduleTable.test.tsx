import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import type { ScheduleShown } from '../api/types.ts'
import { optionOfferFixed, scheduleOf } from '../test/fixtures.ts'
import { ScheduleTable } from './ScheduleTable.tsx'

function renderTable(
  schedule: ScheduleShown = scheduleOf(),
  onShowOption = vi.fn(),
  firstPaymentOn: Date | null = null,
) {
  render(<ScheduleTable
      entryId="l-2"
      schedule={schedule}
      firstPaymentOn={firstPaymentOn}
      onShowOption={onShowOption}
    />)
  return { onShowOption }
}

function rows(): string[][] {
  return within(screen.getByRole('table'))
    .getAllByRole('row')
    .map((row) => Array.from(row.querySelectorAll('th, td'), (cell) => cell.textContent))
}

test('a row per month to the agora, then the totals the option holds', () => {
  renderTable()

  expect(rows()).toEqual([
    ['חודש', 'תשלום', 'ריבית', 'קרן', 'יתרה'],
    ['1', '904.08', '187.71', '716.37', '28,283.63'],
    ['2', '904.08', '183.07', '721.01', '27,562.62'],
    ['3', '904.08', '0.00', '−12.50', '27,575.12'],
    ['סה״כ ל-3 חודשים', '32,546.86', '3,546.86', '29,000.00', ''],
  ])
})

test('a taken loan dates each payment by its month, counted from its first payment', () => {
  renderTable(scheduleOf(), vi.fn(), new Date(2027, 0, 10))

  expect(rows().slice(1, 4).map(([month]) => month)).toEqual(['101/27', '202/27', '303/27'])
})

test('the totals row colours what holds interest apart from its months and principal', () => {
  renderTable()

  expect(screen.getByText('3', { selector: 'tfoot .reply-value' })).toBeInTheDocument()
  expect(screen.getByText('29,000.00')).toHaveClass('reply-value')
  expect(screen.getByText('32,546.86')).toHaveClass('interest-value')
  expect(screen.getByText('3,546.86')).toHaveClass('interest-value')
})

test('a linked track names the indexation in its interest heading', () => {
  const unlinked = scheduleOf()
  const [track] = unlinked.loan.tracks
  renderTable({ ...unlinked, loan: { tracks: [{ ...track, cpi_linked: true }] } })

  expect(screen.getByRole('columnheader', { name: 'ריבית והצמדה' })).toBeInTheDocument()
})

test('a one-time fee has its own row and a monthly fee a note, each only when there is one', () => {
  renderTable(scheduleOf(undefined, { one_time_fee: '500', monthly_fee: '10' }))

  expect(rows().at(-2)).toEqual(['עמלה חד-פעמית', '500.00', '', '', ''])
  expect(screen.getByText('כל תשלום כולל עמלה חודשית של 10.00 ₪')).toBeInTheDocument()
})

test('a schedule without fees shows neither the fee row nor the note', () => {
  renderTable()

  expect(screen.queryByText('עמלה חד-פעמית')).toBeNull()
  expect(screen.queryByText(/עמלה חודשית/)).toBeNull()
})

test('the table scrolls in a region named by its title, which a keyboard can reach', () => {
  renderTable()

  const region = screen.getByRole('region', { name: /^לוח סילוקין בתנאי היום: מסלול פריים/ })
  expect(region).toHaveAttribute('tabindex', '0')
  expect(within(region).getByRole('table')).toBeInTheDocument()
})

test('a real offer names its lender, whose chip opens its card', async () => {
  const { onShowOption } = renderTable(scheduleOf(optionOfferFixed))

  await userEvent.click(screen.getByRole('button', { name: /בנק הפועלים/ }))

  expect(onShowOption).toHaveBeenCalledWith('offer-hapoalim')
})
