import { expect, test } from 'vitest'
import { NO_OFFER_YET, OFFER_CANCEL, OFFER_SAMPLE } from './copy.ts'
import { foldDeclinedForms } from './declinedForms.ts'
import type { ChatEntry } from './events.ts'

function user(id: string, text: string): ChatEntry {
  return { id, role: 'user', text, complete: true }
}

function form(id: string, answered: boolean): ChatEntry {
  return {
    id,
    role: 'question',
    question: { kind: 'offer', lender: null, tracks: [], max_term_months: null },
    leadIn: null,
    answered,
  }
}

const term = user('u-1', 'מתאים לי: 48 חודשים.')

test('a form the offer chip opened and the person declined folds into one row', () => {
  const round = [user('u-2', OFFER_SAMPLE.text), form('q-2', true), user('u-3', NO_OFFER_YET)]
  const entries = [term, ...round]

  expect(foldDeclinedForms(entries)).toEqual([
    { entry: term, index: 0 },
    {
      declined: [
        { entry: entries[1], index: 1 },
        { entry: entries[2], index: 2 },
        { entry: entries[3], index: 3 },
      ],
    },
  ])
})

test('consecutive declined forms fold into the same row', () => {
  const entries = [
    user('u-2', OFFER_SAMPLE.text),
    form('q-2', true),
    user('u-3', NO_OFFER_YET),
    user('u-4', OFFER_SAMPLE.text),
    form('q-4', true),
    user('u-5', NO_OFFER_YET),
    user('u-6', 'ומה הפריים היום?'),
  ]

  const rows = foldDeclinedForms(entries)

  expect(rows).toHaveLength(2)
  const folded = entries.slice(0, 6).map((entry, index) => ({ entry, index }))
  expect(rows[0]).toEqual({ declined: folded })
  expect(rows[1]).toEqual({ entry: entries[6], index: 6 })
})

test('a form the offer chip opened and the person cancelled folds as a declined one does', () => {
  const entries = [user('u-2', OFFER_SAMPLE.text), form('q-2', true), user('u-3', OFFER_CANCEL)]

  expect(foldDeclinedForms(entries)).toEqual([
    { declined: entries.map((entry, index) => ({ entry, index })) },
  ])
})

test('the form that answered a confirmed term stays, declined or not', () => {
  const entries = [term, form('q-1', true), user('u-2', NO_OFFER_YET)]

  expect(foldDeclinedForms(entries)).toEqual(entries.map((entry, index) => ({ entry, index })))
})

test('a form the chip opened stays while it waits, and once it took an offer', () => {
  const waiting = [user('u-2', OFFER_SAMPLE.text), form('q-2', false)]
  const answered = [...waiting, user('u-3', 'הגוף המלווה: מקס, פריים + 1%')]

  expect(foldDeclinedForms(waiting)).toEqual(waiting.map((entry, index) => ({ entry, index })))
  expect(foldDeclinedForms(answered)).toEqual(answered.map((entry, index) => ({ entry, index })))
})
