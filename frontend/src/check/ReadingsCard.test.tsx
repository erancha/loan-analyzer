import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { ApiException } from '../api/client.ts'
import type { AwaitingOffer, MarketRates, Part, Reading } from '../api/types.ts'
import {
  avisReading,
  awaitingAvis,
  awaitingBalloonShort,
  awaitingMaxShort,
  identifiedMax,
  graceDropped,
  offerDropped,
  typedBalloon,
} from '../test/fixtures.ts'
import type { ReadingsEntry } from './events.ts'
import { MARKET_RATES } from '../test/fixtures.ts'
import { ReadingsCard } from './ReadingsCard.tsx'

const LIKELY_FIXED: AwaitingOffer = {
  ...awaitingAvis,
  likely: 'fixed_unlinked',
  type_words: ['fixed'],
}

function entry(
  offer: AwaitingOffer,
  settled: ReadingsEntry['settled'] = null,
  dropped: ReadingsEntry['dropped'] = null,
): ReadingsEntry {
  return {
    id: `r-${offer.awaiting_id}`,
    role: 'readings',
    offer,
    settled,
    dropped,
    tracks: [],
    tracksSettled: [],
    retired: false,
  }
}

interface Options {
  offer?: AwaitingOffer
  part?: Part | null
  settled?: ReadingsEntry['settled']
  dropped?: ReadingsEntry['dropped']
  loanAmount?: string
  termMonths?: number | null
  live?: boolean
  onConfirm?: (reading: Reading) => Promise<void>
  onAnswerAmount?: (covers: boolean, reading: Reading | null) => Promise<void>
  market?: MarketRates
}

const USUAL_MARKET: MarketRates = MARKET_RATES
const MARKET: MarketRates = {
  average: '7.9',
  above_from: '8.15',
  fixed_example: '7.5',
  prime_margin_example: '1.5',
}

function renderCard({
  offer = LIKELY_FIXED,
  part = null,
  market = USUAL_MARKET,
  settled = null,
  dropped = null,
  loanAmount = '45000',
  termMonths = null,
  live = true,
  onConfirm = vi.fn(() => Promise.resolve()),
  onAnswerAmount = vi.fn(() => Promise.resolve()),
}: Options = {}) {
  render(
    <ReadingsCard
      entry={entry(offer, settled, dropped)}
      part={part}
      market={market}
      loanAmount={loanAmount}
      termMonths={termMonths}
      live={live}
      onConfirm={onConfirm}
      onAnswerAmount={onAnswerAmount}
    />,
  )
  return { onConfirm, onAnswerAmount }
}

const card = () => document.getElementById('awaiting-a-1')!

const SHOWS_ALL =
  'the card shows the equivalent rate, what the word suggests, the question and the readings'

test(SHOWS_ALL, () => {
  renderCard()
  expect(card()).toHaveTextContent('ההחזר הזה שקול לריבית של כ-10.58% לשנה.')
  expect(card()).toHaveTextContent(
    'בגלל המילה "קבוע", סביר שההלוואה אינה צמודה למדד ושההחזר לא ישתנה. גורמים מממנים משתמשים במילה' +
      ' הזו גם כשרק הריבית קבועה וההחזר עדיין עולה עם המדד, ולכן כדאי לוודא זאת מול' +
      ' סוכנות אוויס רכבים.',
  )
  expect(card()).toHaveTextContent('צריך לשאול את סוכנות אוויס רכבים')
  expect(card()).toHaveTextContent(
    'האם ההחזר החודשי של 969 ₪ נשאר זהה עד סוף ההלוואה? האם הריבית קבועה או תלויה בריבית' +
      ' הפריים, והאם ההלוואה צמודה למדד?',
  )
  const group = screen.getByRole('group', { name: 'מה ענה סוכנות אוויס רכבים?' })
  const radios = within(group).getAllByRole('radio')
  expect(radios.map((radio) => radio.closest('label')?.textContent)).toEqual([
    'ריבית קבועה, לא צמודה למדד — החזר קבועהסביר ביותר',
    'ריבית פריים + 5.83% — משתנה עם הפריים',
    'ריבית קבועה, צמודה למדד — עולה עם המדד',
  ])
  expect(radios.map((radio) => (radio as HTMLInputElement).checked)).toEqual([true, false, false])
  expect(card()).toHaveTextContent(
    'אפשר להמשיך בינתיים בשיחה. כשתגיע התשובה, אפשר לחזור לכאן מהעיגול הצהוב שליד הבדיקה.',
  )
})

test('with no likely reading none is chosen and אישור asks for a choice', async () => {
  const { onConfirm } = renderCard({ offer: awaitingAvis })
  expect(screen.getAllByRole('radio').some((radio) => (radio as HTMLInputElement).checked)).toBe(
    false,
  )
  expect(screen.queryByText('הסביר ביותר')).toBeNull()
  const confirm = screen.getByRole('button', { name: 'אישור' })
  expect(confirm).toBeEnabled()
  expect(confirm).toHaveClass('looks-disabled')
  await userEvent.click(confirm)
  expect(screen.getByText('צריך לבחור אחת מהאפשרויות')).toBeInTheDocument()
  expect(screen.getByRole('group')).toHaveClass('readings-flash')
  expect(onConfirm).not.toHaveBeenCalled()

  await userEvent.click(screen.getAllByRole('radio')[0])
  expect(confirm).not.toHaveClass('looks-disabled')
})

test('אישור confirms the chosen reading', async () => {
  const { onConfirm } = renderCard()
  await userEvent.click(screen.getByRole('radio', { name: /ריבית פריים/ }))
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onConfirm).toHaveBeenCalledWith(awaitingAvis.readings[1])
})

test('the copy button copies the question', async () => {
  const user = userEvent.setup()
  const writeText = vi.spyOn(navigator.clipboard, 'writeText')
  renderCard()
  await user.click(screen.getByRole('button', { name: 'העתקה' }))
  expect(writeText).toHaveBeenCalledWith(
    'האם ההחזר החודשי של 969 ₪ נשאר זהה עד סוף ההלוואה? האם הריבית קבועה או תלויה בריבית' +
      ' הפריים, והאם ההלוואה צמודה למדד?',
  )
})

test('the card offers its answer alone, leaving what comes next to the chat', () => {
  renderCard()
  expect(screen.getAllByRole('button', { name: /^(אישור|המשך)/ })).toHaveLength(1)
})

test('the question opens whole from its fold, and folds back', async () => {
  renderCard()
  const question = card().querySelector('.readings-ask p')!
  expect(question).toHaveClass('readings-question-folded')
  await userEvent.click(screen.getByRole('button', { name: '▾ הצג עוד' }))
  expect(question).not.toHaveClass('readings-question-folded')
  await userEvent.click(screen.getByRole('button', { name: '▴ הצג פחות' }))
  expect(question).toHaveClass('readings-question-folded')
})

test('a settled card shows the confirmed reading and no buttons', () => {
  renderCard({ settled: avisReading('fixed_unlinked') })
  expect(card()).toHaveTextContent('אושר: ריבית קבועה 10.58%, לא צמודה למדד.')
  expect(card()).not.toHaveTextContent('כדאי לוודא')
  expect(screen.queryAllByRole('button')).toEqual([])
  expect(screen.queryAllByRole('radio')).toEqual([])
})

test('a settled card shows the saved reading even when the card never offered it', () => {
  const total: Reading = {
    ...avisReading('prime_margin'),
    kind: 'prime_total',
    track: { ...avisReading('prime_margin').track, prime_spread: '6.20' },
    total_rate: '10.95',
  }
  renderCard({ settled: total })
  expect(card()).toHaveTextContent('אושר:')
  expect(card()).toHaveTextContent('10.95%')
})

const STAYS_READABLE =
  'a card is not answerable while a turn runs, but its question can still be opened and copied'

test('the WhatsApp link opens WhatsApp with the question typed', () => {
  renderCard()
  const link = screen.getByRole('link', { name: 'שליחה בוואטסאפ' })
  expect(new URL(link.getAttribute('href')!).searchParams.get('text')).toBe(
    'האם ההחזר החודשי של 969 ₪ נשאר זהה עד סוף ההלוואה? האם הריבית קבועה או תלויה בריבית' +
      ' הפריים, והאם ההלוואה צמודה למדד?',
  )
  expect(link.getAttribute('href')).toMatch(/^https:\/\/wa\.me\/\?text=/)
})

test(STAYS_READABLE, () => {
  renderCard({ live: false })
  for (const radio of screen.getAllByRole('radio')) expect(radio).toBeDisabled()
  const reads = ['העתקה', '▾ הצג עוד'].map((name) => screen.getByRole('button', { name }))
  for (const button of reads) expect(button).toBeEnabled()
  for (const button of screen.getAllByRole('button').filter((b) => !reads.includes(b))) {
    expect(button).toBeDisabled()
  }
})

const checkedKinds = () =>
  screen
    .getAllByRole('radio')
    .filter((radio) => (radio as HTMLInputElement).checked)
    .map((radio) => radio.closest('label')?.textContent)

/** Renders the card, then hands back a re-render of it with the same awaiting id. */
function renderReplaced(first: AwaitingOffer, onConfirm = vi.fn(() => Promise.resolve())) {
  const props = {
    part: null,
    market: USUAL_MARKET,
    loanAmount: '45000',
    termMonths: null,
    live: true,
    onConfirm,
    onAnswerAmount: vi.fn(),
  }
  const { rerender } = render(<ReadingsCard entry={entry(first)} {...props} />)
  return {
    onConfirm,
    replace: (offer: AwaitingOffer) => rerender(<ReadingsCard entry={entry(offer)} {...props} />),
  }
}

test('an offer emitted again with another likely reading chooses that one', () => {
  const { replace } = renderReplaced(awaitingAvis)
  expect(checkedKinds()).toEqual([])
  replace(LIKELY_FIXED)
  expect(checkedKinds()).toEqual([
    'ריבית קבועה, לא צמודה למדד — החזר קבועהסביר ביותר',
  ])
})

const NARROWED_LIKELY =
  'readings narrowed past the chosen one choose the likely one, and אישור confirms it'

test(NARROWED_LIKELY, async () => {
  const { replace, onConfirm } = renderReplaced(awaitingAvis)
  await userEvent.click(screen.getByRole('radio', { name: /ריבית פריים/ }))
  const fixedOnly = {
    ...LIKELY_FIXED,
    readings: awaitingAvis.readings.filter((r) => r.kind !== 'prime_margin'),
  }
  replace(fixedOnly)
  expect(checkedKinds()).toEqual([
    'ריבית קבועה, לא צמודה למדד — החזר קבועהסביר ביותר',
  ])
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onConfirm).toHaveBeenCalledWith(awaitingAvis.readings[0])
})

test('readings narrowed past the chosen one with no likely reading choose none', async () => {
  const { replace, onConfirm } = renderReplaced(awaitingAvis)
  await userEvent.click(screen.getByRole('radio', { name: /ריבית פריים/ }))
  replace({ ...awaitingAvis, readings: [awaitingAvis.readings[0]] })
  expect(checkedKinds()).toEqual([])
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))
  expect(screen.getByText('צריך לבחור אחת מהאפשרויות')).toBeInTheDocument()
  expect(onConfirm).not.toHaveBeenCalled()
})

test('a confirmation that went through keeps the card locked until the offer settles', async () => {
  const { onConfirm } = renderCard()
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))
  expect(onConfirm).toHaveBeenCalledOnce()
  expect(screen.getByRole('button', { name: 'אישור' })).toBeDisabled()
  for (const radio of screen.getAllByRole('radio')) expect(radio).toBeDisabled()
})

test('a refused confirmation shows its reason and keeps the card', async () => {
  const onConfirm = vi.fn(() => Promise.reject(new ApiException(422, 'the offer is refused')))
  renderCard({ onConfirm })
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))
  expect(await screen.findByText('הערך לא התקבל: the offer is refused')).toBeInTheDocument()
  expect(screen.getAllByRole('radio')).toHaveLength(3)
  expect(screen.getByRole('button', { name: 'אישור' })).toBeEnabled()
})

const maxCard = () => document.getElementById('awaiting-a-max')!

const IDENTIFIED_SHORT =
  'an identified offer quoted for less shows its reading and asks the lender for the loan amount'

test(IDENTIFIED_SHORT, () => {
  renderCard({ offer: awaitingMaxShort })
  expect(maxCard()).toHaveTextContent('זיהיתי שזו הלוואה בריבית פריים + 6.45%.')
  expect(maxCard()).toHaveTextContent('ההחזר שמסרת, 934 ₪, תואם לחישוב הזה.')
  expect(maxCard()).toHaveTextContent('ההצעה על 20,000 ₪, הבדיקה על 45,000 ₪.')
  expect(maxCard()).toHaveTextContent('צריך לשאול את מקס')
  expect(maxCard()).toHaveTextContent('האם תוכלו להציע 45,000 ₪ באותם תנאים?')
  expect(screen.queryAllByRole('radio')).toEqual([])
  expect(screen.queryByRole('button', { name: 'אישור' })).toBeNull()
})

const HELD_SHORT =
  'a saved offer the loan grew past shows the reading it was saved with and asks for the amount'

test(HELD_SHORT, () => {
  renderCard({ offer: { ...awaitingMaxShort, monthly_payment: null, payment_rate: null } })
  expect(maxCard()).toHaveTextContent('ההצעה היא הלוואה בריבית פריים + 6.45%.')
  expect(maxCard()).toHaveTextContent('הריבית הכוללת היום היא 11.2% (4.75 + 6.45).')
  expect(maxCard()).not.toHaveTextContent('ההחזר שמסרת')
  expect(maxCard()).toHaveTextContent('האם תוכלו להציע 45,000 ₪ באותם תנאים?')
  expect(screen.getByRole('button', { name: 'כן, באותם תנאים' })).toBeEnabled()
})

test('כן, באותם תנאים on an identified offer answers with its one reading', async () => {
  const { onAnswerAmount, onConfirm } = renderCard({ offer: awaitingMaxShort })
  await userEvent.click(screen.getByRole('button', { name: 'כן, באותם תנאים' }))
  expect(onAnswerAmount).toHaveBeenCalledWith(true, identifiedMax.reading)
  expect(onConfirm).not.toHaveBeenCalled()
})

test("an offer's other tracks show on its card, and its yes answers for them all", async () => {
  const onAnswerAmount = vi.fn(() => Promise.resolve())
  const fixed = { ...awaitingMaxShort, awaiting_id: 'a-max-2', monthly_payment: null }
  render(
    <ReadingsCard
      entry={{ ...entry(awaitingMaxShort), tracks: [fixed] }}
      part={null}
      market={USUAL_MARKET}
      loanAmount="45000"
      termMonths={null}
      live
      onConfirm={vi.fn()}
      onAnswerAmount={onAnswerAmount}
    />,
  )
  expect(maxCard()).toHaveTextContent('ההצעה היא הלוואה בריבית פריים + 6.45%.')
  expect(screen.getAllByRole('button', { name: 'כן, באותם תנאים' })).toHaveLength(1)
  await userEvent.click(screen.getByRole('button', { name: 'כן, באותם תנאים' }))
  expect(onAnswerAmount).toHaveBeenCalledWith(true, identifiedMax.reading)
})

test('an offer quoted for another term asks the lender for the term of the check', () => {
  renderCard({ offer: { ...awaitingMaxShort, amount: '45000' }, termMonths: 54 })
  expect(maxCard()).toHaveTextContent('ההצעה ל-24 חודשים, הבדיקה ל-54 חודשים.')
  expect(maxCard()).toHaveTextContent('האם תוכלו להציע 54 חודשים באותם תנאים?')
  expect(screen.getByRole('button', { name: 'כן, באותם תנאים' })).toBeEnabled()
})

test('an offer short of both the amount and the term asks for both at once', () => {
  renderCard({ offer: { ...awaitingMaxShort, max_term_months: 48 }, termMonths: 54 })
  expect(maxCard()).toHaveTextContent(
    'ההצעה על 20,000 ₪ עד 48 חודשים, הבדיקה על 45,000 ₪ ל-54 חודשים.',
  )
  expect(maxCard()).toHaveTextContent('האם תוכלו להציע 45,000 ₪ ל-54 חודשים באותם תנאים?')
})

test.each([
  {
    gap: 'the amount',
    offer: awaitingBalloonShort,
    termMonths: 48,
    states: 'ההצעה על 30,000 ₪, הבדיקה על 40,000 ₪.',
    asks: 'האם תוכלו להציע 40,000 ₪ באותם תנאים?',
  },
  {
    gap: 'the term',
    offer: { ...awaitingBalloonShort, amount: '40000', max_term_months: 50 },
    termMonths: 60,
    states: 'ההצעה עד 50 חודשים, הבדיקה ל-60 חודשים.',
    asks: 'האם תוכלו להציע 60 חודשים באותם תנאים?',
  },
  {
    gap: 'both',
    offer: { ...awaitingBalloonShort, max_term_months: 50 },
    termMonths: 60,
    states: 'ההצעה על 30,000 ₪ עד 50 חודשים, הבדיקה על 40,000 ₪ ל-60 חודשים.',
    asks: 'האם תוכלו להציע 40,000 ₪ ל-60 חודשים באותם תנאים?',
  },
])('a balloon offer short of $gap states the gap and asks its lender', (short) => {
  renderCard({ offer: short.offer, loanAmount: '40000', termMonths: short.termMonths })
  const balloonCard = document.getElementById('awaiting-a-balloon')!
  expect(balloonCard).toHaveTextContent(short.states)
  expect(balloonCard).toHaveTextContent('כדי להשוות את ההצעה הזאת לאחרות, צריך לשאול את סוכנות הרכב:')
  expect(balloonCard).toHaveTextContent(short.asks)
  expect(screen.getByRole('button', { name: 'כן, באותם תנאים' })).toBeEnabled()
  expect(screen.getByRole('button', { name: 'לא' })).toBeEnabled()
})

test('לא answers that the lender does not lend the loan amount', async () => {
  const { onAnswerAmount } = renderCard({ offer: awaitingMaxShort })
  await userEvent.click(screen.getByRole('button', { name: 'לא' }))
  expect(onAnswerAmount).toHaveBeenCalledWith(false, null)
})

test('an offer quoted for the loan amount or more asks no amount question', () => {
  renderCard({ offer: { ...LIKELY_FIXED, amount: '45000' }, loanAmount: '45000' })
  expect(card()).not.toHaveTextContent('באותם תנאים')
  expect(screen.getByRole('button', { name: 'אישור' })).toBeEnabled()
  expect(screen.queryByRole('button', { name: 'לא' })).toBeNull()
})

const READINGS_SHORT =
  'a card of readings quoted for less asks both questions and answers with the chosen reading'

test(READINGS_SHORT, async () => {
  const short = { ...LIKELY_FIXED, amount: '20000' }
  const writeText = vi.spyOn(navigator.clipboard, 'writeText')
  const { onAnswerAmount } = renderCard({ offer: short })
  expect(card()).toHaveTextContent(
    'ההצעה על 20,000 ₪, הבדיקה על 45,000 ₪.',
  )
  expect(screen.getAllByRole('radio')).toHaveLength(3)
  await userEvent.click(screen.getByRole('button', { name: 'העתקה' }))
  expect(writeText).toHaveBeenCalledWith(
    'האם תוכלו להציע 45,000 ₪ באותם תנאים? האם ההחזר החודשי של 969 ₪ נשאר זהה עד סוף' +
      ' ההלוואה? האם הריבית קבועה או תלויה בריבית הפריים, והאם ההלוואה צמודה למדד?',
  )
  expect(screen.queryByRole('button', { name: 'אישור' })).toBeNull()
  await userEvent.click(screen.getByRole('radio', { name: /ריבית פריים/ }))
  await userEvent.click(screen.getByRole('button', { name: 'כן, באותם תנאים' }))
  expect(onAnswerAmount).toHaveBeenCalledWith(true, awaitingAvis.readings[1])
})

test('כן, באותם תנאים on a card of readings asks for a choice first', async () => {
  const { onAnswerAmount } = renderCard({ offer: { ...awaitingAvis, amount: '20000' } })
  await userEvent.click(screen.getByRole('button', { name: 'כן, באותם תנאים' }))
  expect(screen.getByText('צריך לבחור אחת מהאפשרויות')).toBeInTheDocument()
  expect(onAnswerAmount).not.toHaveBeenCalled()
})

test('a refused amount answer shows the reason and unlocks the card', async () => {
  const refused = vi.fn(() => Promise.reject(new ApiException(422, 'refused')))
  renderCard({ offer: awaitingMaxShort, onAnswerAmount: refused })
  await userEvent.click(screen.getByRole('button', { name: 'לא' }))
  expect(maxCard().querySelector('.field-error')).not.toBeNull()
  expect(screen.getByRole('button', { name: 'לא' })).toBeEnabled()
})

test('a dropped card says the offer does not cover the loan and shows no buttons', () => {
  renderCard({
    offer: awaitingMaxShort,
    dropped: offerDropped(5, awaitingMaxShort, '45000').data,
  })
  expect(maxCard()).toHaveTextContent(
    'ההצעה של מקס לא מכסה את ההלוואה של 45,000 ₪, ולכן היא לא נכנסת להשוואה.',
  )
  expect(maxCard()).not.toHaveTextContent('האם תוכלו')
  expect(screen.queryAllByRole('button')).toEqual([])
})

test('a card dropped for its grace period says why and when to enter the offer again', () => {
  renderCard({
    offer: awaitingMaxShort,
    dropped: graceDropped(5, awaitingMaxShort, 24, 12).data,
  })
  expect(maxCard()).toHaveTextContent(
    'ההצעה של מקס יצאה מהבדיקה. בהצעה גרייס של 24 חודשים, לא פחות מתקופת הבדיקה של 12 חודשים,' +
      ' ולכן אי אפשר להשוות אותה בתקופה הזאת. אפשר להזין אותה שוב בתקופה ארוכה יותר.',
  )
  expect(maxCard()).not.toHaveTextContent('לא מכסה')
  expect(screen.queryAllByRole('button')).toEqual([])
})

test('a rate above the bank average is flagged once, in the colour of its level', () => {
  renderCard({ market: MARKET })
  const flag = card().querySelector('.rate-flag')!
  expect(flag).toHaveTextContent('מעל הממוצע בבנקים, כ-7.9%.')
  expect(flag).toHaveClass('rate-high')
  expect(card().querySelectorAll('.rate-flag')).toHaveLength(1)
  expect(card().querySelector('.reply-value.rate-high')).toHaveTextContent('10.58%')
})

test('a rate of twice the bank average or more is flagged with how many times it is', () => {
  const offer = {
    ...LIKELY_FIXED,
    payment_rate: '29.42',
    readings: LIKELY_FIXED.readings.map((reading) => ({ ...reading, total_rate: '29.42' })),
  }
  renderCard({ offer, market: MARKET })
  const flag = card().querySelector('.rate-flag')!
  expect(flag).toHaveTextContent('פי 3.7 מהממוצע בבנקים, כ-7.9%.')
  expect(flag).toHaveClass('rate-very-high')
  expect(card().querySelectorAll('.reply-value.rate-very-high').length).toBeGreaterThan(1)
})

test('a card whose rates are all usual carries no flag and no rate colour', () => {
  renderCard()
  expect(card().querySelector('.rate-flag')).toBeNull()
  expect(card().querySelector('.rate-high, .rate-very-high')).toBeNull()
})

const repayment = (amount: string) => `כל חודש ריבית בלבד, והקרן, ${amount} ₪, בסוף`

/** Taps the balloon's words and returns the tooltip they open. */
async function balloonTip(): Promise<HTMLElement> {
  expect(screen.queryByRole('tooltip')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'עבור הבלון' }))
  return screen.getByRole('tooltip')
}

test('a balloon typed with its rate tells how it is repaid in a tooltip on its part', async () => {
  renderCard({ offer: typedBalloon, part: 'balloon', loanAmount: '40000', termMonths: 48 })
  const card = document.getElementById('awaiting-a-typed-balloon')!
  expect(card).toHaveTextContent('עבור הבלון')
  expect(card).not.toHaveTextContent('ריבית בלבד')
  expect(await balloonTip()).toHaveTextContent(repayment('40,000'))
  expect(screen.getByRole('button', { name: 'עבור הבלון' })).toHaveAccessibleDescription(
    repayment('40,000'),
  )
  expect(screen.getAllByRole('radio').map((radio) => radio.closest('label')?.textContent)).toEqual([
    'ריבית פריים + 6% · 358 ₪ בחודש — משתנה עם הפריים',
    'ריבית קבועה 6%, לא צמודה למדד · 200 ₪ בחודש — החזר קבוע',
  ])
})

test('a balloon typed with its payment shows the rate and does not repeat the payment', () => {
  const offer = { ...typedBalloon, monthly_payment: '200', payment_rate: '6' }
  renderCard({ offer, part: 'balloon', loanAmount: '40000', termMonths: 48 })
  const card = document.getElementById('awaiting-a-typed-balloon')!
  expect(card).toHaveTextContent('ההחזר הזה שקול לריבית של כ-6% לשנה.')
  expect(card).not.toHaveTextContent('200 ₪ בחודש')
})

test('a balloon held for its lender states its payment, and a settled one its part', async () => {
  renderCard({ offer: awaitingBalloonShort, part: 'balloon', loanAmount: '40000', termMonths: 48 })
  const card = document.getElementById('awaiting-a-balloon')!
  expect(await balloonTip()).toHaveTextContent(repayment('30,000'))
  expect(card).toHaveTextContent('לא צמודה למדד. 150 ₪ בחודש.')
  cleanup()

  renderCard({ offer: typedBalloon, part: 'balloon', settled: typedBalloon.readings[1] })
  expect(await balloonTip()).toHaveTextContent(repayment('40,000'))
})

test('an offer for the regular part names it alone', () => {
  renderCard({ part: 'regular' })
  expect(screen.getByText('עבור החלק הרגיל')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'עבור החלק הרגיל' })).not.toBeInTheDocument()
  expect(card()).not.toHaveTextContent('בחודש')
})
