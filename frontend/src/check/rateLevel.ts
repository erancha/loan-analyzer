/**
 * How an annual rate stands against the bank average on consumer loans, which decides the colour
 * a card shows the rate in and whether it flags it in words.
 *
 * - rateLevel: 'veryHigh' from VERY_HIGH_TIMES the average, 'high' above the average by the
 *   engine's own verdict, 'usual' otherwise
 * - highest: the gravest of several levels, for a card that shows several rates
 * - RATE_CLASS: the class that colours a rate of each level
 */
import { isAtLeastTimes } from '../money.ts'

export type RateLevel = 'usual' | 'high' | 'veryHigh'

/** A rate this many times the average, or more, is very high. */
const VERY_HIGH_TIMES = 2n

const ORDER = ['usual', 'high', 'veryHigh'] as const satisfies readonly RateLevel[]

/** above is the engine's verdict that the rate is above the average, not similar to it. */
export function rateLevel(rate: string, average: string, above: boolean): RateLevel {
  if (isAtLeastTimes(rate, VERY_HIGH_TIMES, average)) return 'veryHigh'
  return above ? 'high' : 'usual'
}

export function highest(levels: RateLevel[]): RateLevel {
  return ORDER[Math.max(0, ...levels.map((level) => ORDER.indexOf(level)))]
}

export const RATE_CLASS = {
  usual: undefined,
  high: 'rate-high',
  veryHigh: 'rate-very-high',
} as const satisfies Record<RateLevel, string | undefined>
