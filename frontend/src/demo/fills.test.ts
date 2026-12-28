import { expect, test } from 'vitest'
import { INPUT_LABEL, OFFER_LENDER_LABEL, OFFER_MONTHS_LABEL, OFFER_SAMPLE } from '../check/copy.ts'
import type { Recording } from './backend.ts'
import { initialState } from '../check/events.ts'
import { awaitingMaxShort, graceDropped } from '../test/fixtures.ts'
import { fillOf, fillsOf } from './fills.ts'
import recording from './recording.loan.json'

const fills = fillsOf((recording as Recording).events)
const boxes = (index: number) =>
  (fills[index]?.entries ?? []).flatMap((entry) => ('box' in entry ? [entry] : []))

test('the car-loan recording holds seven sends', () => {
  expect(fills).toHaveLength(7)
})

test('the opening card is filled with the loan type, the amount and the goal', () => {
  expect(fills[0]?.sent).toEqual({ sends: '.opening-card' })
  expect(fills[0]?.entries.some((entry) => 'tick' in entry)).toBe(true)
  expect(fills[0]?.entries[0]).toEqual({ tick: 0, within: '.opening-card' })
  expect(boxes(0)).toEqual([
    { box: 'סכום ההלוואה', value: '150000' },
    { box: 'מטרה (לא חובה)', value: 'רכב' },
  ])
})

test('an offer typed while the term card waits is typed into the chat box', () => {
  expect(fills[1]).toEqual({
    entries: [{ box: INPUT_LABEL, value: 'סוכנות הרכב: 150 אלף ל-60 חודשים, 3,190 ₪ קבוע בחודש' }],
    emptied: true,
    sent: { sends: '.chat-input' },
  })
})

test('a reading is confirmed in place on the card the conversation ends with', () => {
  expect(fills[2]?.sent?.sends).toMatch(/^#awaiting-/)
  const elsewhere = fills[2]?.entries.filter(
    (entry) => 'within' in entry && ['.tab-bar', '.checks-list'].includes(entry.within),
  )
  expect(elsewhere).toEqual([])
})

test('the ceiling is typed into the box of its question', () => {
  expect(boxes(3).map((box) => box.value.replace(/\D/g, ''))).toEqual(['3200'])
  expect(fills[3]?.sent).toEqual({ sends: '.bubble-question' })
})

test('a chip that sends at once is the send itself', () => {
  expect(fills[4]).toEqual({
    entries: [],
    emptied: false,
    sent: { sends: '.chat-samples', button: OFFER_SAMPLE.label },
  })
})

test('the offer form is filled with the lender, the track and the longest period', () => {
  expect(fills[5]?.sent).toEqual({ sends: '.offer-form' })
  const typed = Object.fromEntries(boxes(5).map((box) => [box.box, box.value]))
  expect(typed[OFFER_LENDER_LABEL]).toBe('קרן הפנסיה')
  expect(typed[OFFER_MONTHS_LABEL]).toBe('60')
})

test('a term confirmed as its card offers it fills nothing and is sent from the card', () => {
  expect(fills[6]).toEqual({ entries: [], emptied: false, sent: { sends: '.term-form' } })
})

test('an offer that leaves with the new term is no answer the person gave on a card', () => {
  expect(fillOf([graceDropped(1, awaitingMaxShort, 24, 12)], [], initialState, null)).toBeNull()
})
