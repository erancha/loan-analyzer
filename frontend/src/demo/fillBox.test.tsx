import { act, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { expect, test, vi } from 'vitest'
import type { Question } from '../api/types.ts'
import {
  OFFER_ADD_TRACK,
  OFFER_LENDER_LABEL,
  OFFER_LINKED,
  OFFER_MONTHS_LABEL,
  offerKindBox,
  offerRateBox,
} from '../check/copy.ts'
import { DateBox } from '../check/DateBox.tsx'
import { OfferForm } from '../check/OfferForm.tsx'
import { OpeningCard } from '../check/OpeningCard.tsx'
import { MARKET_RATES } from '../test/fixtures.ts'
import { fillBox } from './fillBox.ts'

/** A controlled box, as the page's composer and question boxes are. */
function Box() {
  const [value, setValue] = useState('')
  return <input aria-label="הכנסה קבועה" value={value} onChange={(e) => setValue(e.target.value)} />
}

test('fills a controlled box by its label through React, and the returned call empties it', () => {
  render(<Box />)
  const clear = fillBox({ box: 'הכנסה קבועה', value: '8,300' })
  expect(screen.getByRole('textbox', { name: 'הכנסה קבועה' })).toHaveValue('8,300')

  clear()
  expect(screen.getByRole('textbox', { name: 'הכנסה קבועה' })).toHaveValue('')
})

test('a box missing from the page throws, naming it', () => {
  expect(() => fillBox({ box: 'אין כזה', value: '1' })).toThrow('אין כזה')
})

test("ticks the opening card's loan type and types its amount and goal, which enables its button", () => {
  render(
    <OpeningCard
      onSubmit={() => Promise.resolve(true)}
      onRolling={() => Promise.resolve(true)}
      onRollingChat={() => Promise.resolve(true)}
      rollingChat={false}
      initialType={null}
      turnRunning={false}
      onFolder={() => Promise.resolve(true)}
      explained={false}
    />,
  )
  fillBox({ tick: 0, within: '.opening-card' })
  fillBox({ box: 'סכום ההלוואה', value: '45000' })
  fillBox({ box: 'מטרה (לא חובה)', value: 'רכב' })

  expect(screen.getByRole('radio', { name: 'רגילה' })).toBeChecked()
  expect(screen.getByRole('textbox', { name: 'מטרה (לא חובה)' })).toHaveValue('רכב')
  expect(screen.getByRole('textbox', { name: 'סכום ההלוואה' })).toHaveValue('45,000')
  expect(screen.getByRole('button', { name: 'המשך' })).toBeEnabled()
})

test("fills the offer form: its lender, a second track's kind, rate and linkage, and its months", () => {
  const question: Extract<Question, { kind: 'offer' }> = {
    kind: 'offer',
    lender: null,
    tracks: [],
    max_term_months: null,
  }
  render(
    <OfferForm
      entry={{ id: 'q-1', role: 'question', question, leadIn: null, answered: false }}
      question={question}
      market={MARKET_RATES}
      termRange={{ min: 6, max: 84 }}
      checkTerm={null}
      onAnswer={() => Promise.resolve(true)}
      onSkip={() => Promise.resolve(true)}
      onNoOffer={null}
      onDescribeOffer={() => {}}
      onDraft={() => {}}
    />,
  )
  act(() => void fillBox({ box: OFFER_LENDER_LABEL, value: 'קרן פנסיה הדר' }))
  act(() => void fillBox({ box: offerRateBox(1), value: '0.5' }))
  act(() => void fillBox({ press: OFFER_ADD_TRACK, within: '.offer-form' }))
  act(() => void fillBox({ choose: offerKindBox(2), value: 'fixed' }))
  act(() => void fillBox({ box: offerRateBox(2), value: '3.5' }))
  act(() => void fillBox({ tick: 0, within: '.offer-track' }))
  act(() => void fillBox({ box: OFFER_MONTHS_LABEL, value: '84' }))

  expect(screen.getByRole('textbox', { name: OFFER_LENDER_LABEL })).toHaveValue('קרן פנסיה הדר')
  expect(screen.getByRole('textbox', { name: offerRateBox(1) })).toHaveValue('0.5')
  expect(screen.getByRole('combobox', { name: offerKindBox(2) })).toHaveValue('fixed')
  expect(screen.getByRole('textbox', { name: offerRateBox(2) })).toHaveValue('3.5')
  expect(screen.getByRole('checkbox', { name: OFFER_LINKED })).toBeChecked()
  expect(screen.getByRole('textbox', { name: OFFER_MONTHS_LABEL })).toHaveValue('84')
})

test('a toggle is opened when closed and left alone when open', () => {
  const clicks = vi.fn()
  document.body.innerHTML =
    '<nav class="checks-list"><button type="button" aria-expanded="false">2</button></nav>'
  const toggle = document.querySelector('button')!
  toggle.addEventListener('click', () => {
    clicks()
    toggle.setAttribute('aria-expanded', 'true')
  })

  fillBox({ expand: '2', within: '.checks-list' })
  fillBox({ expand: '2', within: '.checks-list' })
  expect(clicks).toHaveBeenCalledOnce()
})

test('the sign of a tap to come shows over its control and presses nothing', () => {
  const clicks = vi.fn()
  document.body.innerHTML =
    '<form class="offer-form"><button type="button">עוד</button><button type="submit">המשך</button></form>'
  for (const button of document.querySelectorAll('button')) button.addEventListener('click', clicks)

  fillBox({ points: { press: 'עוד', within: '.offer-form' } })
  fillBox({ points: { sends: '.offer-form' } })
  expect(document.querySelectorAll('.demo-tap')).toHaveLength(2)
  expect(clicks).not.toHaveBeenCalled()
})

test('a toggle that is open already gets no sign', () => {
  document.body.innerHTML =
    '<nav class="checks-list"><button type="button" aria-expanded="true">2</button></nav>'
  fillBox({ points: { expand: '2', within: '.checks-list' } })
  expect(document.querySelector('.demo-tap')).toBeNull()
})

/** A date box holding a day, as the taken loan's card holds the day of its first payment. */
function Day() {
  const [value, setValue] = useState('')
  return <DateBox label="תאריך התשלום הראשון" value={value} disabled={false} onChange={setValue} />
}

test('fills a date box by its label with an ISO day, which its parts then show', () => {
  render(<Day />)
  const parts = () => screen.getAllByRole('spinbutton').map((part) => part.textContent)

  act(() => {
    fillBox({ box: 'תאריך התשלום הראשון', value: '2026-12-14' })
  })

  expect(parts()).toEqual(['14', '12', '2026'])
})
