import type { Part } from '../api/types.ts'
import { WordsHint } from './AskHint.tsx'
import { balloonRepaymentText, FOR_PART } from './copy.ts'
import { withValues } from './emphasis.tsx'

/** The line that names the loan of a rolling check a described offer was read for; the balloon's
 * words explain in a tooltip how it is repaid, on the amount its lender quoted. */
export function PartLine({ part, amount }: { part: Part; amount: string }) {
  return (
    <p className="part-line">
      {part === 'regular' ? (
        FOR_PART.regular
      ) : (
        <WordsHint text={withValues(balloonRepaymentText(amount))}>{FOR_PART.balloon}</WordsHint>
      )}
    </p>
  )
}
