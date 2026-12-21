import type { ReactNode } from 'react'
import type { CheckSummary } from '../api/types.ts'
import { listedTitle, termText } from '../check/copy.ts'
import { withValues } from '../check/emphasis.tsx'
import {
  trackAmount,
  trackEndMonth,
  trackKind,
  trackKindFull,
  trackNumber,
  trackRate,
} from './copy.ts'

/** A figure of a track as its folder lists it, with the tooltip it shows, if any. */
export interface TrackCell {
  key: 'number' | 'kind' | 'rate' | 'amount' | 'ends'
  title: string | undefined
  content: ReactNode
}

/**
 * A track's figures as both the checks list and the folder's card line it up: its number, its
 * kind, its rate, its amount and its last month (MM/YYYY), which the list prefixes with "עד" and
 * the card's table heads with it. A track whose stored figures hold no price shows no number, no
 * kind and no rate, and one whose check holds no loan yet, while it is being built, shows the
 * check's title in place of its amount.
 */
export function trackCells(check: CheckSummary): TrackCell[] {
  const track = check.track
  const term = check.term_months
  return [
    { key: 'number', title: track?.name ?? undefined, content: track && trackNumber(track) },
    {
      key: 'kind',
      title: track ? trackKindFull(track) : undefined,
      content: track && trackKind(track),
    },
    { key: 'rate', title: undefined, content: track && withValues(trackRate(track)) },
    {
      key: 'amount',
      title: undefined,
      content:
        check.loan === null ? listedTitle(check) : withValues(trackAmount(check.loan.amount)),
    },
    {
      key: 'ends',
      title: term === null ? undefined : termText(term),
      content: term === null ? null : withValues(trackEndMonth(check.created_at, term)),
    },
  ]
}
