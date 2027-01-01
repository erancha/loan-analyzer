import { render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import type { CheckEvent } from '../api/types.ts'
import { loanSet, optionOfferFixed, statusPrime, takenConfirmed } from '../test/fixtures.ts'
import { takenLines } from './card.ts'
import { initialState, reduce } from './events.ts'
import { StatusBubble } from './StatusBubble.tsx'

/** The status of a check whose person confirmed, on startedOn, the loan they took. */
function takenStatus(startedOn: string) {
  const events = [loanSet, optionOfferFixed, takenConfirmed(9, startedOn)] as CheckEvent[]
  const { taken } = events.reduce(reduce, initialState)
  if (taken === null) throw new Error('the fixture confirms a taken loan')
  render(
    <StatusBubble
      status={{ ...statusPrime, real_offers: 1, taken }}
      at={undefined}
      title={null}
      listed={null}
      mortgage={false}
      loadedTrack={false}
      cardShown
      onShowCardPane={vi.fn()}
      onShowListPane={vi.fn()}
      onAskTaken={null}
    />,
  )
  return takenLines(taken, new Date())
}

/** The text of each line of the status, its values' spans read through. */
function lineTexts(): (string | null)[] {
  return [...document.querySelectorAll('.status > p')].map((line) => line.textContent)
}

test('a status of a taken loan tells the loan, not the comparison', () => {
  const { decision, standing } = takenStatus('2026-10-01')

  expect(screen.getByText('הלוואה נלקחה')).toHaveClass('chip-taken')
  expect(lineTexts()).toContain(decision)
  expect(lineTexts()).toContain(standing)
  expect(screen.queryByText(/ההמלצה כרגע/)).not.toBeInTheDocument()
  expect(screen.queryByText(/לכשתהיה הצעה/)).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'לכרטיס ההמלצה' })).toBeNull()
})

test('a status of a loan whose payments all fell due carries the ended mark', () => {
  const { decision, standing } = takenStatus('2010-10-01')

  expect(standing).toBeNull()
  expect(lineTexts()).toContain(decision)
  expect(screen.getByText('הלוואה הסתיימה')).toHaveClass('chip-taken', 'chip-ended')
  expect(document.querySelectorAll('.status > p')).toHaveLength(2)
  expect(screen.queryByText(/ההמלצה כרגע/)).not.toBeInTheDocument()
})

test('a status colours its amounts and months as the rest of the page does', () => {
  takenStatus('2026-10-01')

  const spans = [...document.querySelectorAll('.status > p .reply-value')]
  const values = spans.map((span) => span.textContent)
  expect(values.some((value) => value?.endsWith('₪'))).toBe(true)
  expect(values.some((value) => /^\d+$/.test(value ?? ''))).toBe(true)
})
