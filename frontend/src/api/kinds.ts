/** Narrowing of a check in the checks list to the kinds that share a part. */
import type { CheckSummary, LoanCheckSummary, TrackCheckSummary } from './types.ts'

/** check when it holds a loan, as a loan's check and a track's do; null for a new check and for
 * a mortgage folder. */
export function withLoan(check: CheckSummary): LoanCheckSummary | TrackCheckSummary | null {
  return check.kind === 'loan' || check.kind === 'track' ? check : null
}
