import { expect, test } from 'vitest'
import type { ListedTrack } from '../api/types.ts'
import { listedCheck, listedFolder, listedTrack } from '../test/fixtures.ts'
import { tracksOf } from './ChecksList.tsx'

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

const AT = '2026-03-02T00:00:00Z'
const MORTGAGE = { purpose: null, amount: '100000', mortgage: true }
const folder = listedFolder('folder', AT)
const inFolder = (id: string, track: ListedTrack | null) =>
  listedTrack(id, AT, 'folder', { loan: MORTGAGE, track })

test("a folder's tracks are listed by position, whatever their names", () => {
  const group = [
    inFolder('second', placed(2, 'מסלול 1')),
    inFolder('first', placed(1, 'מסלול 2')),
    folder,
  ]
  expect(tracksOf(folder, group).map((track) => track.id)).toEqual(['first', 'second'])
})

test('a track whose figures hold no price follows the placed ones', () => {
  const group = [inFolder('building', null), inFolder('placed', placed(7, null)), folder]
  expect(tracksOf(folder, group).map((track) => track.id)).toEqual(['placed', 'building'])
})

test('a check that is no folder has no tracks', () => {
  const loan = listedCheck('folder', AT)
  expect(tracksOf(loan, [inFolder('t', placed(1, null)), loan])).toEqual([])
})
