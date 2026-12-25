import { expect, test } from 'vitest'
import {
  CEILING_LABEL,
  CONTINUE,
  FOLDER_PLAN_LINK,
  MORTGAGE_PLAN_FORM,
  MORTGAGE_PURPOSE,
  OPENING_MODE,
  OPENING_PURPOSE_CHOICES,
  SKIP_TO_FOLDER,
} from '../check/copy.ts'
import type { Recording } from './backend.ts'
import { fillsOf } from './fills.ts'
import recording from './recording.mortgage.json'

const fills = fillsOf((recording as Recording).events)

test('the mortgage recording holds two sends: the folder, then its plan', () => {
  expect(fills).toHaveLength(2)
})

test("the opening card gives the goal and the plan's amount, and its button is pressed", () => {
  expect(fills[0]).toEqual({
    entries: [
      { tick: OPENING_PURPOSE_CHOICES.indexOf(MORTGAGE_PURPOSE), within: '.opening-card' },
      { box: OPENING_MODE.loan, value: '1000000' },
      { press: CONTINUE, within: '.opening-card' },
    ],
    emptied: false,
    sent: null,
  })
})

test("the plan form, open on the amount, is filled step by step, the bank's offer last", () => {
  const step = { press: CONTINUE, within: '.plan-form' }
  expect(fills[1]).toEqual({
    entries: [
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
    restores: [
      { press: FOLDER_PLAN_LINK, within: '.folder-note' },
      { box: MORTGAGE_PLAN_FORM.amount, value: '1000000' },
    ],
  })
})

test('a folder the recording never plans is made with the skip button', () => {
  const [folder] = fillsOf((recording as Recording).events.slice(0, 1))
  expect(folder).toEqual({
    entries: [{ tick: OPENING_PURPOSE_CHOICES.indexOf(MORTGAGE_PURPOSE), within: '.opening-card' }],
    emptied: false,
    sent: { sends: '.opening-card', button: SKIP_TO_FOLDER },
  })
})
