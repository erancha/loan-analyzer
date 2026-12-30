/**
 * The replies to an offer that needs no card: one whose reading the agent identified, with the
 * market chip for checking today's prime, and one whose loan type it could not tell.
 */
import type { OfferIdentified, Part } from '../api/types.ts'
import { identifiedText, MARKET_SAMPLE, OFFER_UNRECOGNIZED } from './copy.ts'
import { withValues } from './emphasis.tsx'
import { PartLine } from './PartLine.tsx'

interface IdentifiedProps {
  offer: OfferIdentified
  /** The part of a rolling check the offer is for; null in any other check. */
  part: Part | null
  /** False while a turn runs or the check is archived, which has no input for the chip to fill. */
  live: boolean
  onMarketChip: () => void
}

export function IdentifiedBubble({ offer, part, live, onMarketChip }: IdentifiedProps) {
  return (
    <div className="bubble bubble-assistant offer-identified">
      {part !== null && <PartLine part={part} amount={offer.quoted_amount} />}
      <p>{withValues(identifiedText(offer))}</p>
      <div className="chat-samples">
        <button type="button" disabled={!live} onClick={onMarketChip}>
          {MARKET_SAMPLE.label}
        </button>
      </div>
    </div>
  )
}

export function UnrecognizedBubble() {
  return <p className="bubble bubble-assistant">{OFFER_UNRECOGNIZED}</p>
}
