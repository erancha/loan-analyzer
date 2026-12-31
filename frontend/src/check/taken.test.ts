import { expect, test } from 'vitest'
import { takenConfirmed } from '../test/fixtures.ts'
import { lastPaymentOn, paymentsMade, standingOf } from './taken.ts'

// The cases of the agent's own count (payments_made in domain/models.py), so the two agree.
test.each([
  [new Date(2026, 9, 31), 0],
  [new Date(2026, 10, 1), 1],
  [new Date(2026, 10, 30), 1],
  [new Date(2026, 11, 1), 2],
  [new Date(2031, 9, 1), 60],
  [new Date(2040, 0, 1), 60],
  [new Date(2026, 9, 1), 0],
])('by %s a loan of 60 months from 1.11.2026 had %i payments fall due', (today, made) => {
  expect(paymentsMade('2026-11-01', today, 60)).toBe(made)
})

test('a taken loan stands on its principal until its first payment', () => {
  const taken = takenConfirmed(9, '2026-11-01').data

  expect(standingOf(taken, new Date(2026, 9, 20))).toEqual({
    monthsLeft: 36,
    balance: '29000.00',
    nextPaymentOn: '2026-11-01',
  })
  expect(standingOf(taken, new Date(2026, 11, 15))).toEqual({
    monthsLeft: 34,
    balance: '27200.00',
    nextPaymentOn: '2027-01-01',
  })
  expect(standingOf(taken, new Date(2030, 0, 1))).toEqual({
    monthsLeft: 0,
    balance: '0.00',
    nextPaymentOn: null,
  })
  expect(lastPaymentOn(taken)).toBe('2029-10-01')
})

test('a payment day its month lacks falls on the last day of that month', () => {
  const taken = takenConfirmed(9, '2027-01-31').data

  expect(standingOf(taken, new Date(2027, 1, 1)).nextPaymentOn).toBe('2027-02-28')
})
