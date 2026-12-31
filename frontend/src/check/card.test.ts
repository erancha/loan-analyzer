import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import type { AwaitingOffer, CheckEvent, OptionFigures, OptionPrice, Track } from '../api/types.ts'
import {
  ceilingSet,
  loanSet,
  optionPartialBalloon,
  optionFixed36,
  optionGrace,
  optionInterestOnly,
  optionOfferFixed,
  takenConfirmed,
  optionPrime36,
  primeTrack,
  offerAwaiting,
  awaitingAvis,
  awaitingBalloonShort,
  awaitingMaxShort,
  recommendationPrime,
  exampleBalloon,
  exampleRegular,
  optionBalloon,
  optionBalloonDearer,
  optionRegular,
  optionRegularDearer,
  rollingRecommended,
  rollingSet,
} from '../test/fixtures.ts'
import {
  buildCard,
  buildRollingCard,
  comparesOptions,
  optionName,
  recommendedOffers,
} from './card.ts'
import { NO_WORST_CASE_FOR_MORTGAGE } from './copy.ts'
import { initialState, reduce } from './events.ts'

// The loan starts the month after the card is shown: shown in 11/2026, 36 months run to 11/2029.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(2026, 10, 16))
})
afterEach(() => {
  vi.useRealTimers()
})

function stateOf(...events: CheckEvent[]) {
  return events.reduce(reduce, initialState)
}

const SPITZER_BY_RATE = 'שפיצר (תשלום חודשי שווה כל עוד הריבית לא זזה)'
const SPITZER_BY_INDEX = 'שפיצר (תשלום חודשי שווה כל עוד המדד לא זז)'

const PRIME_CARD = {
  id: 'prime-36',
  label: 'מועדפת',
  isPreferred: true,
  track: 'מסלול פריים − 0.5%, שפיצר, 36 חודשים',
  lender: 'לפי ריבית ממוצעת בבנקים',
  isExample: true,
  payment: '904 ₪',
  aboveCeiling: null,
  worst: {
    text: 'עד ~955 ₪ אם הריבית תעלה כמו ב-2022–2025',
    amount: '~955 ₪',
    bigJump: false,
  },
  noWorstCase: null,
  method: { text: 'תשלום חודשי שווה', name: 'שפיצר', falls: false, pinned: false, exact: false },
  balloon: null,
  graceNote: null,
  totalToday: '32,547 ₪',
  totalRange: { range: '32,432 עד 34,026 ₪', basis: 'לפי 85 תקופות מהעבר' },
  untilChange: null,
  price: null,
}

const FIXED_CARD = {
  id: 'fixed-36',
  label: 'חלופה',
  isPreferred: false,
  track: 'ריבית קבועה 6.9%, שפיצר, 36 חודשים',
  lender: 'לפי ריבית ממוצעת בבנקים',
  isExample: true,
  payment: '907 ₪',
  aboveCeiling: null,
  worst: null,
  noWorstCase: null,
  method: { text: 'תשלום חודשי שווה', name: 'שפיצר', falls: false, pinned: true, exact: true },
  balloon: null,
  graceNote: null,
  totalToday: '32,667 ₪',
  totalRange: null,
  untilChange: null,
  price: null,
}

test('no options: empty card', () => {
  expect(buildCard(initialState)).toEqual({
    decision: null,
    check: 'unchecked',
    checkNote: null,
    ceiling: { label: 'החזר חודשי מרבי', amount: 'לא נקבע', source: null },
    recommended: [],
    others: null,
    awaiting: [],
    reasoning: null,
    fold: null,
    totalOnOptions: false,
    taken: null,
  })
})

test('options before a recommendation: listed under others with no decision', () => {
  const card = buildCard(stateOf(optionPrime36, optionFixed36))
  expect(card.decision).toBeNull()
  expect(card.recommended).toEqual([])
  expect(card.fold).toBeNull()
  expect(card.others?.title).toBe('האפשרויות שנבדקו')
  expect(card.others?.options).toEqual([
    { ...PRIME_CARD, label: null, isPreferred: false },
    { ...FIXED_CARD, label: null },
  ])
})

test('the reference recommendation', () => {
  const card = buildCard(stateOf(optionPrime36, optionFixed36, recommendationPrime))
  expect(card.decision).toBe(
    'הלוואה של 29,000 ₪ ל-36 חודשים (עד 11/2029).',
  )
  expect(card.recommended).toEqual([PRIME_CARD, FIXED_CARD])
  expect(card.others).toBeNull()
  expect(card.reasoning).toBe(recommendationPrime.data.reasoning)
  expect(card.fold).toEqual({
    assumptions: [
      'ריבית בנק ישראל נכון ל-28.10.2026, מדד המחירים נכון ל-09/2026',
      'ריבית ממוצעת על הלוואות צרכניות חדשות שמפרסם בנק ישראל, עד שיוזנו הצעות אמיתיות',
      'טווח בתרחישים: סך התשלומים אם הריבית והמדד ישתנו כמו בכל אחת מהתקופות באורך ההלוואה בעשר ' +
        'השנים האחרונות, מהזולה ועד היקרה',
    ],
    gaps: { 'prime-36': null, 'fixed-36': null },
  })
})

describe('totals today above the cheapest one', () => {
  // The prime example totals 32,546.86 today: 2.5% above is 33,360.53, 5% above 34,174.20.
  function withFixedTotal(total: string) {
    const fixed = { ...optionFixed36, data: { ...optionFixed36.data } }
    fixed.data.figures = { ...fixed.data.figures, total_paid: total }
    return buildCard(stateOf(optionPrime36, fixed, recommendationPrime)).fold!.gaps
  }

  test('past 5% is large', () => {
    expect(withFixedTotal('34200.00')['fixed-36']).toEqual({
      level: 'large',
      hint: 'יקר ביותר מ-5% מסך התשלומים הזול ביותר בתנאי היום',
    })
  })

  test('past 2.5% up to 5% is notable', () => {
    expect(withFixedTotal('33400.00')['fixed-36']).toEqual({
      level: 'notable',
      hint: 'יקר ב-2.5% עד 5% מסך התשלומים הזול ביותר בתנאי היום',
    })
  })

  test('2.5% or less, and the cheapest itself, are unmarked', () => {
    expect(withFixedTotal('33360.00')).toEqual({ 'prime-36': null, 'fixed-36': null })
  })
})

test('an offer after the recommendation goes under "הצעות חדשות, עוד לא נכללו בהמלצה"', () => {
  const card = buildCard(
    stateOf(optionPrime36, optionFixed36, recommendationPrime, optionOfferFixed),
  )
  expect(card.recommended.map((o) => o.id)).toEqual(['prime-36', 'fixed-36'])
  expect(card.others?.title).toBe('הצעות חדשות, עוד לא נכללו בהמלצה')
  expect(card.others?.options).toEqual([
    {
      id: 'offer-hapoalim',
      label: null,
      isPreferred: false,
      track: 'ריבית קבועה 6.9%, שפיצר, 36 חודשים',
      lender: 'הצעה מבנק הפועלים · 02.11.2026',
      isExample: false,
      payment: '890 ₪',
      aboveCeiling: null,
      worst: null,
      noWorstCase: null,
      method: { text: 'תשלום חודשי שווה', name: 'שפיצר', falls: false, pinned: true, exact: true },
      balloon: null,
      graceNote: null,
      totalToday: '32,040 ₪',
      totalRange: null,
      untilChange: null,
      price: {
        interest: 'ריבית: כ-3,040 ₪ על 29,000 ₪',
        rate: '6.9% היום — מתחת לריבית הממוצעת בבנקים להלוואה צרכנית, כ-7.9% (נכון ל-08/2026)',
        rateLevel: 'usual',
      },
    },
  ])
})

describe("a real offer's price", () => {
  const offerAt = (price: Partial<OptionPrice>, track: Partial<Track> = {}) => ({
    ...optionOfferFixed,
    data: {
      ...optionOfferFixed.data,
      loan: { tracks: [{ ...optionOfferFixed.data.loan.tracks[0], ...track }] },
      figures: {
        ...optionOfferFixed.data.figures,
        price: { ...optionOfferFixed.data.figures.price!, ...price },
      },
    },
  })
  const priceOf = (event: CheckEvent) => buildCard(stateOf(event)).others!.options[0].price

  test('a rate above the market average says so with both rates and the month', () => {
    expect(priceOf(offerAt({ rate_today: '10.75', against_market: 'above' }))).toEqual({
      interest: 'ריבית: כ-3,040 ₪ על 29,000 ₪',
      rate: '10.75% היום — מעל הריבית הממוצעת בבנקים להלוואה צרכנית, כ-7.9% (נכון ל-08/2026)',
      rateLevel: 'high',
    })
  })

  test('a rate of twice the average or more is very high, a linked one included', () => {
    expect(priceOf(offerAt({ rate_today: '29.4', against_market: 'above' }))?.rateLevel).toBe(
      'veryHigh',
    )
    const linked = offerAt({ rate_today: '16', against_market: null }, { cpi_linked: true })
    expect(priceOf(linked)?.rateLevel).toBe('veryHigh')
  })

  test('a rate within the band reads as similar to the average', () => {
    expect(priceOf(offerAt({ rate_today: '8', against_market: 'similar' }))?.rate).toBe(
      '8% היום — דומה לריבית הממוצעת בבנקים להלוואה צרכנית, כ-7.9% (נכון ל-08/2026)',
    )
  })

  test('a CPI-linked rate is on top of the index, with no comparison', () => {
    const linked = offerAt(
      { rate_today: '4', against_market: null },
      { annual_rate: '4', cpi_linked: true },
    )
    expect(priceOf(linked)).toEqual({
      interest: 'ריבית והצמדה: כ-3,040 ₪ על 29,000 ₪',
      rate: '4% מעל המדד',
      rateLevel: 'usual',
    })
  })

  test('a mortgage track reads against the average of mortgage tracks of its kind', () => {
    const average = { market_rate: '3.29', market_rate_month: '2026-08-01' }
    const linked = offerAt(
      { rate_today: '3.6', against_market: 'above', ...average },
      { annual_rate: '3.6', cpi_linked: true, mortgage: true },
    )
    expect(priceOf(linked)?.rate).toBe(
      '3.6% מעל המדד — מעל הריבית הממוצעת בבנקים למשכנתא בריבית קבועה צמודה למדד, ' +
        'כ-3.29% (נכון ל-08/2026)',
    )
    const unlinked = offerAt(
      { rate_today: '4.2', against_market: 'below', market_rate: '4.62' },
      { mortgage: true },
    )
    expect(priceOf(unlinked)?.rate).toBe(
      '4.2% היום — מתחת לריבית הממוצעת בבנקים למשכנתא בריבית קבועה לא צמודה, ' +
        'כ-4.62% (נכון ל-08/2026)',
    )
  })

  test('a mortgage prime track, whose average is not held, shows its rate alone', () => {
    const prime = offerAt(
      { rate_today: '5.1', against_market: null, market_rate: null, market_rate_month: null },
      { mortgage: true },
    )
    expect(priceOf(prime)).toMatchObject({ rate: '5.1% היום', rateLevel: 'usual' })
  })

  test('a mortgage prime track is set against the average of mortgage prime tracks', () => {
    const prime = offerAt(
      { rate_today: '6.25', against_market: 'above', market_rate: '5.35' },
      { mortgage: true, rate_kind: 'prime', annual_rate: null, prime_spread: '1.5' },
    )
    expect(priceOf(prime)?.rate).toBe(
      '6.25% היום — מעל הריבית הממוצעת בבנקים למשכנתא במסלול פריים, כ-5.35% (נכון ל-08/2026)',
    )
  })

  test('an offer stored before the engine priced rates shows its interest cost only', () => {
    const { price: _, ...figures } = optionOfferFixed.data.figures
    const old = { ...optionOfferFixed, data: { ...optionOfferFixed.data, figures } }
    expect(priceOf(old)).toEqual({
      interest: 'ריבית: כ-3,040 ₪ על 29,000 ₪',
      rate: null,
      rateLevel: 'usual',
    })
  })
})

test('a recommendation of the only option on the card frames it with no label', () => {
  const only: CheckEvent = {
    ...recommendationPrime,
    seq: 9,
    data: { ...recommendationPrime.data, preferred: optionOfferFixed.data, alternative: null },
  }
  const state = stateOf(optionOfferFixed, only)
  expect(buildCard(state).recommended.map((o) => [o.id, o.label, o.isPreferred])).toEqual([
    ['offer-hapoalim', null, true],
  ])
  expect(comparesOptions(state)).toBe(false)
  expect(comparesOptions(stateOf(optionPrime36, optionFixed36, recommendationPrime))).toBe(true)
})

test('after a new recommendation, unnamed options go under "אפשרויות נוספות"', () => {
  const second: CheckEvent = {
    ...recommendationPrime,
    seq: 9,
    data: { ...recommendationPrime.data, preferred: optionOfferFixed.data, alternative: null },
  }
  const card = buildCard(
    stateOf(optionPrime36, optionFixed36, recommendationPrime, optionOfferFixed, second),
  )
  expect(card.recommended.map((o) => [o.id, o.label])).toEqual([['offer-hapoalim', 'מועדפת']])
  expect(card.others?.title).toBe('אפשרויות נוספות')
  expect(card.others?.options.map((o) => o.id)).toEqual(['prime-36', 'fixed-36'])
  expect(card.fold?.assumptions[0]).toBe(
    'ריבית בנק ישראל נכון ל-28.10.2026, מדד המחירים נכון ל-09/2026',
  )
})

test('options made for another term drop out once the term changes, offers included', () => {
  const card = buildCard(
    stateOf(optionPrime36, optionFixed36, optionOfferFixed, {
      type: 'term.set',
      data: { term_months: 72 },
      seq: 10,
    }),
  )
  expect(card.others).toBeNull()
})

test("the header names the check's term, not the preferred option's", () => {
  const card = buildCard(
    stateOf(optionPrime36, optionFixed36, recommendationPrime, {
      type: 'term.set',
      data: { term_months: 54 },
      seq: 10,
    }),
  )
  expect(card.decision).toBe('הלוואה של 29,000 ₪ ל-54 חודשים (עד 05/2031).')
})

test('samples for the confirmed term stay among the other options', () => {
  const card = buildCard(
    stateOf(optionPrime36, optionFixed36, { type: 'term.set', data: { term_months: 36 }, seq: 10 }),
  )
  expect(card.others?.options.map((o) => o.id)).toEqual(['prime-36', 'fixed-36'])
})

test('the other options are listed cheapest first', () => {
  const cheaper = { ...optionOfferFixed.data, option_id: 'offer-cheaper', lender: 'הארי פוטר' }
  cheaper.figures = { ...cheaper.figures, total_paid: '31000.00' }
  const card = buildCard(stateOf(optionOfferFixed, { ...optionOfferFixed, data: cheaper, seq: 8 }))
  expect(card.others?.options.map((o) => o.id)).toEqual(['offer-cheaper', 'offer-hapoalim'])
})

describe('a track whose rate changes to one not known today', () => {
  const until_change = { months: 28, paid: '24920.00', balance: '5000.40' }
  // The engine compares no rate of a track whose rate changes, so it holds no market reading.
  const price = {
    rate_today: '6.9',
    against_market: null,
    market_rate: null,
    market_rate_month: null,
  }
  const changing = {
    ...optionOfferFixed,
    data: {
      ...optionOfferFixed.data,
      figures: { ...optionOfferFixed.data.figures, until_change, price },
    },
  }

  test('shows what is paid up to the change in place of its total and interest', () => {
    const [card] = buildCard(stateOf(changing)).others!.options
    expect(card.untilChange).toBe(
      'ב-28 החודשים עד שינוי הריבית ישולמו 24,920 ₪, והיתרה אז 5,000 ₪. ' +
        'הריבית לאחר מכן אינה ידועה.',
    )
    expect(card.totalToday).toBeNull()
    expect(card.totalRange).toBeNull()
    expect(card.price).toMatchObject({ interest: null, rate: '6.9% היום' })
  })

  test('leaves a track with no change as it was', () => {
    const [card] = buildCard(stateOf(optionOfferFixed)).others!.options
    expect(card).toMatchObject({ untilChange: null, totalToday: '32,040 ₪' })
    expect(card.price?.interest).toBe('ריבית: כ-3,040 ₪ על 29,000 ₪')
  })
})

test('balloon option shows the balloon line with the amber chip', () => {
  const [option] = buildCard(stateOf(optionPartialBalloon)).others!.options
  expect(option.track).toBe('מסלול פריים − 0.5%, בלון (חלק מהקרן נדחה לסוף), 36 חודשים')
  expect(option.balloon).toBe('ובסוף התקופה תשלום אחד של 10,000 ₪')
  expect(option.worst).toMatchObject({
    text: 'עד ~688 ₪ אם הריבית תעלה כמו ב-2022–2025',
  })
})

test('a balloon on the whole loan pays interest alone each month and keeps its end line', () => {
  const [option] = buildCard(stateOf(optionInterestOnly)).others!.options
  expect(option.track).toBe('ריבית קבועה 6.9%, בלון (תשלום הקרן כולה נדחה לסוף ההלוואה), 36 חודשים')
  expect(option.method).toMatchObject({ pinned: true, exact: false })
  expect(option.method.text).toBe('ריבית בלבד כל חודש')
  expect(option.method.name).toBeNull()
  expect(option.balloon).toBe('ובסוף התקופה תשלום אחד של 29,000 ₪')
})

test('a balloon on part of the loan keeps the level payment chip', () => {
  const [option] = buildCard(stateOf(optionPartialBalloon)).others!.options
  expect(option.method.text).toBe('תשלום חודשי שווה')
})

test('a fixed balloon on part of the loan has no equals sign: its last month pays more', () => {
  const [track] = optionInterestOnly.data.loan.tracks
  const partial = {
    ...optionInterestOnly,
    data: { ...optionInterestOnly.data, loan: { tracks: [{ ...track, balloon_amount: '10000' }] } },
  }
  const [option] = buildCard(stateOf(partial)).others!.options
  expect(option.method).toMatchObject({ pinned: true, exact: false })
})

describe('a grace period', () => {
  const cardOf = (option: typeof optionGrace, ...events: CheckEvent[]) =>
    buildCard(stateOf(option, ...events)).others!.options[0]

  const ceilingOf = (payment_ceiling: string): CheckEvent => ({
    ...ceilingSet,
    seq: 11,
    data: { ...ceilingSet.data, payment_ceiling },
  })

  const withFigures = (
    figures: Partial<OptionFigures>,
    track: Track = optionGrace.data.loan.tracks[0],
  ) => ({
    ...optionGrace,
    data: {
      ...optionGrace.data,
      loan: { tracks: [track] },
      figures: { ...optionGrace.data.figures, ...figures },
    },
  })

  test('names its method on the chip, with no equals sign', () => {
    const chipOf = (method: Track['method']) =>
      cardOf(withFigures({}, { ...optionGrace.data.loan.tracks[0], method })).method

    expect(chipOf('spitzer')).toEqual({
      text: 'תשלום חודשי שווה',
      name: 'שפיצר',
      falls: false,
      pinned: true,
      exact: false,
    })
    expect(chipOf('equal_principal')).toMatchObject({ text: 'תשלום חודשי יורד', exact: false })
  })

  test('leads with the payment after the grace period, the grace payment beside it', () => {
    const card = cardOf(optionGrace)
    expect(card.payment).toBe('2,349 ₪')
    expect(card.graceNote).toBe('(167 ₪ ב-12 החודשים הראשונים)')
  })

  test('words a grace period of one or two months', () => {
    const noteOf = (grace_months: number) =>
      cardOf(withFigures({}, { ...optionGrace.data.loan.tracks[0], grace_months })).graceNote

    expect(noteOf(1)).toBe('(167 ₪ בחודש הראשון)')
    expect(noteOf(2)).toBe('(167 ₪ בחודשיים הראשונים)')
  })

  test('no grace period: the first payment leads, the later one absent or null', () => {
    const [absent] = buildCard(stateOf(optionFixed36)).others!.options
    expect(absent).toMatchObject({ payment: '907 ₪', graceNote: null })
    const none = withFigures({ payment_after_grace: null }, optionFixed36.data.loan.tracks[0])
    expect(cardOf(none).graceNote).toBeNull()
  })

  test('is above the ceiling by its payment after the grace period', () => {
    expect(cardOf(optionGrace, ceilingOf('1900')).aboveCeiling).toBe(
      'מעל התקרה שלך: 2,349 ₪ מול 1,900 ₪',
    )
    expect(cardOf(optionGrace, ceilingOf('2400')).aboveCeiling).toBeNull()
  })

  test('measures the worst period jump from its payment after the grace period', () => {
    const prime: Track = { ...primeTrack, grace_months: 12 }
    const worstPeak = (worst_peak_payment: string) =>
      cardOf(
        withFigures(
          { worst_peak_payment, worst_start: '2022-04-01', worst_end: '2025-03-01' },
          prime,
        ),
      ).worst
    expect(worstPeak('2500.00')?.bigJump).toBe(false)
    expect(worstPeak('2600.00')?.bigJump).toBe(true)
  })
})

test('a mortgage track on prime says it has no worst period, and a fixed one says nothing', () => {
  const marked = (track: Track) => ({
    ...optionOfferFixed,
    data: { ...optionOfferFixed.data, loan: { tracks: [{ ...track, mortgage: true }] } },
  })
  const [onPrime] = buildCard(stateOf(marked(primeTrack))).others!.options
  expect(onPrime).toMatchObject({ worst: null, noWorstCase: NO_WORST_CASE_FOR_MORTGAGE })
  const [fixed] = buildCard(stateOf(marked(optionOfferFixed.data.loan.tracks[0]))).others!.options
  expect(fixed.noWorstCase).toBeNull()
})

describe('a CPI-linked fixed track', () => {
  const linked = {
    ...optionFixed36,
    data: {
      ...optionFixed36.data,
      loan: {
        tracks: [{ ...optionFixed36.data.loan.tracks[0], annual_rate: 3.1, cpi_linked: true }],
      },
      figures: {
        ...optionFixed36.data.figures,
        worst_peak_payment: '980.00',
        worst_start: '2022-04-01',
        worst_end: '2025-03-01',
      },
    },
  }

  test('says prices, not the rate', () => {
    const [option] = buildCard(stateOf(linked)).others!.options
    expect(option.track).toBe('ריבית קבועה 3.1%, שפיצר, 36 חודשים, צמוד למדד')
    expect(option.worst).toMatchObject({
      text: 'עד ~980 ₪ אם המחירים יעלו כמו ב-2022–2025',
    })
  })
})

test('a CPI-linked example names the pension fund terms it follows', () => {
  const pension = {
    ...optionFixed36,
    data: {
      ...optionFixed36.data,
      loan: {
        tracks: [{ ...optionFixed36.data.loan.tracks[0], annual_rate: 4, cpi_linked: true }],
      },
    },
  }
  const [option] = buildCard(stateOf(pension)).others!.options
  expect(option.lender).toBe('לפי תנאים שקרן פנסיה מפרסמת לעמיתיה')
  expect(option.isExample).toBe(true)
  expect(buildCard(stateOf(optionFixed36)).others!.options[0].lender).toBe(
    'לפי ריבית ממוצעת בבנקים',
  )
})

test('a prime track linked to the index says both the rate and prices', () => {
  const linked = {
    ...optionPrime36,
    data: {
      ...optionPrime36.data,
      loan: { tracks: [{ ...optionPrime36.data.loan.tracks[0], cpi_linked: true }] },
    },
  }
  const [option] = buildCard(stateOf(linked)).others!.options
  expect(option.track.endsWith(', צמוד למדד')).toBe(true)
  expect(option.worst).toMatchObject({
    text: 'עד ~955 ₪ אם הריבית והמחירים יעלו כמו ב-2022–2025',
  })
})

test("a fixed offer by equal principal goes by the method's name; its chip says the payment falls", () => {
  const falling = {
    ...optionOfferFixed,
    data: {
      ...optionOfferFixed.data,
      loan: {
        tracks: [{ ...optionOfferFixed.data.loan.tracks[0], method: 'equal_principal' as const }],
      },
    },
  }
  const [option] = buildCard(stateOf(falling)).others!.options
  expect(option.track).toBe('ריבית קבועה 6.9%, קרן שווה, 36 חודשים')
  expect(option.worst).toBeNull()
  expect(option.method).toEqual({
    text: 'תשלום חודשי יורד',
    name: 'קרן שווה',
    falls: true,
    pinned: true,
    exact: false,
  })
  expect(optionName(falling.data).track).toBe(
    'ריבית קבועה 6.9%, קרן שווה (התשלום יורד עם הזמן), 36 חודשים',
  )
})

test('a prime offer by equal principal says the payment falls, beside its worst period', () => {
  const [track] = optionPrime36.data.loan.tracks
  const falling = {
    ...optionPrime36,
    data: {
      ...optionPrime36.data,
      loan: { tracks: [{ ...track, method: 'equal_principal' as const }] },
    },
  }
  const [option] = buildCard(stateOf(falling)).others!.options
  expect(option.track).toBe('מסלול פריים − 0.5%, קרן שווה, 36 חודשים')
  expect(option.method).toEqual({
    text: 'תשלום חודשי יורד',
    name: 'קרן שווה',
    falls: true,
    pinned: false,
    exact: false,
  })
  expect(option.worst).not.toBeNull()
})

test('outside a card, a spitzer payment that can move says what moves it', () => {
  const [prime] = optionPrime36.data.loan.tracks
  const linked = { ...optionFixed36.data.loan.tracks[0], annual_rate: 3.1, cpi_linked: true }
  expect(optionName(optionPrime36.data).track).toBe(
    `מסלול פריים − 0.5%, ${SPITZER_BY_RATE}, ${prime.term_months} חודשים`,
  )
  expect(optionName({ ...optionFixed36.data, loan: { tracks: [linked] } }).track).toBe(
    `ריבית קבועה 3.1%, ${SPITZER_BY_INDEX}, 36 חודשים, צמוד למדד`,
  )
})

test('an offer names its lender, with a hyphen before a non-Hebrew name', () => {
  const lender = (name: string) => ({
    ...optionOfferFixed,
    data: { ...optionOfferFixed.data, lender: name },
  })
  expect(buildCard(stateOf(lender('Max'))).others!.options[0].lender).toBe(
    'הצעה מ-Max · 02.11.2026',
  )
  expect(buildCard(stateOf(lender('בנק לאומי'))).others!.options[0].lender).toBe(
    'הצעה מבנק לאומי · 02.11.2026',
  )
})

test('a recommended id missing from the options throws, naming it', () => {
  expect(() => buildCard(stateOf(optionPrime36, recommendationPrime))).toThrow('fixed-36')
})

const WITHOUT_CEILING: CheckEvent = {
  ...recommendationPrime,
  data: {
    ...recommendationPrime.data,
    payment_ceiling: null,
    ceiling_source: null,
    checked: false,
  },
}

test('an unchecked recommendation is labelled', () => {
  const card = buildCard(stateOf(optionPrime36, optionFixed36, WITHOUT_CEILING))
  expect(card.check).toBe('unchecked')
  expect(card.checkNote).toBe('ההמלצה לפי ההלוואות עצמן; עוד לא נבדקה מול ההחזר שנוח לך')
  expect(card.ceiling).toEqual({ label: 'החזר חודשי מרבי', amount: 'לא נקבע', source: null })
})

test('an unchecked mortgage track leaves the limit to its folder: no note, no ceiling line', () => {
  const track = { ...loanSet, data: { ...loanSet.data, mortgage: true } }
  const card = buildCard(stateOf(track, optionPrime36, optionFixed36, WITHOUT_CEILING))
  expect(card.check).toBe('unchecked')
  expect(card.checkNote).toBeNull()
  expect(card.ceiling).toBeNull()
})

test('a mortgage track ends each option with its total, with no reasoning or fold', () => {
  const track = { ...loanSet, data: { ...loanSet.data, mortgage: true } }
  const card = buildCard(stateOf(track, optionPrime36, optionFixed36, recommendationPrime))
  expect(card).toMatchObject({ reasoning: null, fold: null, totalOnOptions: true })
  expect(buildCard(stateOf(optionPrime36, optionFixed36, recommendationPrime)).totalOnOptions).toBe(
    false,
  )
})

test('a recommendation made with a ceiling fits and shows the ceiling with its source', () => {
  const card = buildCard(
    stateOf(ceilingSet, optionPrime36, optionFixed36, recommendationPrime),
  )
  expect(card.check).toBe('fits')
  expect(card.checkNote).toBeNull()
  expect(card.ceiling).toEqual({
    label: 'החזר חודשי מרבי',
    amount: '1,900 ₪',
    source: 'לפי מה שאמרת',
  })
})

test('a worst-period payment more than 10% above the payment today is a big jump', () => {
  const worstAt = (worst: string): CheckEvent => ({
    ...optionPrime36,
    data: {
      ...optionPrime36.data,
      figures: { ...optionPrime36.data.figures, worst_peak_payment: worst },
    },
  })
  // The payment today is 904.08, so the line is at 994.49.
  const [near] = buildCard(stateOf(worstAt('994.48'))).others!.options
  const [far] = buildCard(stateOf(worstAt('994.49'))).others!.options
  expect(near.worst).toMatchObject({ amount: '~994 ₪', bigJump: false })
  expect(far.worst).toMatchObject({ amount: '~994 ₪', bigJump: true })
})

test('a recommendation above the ceiling shows both payments', () => {
  const lower: CheckEvent = {
    ...ceilingSet,
    seq: 7,
    data: { ...ceilingSet.data, payment_ceiling: '900' },
  }
  const card = buildCard(stateOf(optionPrime36, optionFixed36, recommendationPrime, lower))
  expect(card.check).toBe('above')
  expect(card.checkNote).toBe('מעל התקרה שלך: 904 ₪ מול 900 ₪')
})

test('a payment above the ceiling by less than shows in whole shekels is within it', () => {
  const ceilingOf = (payment_ceiling: string): CheckEvent => ({
    ...ceilingSet,
    seq: 7,
    data: { ...ceilingSet.data, payment_ceiling },
  })
  const cardAt = (ceiling: string) =>
    buildCard(stateOf(optionPrime36, optionFixed36, recommendationPrime, ceilingOf(ceiling)))
  // The preferred option's payment is 904.08 and the other's 907.42.
  expect(cardAt('904')).toMatchObject({ check: 'fits', checkNote: null })
  expect(cardAt('907').recommended.map((o) => o.aboveCeiling)).toEqual([null, null])
  expect(cardAt('903').checkNote).toBe('מעל התקרה שלך: 904 ₪ מול 903 ₪')
})

test('an option whose payment today passes the ceiling is marked, whatever its worst period', () => {
  const between: CheckEvent = {
    ...ceilingSet,
    seq: 7,
    data: { ...ceilingSet.data, payment_ceiling: '905' },
  }
  const card = buildCard(stateOf(optionPrime36, optionFixed36, recommendationPrime, between))
  expect(card.recommended.map((o) => [o.id, o.aboveCeiling])).toEqual([
    ['prime-36', null],
    ['fixed-36', 'מעל התקרה שלך: 907 ₪ מול 905 ₪'],
  ])
})

test('a recommendation above the ceiling only in the worst period has no note', () => {
  const between: CheckEvent = {
    ...ceilingSet,
    seq: 7,
    data: { ...ceilingSet.data, payment_ceiling: '930' },
  }
  const card = buildCard(stateOf(optionPrime36, optionFixed36, recommendationPrime, between))
  expect(card.check).toBe('fits')
  expect(card.checkNote).toBeNull()
})

test('awaiting offers are listed by lender and are not among the options', () => {
  const card = buildCard(stateOf(optionPrime36, offerAwaiting(20, awaitingAvis)))
  expect(card.awaiting).toEqual(['סוכנות אוויס רכבים: ממתינה לבירור סוג ההלוואה, לא נכללת בהשוואה'])
  expect(card.others?.options.map((o) => o.id)).toEqual(['prime-36'])
})

test('an offer quoted for less than the loan is listed as awaiting the loan amount', () => {
  const card = buildCard(stateOf(loanSet, offerAwaiting(20, awaitingMaxShort)))
  expect(card.awaiting).toEqual(['מקס: ממתינה לתשובה על סכום ההלוואה, לא נכללת בהשוואה'])
})

test('an offer quoted for another term is listed as awaiting the term', () => {
  const offer = { ...awaitingMaxShort, amount: loanSet.data.amount }
  const term: CheckEvent = { type: 'term.set', data: { term_months: 54 }, seq: 4 }
  expect(buildCard(stateOf(loanSet, term, offerAwaiting(20, offer))).awaiting).toEqual([
    'מקס: ממתינה לתשובה על תקופת ההלוואה, לא נכללת בהשוואה',
  ])
  expect(buildCard(stateOf(loanSet, term, offerAwaiting(20, awaitingMaxShort))).awaiting).toEqual([
    'מקס: ממתינה לתשובה על סכום ההלוואה ותקופתה, לא נכללת בהשוואה',
  ])
})

test("an offer awaiting its lender in a rolling check is noted by its part's amount and term", () => {
  const plan = { ...rollingSet, data: { ...rollingSet.data, months: 60 } }
  const awaiting = (offer: AwaitingOffer) =>
    buildRollingCard(stateOf(plan, offerAwaiting(20, offer))).groups.map((g) => g.awaiting)
  const covered = { ...awaitingBalloonShort, amount: '40000', max_term_months: 84 }
  expect(awaiting({ ...covered, amount: '30000' })).toEqual([
    [],
    ['סוכנות הרכב: ממתינה לתשובה על סכום ההלוואה, לא נכללת בהשוואה'],
  ])
  expect(awaiting({ ...covered, max_term_months: 50 })).toEqual([
    [],
    ['סוכנות הרכב: ממתינה לתשובה על תקופת ההלוואה, לא נכללת בהשוואה'],
  ])
})

describe("a rolling check's card", () => {
  const PLAN =
    'רגילה 60,000 ₪ ועוד בלון 40,000 ₪. אחרי מכירת הרכב ב-90,000 ₪ נשארים בידך 50,000 ₪, ' +
    'ההון העצמי איתו התחלת.'
  const OFFERS = [optionRegular, optionBalloon, optionRegularDearer, optionBalloonDearer]
  const EXAMPLES = [exampleRegular, exampleBalloon]

  function recommended(fields: Partial<typeof rollingRecommended.data> = {}): CheckEvent {
    const data = {
      ...rollingRecommended.data,
      regular: { preferred: 'rolling-regular', alternative: 'rolling-regular-2' },
      balloon: { preferred: 'rolling-balloon', alternative: 'rolling-balloon-2' },
      ...fields,
    }
    return { ...rollingRecommended, data, seq: 10 }
  }

  const ceilingOf = (payment_ceiling: string): CheckEvent => ({
    ...ceilingSet,
    data: { ...ceilingSet.data, payment_ceiling },
    seq: 9,
  })

  const cardOf = (...events: CheckEvent[]) => buildRollingCard(stateOf(rollingSet, ...events))

  const regularOnly = (): CheckEvent[] => [
    optionRegular,
    exampleBalloon,
    recommended({
      regular: { preferred: 'rolling-regular', alternative: null },
      balloon: { preferred: null, alternative: null },
      payment_together: '1599.09',
      example_parts: ['balloon'],
    }),
  ]

  const named = (card: ReturnType<typeof buildRollingCard>) =>
    card.groups.map(({ heading, options }) => [
      heading,
      ...options.map(({ id, label, isPreferred }) => [id, label, isPreferred]),
    ])

  test('states the plan, the two payments together and no ceiling set', () => {
    const { decision, reasoning, nextStep } = cardOf(...OFFERS, recommended())
    // The tests' clock stands in 11/2026.
    expect(decision).toEqual({
      title: 'הלוואה מתגלגלת של 100,000 ₪ ל-48 חודשים (עד 11/2030).',
      plan: PLAN,
      together: 'ביחד: 1,582 ₪ בחודש.',
      check: 'unchecked',
      checkNote: 'ההמלצה לפי ההלוואות עצמן; עוד לא נבדקה מול ההחזר שנוח לך',
      ceiling: { label: 'החזר חודשי מרבי', amount: 'לא נקבע', source: null },
    })
    expect(reasoning).toBe(rollingRecommended.data.reasoning)
    expect(nextStep).toBeNull()
  })

  test('tests the two payments together against the ceiling, and no option alone', () => {
    const above = cardOf(...OFFERS, ceilingOf('1500'), recommended({ payment_ceiling: '1500' }))
    expect(above.decision).toMatchObject({
      check: 'above',
      checkNote: 'מעל התקרה שלך: 1,582 ₪ מול 1,500 ₪',
      ceiling: { amount: '1,500 ₪' },
    })
    const low = cardOf(...OFFERS, ceilingOf('1000'), recommended({ payment_ceiling: '1000' }))
    const options = low.groups.flatMap((group) => group.options)
    expect(options.map((option) => option.aboveCeiling)).toEqual([null, null, null, null])

    const fits = cardOf(...OFFERS, ceilingOf('1600'), recommended({ payment_ceiling: '1600' }))
    expect(fits.decision).toMatchObject({ check: 'fits', checkNote: null })
  })

  // The two payments sum to 1,581.76, which the card states as 1,582.
  test.each([
    ['1581.75', 'fits', null],
    ['1581.5', 'fits', null],
    ['1581.49', 'above', 'מעל התקרה שלך: 1,582 ₪ מול 1,581 ₪'],
  ])('is above a ceiling of %s only by what shows in whole shekels', (amount, check, note) => {
    const card = cardOf(...OFFERS, ceilingOf(amount), recommended({ payment_ceiling: amount }))
    expect(card.decision).toMatchObject({ check, checkNote: note })
  })

  test("groups each part's offers under its heading, the preferred then the alternative", () => {
    // Saved after the recommendation, it stands last in its part whatever it costs.
    const later = structuredClone(optionRegular)
    later.data.option_id = 'later'
    later.data.figures.total_paid = '66000.00'
    later.seq = 11
    expect(named(cardOf(...OFFERS, recommended(), later))).toEqual([
      [
        'הלוואה רגילה · 60,000 ₪',
        ['rolling-regular', 'מועדפת', true],
        ['rolling-regular-2', 'חלופה', false],
        ['later', null, false],
      ],
      [
        'הלוואת בלון · 40,000 ₪',
        ['rolling-balloon', 'מועדפת', true],
        ['rolling-balloon-2', 'חלופה', false],
      ],
    ])
  })

  test('shows a preferred offer that is not the cheapest as the agent sent it', () => {
    const picked = recommended({
      regular: { preferred: 'rolling-regular-2', alternative: 'rolling-regular' },
      payment_together: '1623.00',
    })
    const card = cardOf(...OFFERS, picked)
    expect(named(card)[0].slice(1)).toEqual([
      ['rolling-regular-2', 'מועדפת', true],
      ['rolling-regular', 'חלופה', false],
    ])
    expect(card.decision.together).toBe('ביחד: 1,623 ₪ בחודש.')
  })

  test("leaves out an option of the plan's earlier amount or months", () => {
    const longer = { ...rollingSet, data: { ...rollingSet.data, months: 60 }, seq: 20 }
    const larger = { ...rollingSet, data: { ...rollingSet.data, regular: '70000' }, seq: 20 }
    expect(named(cardOf(...EXAMPLES, longer)).map((group) => group.length)).toEqual([1, 1])
    expect(named(cardOf(...EXAMPLES, larger)).map((group) => group.length)).toEqual([1, 2])
  })

  test('sums the two preferred offers in the fold, and marks gaps within a part', () => {
    const { fold } = cardOf(...OFFERS, recommended())
    expect(fold!.together).toBe('115,924 ₪')
    // The balloon costs less than the regular loan, which is no gap between offers.
    expect(fold!.gaps['rolling-regular']).toBeNull()
    expect(fold!.gaps['rolling-regular-2']).toMatchObject({ level: 'notable' })
    expect(fold!.gaps['rolling-balloon-2']).toMatchObject({ level: 'notable' })
  })

  test('before any offer, holds an example per part, their sum and what to ask lenders for', () => {
    const card = cardOf(...EXAMPLES)
    expect(named(card)).toEqual([
      ['הלוואה רגילה · 60,000 ₪', ['example-regular', null, false]],
      ['הלוואת בלון · 40,000 ₪', ['example-balloon', null, false]],
    ])
    expect(card.decision).toMatchObject({
      plan: PLAN,
      together: 'ביחד: 1,677 ₪ בחודש, עם דוגמאות עבור שני החלקים.',
      checkNote: null,
    })
    expect(card.reasoning).toBeNull()
    expect(card.nextStep).toBe(
      'לבקש מגורמים מממנים שתי הצעות ל-48 חודשים: הלוואה רגילה של 60,000 ₪, ' +
        'והלוואת בלון של 40,000 ₪. אפשר לקחת כל אחת מגורם אחר.',
    )
    expect(card.fold!.together).toBeNull()
    expect(cardOf(...EXAMPLES, ceilingOf('1500')).decision.checkNote).toBe(
      'מעל התקרה שלך: 1,677 ₪ מול 1,500 ₪',
    )
  })

  test("with an offer for one part only, the other part's example stands in for the sum", () => {
    const card = cardOf(...regularOnly())
    expect(card.decision.together).toBe('ביחד: 1,599 ₪ בחודש, עם דוגמא עבור הבלון.')
    expect(named(card)).toEqual([
      ['הלוואה רגילה · 60,000 ₪', ['rolling-regular', null, true]],
      ['הלוואת בלון · 40,000 ₪', ['example-balloon', null, false]],
    ])
    expect(card.nextStep).toBeNull()
    expect(card.fold!.together).toBeNull()

    const balloonOnly = recommended({
      regular: { preferred: null, alternative: null },
      balloon: { preferred: 'rolling-balloon', alternative: null },
      example_parts: ['regular'],
      payment_together: '1660.00',
    })
    expect(cardOf(optionBalloon, exampleRegular, balloonOnly).decision.together).toBe(
      'ביחד: 1,660 ₪ בחודש, עם דוגמא עבור החלק הרגיל.',
    )
  })

  test("a part's example stands beside its offer that waits on the lender", () => {
    const [regular, balloon] = cardOf(
      ...regularOnly(),
      offerAwaiting(20, awaitingBalloonShort),
    ).groups
    expect(regular.awaiting).toEqual([])
    expect(balloon.options.map((option) => option.id)).toEqual(['example-balloon'])
    expect(balloon.awaiting).toEqual([
      'סוכנות הרכב: ממתינה לתשובה על סכום ההלוואה, לא נכללת בהשוואה',
    ])
  })

  test('the next step shows while every option is an example, beside a waiting offer too', () => {
    const waiting = offerAwaiting(20, awaitingBalloonShort)
    const both = cardOf(...EXAMPLES, waiting)
    expect(both.nextStep).toBe(cardOf(...EXAMPLES).nextStep)
    expect(both.decision.together).not.toBeNull()

    const one = cardOf(exampleRegular, waiting)
    expect(one.nextStep).not.toBeNull()
    expect(one.decision.together).toBeNull()

    expect(cardOf(waiting).nextStep).toBeNull()
  })

  test('the offers a recommendation names are read for both parts', () => {
    const ids = (...events: CheckEvent[]) =>
      recommendedOffers(stateOf(rollingSet, ...events)).map((option) => option.option_id)
    expect(ids(...EXAMPLES)).toEqual([])
    expect(ids(...regularOnly())).toEqual(['rolling-regular'])
    expect(ids(...OFFERS, recommended())).toEqual([
      'rolling-regular',
      'rolling-regular-2',
      'rolling-balloon',
      'rolling-balloon-2',
    ])
  })
})

describe('a check whose person confirmed the loan they took', () => {
  const dearerOffer: CheckEvent = {
    ...optionOfferFixed,
    seq: 8,
    data: {
      ...optionOfferFixed.data,
      option_id: 'offer-dearer',
      lender: 'מקס',
      figures: { ...optionOfferFixed.data.figures, total_paid: '33000.00' },
    },
  }

  test('shows the loan as approved, where it stands today, and the other offers', () => {
    const { taken } = buildCard(
      stateOf(loanSet, optionOfferFixed, dearerOffer, takenConfirmed(9, '2026-11-01', true)),
    )

    expect(taken).toMatchObject({
      decision: '29,000 ₪ מבנק הפועלים, מ-01.11.2026 ל-36 חודשים (עד 10/2029).',
      // One payment fell due by 16.11.2026.
      standing: 'יתרה היום: 28,000 ₪ · נותרו 35 חודשים · ההחזר הבא ב-01.12.2026',
      differs: 'אושרה בתנאים אחרים. בהצעה: ריבית קבועה 6.9%, שפיצר, 36 חודשים, 890 ₪ בחודש',
    })
    expect(taken?.option).toMatchObject({
      id: 'offer-hapoalim',
      track: 'ריבית קבועה 7.4%, שפיצר, 36 חודשים',
      payment: '897 ₪',
      isPreferred: true,
      totalRange: null,
    })
    expect(taken?.notChosen.map((option) => option.id)).toEqual(['offer-dearer'])
  })

  test('a loan taken as offered has no line of other terms', () => {
    const { taken } = buildCard(stateOf(loanSet, optionOfferFixed, takenConfirmed(9, '2026-10-01')))

    expect(taken?.differs).toBeNull()
    expect(taken?.notChosen).toEqual([])
  })

  test('a check that compares offers has no taken loan', () => {
    expect(buildCard(stateOf(loanSet, optionOfferFixed)).taken).toBeNull()
  })
})
