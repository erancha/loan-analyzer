import { render, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import type {
  CheckSummary,
  ListedTrack,
  LoanCheckSummary,
  RollingCheckSummary,
} from '../api/types.ts'
import { listedCheck, listedFolder, listedRolling, listedTrack, loan } from '../test/fixtures.ts'
import { ChecksList, tracksOf } from './ChecksList.tsx'
import { FINANCES_LINK } from './copy.ts'

function placed(position: number, name: string | null): ListedTrack {
  return {
    name,
    position,
    rate_kind: 'fixed',
    rate_today: '4.10',
    cpi_linked: false,
    first_payment: '1442.25',
    total_paid: '201500.40',
  }
}

const AT = '2026-03-02T00:00:00Z'
const MORTGAGE = { purpose: null, amount: '100000', mortgage: true }
const folder = listedFolder('folder', AT)
const inFolder = (id: string, track: ListedTrack | null) =>
  listedTrack(id, AT, 'folder', { loan: MORTGAGE, track })

test("a folder's tracks are listed by position, whatever their names", () => {
  const group = [
    inFolder('second', placed(2, 'מסלול 1')),
    inFolder('first', placed(1, 'מסלול 2')),
    folder,
  ]
  expect(tracksOf(folder, group).map((track) => track.id)).toEqual(['first', 'second'])
})

test('a track whose figures hold no price follows the placed ones', () => {
  const group = [inFolder('building', null), inFolder('placed', placed(7, null)), folder]
  expect(tracksOf(folder, group).map((track) => track.id)).toEqual(['placed', 'building'])
})

test('a check that is no folder has no tracks', () => {
  const loan = listedCheck('folder', AT)
  expect(tracksOf(loan, [inFolder('t', placed(1, null)), loan])).toEqual([])
})

/** The list with every fold open, so each check shows on its own row. */
function renderList(checks: CheckSummary[], selectedId: string | null = null) {
  return render(
    <ChecksList
      checks={checks}
      archivedCount={checks.filter((check) => check.archived).length}
      selectedId={selectedId}
      onSelect={vi.fn()}
      onCreate={vi.fn()}
      moreOpen
      onMoreToggle={vi.fn()}
      createPending={false}
      onCancel={vi.fn()}
      archivedOpen
      onArchivedToggle={vi.fn()}
      onArchivedWanted={vi.fn()}
      mortgagesTicked={false}
      onMortgagesTick={vi.fn()}
      openFolders={new Set(['folder'])}
      onFolderToggle={vi.fn()}
      onClone={vi.fn()}
      onArchive={vi.fn()}
      onRestore={vi.fn()}
      onOpenAwaiting={vi.fn()}
      financesShown={false}
      financesLocked={false}
      onFinancesToggle={vi.fn()}
    />,
  )
}

const row = (name: string | RegExp) =>
  screen.getByRole('button', { name }).closest<HTMLElement>('.check-entry')!

test('a rolling check has its row beside a loan, a track and a folder', () => {
  const totals = { balance: '100000', first_payment: '1442.25', total_paid: '201500.40' }
  renderList([
    listedRolling('rolling', AT, { purpose: 'קונה', has_finances: true }),
    listedCheck('loan', AT, { loan }),
    listedFolder('folder', AT, { totals }),
    inFolder('track', placed(1, 'מסלול 1')),
  ])

  const rolling = within(row('קונה · הלוואה מתגלגלת · 100,000 ₪ 48 חודשים'))
  expect(rolling.getByRole('button', { name: FINANCES_LINK })).toBeInTheDocument()
  expect(
    rolling.getByRole('button', { name: 'העברה לארכיון: קונה · הלוואה מתגלגלת · 100,000 ₪' }),
  ).toBeInTheDocument()
  expect(rolling.queryByRole('button', { name: /^שכפול הבדיקה/ })).toBeNull()
  expect(row('רכב · הלוואה רגילה · 29,000 ₪')).toBeInTheDocument()
  expect(row(/^משכנתא/)).toHaveTextContent('1,442')
})

test('a rolling check beside a folder alone is enough for the mortgages filter to show', () => {
  renderList([listedRolling('rolling', AT), listedFolder('folder', AT)])
  const filter = screen.getByRole('checkbox', { name: 'משכנתאות' })
  expect(filter).toBeInTheDocument()
  expect(filter.closest('label')).toHaveAttribute('title', 'הצגת המשכנתאות בלבד')
})

const RECOMMENDATION: RollingCheckSummary['recommendation'] = {
  regular: { preferred_option_id: 'a', alternative_option_id: null },
  balloon: { preferred_option_id: null, alternative_option_id: null },
  payment_together: '1600',
  payment_ceiling: null,
  checked: false,
  above_ceiling: false,
  example_parts: ['balloon'],
}

test("a rolling check's row counts its waiting offers and says what its card holds", () => {
  renderList([
    listedRolling('one', AT, {
      recommendation: RECOMMENDATION,
      awaiting_offers: [
        { id: 'a-1', lender: 'סוכנות הרכב', monthly_payment: null, part: 'balloon' },
      ],
      purpose: 'אחת',
    }),
    listedRolling('two', AT, {
      recommendation: RECOMMENDATION,
      compares_options: true,
      purpose: 'שתיים',
    }),
  ])
  const evaluated = within(row(/^אחת .* הצעה נבדקה$/))
  expect(evaluated.getByText('1')).toHaveClass('check-awaiting')
  expect(row(/^שתיים .* המלצה מוכנה$/)).toBeInTheDocument()
})

test('a track a plan priced at the market averages has no chip until a bank offers it', () => {
  const recommendation = {} as LoanCheckSummary['recommendation']
  const tracks = [
    folder,
    listedTrack('planned', AT, 'folder', {
      loan: MORTGAGE,
      track: placed(1, null),
      recommendation,
      recommends_plan_only: true,
    }),
    listedTrack('offered', AT, 'folder', {
      loan: MORTGAGE,
      track: placed(2, null),
      recommendation,
    }),
  ]
  // A track shows its chip on its card, which it has while it is the selected check.
  const offered = renderList(tracks, 'offered')
  expect(screen.getByText('הצעה נבדקה')).toBeInTheDocument()
  offered.unmount()

  renderList(tracks, 'planned')
  expect(screen.queryByText('הצעה נבדקה')).toBeNull()
})

test('a taken loan counts its months left, and one fully paid says only that it ended', () => {
  const now = new Date()
  const started = (monthsAgo: number) =>
    new Date(now.getFullYear(), now.getMonth() - monthsAgo, 1).toISOString().slice(0, 10)
  const taken = (monthsAgo: number) => ({
    recommendation: {} as LoanCheckSummary['recommendation'],
    has_finances: true,
    taken: { lender: 'בנק', started_on: started(monthsAgo), term_months: 12 },
  })
  renderList([
    listedCheck('running', AT, { ...taken(2), loan: { ...loan, purpose: 'רצה' } }),
    listedCheck('ended', AT, { ...taken(30), loan: { ...loan, purpose: 'תמה' } }),
  ])

  const running = within(row(/^רצה /).closest('li')!)
  expect(running.getByText('הלוואה נלקחה')).toHaveClass('chip-taken')
  expect(running.getByText('הלוואה נלקחה')).not.toHaveClass('chip-ended')
  expect(running.getByText(/^נותרו/)).toBeInTheDocument()
  expect(running.getByRole('button', { name: FINANCES_LINK })).toBeInTheDocument()

  const ended = within(row(/^תמה /).closest('li')!)
  expect(ended.getByText('הלוואה הסתיימה')).toHaveClass('chip-taken', 'chip-ended')
  expect(ended.getByText('הלוואה הסתיימה').querySelectorAll('.icon')).toHaveLength(2)
  expect(ended.queryByText(/נותרו/)).not.toBeInTheDocument()
  expect(ended.queryByRole('button', { name: FINANCES_LINK })).not.toBeInTheDocument()
})
