import { expect, test } from 'vitest'
import {
  awaitingAvis,
  awaitingBalloonShort,
  optionBalloon,
  optionGrace,
  optionPartialBalloon,
  optionPrime36,
  optionRegular,
} from '../test/fixtures.ts'
import { awaitingPart, partOf } from './part.ts'

test('only a balloon on the whole loan is the balloon part of a rolling check', () => {
  expect(partOf(optionBalloon.data)).toBe('balloon')
  for (const option of [optionRegular, optionPartialBalloon, optionGrace, optionPrime36]) {
    expect(partOf(option.data)).toBe('regular')
  }
  const [track] = optionBalloon.data.loan.tracks
  const withGrace = { ...track, grace_months: 12, principal: '40000.00' }
  expect(partOf({ loan: { tracks: [withGrace] } })).toBe('balloon')
})

test('an awaiting offer is for the part its readings tell', () => {
  expect(awaitingPart(awaitingBalloonShort)).toBe('balloon')
  expect(awaitingPart(awaitingAvis)).toBe('regular')
  const mixed = [...awaitingAvis.readings, ...awaitingBalloonShort.readings]
  expect(() => awaitingPart({ ...awaitingAvis, readings: mixed })).toThrow('a-1')
  expect(() => awaitingPart({ ...awaitingAvis, readings: [] })).toThrow('a-1')
})
