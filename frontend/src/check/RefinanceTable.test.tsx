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
    ['מסלול', 'ריבית', 'החזר חודשי', 'חיסכון בסך התשלומים'],
    ['היום', 'ממוצע', 'היום', 'בממוצע'],
    ['1', '4.2%', '3.9%', '1,971 ₪', '1,935 ₪', '6,087 ₪'],
    ['2', '4.5%', 'לא הושווה: לא הוזן מרווח ממוצע מהפריים'],
    ['3', '3.1%', '3.2%', '1,222 ₪', 'דומה לממוצע', '—'],
    ['כל המשכנתא', '4,393 ₪', '4,357 ₪', '6,087 ₪'],
  ])
  expect(screen.getByRole('table', { name: /מיחזור לריבית הממוצעת/ })).toBeInTheDocument()
  expect(screen.getByText(/לפני עמלת פירעון מוקדם/)).toBeInTheDocument()
})

test("a bank's offer is set against the averages, with no cost of refinancing", () => {
  renderTable({ ...refinanceThree, offer: true })

  expect(rows()[0]).toEqual(['מסלול', 'ריבית', 'החזר חודשי', 'הפרש בסך התשלומים'])
  expect(rows()[1]).toEqual(['בהצעה', 'ממוצע', 'בהצעה', 'בממוצע'])
  expect(screen.getByRole('table', { name: 'ההצעה מול הריבית הממוצעת בבנקים' })).toBeInTheDocument()
  expect(screen.getByText('אומדן לפי הריבית הממוצעת בבנקים, ולא הצעה של בנק אחר.')).toBeVisible()
  expect(screen.queryByText(/עמלת פירעון מוקדם/)).not.toBeInTheDocument()
})

/** The classes of a row's cells after its heading. */
function classesOf(row: HTMLElement): string[] {
  return Array.from(row.querySelectorAll('td'), (cell) => cell.className)
}

test("a bank's offer above the average marks its own figures, and leaves the averages plain", () => {
  renderTable({ ...refinanceThree, offer: true })
  const [, , above, , similar, total] = within(screen.getByRole('table')).getAllByRole('row')

  expect(classesOf(above)).toEqual(['rate-high', '', 'rate-high', '', 'rate-high'])
  expect(classesOf(similar)).toEqual(['', '', '', '', ''])
  expect(classesOf(total)).toEqual(['rate-high', '', 'rate-high'])
})

test('a refinancing marks what a track above its average pays, and the average\'s side', () => {
  renderTable()
  const [, , above, , , total] = within(screen.getByRole('table')).getAllByRole('row')

  const good = 'scenario-lower'
  expect(classesOf(above)).toEqual(['rate-high', good, 'rate-high', good, good])
  expect(classesOf(total)).toEqual(['', '', 'scenario-lower'])
})

test('a rate below its average reads as good news, and one similar to it stays plain', () => {
  const [fixed] = refinanceThree.rows
  renderTable({
    ...refinanceThree,
    rows: [
      { ...fixed, against: 'below', difference: null },
      { ...fixed, name: 'מסלול 2', against: 'similar', difference: null },
    ],
  })

  expect(screen.getByText('מתחת לממוצע')).toHaveClass('scenario-lower')
  expect(screen.getByText('דומה לממוצע')).not.toHaveClass('scenario-lower')
})

test('a track compared up to its rate change stars its saving and the total, with a note', () => {
  const [fixed] = refinanceThree.rows
  renderTable({
    ...refinanceThree,
    rows: [{ ...fixed, name: 'מסלול 4', rate_changes_month: '2029-12-01' }, refinanceThree.rows[2]],
  })

  expect(rows().slice(2)).toEqual([
    ['4', '4.2%', '3.9%', '1,971 ₪', '1,935 ₪', '6,087 ₪ *'],
    ['3', '3.1%', '3.2%', '1,222 ₪', 'דומה לממוצע', '—'],
    ['כל המשכנתא', '4,393 ₪', '4,357 ₪', '6,087 ₪ *'],
  ])
  expect(
    screen.getByText(
      '* במסלול 4 הריבית משתנה ב-12/2029, והריבית אחריה אינה ידועה. ' +
        'ההפרש שלו הוא עד אז: מה שישולם ומה שיישאר לשלם.',
    ),
  ).toBeInTheDocument()
})

test('a table with no track compared up to a rate change has no star and no note', () => {
  renderTable()

  expect(screen.getByRole('table')).not.toHaveTextContent('*')
  expect(screen.queryByText(/הריבית משתנה ב-/)).not.toBeInTheDocument()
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
    ['1', '4.2%', 'לא הושווה: הריבית משתנה'],
    ['4', '4.2%', 'לא הושווה: אין ממוצע'],
    ['5', '4.2%', '3.9%', '1,971 ₪', 'מתחת לממוצע', '—'],
    ['כל המשכנתא', '4,393 ₪', '4,357 ₪', '—'],
  ])
})

test('a row is headed by its track number, or by the whole name when it ends with none', () => {
  const [fixed] = refinanceThree.rows
  renderTable({ ...refinanceThree, rows: [fixed, { ...fixed, name: 'מסלול פריים' }] })

  const [numbered, named] = rows().slice(2)
  expect(numbered[0]).toBe('1')
  expect(screen.getByTitle('מסלול 1')).toHaveTextContent('1')
  expect(named[0]).toBe('מסלול פריים')
})
