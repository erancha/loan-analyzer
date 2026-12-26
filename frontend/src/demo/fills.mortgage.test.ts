import { expect, test } from 'vitest'
import {
  CEILING_LABEL,
  CONTINUE,
  FOLDER_PLAN_LINK,
  MORTGAGE_PLAN_FORM,
  MORTGAGE_PURPOSE,
  OPENING_PURPOSE_CHOICES,
} from '../check/copy.ts'
import type { Recording } from './backend.ts'
import { fillsOf } from './fills.ts'
import recording from './recording.mortgage.json'

const fills = fillsOf((recording as Recording).events)

test('the mortgage recording holds two sends: the folder, then its plan', () => {
  expect(fills).toHaveLength(2)
})

test('the opening card gives the mortgage goal alone and is sent by its button', () => {
  expect(fills[0]).toEqual({
    entries: [{ tick: OPENING_PURPOSE_CHOICES.indexOf(MORTGAGE_PURPOSE), within: '.opening-card' }],
    emptied: false,
    sent: { sends: '.opening-card' },
  })
})

test("the plan form is opened from the note and filled step by step, the bank's offer last", () => {
  const step = { press: CONTINUE, within: '.plan-form' }
  expect(fills[1]).toEqual({
    entries: [
      { press: FOLDER_PLAN_LINK, within: '.folder-note' },
      { box: MORTGAGE_PLAN_FORM.amount, value: '1000000' },
      step,
      { box: CEILING_LABEL, value: '7500' },
      step,
      { tick: 0, within: '.plan-offer-toggle' },
      { box: MORTGAGE_PLAN_FORM.offer.lender, value: "בנק א'" },
      { box: MORTGAGE_PLAN_FORM.offer.fixed, value: '4.92' },
      { box: MORTGAGE_PLAN_FORM.offer.primeMargin, value: '-0.29' },
      { box: MORTGAGE_PLAN_FORM.offer.linked, value: '3.59' },
    ],
    emptied: false,
    sent: { sends: '.plan-form' },
  })
})
