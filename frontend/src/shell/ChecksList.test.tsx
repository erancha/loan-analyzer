import { expect, test } from 'vitest'
import type { CheckSummary, ListedTrack } from '../api/types.ts'
import { tracksOf } from './ChecksList.tsx'

function check(id: string, over: Partial<CheckSummary>): CheckSummary {
  return {
    id,
    created_at: '2026-03-02T00:00:00Z',
    loan: null,
    recommendation: null,
    recommends_examples_only: false,
    compares_options: false,
    term_months: null,
    archived: false,
    messages: null,
    has_finances: false,
    awaiting_offers: [],
    folder: false,
    folder_lender: null,
    folder_id: null,
    track: null,
    ...over,
  }
}

function placed(position: number, name: string | null): ListedTrack {
  return {
    name,
    position,
    rate_kind: 'fixed',
    rate_today: '4.10',
    cpi_linked: false,
    first_payment: '1442.25',
    total_paid: '201500.40',
  }
}

const folder = check('folder', { folder: true })
const inFolder = (id: string, track: ListedTrack | null) =>
  check(id, { folder_id: 'folder', track })

test("a folder's tracks are listed by position, whatever their names", () => {
  const group = [
    inFolder('second', placed(2, 'מסלול 1')),
    inFolder('first', placed(1, 'מסלול 2')),
    folder,
  ]
  expect(tracksOf(folder, group).map((track) => track.id)).toEqual(['first', 'second'])
})

test('a track still being built follows the placed ones', () => {
  const group = [inFolder('building', null), inFolder('placed', placed(7, null)), folder]
  expect(tracksOf(folder, group).map((track) => track.id)).toEqual(['placed', 'building'])
})

test('a check that is no folder has no tracks', () => {
  const loan = check('folder', {})
  expect(tracksOf(loan, [inFolder('t', placed(1, null)), loan])).toEqual([])
})
