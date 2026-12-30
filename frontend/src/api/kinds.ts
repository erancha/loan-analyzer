/** Narrowing of a check in the checks list to the kinds that share a part. */
import type {
  CheckSummary,
  LoanCheckSummary,
  RollingCheckSummary,
  TrackCheckSummary,
} from './types.ts'

/** check when it holds a loan, as a loan's check and a track's do; null for a new check, for a
 * mortgage folder and for a rolling check, which holds a plan of two loans. */
export function withLoan(check: CheckSummary): LoanCheckSummary | TrackCheckSummary | null {
  switch (check.kind) {
    case 'loan':
    case 'track':
      return check
    case 'new':
    case 'folder':
    case 'rolling':
      return null
  }
}

/** A check that borrows: it has a term, and may hold a recommendation and waiting offers. */
export type BorrowingSummary = LoanCheckSummary | TrackCheckSummary | RollingCheckSummary

/** check when it may hold a recommendation and offers awaiting their lenders: one with a loan or
 * a rolling plan; null for a new check and for a mortgage folder. */
export function withOffers(check: CheckSummary): BorrowingSummary | null {
  return check.kind === 'rolling' ? check : withLoan(check)
}
