import type { BorrowingSummary } from '../api/kinds.ts'
import { borrowingLines } from '../shell/copy.ts'
import { TO_CHECKS_LIST, listedTitle } from './copy.ts'
import { withValues } from './emphasis.tsx'

/**
 * A check as its item in the checks list names it, drawn smaller: the title, a loaded track's
 * kind and rate, and the months. It holds the lines that tell one check from another and none of
 * the item's links, chips or icons, so a person reading the conversation recognises which check
 * it belongs to. A click anywhere on it shows the checks list's pane, on a screen that shows one
 * pane at a time: as in the list's item, the title is a button whose click area covers the item.
 */
export function CheckThumb({
  check,
  onShowList,
}: {
  check: BorrowingSummary
  onShowList: () => void
}) {
  const { kind, term } = borrowingLines(check)
  return (
    <div className="check-item check-thumb">
      <button type="button" className="check-select" title={TO_CHECKS_LIST} onClick={onShowList}>
        <span className="check-title">{withValues(listedTitle(check))}</span>
      </button>
      {kind !== null && <span className="check-term-row">{withValues(kind)}</span>}
      {term !== null && (
        <span className="check-term-row">
          <span className="check-term">{withValues(term)}</span>
        </span>
      )}
    </div>
  )
}
