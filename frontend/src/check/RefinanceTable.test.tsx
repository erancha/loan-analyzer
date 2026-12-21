import { render, screen, within } from '@testing-library/react'
import { expect, test } from 'vitest'
import type { RefinanceShown } from '../api/types.ts'
import { refinanceThree } from '../test/fixtures.ts'
import { RefinanceTable } from './RefinanceTable.tsx'

function renderTable(refinance: RefinanceShown = refinanceThree) {
  render(<RefinanceTable entryId="r-2" refinance={refinance} />)
}

function rows(): string[][] {
  return within(screen.getByRole('table'))
    .getAllByRole('row')
    .map((row) => Array.from(row.querySelectorAll('th, td'), (cell) => cell.textContent))
}

test('a row per track, each against its average, then the whole mortgage', () => {
  renderTable()

  expect(rows()).toEqual([
    ['מסלול', 'ריבית', 'החזר חודשי', 'הפרש בסך התשלומים'],
    ['היום', 'ממוצע', 'היום', 'בממוצע'],
    ['מסלול 1', '4.2%', '3.9%', '1,971 ₪', '1,935 ₪', '6,087 ₪'],
    ['מסלול 2', '4.5%', 'לא הושווה: לא הוזן מרווח ממוצע מהפריים'],
    ['מסלול 3', '3.1%', '3.2%', '1,222 ₪', 'דומה לממוצע'],
    ['כל המשכנתא', '4,393 ₪', '4,357 ₪', '6,087 ₪'],
  ])
  expect(screen.getByRole('table', { name: /מיחזור לריבית הממוצעת/ })).toBeInTheDocument()
  expect(screen.getByText(/לפני עמלת פירעון מוקדם/)).toBeInTheDocument()
})

test('a rate above its average is flagged, and the average names its month and kind', () => {
  const [fixed] = refinanceThree.rows
  const prime = { ...fixed, name: 'מסלול 2', rate_kind: 'prime' as const }
  renderTable({ ...refinanceThree, rows: [fixed, prime] })

  const [fixedRate, primeRate] = screen.getAllByTitle('מעל הריבית הממוצעת')
  expect(fixedRate).toHaveClass('rate-high')
  expect(primeRate).toHaveTextContent('4.2%')
  expect(screen.getByTitle('נכון ל-11/2026')).toHaveTextContent('3.9%')
  expect(screen.getByTitle('פריים ועוד המרווח הממוצע, נכון ל-11/2026')).toHaveTextContent('3.9%')
})

test('a track whose rate changes, or with no average, says why it is not compared', () => {
  const [fixed] = refinanceThree.rows
  const unpriced = { ...fixed, average: null, average_month: null, against: null }
  renderTable({
    totals: { ...refinanceThree.totals, difference: null },
    rows: [
      { ...unpriced, not_compared: 'rate_changes' },
      { ...unpriced, name: 'מסלול 4', not_compared: 'no_average' },
      { ...fixed, name: 'מסלול 5', against: 'below', difference: null },
    ],
  })

  expect(rows().slice(2)).toEqual([
    ['מסלול 1', '4.2%', 'לא הושווה: הריבית משתנה'],
    ['מסלול 4', '4.2%', 'לא הושווה: אין ממוצע'],
    ['מסלול 5', '4.2%', '3.9%', '1,971 ₪', 'מתחת לממוצע'],
    ['כל המשכנתא', '4,393 ₪', '4,357 ₪', ''],
  ])
})
