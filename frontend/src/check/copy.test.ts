import { expect, test } from 'vitest'
import {
  ceilingFormula,
  questionText,
  scenarioLine,
  scheduleRequest,
  scenarioTitle,
  answerLine,
  capNotice,
  messagesLeft,
  amountText,
  checkTitle,
  confirmedReadingLine,
  equivalentRateText,
  identifiedText,
  lenderQuestion,
  listedTitle,
  openingLine,
  readingText,
  settledReadingText,
  wordsSuggestText,
  questionLabel,
  skipLine,
  termBasisLine,
  termRange,
  withLastMonth,
  termMarketLine,
  termMarketShortLine,
  loadedTrackText,
  paymentDiffers,
  skipReasonText,
  trackLabel,
  trackSkipped,
  takenAskDraft,
  takenConfirmLine,
  historyLine,
} from './copy.ts'
import type { Reading, TrackSkipped } from '../api/types.ts'
import { awaitingAvis, identifiedMax, rollingPlan, trackLoaded } from '../test/fixtures.ts'

const now = new Date(2026, 9, 29, 22, 40)

test('the cap notice gives the time alone when sending resumes today', () => {
  expect(capNotice(new Date(2026, 9, 29, 23, 5), now)).toBe(
    'הגעתם למכסת ההודעות מבוססות ה-AI. אפשר להמשיך ב-23:05',
  )
})

test('the cap notice says tomorrow when sending resumes on the next day', () => {
  expect(capNotice(new Date(2026, 9, 30, 7, 5), now)).toBe(
    'הגעתם למכסת ההודעות מבוססות ה-AI. אפשר להמשיך מחר ב-07:05',
  )
})

test('the cap notice gives the date when sending resumes later than tomorrow', () => {
  expect(capNotice(new Date(2026, 10, 1, 9, 0), now)).toBe(
    'הגעתם למכסת ההודעות מבוססות ה-AI. אפשר להמשיך ב-01.11 ב-09:00',
  )
})

test('a question is labelled from the field copy, the term card or the model', () => {
  expect(questionLabel({ field: 'net_fixed_income', text: null, choices: null })).toBe(
    'הכנסה קבועה',
  )
  expect(questionLabel({ field: 'amount', text: null, choices: null })).toBe('כמה צריך ללוות?')
  expect(questionLabel({ field: null, text: 'חדש או משומש?', choices: null })).toBe(
    'חדש או משומש?',
  )
  expect(questionLabel({ kind: 'term', term_months: 60, first_payment: '812.4' })).toBe(
    '60 חודשים · החזר מ-812 ₪',
  )
  expect(
    questionLabel({
      kind: 'term',
      term_months: 60,
      first_payment: '812.4',
      basis: { kind: 'first_payment_target', amount: '1000', fits: true },
    }),
  ).toBe('הנחת עבודה ראשונית: החזר חודשי עד 1,000 ₪ · 60 חודשים')
})

test('a term worked out from a payment leads with the payment, which its title gives', () => {
  const ceiling = { kind: 'ceiling', amount: '1750.00', fits: true } as const
  const assumed = { kind: 'first_payment_target', amount: '1000', fits: true } as const
  expect(
    questionLabel({ kind: 'term', term_months: 48, first_payment: '1096.4', basis: ceiling }),
  ).toBe('החזר חודשי עד 1,750 ₪ · 48 חודשים')
  expect(termBasisLine(assumed, '992.9', 84)).toBeNull()
  expect(termBasisLine(ceiling, '1096.4', 84)).toBe(
    'לפי ההחזר המרבי שלך, זה מספר החודשים הקצר ביותר שמתאים.',
  )
})

test('a term that fits nothing is not called a fit', () => {
  const stated = termBasisLine({ kind: 'ceiling', amount: '700', fits: false }, '1553.64', 84)
  expect(stated).toContain('גם ב-84 חודשים')
  expect(stated).not.toContain('המתאים')
  expect(stated).toContain('700 ₪')
  expect(
    questionLabel({
      kind: 'term',
      term_months: 84,
      first_payment: '1553.64',
      basis: { kind: 'ceiling', amount: '700', fits: false },
    }),
  ).toBe('84 חודשים · החזר מ-1,554 ₪')
  expect(
    questionLabel({
      kind: 'term',
      term_months: 60,
      first_payment: '2022.6',
      basis: { kind: 'typed', ceiling_set: false },
    }),
  ).toBe('60 חודשים · החזר (הנחת עבודה) 2,023 ₪')
})

test('with no payment from the person, the longest term states the lowest payment the loan allows', () => {
  // The first payment the analyzer aims at is its own starting point, never the person's, so
  // the card that cannot meet it says what the longest term gives and names no assumed amount.
  expect(termBasisLine({ kind: 'first_payment_target', amount: '1000', fits: false }, '1553.64', 84)).toBe(
    '84 חודשים היא התקופה הארוכה ביותר שהעוזר מחשב בהלוואה רגילה, וההחזר בה מתחיל בכ-1,554 ₪.',
  )
  expect(
    questionLabel({
      kind: 'term',
      term_months: 84,
      first_payment: '1553.64',
      basis: { kind: 'first_payment_target', amount: '1000', fits: false },
    }),
  ).toBe('הנחת עבודה ראשונית: 84 חודשים · החזר מ-1,554 ₪')
})

test('a suggested shorter term is titled as one and states what it saves', () => {
  const basis = {
    kind: 'shorter',
    amount: '2000',
    from_term_months: 72,
    worst_payment: '1936',
    saving: '1595',
  } as const
  expect(
    questionLabel({ kind: 'term', term_months: 66, first_payment: '1872.99', basis }),
  ).toBe('אפשר לקצר: החזר חודשי עד 2,000 ₪ · 66 חודשים')
  expect(termBasisLine(basis, '1872.99', 84)).toBe(
    'במקום 72 חודשים. ההחזר יהיה כ-1,936 ₪ בחודש לפי החישוב היום, והסכום הכולל' +
      ' להחזר יקטן ב-1,595 ₪.',
  )
})

test('a suggested shorter term a near miss above the ceiling states the excess', () => {
  const basis = {
    kind: 'shorter',
    amount: '1800',
    from_term_months: 30,
    worst_payment: '1805',
    above: '5',
    saving: '820',
  } as const
  expect(
    questionLabel({ kind: 'term', term_months: 24, first_payment: '1804.53', basis }),
  ).toBe('אפשר לקצר: 24 חודשים · החזר (הנחת עבודה) 1,805 ₪')
  expect(termBasisLine(basis, '1804.53', 84)).toBe(
    'במקום 30 חודשים. ההחזר יהיה כ-1,805 ₪ בחודש לפי החישוב היום, והסכום הכולל להחזר' +
      ' יקטן ב-820 ₪. זה 5 ₪ מעל ההחזר החודשי המרבי שלך, והאישור יעדכן אותו ל-1,805 ₪.',
  )
})

test('a mortgage track that fits nothing names its own longest term', () => {
  const stated = termBasisLine({ kind: 'ceiling', amount: '700', fits: false }, '4553.64', 360)
  expect(stated).toContain('גם ב-360 חודשים')
  expect(termRange(true)).toEqual({ min: 1, max: 360 })
  expect(termRange(false)).toEqual({ min: 6, max: 120 })
})

test('a term the person typed is said to be theirs', () => {
  expect(termBasisLine({ kind: 'typed' }, '812.4', 84)).toBe('זה החישוב למספר החודשים שבחרת.')
  expect(termBasisLine({ kind: 'typed', ceiling_set: true }, '812.4', 84)).toBe(
    'זה החישוב למספר החודשים שבחרת.',
  )
})

test('a typed term on a check with no ceiling says none is set and where to set one', () => {
  expect(termBasisLine({ kind: 'typed', ceiling_set: false }, '812.4', 84)).toBe(
    'זה החישוב למספר החודשים שבחרת. לא נקבע החזר חודשי מרבי: אפשר לקבוע אותו בכל שלב,' +
      ' בכפתור "החזר חודשי" או בצ\'אט למטה.',
  )
})

test('a skipped question names its label', () => {
  expect(skipLine('כסף זמין')).toBe('דילוג על: כסף זמין')
})

test('an answer follows its label after a colon, or after a space when the label asks', () => {
  expect(answerLine('הכנסה קבועה', '8,000 ₪')).toBe('הכנסה קבועה: 8,000 ₪')
  expect(answerLine('כמה מההכנסה המשתנה מגיע?', '2,000 ₪')).toBe(
    'כמה מההכנסה המשתנה מגיע? 2,000 ₪',
  )
})

test('an amount reads as a shekel amount', () => {
  expect(amountText('3000')).toBe('3,000 ₪')
})

test('checkTitle names the goal, the kind of loan and the amount', () => {
  expect(checkTitle({ purpose: 'רכב', amount: '29000', mortgage: false })).toBe(
    'רכב · הלוואה רגילה · 29,000 ₪',
  )
})

test('a mortgage check is titled a track of a mortgage', () => {
  expect(checkTitle({ purpose: 'משכנתא', amount: '1200000', mortgage: true })).toBe(
    'משכנתא · מסלול · 1,200,000 ₪',
  )
})

test('a loan with no goal, or with a stored general one, is titled by its kind and amount', () => {
  for (const purpose of [null, 'אחר', 'כללי']) {
    expect(checkTitle({ purpose, amount: '100000', mortgage: false })).toBe(
      'הלוואה רגילה · 100,000 ₪',
    )
  }
})

test('a rolling check is titled by its goal, its kind and what is borrowed in all', () => {
  const titleFor = (purpose: string | null) =>
    listedTitle({ kind: 'rolling', plan: rollingPlan, purpose })
  expect(titleFor('קונה')).toBe('קונה · הלוואה מתגלגלת · 100,000 ₪')
  expect(titleFor(null)).toBe('הלוואה מתגלגלת · 100,000 ₪')
})

test("a reply's line of months gains the loan's last month, once", () => {
  const today = new Date(2026, 10, 16)
  expect(withLastMonth('סכום ההלוואה: 60,000 ₪\nמספר החודשים: 24\nבדקתי', today)).toBe(
    'סכום ההלוואה: 60,000 ₪\nמספר החודשים: 24 (עד 11/2028)\nבדקתי',
  )
  expect(withLastMonth('מספר החודשים: 24 (עד 11/2028)', today)).toBe(
    'מספר החודשים: 24 (עד 11/2028)',
  )
  expect(withLastMonth('ל-24 חודשים', today)).toBe('ל-24 חודשים')
})

const IDENTIFIED =
  'זיהיתי שזו הלוואה בריבית פריים + 6.45%. ריבית הפריים נכון ל-15.11.2026 היא 4.75%, כך שהריבית' +
  ' הכוללת היום היא 11.2% (4.75 + 6.45). ההחזר שמסרת, 934 ₪, תואם לחישוב הזה.'

test('the identified reply names the loan, the prime, its date, the total and the payment', () => {
  expect(identifiedText({ ...identifiedMax, quoted_amount: '45000' })).toBe(IDENTIFIED)
})

test('an offer quoted on another amount says which amount the check prices', () => {
  expect(identifiedText(identifiedMax)).toBe(
    `${IDENTIFIED} ההצעה ניתנה על 20,000 ₪; בבדיקה היא מחושבת על סכום ההלוואה, 45,000 ₪.`,
  )
})

test('each reading is worded by its kind, a rate fixed by the payment as approximate', () => {
  const [unlinked, margin, linked] = awaitingAvis.readings
  expect(readingText(unlinked)).toBe('ריבית קבועה 10.58%, לא צמודה למדד')
  expect(readingText(margin)).toBe('ריבית פריים + 5.83%')
  expect(readingText(linked)).toBe('ריבית קבועה כ-10.58%, צמודה למדד')
  const total: Reading = {
    ...margin,
    kind: 'prime_total',
    total_rate: '6.45',
    track: { ...margin.track, prime_spread: '1.7' },
  }
  expect(readingText(total)).toBe('ריבית כוללת 6.45% היום (פריים + 1.7%)')
  const negative: Reading = { ...margin, track: { ...margin.track, prime_spread: '-0.25' } }
  expect(readingText(negative)).toBe('ריבית פריים − 0.25%')
  expect(settledReadingText(unlinked)).toBe('אושר: ריבית קבועה 10.58%, לא צמודה למדד.')
  expect(confirmedReadingLine(unlinked)).toBe('אישור: ריבית קבועה 10.58%, לא צמודה למדד')
})

test('the lender question names the payment when one was given', () => {
  expect(lenderQuestion('969', awaitingAvis.readings)).toBe(
    'האם ההחזר החודשי של 969 ₪ נשאר זהה עד סוף ההלוואה? האם הריבית קבועה או תלויה בריבית' +
      ' הפריים, והאם ההלוואה צמודה למדד?',
  )
  expect(lenderQuestion(null, awaitingAvis.readings)).toBe(
    'האם הריבית קבועה או תלויה בריבית הפריים, והאם ההלוואה צמודה למדד?',
  )
})

test('the lender question asks only what tells the offered readings apart', () => {
  const [unlinked, margin, linked] = awaitingAvis.readings
  expect(lenderQuestion(null, [unlinked, linked])).toBe('האם ההלוואה צמודה למדד?')
  expect(lenderQuestion(null, [margin])).toBe('האם הריבית תלויה בריבית הפריים?')
  expect(() => lenderQuestion(null, [])).toThrow('no reading')
})

test('"קבוע" and "צמוד" each explain what they suggest; no word suggests nothing', () => {
  expect(wordsSuggestText('fixed_unlinked', ['fixed'], 'אוויס')).toBe(
    'בגלל המילה "קבוע", סביר שההלוואה אינה צמודה למדד ושההחזר לא ישתנה. גורמים מממנים משתמשים במילה' +
      ' הזו גם כשרק הריבית קבועה וההחזר עדיין עולה עם המדד, ולכן כדאי לוודא זאת מול אוויס.',
  )
  expect(wordsSuggestText('fixed_linked', ['linked'], 'אוויס')).toBe(
    'בגלל המילה "צמוד", סביר שהריבית קבועה וההלוואה צמודה למדד, כך שההחזר יעלה עם המדד.' +
      ' כדאי לוודא זאת מול אוויס.',
  )
  expect(wordsSuggestText(null, [], 'אוויס')).toBeNull()
  expect(wordsSuggestText(null, ['prime'], 'אוויס')).toBeNull()
})

test('the equivalent rate is rounded to one decimal', () => {
  expect(equivalentRateText('10.58')).toBe('ההחזר הזה שקול לריבית של כ-10.58% לשנה.')
  expect(equivalentRateText('4.185')).toBe('ההחזר הזה שקול לריבית של כ-4.185% לשנה.')
})

test('the opening line names the purpose and the amount', () => {
  expect(openingLine('רכב', '45000', false)).toBe('רכב: הלוואה בסך 45,000 ₪')
  expect(openingLine('משכנתא', '900000', true)).toBe('מסלול במשכנתא בסך 900,000 ₪')
})

test('the opening line of a loan with no goal names the amount alone', () => {
  expect(openingLine(null, '45000', false)).toBe('הלוואה בסך 45,000 ₪')
})

const twoFigures = { net_fixed_income: '10000', fixed_expenses: '6500' }

test('a derived ceiling names the lower of its two caps', () => {
  const caps = {
    income_percent: '30.00',
    ceiling_by_income_share: '3000.00',
    disposable_percent: '50.00',
    ceiling_by_disposable_income: '1750.00',
  }
  expect(ceilingFormula(caps, twoFigures)).toBe(
    '(50% מההפרש בין הכנסה של 10,000 ₪ להוצאות של 6,500 ₪)',
  )
  expect(ceilingFormula({ ...caps, ceiling_by_income_share: '1500.00' }, twoFigures)).toBe(
    '(30% מהכנסה של 10,000 ₪)',
  )
})

function on(cpi: string, prime: string, cpiYears: number | null = null) {
  return {
    cpi_per_year: cpi,
    prime_per_year: prime,
    cpi_like_last_years: cpiYears,
    prime_like_last_years: null,
  }
}

test('a scenario title names both movements, a fall and no change included', () => {
  expect(scenarioTitle(on('5', '0'))).toBe('אם המדד יעלה 5% בשנה והפריים לא ישתנה')
  expect(scenarioTitle(on('2.0', '1'))).toBe('אם המדד יעלה 2% בשנה והפריים יעלה ב-1% בשנה')
  expect(scenarioTitle(on('0', '-0.5'))).toBe('אם המדד לא ישתנה והפריים ירד ב-0.5% בשנה')
  expect(scenarioTitle(on('-1', '0'))).toBe('אם המדד ירד 1% בשנה והפריים לא ישתנה')
})

test('a scenario title says a movement taken from the last years, with its yearly figure', () => {
  expect(scenarioTitle(on('3.14', '0', 3))).toBe(
    'אם המדד יעלה כמו ב-3 השנים האחרונות (3.14% בשנה) והפריים לא ישתנה',
  )
})

test('a scenario form names its movement, and its line states the yearly rise', () => {
  expect(questionText({ kind: 'scenario', movement: 'prime' })).toBe('סימולציה למקרה שהפריים יעלה')
  expect(scenarioLine('cpi', '3')).toBe('סימולציה: המדד יעלה 3% בשנה')
})


test('the message status names what it counts: the messages the model answers', () => {
  expect(messagesLeft(20, 20, null, now)).toBe('נותרו 20 מתוך 20 הודעות מבוססות AI')
})

test('the message status says until when the count holds: today, the next day or a date', () => {
  expect(messagesLeft(14, 20, new Date(2026, 9, 29, 23, 5), now)).toBe(
    'נותרו 14 מתוך 20 הודעות מבוססות AI עד 23:05',
  )
  expect(messagesLeft(14, 20, new Date(2026, 9, 30, 9, 5), now)).toBe(
    'נותרו 14 מתוך 20 הודעות מבוססות AI עד 09:05 ביום הבא',
  )
  expect(messagesLeft(14, 20, new Date(2026, 10, 1, 9, 0), now)).toBe(
    'נותרו 14 מתוך 20 הודעות מבוססות AI עד 09:00 ב-01.11',
  )
})

test('the schedule request names the option as its card does, and marks an example', () => {
  expect(scheduleRequest('פריים − 0.5%', 'בנק הפועלים', false)).toBe(
    'אפשר לראות את לוח הסילוקין של פריים − 0.5%, בנק הפועלים?',
  )
  expect(scheduleRequest('פריים − 0.5%', 'לפי ריבית ממוצעת בבנקים', true)).toBe(
    'אפשר לראות את לוח הסילוקין של פריים − 0.5%, לפי ריבית ממוצעת בבנקים (דוגמא)?',
  )
})

test('a term card names the average it was worked out at, by the kind of loan', () => {
  const market = { rate: '4.62', month: '2026-08-01' }
  expect(termMarketLine(market)).toBe(
    'חישוב לפי הריבית הממוצעת להלוואות, 4.62% (בנק ישראל, 08/2026)',
  )
  expect(termMarketLine({ ...market, mortgage: true })).toBe(
    'חישוב לפי הריבית הממוצעת למשכנתאות בריבית קבועה לא צמודה, 4.62% (בנק ישראל, 08/2026)',
  )
  expect(termMarketShortLine(market)).toBe('חושב לפי\nממוצע בנק ישראל, 4.62%')
})

test("a loaded track's line names its figures, as the person's bank report shows them", () => {
  expect(loadedTrackText(trackLoaded.data)).toBe(
    'נטען מסלול 9: 617,517 ₪, 144 חודשים, ריבית קבועה 3.99%, לא צמוד.',
  )
})

test("a loaded track's line adds both payments when code's differs from the bank's", () => {
  const payment = { bank: '5100', computed: '5236.18' }
  expect(loadedTrackText({ ...trackLoaded.data, payment })).toBe(
    'נטען מסלול 9: 617,517 ₪, 144 חודשים, ריבית קבועה 3.99%, לא צמוד.' +
      paymentDiffers('5,236', '5,100'),
  )
})

test("a changing track's line says when its rate changes; a prime one gives its rate today", () => {
  const changing = { ...trackLoaded.data, rate_kind: 'changing' as const, cpi_linked: true }
  expect(loadedTrackText({ ...changing, next_change_month: '2029-04-01' })).toBe(
    'נטען מסלול 9: 617,517 ₪, 144 חודשים, ריבית קבועה 3.99%, צמוד למדד. הריבית תתעדכן ב-04/2029.',
  )
  const prime = { ...trackLoaded.data, rate_kind: 'prime' as const, rate_today: '5.5', name: null }
  expect(loadedTrackText(prime)).toBe(
    'נטען מסלול משכנתא: 617,517 ₪, 144 חודשים, מסלול פריים, 5.5% היום.',
  )
})

test('a skipped track names what is missing, or why it was not loaded', () => {
  const missing: TrackSkipped = {
    position: 2,
    name: null,
    reason: 'missing',
    missing: ['rate', 'end'],
  }
  expect(skipReasonText(missing)).toBe('חסר: ריבית, מועד סיום')
  expect(skipReasonText({ ...missing, reason: 'ended', missing: [] })).toBe('המסלול הסתיים')
  expect(skipReasonText({ ...missing, reason: 'failed', missing: [] })).toBe(
    'לא ניתן היה ליצור את הבדיקה',
  )
  expect(skipReasonText({ ...missing, reason: 'change', missing: [] })).toBe(
    'מועד שינוי הריבית חל עד התשלום הקרוב',
  )
})

test("a skipped track is named by the person's name for it, else by its place", () => {
  expect(trackSkipped('פריים', 2, 'המסלול הסתיים')).toBe('פריים לא נוסף: המסלול הסתיים')
  expect(trackSkipped(null, 2, 'המסלול הסתיים')).toBe('מסלול II לא נוסף: המסלול הסתיים')
})

test('a track is labelled by the number in its name, else by its place in Roman numerals', () => {
  expect(trackLabel('מסלול 11', 1)).toBe('11')
  expect(trackLabel('פריים', 4)).toBe('IV')
  expect(trackLabel(null, 9)).toBe('IX')
  expect(trackLabel(null, 12)).toBe('XII')
})

test('the line a loan is confirmed with says whether it started or will', () => {
  expect(takenConfirmLine('01.11.2026', true, null)).toBe('ההלוואה שלקחתי התחילה ב-01.11.2026.')
  expect(takenConfirmLine('15.01.2027', false, null)).toBe('ההלוואה שלקחתי תתחיל ב-15.01.2027.')
  expect(takenConfirmLine('14.12.2026', true, '19.11.2026')).toBe(
    'ההלוואה שלקחתי התחילה ב-14.12.2026. הכסף התקבל ב-19.11.2026.',
  )
})

test('the line the taken chip fills names the one lender, or leaves it to the person', () => {
  expect(takenAskDraft('בנק לאומי')).toBe('לקחתי את ההלוואה מבנק לאומי.')
  expect(takenAskDraft(null)).toBe('לקחתי את ההלוואה של')
})

test('the range line names ten years up to 84 months, and the years a longer loan looks back', () => {
  expect(historyLine(48)).toContain('בעשר השנים האחרונות')
  expect(historyLine(84)).toContain('בעשר השנים האחרונות')
  // 96 months look back 96 + 36 = 132 months, and 120 months look back 156.
  expect(historyLine(96)).toContain('ב-11 השנים האחרונות')
  expect(historyLine(120)).toContain('ב-13 השנים האחרונות')
})
