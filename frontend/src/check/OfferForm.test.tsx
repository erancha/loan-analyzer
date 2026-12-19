import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import type { Question } from '../api/types.ts'
import { MARKET_RATES } from '../test/fixtures.ts'
import {
  CONTINUE,
  OFFER_ADD_TRACK,
  OFFER_FIX_ABOVE,
  OFFER_LENDER_LABEL,
  OFFER_LENDER_MISSING,
  OFFER_LINKED,
  OFFER_METHOD_CHOICE,
  OFFER_MAX_TRACKS,
  offerMonthsInvalid,
  OFFER_METHOD_LABEL,
  OFFER_MONTHS_LABEL,
  OFFER_REMOVE_TRACK,
  OFFER_TRACK_REPEATED,
  offerKindBox,
  offerLine,
  offerRateBox,
  offerRateInvalid,
  NO_OFFER_YET,
  OFFER_CANCEL,
  OFFER_IN_WORDS_LINK,
  termRange,
  type TermRange,
} from './copy.ts'
import type { QuestionEntry } from './events.ts'
import { QuestionBubble } from './QuestionBubble.tsx'

const LOAN_TERMS = termRange(false)

type OfferQuestion = Extract<Question, { kind: 'offer' }>

const EMPTY: OfferQuestion = { kind: 'offer', lender: null, tracks: [], max_term_months: null }

const PENSION_FUND_LINE =
  'קיבלתי הצעה. הגורם המממן: קרן הפנסיה. (1) פריים פלוס 0.5%, לא צמוד למדד (2) ריבית קבועה 3.5%,' +
  ' צמוד למדד. לתקופה של עד 84 חודשים, בתשלומים חודשיים שווים.'

function form(
  question: OfferQuestion,
  onSkip = vi.fn().mockResolvedValue(true),
  onNoOffer: (() => void) | null = vi.fn(),
  onDescribeOffer = vi.fn(),
  onDraft = vi.fn(),
  range: TermRange = LOAN_TERMS,
) {
  const entry: QuestionEntry = { id: 'q-1', role: 'question', question, leadIn: null, answered: false }
  const onAnswer = vi.fn().mockResolvedValue(true)
  render(
    <QuestionBubble
      marketRates={MARKET_RATES}
      termRange={range}
      entry={entry}
      live
      finances={null}
      ceiling={null}
      ceilingFormula={null}
      onAnswer={onAnswer}
      onSkip={onSkip}
      onNoOffer={onNoOffer}
      onDescribeOffer={onDescribeOffer}
      onOfferDraft={onDraft}
      onClone={vi.fn()}
    />,
  )
  return onAnswer
}

const lenderBox = () => screen.getByRole('textbox', { name: OFFER_LENDER_LABEL })
const monthsBox = () => screen.getByRole('textbox', { name: OFFER_MONTHS_LABEL })
const rateBox = (row: number) => screen.getByRole('textbox', { name: offerRateBox(row) })
const kindBox = (row: number) => screen.getByRole('combobox', { name: offerKindBox(row) })
const methodBox = () => screen.getByRole('combobox', { name: OFFER_METHOD_LABEL })
/** Opens the method box and taps a method in its list. */
async function pickMethod(
  user: Pick<typeof userEvent, 'click'>,
  method: keyof typeof OFFER_METHOD_CHOICE,
) {
  await user.click(methodBox())
  await user.click(screen.getByRole('option', { name: OFFER_METHOD_CHOICE[method] }))
}
const proceed = () => screen.getByRole('button', { name: CONTINUE })

test('the worded offer names the lender, every track with its linkage, and the period', () => {
  const line = offerLine(
    'קרן הפנסיה',
    [
      { kind: 'prime_plus', rate: '0.5', linked: false },
      { kind: 'fixed', rate: '3.5', linked: true },
    ],
    84,
    'spitzer',
  )
  expect(line).toBe(PENSION_FUND_LINE)
  expect(
    offerLine('הבנק', [{ kind: 'prime_minus', rate: '0.25', linked: false }], 60, 'equal_principal'),
  ).toContain(
    '(1) פריים מינוס 0.25%, לא צמוד למדד. לתקופה של עד 60 חודשים, בקרן שווה, כשהתשלום יורד עם הזמן.',
  )
})

test('the form says what it is for', () => {
  form(EMPTY)
  expect(document.querySelector('.card-note')).toHaveTextContent(
    "אפשר למלא כאן, או לתאר במילים בצ'אט למטה.",
  )
})

test('the form reports what it holds as an offer in words, the method only once picked, and nothing while empty', async () => {
  const onDraft = vi.fn()
  form(EMPTY, undefined, undefined, undefined, onDraft)
  expect(onDraft).toHaveBeenLastCalledWith(null)

  await userEvent.type(screen.getByRole('textbox', { name: OFFER_LENDER_LABEL }), 'הראל')
  expect(onDraft).toHaveBeenLastCalledWith(
    'קיבלתי הצעה. הגורם המממן: הראל.',
  )

  await userEvent.type(screen.getByRole('textbox', { name: OFFER_MONTHS_LABEL }), '48')
  expect(onDraft).toHaveBeenLastCalledWith(
    'קיבלתי הצעה. הגורם המממן: הראל. לתקופה של עד 48 חודשים.',
  )

  await pickMethod(userEvent, 'equal_principal')
  expect(onDraft).toHaveBeenLastCalledWith(
    'קיבלתי הצעה. הגורם המממן: הראל. לתקופה של עד 48 חודשים, בקרן שווה, כשהתשלום יורד עם הזמן.',
  )
})

test('the empty boxes show an example of what goes in each', async () => {
  form(EMPTY)
  expect(lenderBox()).toHaveAttribute('placeholder', 'למשל: קרן ההשתלמות')
  expect(rateBox(1)).toHaveAttribute('placeholder', MARKET_RATES.prime_margin_example)
  expect(monthsBox()).toHaveAttribute('placeholder', '60')
  await userEvent.selectOptions(kindBox(1), 'fixed')
  expect(rateBox(1)).toHaveAttribute('placeholder', MARKET_RATES.fixed_example)
  await userEvent.selectOptions(kindBox(1), 'prime_minus')
  expect(rateBox(1)).toHaveAttribute('placeholder', '0.5')
})

test('the tracks have no heading, and the months box sits on its question\'s line with no unit', () => {
  form(EMPTY)
  expect(lenderBox().parentElement).toHaveTextContent(OFFER_LENDER_LABEL)
  expect(document.querySelector('.offer-form .question-label')).toBeNull()
  const line = monthsBox().parentElement!
  expect(line).toHaveTextContent(OFFER_MONTHS_LABEL)
  expect(line.querySelector('.unit')).toBeNull()
})

test('the add-track link is muted until the last track has a percentage', async () => {
  form(EMPTY)
  const add = screen.getByRole('button', { name: OFFER_ADD_TRACK })
  expect(add).toHaveClass('offer-add-idle')
  await userEvent.type(screen.getByRole('textbox', { name: offerRateBox(1) }), '1.5')
  expect(add).not.toHaveClass('offer-add-idle')
})

test('an empty form marks the missing boxes and sends nothing', async () => {
  const user = userEvent.setup()
  const onAnswer = form(EMPTY)
  await user.click(proceed())
  expect(screen.getByText(OFFER_LENDER_MISSING)).toBeInTheDocument()
  expect(screen.getByText(offerRateInvalid('prime_plus'))).toBeInTheDocument()
  expect(screen.getByText(offerMonthsInvalid(LOAN_TERMS))).toBeInTheDocument()
  expect(onAnswer).not.toHaveBeenCalled()
})

test('a filled form sends one line with the lender, every track and the period', async () => {
  const user = userEvent.setup()
  const onAnswer = form(EMPTY)
  await user.type(lenderBox(), 'קרן הפנסיה')
  await user.type(rateBox(1), '0.5')
  await user.click(screen.getByRole('button', { name: OFFER_ADD_TRACK }))
  await user.selectOptions(kindBox(2), 'fixed')
  await user.type(rateBox(2), '3.5')
  await user.click(screen.getByRole('checkbox', { name: OFFER_LINKED }))
  await user.type(monthsBox(), '84')
  await user.click(proceed())
  expect(onAnswer).toHaveBeenCalledTimes(1)
  expect(onAnswer).toHaveBeenCalledWith({
    line: PENSION_FUND_LINE,
    offer: {
      lender: 'קרן הפנסיה',
      tracks: [
        { rate_kind: 'prime', rate: '0.5', cpi_linked: false },
        { rate_kind: 'fixed', rate: '3.5', cpi_linked: true },
      ],
      max_term_months: 84,
      method: 'spitzer',
    },
  })
})

test('a form set to equal principal sends that method and says it in its line', async () => {
  const user = userEvent.setup()
  const onAnswer = form({ ...EMPTY, lender: 'הראל', max_term_months: 54 })
  await user.type(rateBox(1), '1.5')
  await pickMethod(user, 'equal_principal')
  await user.click(proceed())
  expect(onAnswer).toHaveBeenCalledWith({
    line:
      'קיבלתי הצעה. הגורם המממן: הראל. (1) פריים פלוס 1.5%, לא צמוד למדד. לתקופה של עד 54' +
      ' חודשים, בקרן שווה, כשהתשלום יורד עם הזמן.',
    offer: {
      lender: 'הראל',
      tracks: [{ rate_kind: 'prime', rate: '1.5', cpi_linked: false }],
      max_term_months: 54,
      method: 'equal_principal',
    },
  })
})

test('a prime minus track is sent as a negative margin over prime', async () => {
  const user = userEvent.setup()
  const onAnswer = form({ ...EMPTY, lender: 'הבנק', max_term_months: 60 })
  await user.type(rateBox(1), '-0.5')
  await user.click(proceed())
  expect(onAnswer).toHaveBeenCalledWith(
    expect.objectContaining({
      offer: expect.objectContaining({
        tracks: [{ rate_kind: 'prime', rate: '-0.5', cpi_linked: false }],
      }),
    }),
  )
})

test('a minus typed on a prime row turns it into prime minus; a fixed rate keeps the sign', async () => {
  const user = userEvent.setup()
  const onAnswer = form({ ...EMPTY, lender: 'הבנק', max_term_months: 60 })
  await user.type(rateBox(1), '-0.5')
  expect(kindBox(1)).toHaveValue('prime_minus')
  expect(rateBox(1)).toHaveValue('0.5')
  await user.click(screen.getByRole('button', { name: OFFER_ADD_TRACK }))
  await user.selectOptions(kindBox(2), 'fixed')
  await user.type(rateBox(2), '-3')
  expect(rateBox(2)).toHaveValue('-3')
  await user.click(proceed())
  expect(screen.getByText(offerRateInvalid('fixed'))).toBeInTheDocument()
  expect(onAnswer).not.toHaveBeenCalled()
})

test('an added track starts as the kind of the track before it, with an empty percentage', async () => {
  const user = userEvent.setup()
  form({ ...EMPTY, lender: 'הבנק', max_term_months: 60 })
  await user.click(screen.getByRole('button', { name: OFFER_ADD_TRACK }))
  expect(kindBox(2)).toHaveValue('prime_plus')
  await user.selectOptions(kindBox(2), 'fixed')
  await user.type(rateBox(2), '3.5')
  await user.click(screen.getByRole('checkbox', { name: OFFER_LINKED }))
  await user.click(screen.getByRole('button', { name: OFFER_ADD_TRACK }))
  expect(kindBox(3)).toHaveValue('fixed')
  expect(rateBox(3)).toHaveValue('')
  expect(screen.getAllByRole('checkbox', { name: OFFER_LINKED })[1]).toBeChecked()
})

test('boxes arrive filled with what the assistant passed', () => {
  form({
    kind: 'offer',
    lender: 'הבנק',
    tracks: [{ rate_kind: 'prime', rate: '-0.25', cpi_linked: false }],
    max_term_months: null,
  })
  expect(lenderBox()).toHaveValue('הבנק')
  expect(kindBox(1)).toHaveValue('prime_minus')
  expect(rateBox(1)).toHaveValue('0.25')
  expect(monthsBox()).toHaveValue('')
})

test('only a fixed-interest row can be linked to the index', async () => {
  const user = userEvent.setup()
  const onAnswer = form({ ...EMPTY, lender: 'הבנק', max_term_months: 60 })
  expect(screen.queryByRole('checkbox')).toBeNull()
  await user.selectOptions(kindBox(1), 'fixed')
  await user.click(screen.getByRole('checkbox', { name: OFFER_LINKED }))
  await user.selectOptions(kindBox(1), 'prime_minus')
  expect(screen.queryByRole('checkbox')).toBeNull()
  await user.type(rateBox(1), '0.25')
  await user.click(proceed())
  expect(onAnswer.mock.calls[0][0].line).toContain('(1) פריים מינוס 0.25%, לא צמוד למדד.')
})

test('a percentage typed with a comma or a percent sign is read as the number', async () => {
  const user = userEvent.setup()
  const onAnswer = form({ ...EMPTY, lender: 'הבנק', max_term_months: 60 })
  await user.selectOptions(kindBox(1), 'fixed')
  await user.type(rateBox(1), ' 3,5% ')
  await user.click(proceed())
  expect(onAnswer.mock.calls[0][0].line).toContain('ריבית קבועה 3.5%,')
})

test('a stray comma or dot around a percentage is ignored', async () => {
  const user = userEvent.setup()
  const onAnswer = form({ ...EMPTY, lender: 'הבנק', max_term_months: 84 })
  await user.type(rateBox(1), '0.5,')
  await user.click(proceed())
  expect(onAnswer.mock.calls[0][0].line).toContain('(1) פריים פלוס 0.5%,')
})

test('a refused form says beside its button that a box above needs fixing', async () => {
  const user = userEvent.setup()
  form({ ...EMPTY, lender: 'הבנק', max_term_months: 84 })
  expect(screen.queryByText(OFFER_FIX_ABOVE)).toBeNull()
  await user.type(rateBox(1), 'abc')
  await user.click(proceed())
  expect(screen.getByText(OFFER_FIX_ABOVE)).toBeInTheDocument()
})

test('a margin over prime above 20 and a lender of spaces are refused', async () => {
  const user = userEvent.setup()
  const onAnswer = form({ ...EMPTY, max_term_months: 60 })
  await user.type(lenderBox(), '   ')
  await user.type(rateBox(1), '21')
  await user.click(proceed())
  expect(screen.getByText(OFFER_LENDER_MISSING)).toBeInTheDocument()
  expect(screen.getByText(offerRateInvalid('prime_plus'))).toBeInTheDocument()
  expect(onAnswer).not.toHaveBeenCalled()
})

test('a margin under prime is refused above 1.5, where it would pass the Bank of Israel rate', async () => {
  const user = userEvent.setup()
  const onAnswer = form({ ...EMPTY, lender: 'הבנק', max_term_months: 60 })
  await user.selectOptions(kindBox(1), 'prime_minus')
  await user.type(rateBox(1), '1.6')
  await user.click(proceed())
  expect(screen.getByText(offerRateInvalid('prime_minus'))).toHaveTextContent('בין 0 ל-1.5')
  expect(onAnswer).not.toHaveBeenCalled()
  await user.clear(rateBox(1))
  await user.type(rateBox(1), '1.5')
  await user.click(proceed())
  expect(onAnswer.mock.calls[0][0].line).toContain('(1) פריים מינוס 1.5%, לא צמוד למדד.')
})

test('a track that repeats an earlier row is refused', async () => {
  const user = userEvent.setup()
  const onAnswer = form({ ...EMPTY, lender: 'הארי פוטר', max_term_months: 77 })
  await user.selectOptions(kindBox(1), 'prime_minus')
  await user.type(rateBox(1), '1.2')
  await user.click(screen.getByRole('button', { name: OFFER_ADD_TRACK }))
  await user.selectOptions(kindBox(2), 'prime_minus')
  await user.type(rateBox(2), '1.20')
  await user.click(proceed())
  expect(screen.getByText(OFFER_TRACK_REPEATED)).toBeInTheDocument()
  expect(onAnswer).not.toHaveBeenCalled()
})

test('a period that is not a whole number of months in range is refused', async () => {
  const user = userEvent.setup()
  const onAnswer = form({
    kind: 'offer',
    lender: 'הבנק',
    tracks: [{ rate_kind: 'fixed', rate: '4', cpi_linked: false }],
    max_term_months: null,
  })
  for (const months of ['5', '12.5', '85']) {
    await user.clear(monthsBox())
    await user.type(monthsBox(), months)
    await user.click(proceed())
    expect(screen.getByText(offerMonthsInvalid(LOAN_TERMS))).toBeInTheDocument()
  }
  expect(onAnswer).not.toHaveBeenCalled()
})

test('a mortgage check\'s offer takes 3 months, which a loan\'s refuses', async () => {
  const user = userEvent.setup()
  const offer: OfferQuestion = {
    kind: 'offer',
    lender: 'הבנק',
    tracks: [{ rate_kind: 'fixed', rate: '4', cpi_linked: false }],
    max_term_months: null,
  }
  const refused = form(offer)
  await user.type(monthsBox(), '3')
  await user.click(proceed())
  expect(screen.getByText(offerMonthsInvalid(LOAN_TERMS))).toBeInTheDocument()
  expect(refused).not.toHaveBeenCalled()
  cleanup()

  const onAnswer = form(offer, undefined, undefined, undefined, undefined, termRange(true))
  await user.type(monthsBox(), '3')
  await user.click(proceed())
  expect(onAnswer).toHaveBeenCalledOnce()
})

test('rows are added up to the limit and a single row has no remove button', async () => {
  const user = userEvent.setup()
  form(EMPTY)
  expect(screen.queryByRole('button', { name: OFFER_REMOVE_TRACK })).toBeNull()
  for (let row = 1; row < OFFER_MAX_TRACKS; row++) {
    await user.click(screen.getByRole('button', { name: OFFER_ADD_TRACK }))
  }
  expect(screen.queryByRole('button', { name: OFFER_ADD_TRACK })).toBeNull()
  const removes = screen.getAllByRole('button', { name: OFFER_REMOVE_TRACK })
  expect(removes).toHaveLength(OFFER_MAX_TRACKS)
  await user.click(removes[0])
  expect(screen.getAllByRole('combobox', { name: /^סוג המסלול/ })).toHaveLength(
    OFFER_MAX_TRACKS - 1,
  )
})

test('the form invites an offer in words with a link above its boxes, and has no skip', async () => {
  const onSkip = vi.fn().mockResolvedValue(true)
  const onDescribeOffer = vi.fn()
  const onAnswer = form(EMPTY, onSkip, vi.fn(), onDescribeOffer)
  expect(screen.getByRole('button', { name: OFFER_IN_WORDS_LINK })).toHaveClass('offer-words-link')
  await userEvent.click(screen.getByRole('button', { name: OFFER_IN_WORDS_LINK }))
  expect(onDescribeOffer).toHaveBeenCalledTimes(1)
  expect(onSkip).not.toHaveBeenCalled()
  expect(onAnswer).not.toHaveBeenCalled()
  expect(document.querySelector('.offer-form')!.lastElementChild).toHaveClass('question-actions')
  expect(screen.queryByRole('button', { name: 'דילוג' })).toBeNull()
})

test('אין לי עדיין הצעה points to the examples and sends nothing', async () => {
  const user = userEvent.setup()
  const onSkip = vi.fn().mockResolvedValue(true)
  const onNoOffer = vi.fn()
  const onAnswer = form(EMPTY, onSkip, onNoOffer)
  await user.click(screen.getByRole('button', { name: 'אין לי עדיין הצעה' }))
  expect(onNoOffer).toHaveBeenCalledTimes(1)
  expect(onSkip).not.toHaveBeenCalled()
  expect(onAnswer).not.toHaveBeenCalled()
  expect(screen.queryByText(OFFER_FIX_ABOVE)).toBeNull()
})

test('with no examples chip to point to, the form has a cancel button that sends its line', async () => {
  const onSkip = vi.fn().mockResolvedValue(true)
  const onAnswer = form(EMPTY, onSkip, null)
  expect(screen.queryByRole('button', { name: NO_OFFER_YET })).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: OFFER_CANCEL }))
  expect(onSkip).toHaveBeenCalledExactlyOnceWith(OFFER_CANCEL)
  expect(onAnswer).not.toHaveBeenCalled()
  expect(screen.queryByText(OFFER_FIX_ABOVE)).toBeNull()
})

test('the no-offer button stands in for the cancel button', () => {
  form(EMPTY)
  expect(screen.getByRole('button', { name: NO_OFFER_YET })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: OFFER_CANCEL })).toBeNull()
})
