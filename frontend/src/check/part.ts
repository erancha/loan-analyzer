/**
 * Tells which of a rolling check's two loans a track, an option or an awaiting offer is for.
 *
 * - PARTS: both parts, in the order the page shows them
 * - isInterestOnly: whether a track is a balloon on the whole loan, the rule the parts are told by
 * - partOfTrack, partOf: the part of a track, and of a saved option
 * - awaitingPart: the part of an offer that waits on its lender
 */
import type { AwaitingOffer, OptionData, Part, Track } from '../api/types.ts'
import { decimalText, exceeds } from '../money.ts'

export const PARTS: readonly Part[] = ['regular', 'balloon']

/** Whether the balloon is the whole loan, so that each month pays the interest alone. */
export function isInterestOnly(track: Track): boolean {
  if (track.method !== 'balloon') return false
  if (track.balloon_amount === undefined) throw new Error('a balloon track has no balloon_amount')
  return !exceeds(decimalText(track.principal), decimalText(track.balloon_amount))
}

/** A balloon on the whole loan is the balloon part, any other loan the regular part, as
 * part_of_track of the agent's domain/models.py decides it. */
export function partOfTrack(track: Track): Part {
  return isInterestOnly(track) ? 'balloon' : 'regular'
}

/** The part of a rolling check an option is for, told by its repayment method. */
export function partOf(option: Pick<OptionData, 'loan'>): Part {
  return partOfTrack(option.loan.tracks[0])
}

/** The part an awaiting offer is for, told by its readings, which all share one repayment method.
 * The `offer.awaiting` event does not name the part. */
export function awaitingPart(offer: AwaitingOffer): Part {
  const parts = new Set(offer.readings.map((reading) => partOfTrack(reading.track)))
  const [part] = parts
  if (parts.size !== 1) throw new Error(`the readings of ${offer.awaiting_id} tell no one part`)
  return part
}
