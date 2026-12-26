import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import type { MortgagePlanned, PlanTotals, TrackCheckSummary } from '../api/types.ts'
import { FolderCard } from './FolderCard.tsx'

const TOTALS: PlanTotals = { balance: '1000000', first_payment: '7393.74', total_paid: '1449109' }
const BY_TERM: MortgagePlanned = {
  amount: '1000000',
  term_months: 360,
  payment_ceiling: null,
  first_payment: '4346.20',
}
/** A track whose stored figures hold no price, so its row shows no figure. */
const TRACK = {
  id: 't1',
  kind: 'track',
  folder_id: 'f',
  loan: { purpose: 'משכנתא', amount: '1000000', mortgage: true },
  term_months: 360,
  track: null,
} as unknown as TrackCheckSummary
const BY_CEILING: MortgagePlanned = { ...BY_TERM, term_months: 186, payment_ceiling: '7500' }

function renderCard(plan: MortgagePlanned | null, ceiling: string | null, termsChanged = false) {
  render(
    <FolderCard
      plan={plan}
      tracks={[TRACK]}
      totals={TOTALS}
      ceiling={ceiling}
      termsChanged={termsChanged}
      onOpenTrack={() => {}}
    />,
  )
  return document.querySelector('.card') as HTMLElement
}

test('a ceiling stated in the chat shows on a folder that holds no plan form', () => {
  const card = renderCard(null, '9000')
  expect(card).toHaveTextContent('החזר חודשי של עד 9,000 ₪ לכל המסלולים יחד.')
  expect(card.querySelector('.ceiling-alert')).toBeNull()
})

test('a folder with neither a plan form nor a ceiling states no decision', () => {
  const card = renderCard(null, null)
  expect(card.querySelector('.decision')).toBeNull()
})

test("the tracks' first payments above the stated ceiling are marked", () => {
  const card = renderCard(null, '7000')
  expect(card.querySelector('.ceiling-alert')).toHaveTextContent(
    'מעל התקרה שלך: 7,394 ₪ מול 7,000 ₪',
  )
})

test("a ceiling stated in the chat takes the place of the plan form's, with no term line", () => {
  const card = renderCard(BY_CEILING, '9000')
  expect(card).toHaveTextContent('משכנתא של 1,000,000 ₪ בהחזר חודשי של עד 9,000 ₪.')
  expect(card).not.toHaveTextContent('7,500')
  expect(card).not.toHaveTextContent('התקופה לפי ההחזר')
})

test('a plan whose tracks changed their terms states its amount with no term', () => {
  const byTerm = renderCard(BY_TERM, null, true)
  expect(byTerm).toHaveTextContent('משכנתא של 1,000,000 ₪.')
  expect(byTerm).not.toHaveTextContent('360')
})

test("a plan whose tracks changed their terms keeps the form's ceiling with no term line", () => {
  const card = renderCard(BY_CEILING, null, true)
  expect(card).toHaveTextContent('משכנתא של 1,000,000 ₪ בהחזר חודשי של עד 7,500 ₪.')
  expect(card).not.toHaveTextContent('התקופה לפי ההחזר')
  expect(screen.getByRole('button', { name: 'הסבר' })).toBeInTheDocument()
})

test('a plan nothing changed since keeps its term', () => {
  const card = renderCard(BY_CEILING, null)
  expect(card).toHaveTextContent('התקופה לפי ההחזר: 186 חודשים')
})
