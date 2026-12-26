import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import type { StatementCorrection, StatementRead } from '../api/types.ts'
import { HINT_LABEL, STATEMENT_CARD } from './copy.ts'
import { StatementCard } from './StatementCard.tsx'

const statement: StatementRead = {
  bank: "בנק א'",
  issued: '2026-12-24',
  total_payoff: '595000.00',
  total_payment: '4407.48',
  fees: null,
  missed: [],
  tracks: [
    {
      name: 'מסלול 5',
      rate_kind: 'fixed',
      rate: '3.99',
      cpi_linked: false,
      amount: '117283.19',
      months: 144,
      end: '2038-12',
      linkage: null,
      next_payment: '1026.27',
      next_change: null,
    },
    {
      name: 'מסלול 8',
      rate_kind: 'prime',
      rate: '-0.65',
      cpi_linked: false,
      amount: '336466.78',
      months: 216,
      end: '2044-12',
      linkage: null,
      next_payment: '2195.33',
      next_change: null,
    },
    {
      name: null,
      rate_kind: 'changing',
      rate: '4.27',
      cpi_linked: true,
      amount: '118511.28',
      months: 156,
      end: '2039-12',
      linkage: '22999.32',
      next_payment: '1185.88',
      next_change: '2030-01',
    },
  ],
}

function renderCard(
  read: StatementRead = statement,
  {
    waiting = true,
    live = true,
    onConfirm = vi.fn(() => Promise.resolve()),
    onCorrect = vi.fn((_tracks: StatementCorrection[]) => Promise.resolve()),
  } = {},
) {
  render(
    <StatementCard
      statement={read}
      actions={waiting ? { onConfirm, onCorrect } : null}
      live={live}
    />,
  )
  return onConfirm
}

/** The statement with each track's payment check, as the server sends it; the second track's
 * margin was read ten times too large, so its computed payment is far from the statement's. */
const checkedStatement: StatementRead = {
  ...statement,
  revised: false,
  tracks: statement.tracks.map((track, index) => ({
    ...track,
    rate: index === 1 ? '-6.5' : track.rate,
    payoff: null,
    edited: false,
    computed_payment: index === 1 ? '1310.02' : track.next_payment,
    differs: index === 1,
    problem: null,
  })),
}

/** The tracks as the card sends them back, the given ones changed. */
function sent(changed: Record<number, Partial<StatementCorrection>> = {}): StatementCorrection[] {
  return checkedStatement.tracks.map((track, index) => ({
    name: track.name,
    rate_kind: track.rate_kind,
    rate: track.rate,
    cpi_linked: track.cpi_linked,
    amount: track.amount,
    end: track.end,
    linkage: track.linkage,
    next_payment: track.next_payment,
    next_change: track.next_change,
    payoff: null,
    edited: false,
    ...changed[index],
  }))
}

function renderEditable(read: StatementRead = checkedStatement) {
  const onCorrect = vi.fn((_tracks: StatementCorrection[]) => Promise.resolve())
  renderCard(read, { onCorrect })
  return onCorrect
}

/** Each row's cells as the person reads them, without a heading's hint. */
function rows(): string[][] {
  return within(screen.getByRole('table'))
    .getAllByRole('row')
    .map((row) =>
      Array.from(row.querySelectorAll('th, td'), (cell) => {
        const shown = cell.cloneNode(true) as HTMLElement
        shown.querySelector('.hint')?.remove()
        return shown.textContent
      }),
    )
}

test('a row per track read, then the totals of the tracks', () => {
  renderCard()

  expect(screen.getByText("בנק א' · דוח מיום 24.12.2026 · 3 מסלולים")).toBeInTheDocument()
  expect(rows()).toEqual([
    ['מסלול', 'יתרה', 'ריבית', 'עד', 'החזר חודשי', ''],
    ['5 · קבועה לא צמודה', '117,283 ₪', '3.99%', '12/2038', '1,026 ₪', 'עריכה'],
    ['8 · פריים', '336,467 ₪', 'פריים −0.65%', '12/2044', '2,195 ₪', 'עריכה'],
    ['III · משתנה צמודה', '141,511 ₪', '4.27%', '12/2039', '1,186 ₪', 'עריכה'],
    ['סה"כ', '595,261 ₪', '', '', '4,407 ₪', ''],
  ])
})

test('an i beside the balance heading says why the statement prints a higher payoff amount', async () => {
  renderCard()

  const heading = screen.getByRole('columnheader', { name: /יתרה/ })
  const hint = within(heading).getByRole('button', { name: HINT_LABEL })
  expect(hint).toHaveAttribute('aria-expanded', 'false')
  await userEvent.click(hint)
  expect(hint).toHaveAttribute('aria-expanded', 'true')
  expect(within(heading).getByRole('tooltip')).toHaveTextContent(
    STATEMENT_CARD.headingHints['יתרה'] as string,
  )
  const rate = screen.getByRole('columnheader', { name: 'ריבית' })
  expect(within(rate).queryByRole('button')).not.toBeInTheDocument()
})

test('an i beside the title explains the balance where the card shows no headings', () => {
  renderCard()

  const title = screen.getByText(STATEMENT_CARD.title).closest('p') as HTMLElement
  expect(within(title).getByRole('button', { name: HINT_LABEL })).toBeInTheDocument()
  expect(within(title).getByRole('tooltip')).toHaveTextContent(
    STATEMENT_CARD.boldBalanceHint,
  )
})

test('the confirmation button loads the tracks', async () => {
  const onConfirm = renderCard()

  await userEvent.click(screen.getByRole('button', { name: 'טעינת המסלולים' }))

  expect(onConfirm).toHaveBeenCalledOnce()
})

test('a statement no longer waiting shows no button', () => {
  renderCard(checkedStatement, { waiting: false })

  expect(screen.queryByRole('button', { name: STATEMENT_CARD.confirm })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: STATEMENT_CARD.edit })).not.toBeInTheDocument()
})

test('the button is disabled while a turn runs', () => {
  renderCard(statement, { live: false })

  expect(screen.getByRole('button', { name: 'טעינת המסלולים' })).toBeDisabled()
})

test('a total the tracks do not add up to is said before the person confirms', () => {
  renderCard({ ...statement, missed: ['payment'] })

  expect(screen.getByRole('alert')).toHaveTextContent(
    'סכום ההחזרים של המסלולים שנקראו שונה מסך ההחזר החודשי שבדוח (4,407 ₪)',
  )
})

test('a statement that names no bank and no date says only how many tracks it holds', () => {
  renderCard({ ...statement, bank: null, issued: null })

  expect(screen.getByText('3 מסלולים')).toBeInTheDocument()
})

test('a track whose computed payment is far from the statement\'s is marked, with both', () => {
  renderEditable()

  expect(screen.getByRole('alert')).toHaveTextContent(
    'מסלול 8: לפי הריבית והתקופה שנקראו, ההחזר החודשי יוצא 1,310 ₪, ובדוח 2,195 ₪.',
  )
  expect(screen.getByRole('row', { name: /^8 · פריים/ })).toHaveClass('statement-flagged')
  expect(screen.queryByText('החישוב של כל המסלולים תואם לדוח.')).not.toBeInTheDocument()
})

test('tracks whose computed payments all match the statement say so', () => {
  const tracks = checkedStatement.tracks.map((track) => ({ ...track, differs: false }))
  renderEditable({ ...checkedStatement, tracks })

  expect(screen.getByText('החישוב של כל המסלולים תואם לדוח.')).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('a track that cannot load says why', () => {
  const tracks = checkedStatement.tracks.map((track, index) =>
    index === 0 ? { ...track, problem: 'ended' as const, computed_payment: null } : track,
  )
  renderEditable({ ...checkedStatement, tracks })

  expect(screen.getAllByRole('alert')[0]).toHaveTextContent(
    'מסלול 5: המסלול הסתיים. המסלול לא ייטען כך.',
  )
})

test('a corrected figure goes back with every track, the changed one marked edited', async () => {
  const onCorrect = renderEditable()

  await userEvent.click(screen.getByRole('button', { name: 'עריכת מסלול 8' }))
  const margin = screen.getByLabelText('מרווח מהפריים (%)')
  expect(margin).toHaveValue('-6.5')
  await userEvent.clear(margin)
  await userEvent.type(margin, '-0.65')
  await userEvent.click(screen.getByRole('button', { name: 'סיום' }))

  expect(onCorrect).toHaveBeenCalledExactlyOnceWith(sent({ 1: { rate: '-0.65', edited: true } }))
  expect(screen.queryByLabelText('מרווח מהפריים (%)')).not.toBeInTheDocument()
})

test('every figure of a track can be corrected', async () => {
  const onCorrect = renderEditable()

  await userEvent.click(screen.getByRole('button', { name: 'עריכת מסלול 5' }))
  await userEvent.selectOptions(screen.getByLabelText('סוג הריבית'), 'משתנה')
  await userEvent.selectOptions(screen.getByLabelText('צמוד למדד'), 'כן')
  await userEvent.clear(screen.getByLabelText('יתרת הקרן (₪)'))
  await userEvent.type(screen.getByLabelText('יתרת הקרן (₪)'), '120000.5')
  await userEvent.clear(screen.getByLabelText('ריבית (%)'))
  await userEvent.type(screen.getByLabelText('ריבית (%)'), '4.1')
  await userEvent.clear(screen.getByLabelText('חודש אחרון'))
  await userEvent.type(screen.getByLabelText('חודש אחרון'), '6/2040')
  await userEvent.type(screen.getByLabelText('מועד שינוי הריבית'), '01/2031')
  await userEvent.clear(screen.getByLabelText('החזר חודשי בדוח (₪)'))
  await userEvent.click(screen.getByRole('button', { name: 'סיום' }))

  expect(onCorrect).toHaveBeenCalledExactlyOnceWith(
    sent({
      0: {
        rate_kind: 'changing',
        cpi_linked: true,
        amount: '120000.5',
        rate: '4.1',
        end: '2040-06',
        next_change: '2031-01',
        next_payment: null,
        edited: true,
      },
    }),
  )
})

test('a track opened and left as it was sends nothing', async () => {
  const onCorrect = renderEditable()

  await userEvent.click(screen.getByRole('button', { name: 'עריכת מסלול 5' }))
  await userEvent.click(screen.getByRole('button', { name: 'סיום' }))

  expect(onCorrect).not.toHaveBeenCalled()
  expect(screen.queryByLabelText('ריבית (%)')).not.toBeInTheDocument()
})

test('cancel closes the form and sends nothing', async () => {
  const onCorrect = renderEditable()

  await userEvent.click(screen.getByRole('button', { name: 'עריכת מסלול 5' }))
  await userEvent.clear(screen.getByLabelText('ריבית (%)'))
  await userEvent.click(screen.getByRole('button', { name: 'ביטול' }))

  expect(onCorrect).not.toHaveBeenCalled()
  expect(screen.queryByLabelText('ריבית (%)')).not.toBeInTheDocument()
})

test.each([
  ['חודש אחרון', '13/2040', 'חודש נכתב כך: 12/2044.'],
  ['יתרת הקרן (₪)', 'הרבה', 'יתרת הקרן היא סכום בשקלים, למשל 336,466.78.'],
  ['ריבית (%)', '-1', 'הריבית היא מספר באחוזים, למשל 3.99.'],
])('a figure typed wrong in %s is said and nothing is sent', async (label, typed, line) => {
  const onCorrect = renderEditable()

  await userEvent.click(screen.getByRole('button', { name: 'עריכת מסלול 5' }))
  await userEvent.clear(screen.getByLabelText(label))
  await userEvent.type(screen.getByLabelText(label), typed)
  await userEvent.click(screen.getByRole('button', { name: 'סיום' }))

  expect(screen.getByText(line)).toBeInTheDocument()
  expect(onCorrect).not.toHaveBeenCalled()
})

test('a removed track goes back as the tracks without it', async () => {
  const onCorrect = renderEditable()

  await userEvent.click(screen.getByRole('button', { name: 'עריכת מסלול 8' }))
  await userEvent.click(screen.getByRole('button', { name: 'הסרת המסלול' }))

  const [first, , third] = sent()
  expect(onCorrect).toHaveBeenCalledExactlyOnceWith([first, third])
})

test('the only track left cannot be removed', async () => {
  renderEditable({ ...checkedStatement, tracks: checkedStatement.tracks.slice(0, 1) })

  await userEvent.click(screen.getByRole('button', { name: 'עריכת מסלול 5' }))

  expect(screen.queryByRole('button', { name: 'הסרת המסלול' })).not.toBeInTheDocument()
})

test('a correction the server refuses keeps the form open and says so', async () => {
  const onCorrect = vi.fn(() => Promise.reject(new Error('refused')))
  renderCard(checkedStatement, { onCorrect })

  await userEvent.click(screen.getByRole('button', { name: 'עריכת מסלול 8' }))
  await userEvent.clear(screen.getByLabelText('מרווח מהפריים (%)'))
  await userEvent.type(screen.getByLabelText('מרווח מהפריים (%)'), '-0.65')
  await userEvent.click(screen.getByRole('button', { name: 'סיום' }))

  expect(await screen.findByText('התיקון לא נשמר. אפשר לנסות שוב.')).toBeInTheDocument()
  expect(screen.getByLabelText('מרווח מהפריים (%)')).toHaveValue('-0.65')
})

test('a track the person corrected says so beside its name', () => {
  const tracks = checkedStatement.tracks.map((track, index) => ({ ...track, edited: index === 1 }))
  renderEditable({ ...checkedStatement, revised: true, tracks })

  expect(screen.getByRole('row', { name: /^8 · פריים/ })).toHaveTextContent('8 · פריים (תוקן)')
  expect(screen.getByRole('row', { name: /^5 · קבועה/ })).not.toHaveTextContent('(תוקן)')
})

test('a statement no longer waiting offers no editing', () => {
  renderCard(checkedStatement, { waiting: false })

  expect(screen.queryByRole('button', { name: /עריכת/ })).not.toBeInTheDocument()
})

test('a statement stored before payments were checked shows its tracks with no mark', () => {
  renderCard()

  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(screen.queryByText('החישוב של כל המסלולים תואם לדוח.')).not.toBeInTheDocument()
})

test('a row carries what a phone shows in place of the table: a pencil and the payment\'s unit', () => {
  renderCard()
  const edit = screen.getByRole('button', { name: STATEMENT_CARD.editOf('מסלול 5') })
  expect(edit.querySelector('svg')).not.toBeNull()
  expect(within(edit).getByText(STATEMENT_CARD.edit)).toBeInTheDocument()
  const row = edit.closest('tr') as HTMLTableRowElement
  expect(row.cells[4]).toHaveAttribute('data-unit', STATEMENT_CARD.perMonth)
})
