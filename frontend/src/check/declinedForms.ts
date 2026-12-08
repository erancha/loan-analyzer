/**
 * Folds the offer forms a person opened with the offer chip and then declined out of the chat's
 * flow. Such a round is three stored entries that changed nothing in the check: the chip's
 * sentence, the empty form, and the no-offer line or the cancel line. The chat draws a run of
 * them as one line that opens to the entries.
 *
 * - foldDeclinedForms: the conversation's entries as the chat's rows.
 */
import { OFFER_FORM_CLOSING_LINES, OFFER_SAMPLE } from './copy.ts'
import type { ChatEntry } from './events.ts'

/** An entry with its index in the conversation, which the lines above it are looked up by. */
export interface PlacedEntry {
  entry: ChatEntry
  index: number
}

/** A row of the chat: one entry, or the entries of consecutive declined rounds, three a round. */
export type ChatRow = PlacedEntry | { declined: PlacedEntry[] }

const ROUND_LENGTH = 3

function says(entry: ChatEntry | undefined, lines: readonly string[]): boolean {
  return entry?.role === 'user' && lines.includes(entry.text)
}

/** True when a declined round starts at index. The form that answers a confirmed term follows
 * the term's line, not the chip's sentence, so it is no round and stays in the flow. */
function declinedRoundAt(entries: ChatEntry[], index: number): boolean {
  const form = entries[index + 1]
  return (
    says(entries[index], [OFFER_SAMPLE.text]) &&
    form?.role === 'question' &&
    form.question.kind === 'offer' &&
    says(entries[index + 2], OFFER_FORM_CLOSING_LINES)
  )
}

export function foldDeclinedForms(entries: ChatEntry[]): ChatRow[] {
  const placed = entries.map((entry, index) => ({ entry, index }))
  const rows: ChatRow[] = []
  let index = 0
  while (index < placed.length) {
    let end = index
    while (declinedRoundAt(entries, end)) end += ROUND_LENGTH
    if (end === index) {
      rows.push(placed[index])
      index += 1
    } else {
      rows.push({ declined: placed.slice(index, end) })
      index = end
    }
  }
  return rows
}

/** The number of declined rounds a folded row holds. */
export function roundsIn(declined: PlacedEntry[]): number {
  return declined.length / ROUND_LENGTH
}
