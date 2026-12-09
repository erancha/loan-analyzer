import { expect, test } from 'vitest'
import { highest, rateLevel } from './rateLevel.ts'

test('a rate is very high from twice the average, whatever the verdict', () => {
  expect(rateLevel('15.8', '7.9', true)).toBe('veryHigh')
  expect(rateLevel('15.8', '7.9', false)).toBe('veryHigh')
  expect(rateLevel('15.79', '7.9', true)).toBe('high')
})

test('below twice the average the verdict decides', () => {
  expect(rateLevel('9', '7.9', true)).toBe('high')
  expect(rateLevel('8', '7.9', false)).toBe('usual')
})

test('the highest of several levels is the gravest, usual for none', () => {
  expect(highest(['usual', 'veryHigh', 'high'])).toBe('veryHigh')
  expect(highest([])).toBe('usual')
})
