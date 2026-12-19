import { fireEvent, render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import type { CheckSummary } from '../api/types.ts'
import { AwaitingCount, ChecksList } from './ChecksList.tsx'
import { AWAITING_LIST_TITLE, awaitingLabel } from './copy.ts'

const count = (n: number) => <AwaitingCount count={n} open={false} onToggle={() => {}} />

test('the count a page loads with does not flash; each change of it flashes anew', () => {
  const { rerender } = render(count(2))
  const loaded = screen.getByRole('button')
  expect(loaded).toHaveTextContent('2')
  expect(loaded).not.toHaveClass('check-awaiting-flash')

  rerender(count(3))
  const added = screen.getByRole('button')
  expect(added).toHaveTextContent('3')
  expect(added).toHaveClass('check-awaiting-flash')

  rerender(count(2))
  const handled = screen.getByRole('button')
  expect(handled).toHaveClass('check-awaiting-flash')
  // A new element, so the animation starts over.
  expect(handled).not.toBe(added)
})

test('a check with no awaiting offer shows no count, and its first offer flashes', () => {
  const { rerender } = render(count(0))
  expect(screen.queryByRole('button')).toBeNull()

  rerender(count(1))
  expect(screen.getByRole('button')).toHaveClass('check-awaiting-flash')
})

test('the open list closes with its title when the last awaiting offer is answered', () => {
  const check = (awaiting_offers: CheckSummary['awaiting_offers']): CheckSummary => ({
    id: 'c',
    created_at: '2026-01-01T00:00:00Z',
    loan: null,
    recommendation: null,
    recommends_examples_only: false,
    compares_options: false,
    term_months: null,
    archived: false,
    messages: { first_at: '2026-01-01T08:00:00Z', last_at: '2026-01-02T09:30:00Z' },
    has_finances: false,
    awaiting_offers,
    folder: false,
    folder_lender: null,
    folder_id: null,
    track: null,
  })
  const list = (awaiting_offers: CheckSummary['awaiting_offers']) => (
    <ChecksList
      checks={[check(awaiting_offers)]}
      archivedCount={0}
      selectedId="c"
      onSelect={() => {}}
      onCreate={() => {}}
      moreOpen
      onMoreToggle={() => {}}
      onCancel={() => {}}
      archivedOpen={false}
      onArchivedToggle={() => {}}
      onArchivedWanted={() => {}}
      mortgagesTicked={false}
      onMortgagesTick={() => {}}
      onClone={() => {}}
      onArchive={() => {}}
      onRestore={() => {}}
      onOpenAwaiting={() => {}}
      financesShown={false}
      financesLocked={false}
      onFinancesToggle={() => {}}
      closedFolders={new Set()}
      onFolderToggle={() => {}}
    />
  )
  const { rerender } = render(list([{ id: 'a-1', lender: 'מימון ישיר', monthly_payment: null }]))
  fireEvent.click(screen.getByRole('button', { name: awaitingLabel(1) }))
  expect(screen.getByText(AWAITING_LIST_TITLE)).toBeInTheDocument()

  rerender(list([]))
  expect(screen.queryByText(AWAITING_LIST_TITLE)).not.toBeInTheDocument()
})
