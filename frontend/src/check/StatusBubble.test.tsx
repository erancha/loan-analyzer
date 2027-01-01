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

test('a status of a taken loan tells the loan, not the comparison', () => {
  const { decision, standing } = takenStatus('2026-10-01')

  expect(screen.getByText('הלוואה נלקחה')).toHaveClass('chip-taken')
  expect(screen.getByText(decision)).toBeInTheDocument()
  if (standing === null) throw new Error('a loan with payments ahead has a standing line')
  expect(screen.getByText(standing)).toBeInTheDocument()
  expect(screen.queryByText(/ההמלצה כרגע/)).not.toBeInTheDocument()
  expect(screen.queryByText(/לכשתהיה הצעה/)).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'לכרטיס ההמלצה' })).toBeNull()
})

test('a status of a loan whose payments all fell due carries the ended mark', () => {
  const { decision, standing } = takenStatus('2010-10-01')

  expect(standing).toBeNull()
  expect(screen.getByText(decision)).toBeInTheDocument()
  expect(screen.getByText('הלוואה הסתיימה')).toHaveClass('chip-taken', 'chip-ended')
  expect(document.querySelectorAll('.status > p')).toHaveLength(2)
  expect(screen.queryByText(/ההמלצה כרגע/)).not.toBeInTheDocument()
})
