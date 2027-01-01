/** Every Hebrew label and sentence on a check's page: the conversation and the card. */
import type {
  CeilingBasis,
  CeilingSource,
  ChartShown,
  Finances,
  FormMethod,
  LoanRequest,
  OfferDropped,
  OfferIdentified,
  OptionData,
  OptionPrice,
  Part,
  Question,
  QuestionField,
  Reading,
  ReadingKind,
  RollingAmounts,
  RollingPlan,
  RecommendationPresented,
  ScenarioMovement,
  ScenarioShown,
  TermBasis,
  TermMarket,
  Track,
  TrackLoaded,
  TrackSkipped,
  TypeWord,
} from '../api/types.ts'
import { OFFER_SOURCES } from '../copy.ts'
import type { CheckStatus, RollingStatus } from './events.ts'
import {
  decimalText,
  exceeds,
  formatAmount,
  formatDate,
  formatDay,
  formatMonth,
  formatShekels,
  roundedPercent,
  sumAmounts,
  timesOf,
} from '../money.ts'
import type { RateLevel } from './rateLevel.ts'

/** The one name the page's text gives the chat box, wherever it sends the person to write. */
const IN_CHAT_BELOW = "בצ'אט למטה"

export const RATE_KIND = {
  fixed: 'ריבית קבועה',
  prime: 'מסלול פריים',
} as const satisfies Record<Track['rate_kind'], string>

export const CPI_LINKED = 'צמוד למדד'
const NOT_LINKED = 'לא צמוד'

const SPITZER = 'שפיצר'
const EQUAL_PRINCIPAL = 'קרן שווה'

export const METHOD = {
  spitzer: `${SPITZER} (תשלום חודשי קבוע)`,
  equal_principal: `${EQUAL_PRINCIPAL} (התשלום יורד עם הזמן)`,
  balloon: 'בלון (חלק מהקרן נדחה לסוף)',
} as const satisfies Record<Track['method'], string>
/** A balloon of the whole loan, in a track's line: its name, and what it means in brackets, which
 * a card shows as a tooltip on the name. */
export const BALLOON_NAME = 'בלון'
export const WHOLE_BALLOON_MEANING = 'תשלום הקרן כולה נדחה לסוף ההלוואה'
export const METHOD_WHOLE_BALLOON = `${BALLOON_NAME} (${WHOLE_BALLOON_MEANING})`

/** A method on an option's card, where a chip says how the payment behaves, so the method goes
 * by its name alone. */
export const METHOD_BESIDE_CHIP = {
  ...METHOD,
  spitzer: SPITZER,
  equal_principal: EQUAL_PRINCIPAL,
} as const satisfies Record<Track['method'], string>

/** A spitzer payment that moves, named by what moves it: the prime rate, the index, or both. */
export const SPITZER_MOVING = {
  rate: 'שפיצר (תשלום חודשי שווה כל עוד הריבית לא זזה)',
  index: 'שפיצר (תשלום חודשי שווה כל עוד המדד לא זז)',
  both: 'שפיצר (תשלום חודשי שווה כל עוד הריבית והמדד לא זזים)',
} as const satisfies Record<string, string>

export const LABEL_PREFERRED = 'מועדפת'
export const LABEL_ALTERNATIVE = 'חלופה'
/** Opens the card's sentence on why the preferred option is recommended, so the sentence, which
 * stands under all the options, names the one it is about. A single option carries no label, so
 * its sentence has no lead. */
export const REASONING_LEAD = `למה ה${LABEL_PREFERRED}:`

/** An example's lender, named generically by where its rate comes from: the bank average, or
 * for a loan's CPI-linked example the terms a pension fund publishes for its members. */
export const EXAMPLE_LENDER = {
  bankAverage: 'לפי ריבית ממוצעת בבנקים',
  pensionFund: 'לפי תנאים שקרן פנסיה מפרסמת לעמיתיה',
} as const satisfies Record<string, string>
/** Marks an option nobody can take, so it never reads as a real offer. */
export const CHIP_EXAMPLE = 'דוגמא'
export const EXAMPLES_NOTE =
  'הדוגמאות למטה מחושבות לפי ממוצעים ותנאים מפורסמים. אי אפשר לקחת הלוואה כזאת: היא מוצגת רק' +
  ' עד שתוזן הצעה אמיתית.'

const HEBREW_LETTER = /^[\u05D0-\u05EA]/

/** A lender's name after "from": `מ` before a Hebrew letter, `מ-` otherwise. */
export function fromLender(lender: string): string {
  return `${HEBREW_LETTER.test(lender) ? 'מ' : 'מ-'}${lender}`
}

export function offerLender(lender: string | null, date: string | null): string {
  const from = lender === null ? 'הצעה' : `הצעה ${fromLender(lender)}`
  return date === null ? from : `${from} · ${date}`
}

/** The chip that says how an option's method pays month by month. */
export const CHIP_METHOD = {
  spitzer: 'תשלום חודשי שווה',
  equal_principal: 'תשלום חודשי יורד',
  balloon: 'תשלום חודשי שווה',
} as const satisfies Record<Track['method'], string>
/** That chip on a balloon of the whole loan, whose months pay the interest alone. */
export const CHIP_INTEREST_ONLY = 'ריבית בלבד כל חודש'
/** Key: a count of months at a loan's start that Hebrew words without its digits. */
const FIRST_MONTHS_WORDED: Record<string, string> = {
  '1': 'בחודש הראשון',
  '2': 'בחודשיים הראשונים',
}
/** Those counts, each as written. */
export const WORDED_MONTH_COUNTS = Object.keys(FIRST_MONTHS_WORDED)
/** The months at a loan's start, in words. */
function firstMonthsText(months: number | string): string {
  const count = String(months)
  return count in FIRST_MONTHS_WORDED
    ? FIRST_MONTHS_WORDED[count]
    : `ב-${count} החודשים הראשונים`
}
/** Beside a grace option's payment: what it pays during the grace period. */
export function graceNoteText(amount: string, graceMonths: number): string {
  return `(${amount} ${firstMonthsText(graceMonths)})`
}
/** What the pin on that chip says: the rate is fixed and nothing is linked to the index, so
 * every payment of the loan is known in advance. */
export const CHIP_PIN =
  'התשלום ידוע מראש לכל תקופת ההלוואה, כי הריבית קבועה וההלוואה לא צמודה למדד.'
/** What the equals sign beside the pin says. */
export const CHIP_EQUAL = 'אותו סכום בדיוק בכל חודש, מובטח לכל תקופת ההלוואה.'
/** The question an option's card offers under a method's name and under that chip's words, as the
 * conversation shows it; the server answers it with a fixed text. */
export const ASK_METHODS = 'הסבר את ההבדל בין שפיצר לבין קרן שווה'
/** The link in the tooltip that sends that question. */
export const ASK_METHODS_LINK = 'מה ההבדל בין שפיצר לקרן שווה? לשאול בשיחה'

/** On the card of a mortgage track whose payment the prime rate or the index moves, where a
 * loan's card has the chip of its worst period. */
export const NO_WORST_CASE_FOR_MORTGAGE =
  'במסלול במשכנתא ההחזר מחושב לפי הנתונים של היום בלבד, בלי חישוב של התקופה הגרועה בעבר.'

/** What would have to happen again for the payment to reach its worst level. */
export function chipText(
  amount: string,
  years: string,
  change: { prime: boolean; cpiLinked: boolean },
): string {
  const what = change.prime
    ? change.cpiLinked
      ? 'הריבית והמחירים יעלו'
      : 'הריבית תעלה'
    : 'המחירים יעלו'
  return `עד ${amount} אם ${what} כמו ב-${years}`
}

/** What a real offer costs over its principal; a linked loan's cost holds the CPI's rise too. */
export function interestLine(cost: string, principal: string, cpiLinked: boolean): string {
  return `${cpiLinked ? 'ריבית והצמדה' : 'ריבית'}: כ-${cost} על ${principal}`
}

export const AGAINST_MARKET = {
  above: 'מעל הריבית הממוצעת',
  similar: 'דומה לריבית הממוצעת',
  below: 'מתחת לריבית הממוצעת',
} as const satisfies Record<NonNullable<OptionPrice['against_market']>, string>

/** An offer's rate today against the bank average of its kind, with its month: on consumer
 * loans, for a mortgage's fixed track on mortgage tracks linked as it is, or for a mortgage's
 * prime track on mortgage prime tracks. */
export function rateAgainstMarketLine(
  rate: string,
  against: keyof typeof AGAINST_MARKET,
  marketRate: string,
  month: string,
  track: { mortgage: boolean; prime: boolean; cpiLinked: boolean },
): string {
  const kind = !track.mortgage
    ? 'להלוואה צרכנית'
    : track.prime
      ? 'למשכנתא במסלול פריים'
      : `למשכנתא בריבית קבועה ${track.cpiLinked ? 'צמודה למדד' : 'לא צמודה'}`
  const today = track.cpiLinked ? rateOverIndexLine(rate) : rateTodayLine(rate)
  return `${today} — ${AGAINST_MARKET[against]} בבנקים ${kind}, כ-${marketRate}% (נכון ל-${month})`
}

/** A linked offer's rate, which is on top of the CPI. */
export function rateOverIndexLine(rate: string): string {
  return `${rate}% מעל המדד`
}

/** An unlinked offer's rate, where no average is published to set it against. */
export function rateTodayLine(rate: string): string {
  return `${rate}% היום`
}

export function balloonLine(amount: string): string {
  return `ובסוף התקופה תשלום אחד של ${amount}`
}

/** How many periods of the past a range of totals was replayed over. */
export function historyBasis(windows: number): string {
  return `לפי ${windows} תקופות מהעבר`
}

export function termText(months: number): string {
  return `${months} חודשים`
}

/** The title over the decision line: it sums up the loan being looked for. */
export const DECISION_TITLE = 'מה מחפשים'

/** The loan's last month as MM/YYYY, for a loan that starts the month after `today`. */
export function lastMonthText(termMonths: number, today: Date): string {
  const last = new Date(today.getFullYear(), today.getMonth() + termMonths, 1)
  return `${String(last.getMonth() + 1).padStart(2, '0')}/${last.getFullYear()}`
}

/** The month a loan's payment of a number falls in, as MM/YY, counted from the day of its first
 * payment. */
export function paymentMonthText(firstPaymentOn: Date, payment: number): string {
  const at = new Date(firstPaymentOn.getFullYear(), firstPaymentOn.getMonth() + payment - 1, 1)
  const month = String(at.getMonth() + 1).padStart(2, '0')
  return `${month}/${String(at.getFullYear()).slice(-2)}`
}

/** The term line of a reply's data block, "מספר החודשים: 60", unless it names its last month. */
const REPLY_TERM_LINE = /מספר החודשים: (\d+)(?!\d| \(עד)/g

/** A reply with its term line followed by the loan's last month, as the card's decision shows. */
export function withLastMonth(text: string, today: Date): string {
  return text.replace(
    REPLY_TERM_LINE,
    (line: string, months: string) => `${line} (עד ${lastMonthText(Number(months), today)})`,
  )
}

export function decisionText(loanAmount: string, termMonths: number, today: Date): string {
  return `הלוואה של ${loanAmount} ל-${termWithEnd(termMonths, today)}.`
}

/** What a mortgage folder planned for a term looks for, as a loan card's decision says it. */
export function mortgageDecisionText(amount: string, termMonths: number, today: Date): string {
  return `משכנתא של ${amount} ל-${termWithEnd(termMonths, today)}.`
}

/** What a mortgage folder planned for a payment ceiling looks for. */
export function mortgageCeilingDecisionText(amount: string, ceiling: string): string {
  return `משכנתא של ${amount} בהחזר חודשי של עד ${ceiling}.`
}

/** What a planned mortgage folder looks for once its tracks' terms changed in its chat, so the
 * plan form's term no longer describes them. */
export function mortgageAmountText(amount: string): string {
  return `משכנתא של ${amount}.`
}

/** The ceiling the person stated in the chat of a folder that holds no plan form's amount. */
export function folderCeilingText(ceiling: string): string {
  return `החזר חודשי של עד ${ceiling} לכל המסלולים יחד.`
}

/** The term a mortgage plan's payment ceiling gave. */
export function ceilingTermText(termMonths: number, today: Date): string {
  return `התקופה לפי ההחזר: ${termWithEnd(termMonths, today)}`
}

/** Why a plan's term follows its first payment: what the i beside the term line explains. */
export const CEILING_TERM_HINT =
  'ההחזר המרבי נבדק מול ההחזר החודשי הראשון. במסלול צמוד למדד ההחזר עולה עם המדד, ' +
  'בהנחה שגם ההכנסה עולה איתו.'

function termWithEnd(termMonths: number, today: Date): string {
  return `${termText(termMonths)} (עד ${lastMonthText(termMonths, today)})`
}

/** What a rolling check looks for, its two loans together, as a loan card's decision says it. */
export function rollingDecisionText(plan: RollingPlan, today: Date): string {
  return `${ROLLING_LOAN} של ${formatShekels(plan.borrowed)} ל-${termWithEnd(plan.months, today)}.`
}

/** The whole plan of a rolling check in one place: its two loans, and what the sale leaves. */
export function rollingPlanText(plan: RollingPlan): string {
  return (
    `רגילה ${formatShekels(plan.regular)} ועוד בלון ${formatShekels(plan.balloon)}. ` +
    `אחרי מכירת הרכב ב-${formatShekels(plan.sale_price)} ${keptAfterSale(plan.own_capital)}`
  )
}

/** What the car's sale leaves a rolling plan's owner, closing a sentence about the sale. */
function keptAfterSale(ownCapital: string): string {
  return `נשארים בידך ${formatShekels(ownCapital)}, ההון העצמי איתו התחלת.`
}

/** The monthly payments of a rolling check's two parts as one sum, saying which of them is an
 * example's. */
export function rollingTogetherText(payment: string, exampleParts: readonly Part[]): string {
  const sum = `ביחד: ${monthlyPayment(formatShekels(payment))}`
  if (exampleParts.length === 0) return `${sum}.`
  if (exampleParts.length > 1) return `${sum}, עם דוגמאות עבור שני החלקים.`
  return `${sum}, עם ${CHIP_EXAMPLE} ${FOR_PART[exampleParts[0]]}.`
}

const PART_LOAN: Record<Part, string> = { regular: 'הלוואה רגילה', balloon: 'הלוואת בלון' }
/** Over the offers of a rolling check's part on its card. */
export const partHeading = (plan: RollingPlan, part: Part) =>
  titled(PART_LOAN[part], formatShekels(plan[part]))

/** Under the decision of a recommendation made without a payment ceiling. */
export const UNCHECKED_NOTE = 'ההמלצה לפי ההלוואות עצמן; עוד לא נבדקה מול ההחזר שנוח לך'

/** Under the decision of a recommendation whose highest payment in today's calculation passes
 * the ceiling. */
export function aboveCeilingText(peak: string, ceiling: string): string {
  return `מעל התקרה שלך: ${formatShekels(peak)} מול ${formatShekels(ceiling)}`
}

/** What a check's loan is called: a loan, or a track of a mortgage. */
export function loanNoun(mortgage: boolean): string {
  return mortgage ? 'מסלול במשכנתא' : 'הלוואה'
}

/** How a check of one loan is named, as against a mortgage. */
const REGULAR_LOAN = PART_LOAN.regular
/** How a check of one purchase financed by a regular loan and a balloon is named. */
const ROLLING_LOAN = 'הלוואה מתגלגלת'

/** The parts of a check's title as one line, set apart by middle dots. */
const titled = (...parts: string[]) => parts.join(' · ')

/** A check's title in the checks list. A loan's is its goal when it has one, the kind of loan and
 * the amount; a mortgage check is of one track, and its title says so. */
export function checkTitle(loan: LoanRequest): string {
  const amount = formatShekels(loan.amount)
  if (loan.mortgage) return titled(MORTGAGE_PURPOSE, 'מסלול', amount)
  const goal = goalOf(loan.purpose)
  return goal === null ? titled(REGULAR_LOAN, amount) : titled(goal, REGULAR_LOAN, amount)
}

/** A rolling check's title: its goal when it has one, its kind and what its two loans borrow
 * together. */
function rollingTitle(plan: RollingPlan, purpose: string | null): string {
  const amount = formatShekels(plan.borrowed)
  const goal = goalOf(purpose)
  return goal === null ? titled(ROLLING_LOAN, amount) : titled(goal, ROLLING_LOAN, amount)
}

export const UNTITLED_CHECK = 'בדיקה חדשה'

/** A check's title in the checks list and in a link to it: a mortgage folder's own, with its bank
 * once its tracks name one, a title built from the check's loan or rolling plan, or the new-check
 * title until it has either. */
export function listedTitle(check: Titled): string {
  switch (check.kind) {
    case 'folder':
      return check.lender === null ? FOLDER_TITLE : titled(FOLDER_TITLE, check.lender)
    case 'new':
      return UNTITLED_CHECK
    case 'loan':
    case 'track':
      return checkTitle(check.loan)
    case 'rolling':
      return rollingTitle(check.plan, check.purpose)
  }
}

/** What a check's title is built from, which the checks list's row of a check and a single
 * check's answer both hold. */
type Titled =
  | { kind: 'new' }
  | { kind: 'loan' | 'track'; loan: LoanRequest }
  | { kind: 'rolling'; plan: RollingPlan; purpose: string | null }
  | { kind: 'folder'; lender: string | null }

export const OTHERS_TITLE = {
  checked: 'האפשרויות שנבדקו',
  newSinceRecommendation: 'הצעות חדשות, עוד לא נכללו בהמלצה',
  further: 'אפשרויות נוספות',
} as const satisfies Record<string, string>

export function dataDatesLine(rateDate: string, cpiMonth: string): string {
  return `ריבית בנק ישראל נכון ל-${rateDate}, מדד המחירים נכון ל-${cpiMonth}`
}

export const PUBLISHED_RATE_LINE =
  'ריבית ממוצעת על הלוואות צרכניות חדשות שמפרסם בנק ישראל, עד שיוזנו הצעות אמיתיות'

export const FOLD_TITLE = 'סך התשלומים לכל אפשרות'

/** The person's line when they click an option's total: a request for its repayment schedule. */
export function scheduleRequest(track: string, lender: string, isExample: boolean): string {
  const example = isExample ? ` (${CHIP_EXAMPLE})` : ''
  return `אפשר לראות את לוח הסילוקין של ${track}, ${lender}${example}?`
}

/** The link on a real offer's card that reports the offer as the loan the person took. */
export const TAKE_OFFER = 'סימון כהלוואה שנלקחה'

/** The person's line when they click that link, as they would type it. */
export function takenReport(track: string, lender: string): string {
  return `לקחתי את ה${lender}: ${track}.`
}

/** The card that shows a reported loan to confirm: its opening line, the headings of its table,
 * its question, and the lines that settle it. */
export function takenLead(lender: string, amount: string, termMonths: number): string {
  return `ההלוואה שלקחת ${fromLender(lender)}, ${amount} ל-${termText(termMonths)}:`
}
export const TAKEN_DIFFERS_LEAD = 'לפי מה שאושר, לעומת ההצעה:'
export const TAKEN_HEADINGS = {
  offer: 'בהצעה',
  approved: 'כפי שאושר',
  track: 'תנאים',
  payment: 'החזר חודשי',
  interest: 'ריבית כוללת, בתנאי היום',
  linkedInterest: 'ריבית והצמדה, בתנאי היום',
} as const
/** What each part of an empty date box shows, as the browser's own date box does. */
export const DATE_PARTS = { day: 'dd', month: 'mm', year: 'yyyy' } as const
/** The name of a date box's button that opens its calendar. */
export const DATE_CALENDAR = 'לוח שנה'
export const TAKEN_START_QUESTION = 'תאריך התשלום הראשון'
/** The day the lender paid the loan out, which the person may leave empty. */
export const TAKEN_PAID_OUT_QUESTION = 'תאריך קבלת הכסף (לא חובה)'
/** Under the payout box: what the day is for. */
export const TAKEN_PAID_OUT_HINT = 'לפיו מחושבת הריבית של התשלום הראשון, לפי ימים.'
/** Under the payout box while its day is not before the first payment's. */
export const TAKEN_PAID_OUT_LATE = 'תאריך קבלת הכסף צריך להיות לפני התשלום הראשון.'
/** Under the date box while it holds no day, which is why the confirm button waits. */
export const TAKEN_START_NEEDED = 'יש לבחור תאריך כדי לאשר.'
export const TAKEN_CORRECT = 'ביטול'
/** The person's line when they confirm the card; started is false for a loan signed before the
 * day it starts, and paidOut is the day the money was received, when they gave it. */
export function takenConfirmLine(day: string, started: boolean, paidOut: string | null): string {
  const starts = `ההלוואה שלקחתי ${started ? 'התחילה' : 'תתחיל'} ב-${day}.`
  return paidOut === null ? starts : `${starts} הכסף התקבל ב-${paidOut}.`
}
/** On the card of a report discarded before its confirmation. */
export const TAKEN_WITHDRAWN = 'בוטל: ההלוואה לא נרשמה.'
/** What closes the conversation once a confirmed loan is taken back. */
export const TAKEN_BACK = 'ההלוואה סומנה כלא נלקחה. הבדיקה חזרה להשוואת ההצעות.'

/** The recommendation card of a check whose person confirmed the loan they took. */
export const TAKEN_TITLE = 'ההלוואה שלי'
/** The mark of the loan the person took, wherever the page draws it. */
export const CHIP_TAKEN = 'הלוואה נלקחה'
/** The same mark once every payment of the taken loan fell due. */
export const CHIP_ENDED = 'הלוואה הסתיימה'
export const LABEL_NOT_CHOSEN = 'לא נבחרה'
export const TAKEN_WITHDRAW = `ביטול הסימון "${CHIP_TAKEN}": חזרה להשוואה`
export const TAKEN_OTHERS_NOTE = 'ההצעות האחרות נשארות כפי שהיו, ואי אפשר עוד לבחור בהן:'
export function takenDecision(
  amount: string,
  lender: string,
  startedOn: string,
  termMonths: number,
  lastMonth: string,
): string {
  return `${amount} ${fromLender(lender)}, מ-${startedOn} ל-${termText(termMonths)} (עד ${lastMonth}).`
}
/** Where a taken loan with payments ahead stands today. A balance the prime rate or the index can
 * still move is stated on today's terms. */
export function takenStanding(
  balance: string,
  monthsLeft: number,
  nextPaymentOn: string,
  moves: boolean,
): string {
  const basis = moves ? 'יתרה בתנאי היום' : 'יתרה היום'
  return `${basis}: ${balance} · ${monthsLeftText(monthsLeft)} · ההחזר הבא ב-${nextPaymentOn}`
}
export function monthsLeftText(monthsLeft: number): string {
  return monthsLeft === 1 ? 'נותר חודש אחד' : `נותרו ${termText(monthsLeft)}`
}
/** The amber line of a loan approved on other terms than its offer's. */
export function takenDiffers(offerTrack: string, offerPayment: string): string {
  return `אושרה בתנאים אחרים. בהצעה: ${offerTrack}, ${monthlyPayment(offerPayment)}`
}

/** The title of an option's repayment schedule, which names its track. */
export function scheduleTitle(track: string): string {
  return `לוח סילוקין בתנאי היום: ${track}`
}

/** The title of an option's total in the comparison table, which shows its schedule. */
export const TO_SCHEDULE = 'הצגת לוח הסילוקין בשיחה'

export const SCHEDULE_HEADINGS = {
  month: 'חודש',
  payment: 'תשלום',
  interest: 'ריבית',
  interestLinked: 'ריבית והצמדה',
  principal: 'קרן',
  balance: 'יתרה',
  oneTimeFee: 'עמלה חד-פעמית',
} as const satisfies Record<string, string>

/** The totals row's heading, which counts the months, so it never reads as one more month. */
export function scheduleTotal(months: number): string {
  return `סה״כ ל-${months} חודשים`
}

export function scheduleMonthlyFeeNote(fee: string): string {
  return `כל תשלום כולל עמלה חודשית של ${fee} ₪`
}

export const SCHEDULE_UNITS_NOTE = 'הסכומים בשקלים; כל שורה מעוגלת לאגורה'

export const TOTALS_HEADINGS = {
  option: 'אפשרות',
  today: 'סה"כ תשלומים בתנאי היום',
  range: 'טווח בתרחישים',
} as const

// The engine's HISTORY_MONTHS and LONG_TERM_WINDOWS, in
// mcp-server/src/loan_engine/domain/assumptions.py: a loan's periods start in the last ten years,
// and a loan too long to have 37 of them there looks back as far as that many need.
const HISTORY_MONTHS = 120
const LONG_TERM_WINDOWS = 37

/** What the range column holds, for the longest replayed loan it prices: the whole years that
 * loan's periods lie within, ten for a loan of up to 84 months. */
export function historyLine(termMonths: number): string {
  const years = Math.ceil(Math.max(HISTORY_MONTHS, termMonths + LONG_TERM_WINDOWS - 1) / 12)
  const span = years === 10 ? 'בעשר השנים האחרונות' : `ב-${years} השנים האחרונות`
  return (
    `${TOTALS_HEADINGS.range}: סך התשלומים אם הריבית והמדד ישתנו כמו בכל אחת מהתקופות באורך ` +
    `ההלוואה ${span}, מהזולה ועד היקרה`
  )
}

/**
 * The hint on the range column's heading: why a range may start under the total in today's terms.
 * The 2% is the engine's DEFAULT_CPI_PER_YEAR, in mcp-server/src/loan_engine/domain/assumptions.py.
 */
export const RANGE_HINT =
  'הטווח יכול להתחיל מתחת לסכום בתנאי היום: חישוב היום מניח שהמדד עולה 2% בשנה ושהפריים קבוע, ' +
  'ובחלק מהתקופות בעבר המדד עלה פחות מזה או שהפריים ירד'

/** In the totals table, a figure an option has none of: the range of a total that cannot change,
 * or the total of a track whose rate after a change is unknown. */
export const NO_FIGURE = '—'

export function monthlyPayment(amount: string): string {
  return `${amount} בחודש`
}

export const CARD_FAILED = 'לא הצלחנו להציג את ההמלצה.'

/** The market-data sample, offered at any point of a conversation; the server answers it from
 * the market data with no model call. A tap fills the input, for the person to send. */
export const MARKET_SAMPLE = {
  label: 'פריים ומדדים',
  text:
    'מהי ריבית הפריים הנוכחית, ומה היו השינויים ב-5 השנים האחרונות?\n' +
    'מה היו המדדים לצרכן ב-12 החודשים האחרונים?',
}

/** The real-offer sample, offered once a check has a loan and a term: the way to open the empty
 * offer form at any time. A tap sends it at once, and the server answers it with the form and no
 * model call; an offer in the person's own words goes through the chat box instead. While that
 * form waits with its no-offer button, the chip stays and a tap makes the no-offer choice. */
export const OFFER_SAMPLE = {
  label: 'קיבלתי הצעה',
  text: 'קיבלתי הצעה להלוואה מגורם מממן',
  sendsAtOnce: true,
}

function scenarioSample(options: string) {
  return {
    label: 'סימולציה',
    text:
      `אני רוצה סימולציה של ${options} למקרה שהמדד לצרכן וריבית הפריים ישתנו כמו בשנתיים` +
      ' האחרונות.',
  }
}

/** The simulation sample, offered once a check holds an option: every option priced on the CPI
 * and prime moving as over the last two years. Its sentence names what the check holds, examples
 * or offers the person received, so examples are never asked about as offers. A tap fills the
 * input, for the person to send or to change the years, since the model answers it. */
export const SCENARIO_SAMPLES = {
  examples: scenarioSample('הדוגמאות'),
  offers: scenarioSample('ההצעות שקיבלתי'),
}

/** In place of a scenario's table that the conversation already holds unchanged. */
export const SCENARIO_RECALLED = 'הסימולציה הזאת כבר מוצגת בשיחה, והמספרים שלה לא השתנו.'
export const TO_SCENARIO = 'לטבלת הסימולציה'

export const NEXT_STEP_TITLE = 'מה הלאה'
export const NEXT_STEP =
  `להביא הצעות אמיתיות מ${OFFER_SOURCES}, ולהזין אותן כאן בשיחה עם "${OFFER_SAMPLE.label}".`
export const OFFER_DETAILS =
  'בכל הצעה כדאי לבקש: ריבית (או פריים ומרווח), הצמדה, מספר חודשים, שיטת החזר, עמלות, בלון, שם' +
  ' הגורם המממן ותאריך.'

/** The next step on a rolling check's card before any offer: what to ask lenders for. */
export const ROLLING_NEXT_STEP_TITLE = 'הצעד הבא'
export const rollingNextStep = (plan: RollingPlan) =>
  `לבקש מגורמים מממנים שתי הצעות ל-${termText(plan.months)}: ` +
  `${PART_LOAN.regular} של ${formatShekels(plan.regular)}, ` +
  `ו${PART_LOAN.balloon} של ${formatShekels(plan.balloon)}. אפשר לקחת כל אחת מגורם אחר.`

/** The last row of a rolling card's table of figures: the two preferred offers' totals summed. */
export const PREFERRED_TOGETHER = 'שתי המועדפות יחד'

export const EMPTY_CARD = 'ההמלצה תופיע כאן אחרי שנכיר את ההלוואה.'

export const THINKING = 'העוזר חושב…'
/** What the assistant does in a step: thinking, or the activities of the tools it runs. */
function doingText(activities: string[]): string {
  return activities.length === 0 ? 'חושב' : activities.join(', ')
}

/** The thinking bubble's line: what the assistant does, the seconds the turn has run from the
 * first whole second, and the step it is on, e.g. "העוזר חושב, 99 שניות (שלב 1)". */
export function thinkingLine(activities: string[], step: number | null, seconds: number): string {
  const time = seconds < 1 ? '' : `, ${seconds === 1 ? 'שנייה אחת' : `${seconds} שניות`}`
  const steps = step === null ? '' : ` (שלב ${step})`
  return `העוזר ${doingText(activities)}${time}${steps}`
}

/** The thinking bubble's tooltip: what a step is, then each step of the turn so far. */
export function stepsHint(steps: { step: number; activities: string[] }[]): string {
  const what =
    'כל שלב הוא סבב אחד של העוזר: הוא קורא את השיחה ואת נתוני הבדיקה, ומחליט אם לחשב, לשמור' +
    ' או לכתוב תשובה. שאלה פשוטה נגמרת בשלב אחד; הצעה והמלצה לוקחות כמה שלבים.'
  if (steps.length === 0) return what
  const done = steps.map((step) => `שלב ${step.step}: ${doingText(step.activities)}`)
  return `${what} בתור הזה: ${done.join('; ')}.`
}

export const INPUT_PLACEHOLDER = {
  idle: 'אפשר לכתוב כאן…',
  running: THINKING,
} as const
export const INPUT_LABEL = 'הודעה לעוזר'
/** The button that empties the chat box, shown while it holds text. */
export const CLEAR_INPUT = 'ניקוי הטקסט'
export const SEND_BUTTON = 'שליחה'

const twoDigits = (value: number) => String(value).padStart(2, '0')

function sameDay(a: Date, b: Date): boolean {
  return a.toDateString() === b.toDateString()
}

/**
 * The chat's message status while a message is left: it names what the cap counts and, once a
 * message is used, until when the count holds: `next`, when a used message frees, in local time.
 */
export function messagesLeft(left: number, limit: number, next: Date | null, now: Date): string {
  const count = `נותרו ${left} מתוך ${limit} הודעות מבוססות AI`
  if (next === null) return count
  const time = `${twoDigits(next.getHours())}:${twoDigits(next.getMinutes())}`
  const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1)
  const day = sameDay(next, now)
    ? ''
    : sameDay(next, tomorrow)
      ? ' ביום הבא'
      : ` ב-${twoDigits(next.getDate())}.${twoDigits(next.getMonth() + 1)}`
  return `${count} עד ${time}${day}`
}

/** At this many messages left or fewer, the message status is emphasized. */
export const FEW_MESSAGES_LEFT = 3

/**
 * The chat's message status once no message is left. The message cap counts a rolling window, so
 * sending may resume today, tomorrow or later; `next` is shown in local time.
 */
export function capNotice(next: Date, now: Date): string {
  const time = `${twoDigits(next.getHours())}:${twoDigits(next.getMinutes())}`
  const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1)
  const when = sameDay(next, now)
    ? `ב-${time}`
    : sameDay(next, tomorrow)
      ? `מחר ב-${time}`
      : `ב-${twoDigits(next.getDate())}.${twoDigits(next.getMonth() + 1)} ב-${time}`
  return `הגעתם למכסת ההודעות מבוססות ה-AI. אפשר להמשיך ${when}`
}

export function sendFailed(message: string): string {
  return `ההודעה לא נשלחה: ${message}`
}

/** The goals a stored check may hold for a loan with no goal of its own: the words the opening
 * card's general choice saved while the card asked for a goal. */
const GENERAL_PURPOSES = ['אחר', 'כללי']

/** The goal a loan is named by; null when it has none, or holds a stored general one. */
function goalOf(purpose: string | null): string | null {
  return purpose === null || GENERAL_PURPOSES.includes(purpose) ? null : purpose
}

/** The longest goal a loan takes, so a check's title fits its row of the checks list; the agent's
 * PURPOSE_MAX_LENGTH, in backend/src/loan_agent/domain/models.py. */
export const GOAL_MAX_LENGTH = 12
/** The opening card's type of one loan for any goal. */
export const REGULAR_TYPE = 'רגילה'
/** The opening card's type of one purchase financed by a regular loan and a balloon. */
export const ROLLING_TYPE = 'מתגלגלת'
/** The opening card's type that makes the check a mortgage folder; also the goal a check of one
 * mortgage track holds. */
export const MORTGAGE_PURPOSE = 'משכנתא'
/** The loan types on the opening card. */
export const OPENING_TYPE_CHOICES = [REGULAR_TYPE, ROLLING_TYPE, MORTGAGE_PURPOSE]
/** The hover tooltip of each loan type on the opening card. */
export const OPENING_TYPE_HINTS: Record<string, string> = {
  [REGULAR_TYPE]: 'הלוואה אחת, למטרה כלשהי: רכב, שיפוץ, חתונה ועוד, ללא מישכון נכס.',
  [ROLLING_TYPE]:
    'החלפת רכב כל כמה שנים: שתי הלוואות - אחת רגילה, ושניה בלון, שנפרעת ממכירת הרכב.',
  [MORTGAGE_PURPOSE]: 'תכנון משכנתא חדשה, או בדיקת המסלולים של משכנתא קיימת.',
}
export const SKIP = 'דילוג'
export const FOLDER_TITLE = MORTGAGE_PURPOSE
/** The words of the folder note that open and close its form, which plans a new mortgage. */
export const FOLDER_PLAN_LINK = 'לתכנן חדשה'
/** The note that opens an empty mortgage folder's conversation, one sentence around its two
 * links and the upload button's sign: lead, FOLDER_PLAN_LINK, held, the paperclip in brackets,
 * upload, sample (the link that downloads the sample statement) and end. */
export const FOLDER_NOTE = {
  lead: 'תיק משכנתא: ',
  held: ', או לבדוק קיימת: העלו בתיבה למטה ',
  upload: ' דוח יתרות לסילוק, שלכם או ',
  sample: 'דוח לדוגמא',
  end: '.',
}
/** The folder note's sentence as the person reads it; the brackets hold the paperclip. */
export const FOLDER_NOTE_SENTENCE =
  FOLDER_NOTE.lead +
  FOLDER_PLAN_LINK +
  FOLDER_NOTE.held +
  '()' +
  FOLDER_NOTE.upload +
  FOLDER_NOTE.sample +
  FOLDER_NOTE.end
// The engine's MAX_PRIME_SHARE, in mcp-server/src/loan_engine/domain/limits.py: the Bank of
// Israel has at least a third of a mortgage at a fixed rate.
export const MAX_PRIME_SHARE = '66.66'
export const DEFAULT_PRIME_SHARE = '33.33'
/**
 * The highest percent a row of each kind takes, the engine's own limits: fixed interest up to 30%
 * (MAX_ANNUAL_RATE) and a margin over prime up to 20 (MAX_PRIME_SPREAD). Prime is the Bank of
 * Israel rate plus 1.5 (the engine's PRIME_MARGIN), so a margin under prime goes no lower than the
 * Bank of Israel rate itself.
 */
export const OFFER_MAX_RATE: Record<OfferKind, number> = {
  prime_plus: 20,
  prime_minus: 1.5,
  fixed: 30,
}

export const MORTGAGE_PLAN_FORM = {
  amount: 'סכום המשכנתא',
  primeShare: 'חלק מרבי בפריים',
  primeShareHint: `עד ${MAX_PRIME_SHARE}%: לפי בנק ישראל, לפחות שליש מהמשכנתא בריבית קבועה.`,
  refused: 'אי אפשר לתכנן משכנתא מהנתונים האלה: כל מסלול בה צריך להיות של 1,000 ₪ לפחות',
  submit: 'תכנון',
  /** The line a finished step folds into, its figures grouped as typed. */
  folded: {
    amount: (amount: string, share: string) => `משכנתא ${amount} ₪ · עד ${share}% בפריים`,
    ceiling: (ceiling: string) => `החזר חודשי עד ${ceiling} ₪`,
    months: (months: number) => `${months} חודשים`,
  },
  /** The panel a bank's offer is typed in, one rate per track of the plan. */
  offer: {
    toggle: 'יש לי הצעה מבנק',
    /** The form's button while the offer is ticked, in place of the plan button's word. */
    submit: 'שמירה',
    closedHint: 'בלי הצעה, המסלולים מתומחרים בממוצעי בנק ישראל להיום.',
    lender: 'שם הבנק',
    fixed: 'קבועה לא צמודה',
    primeMargin: 'מרווח מהפריים (מינוס: מתחת לפריים)',
    linked: 'קבועה צמודה למדד',
    rateInvalid:
      `ריבית קבועה: צריך אחוז בין 0 ל-${OFFER_MAX_RATE.fixed}, ` +
      'עם שתי ספרות לכל היותר אחרי הנקודה',
    marginInvalid:
      `מרווח מהפריים: צריך אחוז בין מינוס ${OFFER_MAX_RATE.prime_minus} ` +
      `ל-${OFFER_MAX_RATE.prime_plus}, עם שתי ספרות לכל היותר אחרי הנקודה`,
  },
} as const

export const ANSWER = 'אישור'
export const CONTINUE = 'המשך'

/** The shortest and longest term the analyzer prices, in months. */
export interface TermRange {
  min: number
  max: number
}
const LOAN_TERMS: TermRange = { min: 6, max: 120 }
// A mortgage track near its end still runs its last months, so the analyzer prices it from one.
const MORTGAGE_TERMS: TermRange = { min: 1, max: 360 }
/** The terms the analyzer prices: a loan's, or a mortgage track's. */
export function termRange(mortgage: boolean): TermRange {
  return mortgage ? MORTGAGE_TERMS : LOAN_TERMS
}
/** The shortest term the term searches compare, a mortgage check's too: lenders quote terms in
 * steps of 6 months. */
export const COMPARED_TERM_MIN_MONTHS = LOAN_TERMS.min
export const TERM_BOX_LABEL = 'מספר חודשים'
/** The person's message for a skipped term card, which nothing answers: the term stays unset and
 * the person goes on in the chat, where the ceiling chip sets a maximum payment. */
export const TERM_CARD_SKIP = 'אקבע החזר חודשי מרבי בהמשך.'
export const TERM_CARD_SKIP_LABEL = 'עדיין לא החלטתי'
export const termBoxPlaceholder = (range: TermRange) => `${range.min}–${range.max}`
/** The term card's choice of what to work the term out from, a maximum payment or a term. */
export const CALCULATE_BY = 'לפי מה לחשב בפועל?'
/** The fewest digits of a maximum payment the term card accepts: 100 ₪ and up. */
export const CEILING_MIN_DIGITS = 3
/**
 * The line a confirmed term sends, naming a ceiling typed beside it; the prompt reads its
 * "אישור:" as a term and ceiling already saved.
 */
export function confirmedTermLine(months: number, ceiling: string | null): string {
  const term = `אישור: ${termText(months)}`
  return ceiling === null ? term : `${term}, ${CEILING_LABEL}: ${amountText(ceiling)}`
}
export const termOutOfRange = (range: TermRange) =>
  `אפשר להקליד מספר חודשים שלם בין ${range.min} ל-${range.max}`

/**
 * The person's message for an answered question; the agent's prompt quotes this form. A label
 * that is itself a question takes its value after a space.
 */
export function answerLine(label: string, value: string): string {
  return label.endsWith('?') ? `${label} ${value}` : `${label}: ${value}`
}

/** An amount as an answer line shows it. */
export function amountText(value: string): string {
  return formatShekels(value)
}

/** The person's message for a skipped question; the agent's prompt quotes this form. */
export function skipLine(label: string): string {
  return `דילוג על: ${label}`
}

/** The income and expenses labels and hints, shared by the question bubble and the finances
 * panel. */
export const INCOME_LABEL = 'הכנסה קבועה'
export const INCOME_HINT =
  'המשכורת שנכנסת לחשבון כל חודש, אחרי מסים וניכויים, ועוד ההכנסה המשתנה שנכנסת גם בחודש חלש.'
export const EXPENSES_LABEL = 'הוצאות קבועות'
export const EXPENSES_HINT =
  'מה שיוצא ממך כל חודש: שכר דירה, מזון וקניות, חשבונות, ביטוחים, תחבורה, בילויים, וגם' +
  ' החזרים על הלוואות קיימות. גרים עם עוד אנשים? רק החלק שלך.'

/** Under a box that takes a loan's goal: what the goal is for. */
const GOAL_USE = 'רק כדי לזהות את הבדיקה ברשימה.'
/** The same under a box with no count beside it, so the line also says how long it may be. */
const GOAL_HINT = `${GOAL_USE} עד ${GOAL_MAX_LENGTH} תווים.`

/**
 * What each asked field shows: `label` names it in the person's answer line, `text` is the
 * question the bubble asks, and `hint` says what goes in the box.
 */
const FIELD_COPY: Record<QuestionField, { label: string; text: string; hint: string }> = {
  purpose: {
    label: 'מה רוצים לקנות?',
    text: 'מה רוצים לקנות?',
    hint: GOAL_HINT,
  },
  amount: {
    label: 'כמה צריך ללוות?',
    text: 'כמה צריך ללוות?',
    hint: 'סכום ההלוואה, בשקלים.',
  },
  own_capital: {
    label: 'כמה מהמחיר משולם מכסף שכבר יש?',
    text: 'כמה מהמחיר משולם מכסף שכבר יש?',
    hint: 'הסכום שמשלמים מהכסף שלכם. אם הכול נלקח בהלוואה, כתבו 0.',
  },
  net_fixed_income: {
    label: INCOME_LABEL,
    text: 'מה ההכנסה הקבועה שלך בחודש, נטו?',
    hint: INCOME_HINT,
  },
  fixed_expenses: {
    label: EXPENSES_LABEL,
    text: 'כמה יוצא כל חודש על הוצאות קבועות?',
    hint: EXPENSES_HINT,
  },
  payment_ceiling: {
    label: 'מה ההחזר החודשי הגבוה ביותר שנוח לך?',
    text: 'מה ההחזר החודשי הגבוה ביותר שנוח לך?',
    hint: 'הסכום החודשי שאפשר לעמוד בו גם בחודש קשה.',
  },
}

/** Opens the ceiling question asked after the person's change to the loan left the
 * recommendation above the ceiling. */
export function ceilingPassedLine(above: { ceiling: string; peak_payment: string }): string {
  return (
    `ההחזר החודשי הגבוה ביותר בהמלצה החדשה הוא ${formatShekels(above.peak_payment)},` +
    ` מעל התקרה שלך של ${formatShekels(above.ceiling)}.`
  )
}

/** The label a field carries in a question and in the answer line. */
export function fieldLabel(field: QuestionField): string {
  return FIELD_COPY[field].label
}

/** The question before a change to a check that holds a recommendation: updating the check is
 * the default, and cloning it is the option for comparing the two; the prompt quotes the
 * choices. */
export const CLONE_QUESTION =
  'לעדכן את הבדיקה הזאת? אפשר גם לשכפל אותה ולבדוק בנפרד, כדי להשוות בין השתיים.'
export const CLONE_CHOICE = 'לשכפל ולבדוק בנפרד'
/** The clone's first line: the choice and the request that brought the offer, which the clone
 * carries out; the prompt reads the request after the colon. */
export const cloneLine = (request: string) => `${CLONE_CHOICE}: ${request}`
export const STAY_CHOICE = 'לעדכן את הבדיקה הזאת'

const INITIAL_CALCULATION = 'הנחת עבודה ראשונית: '
const SHORTER_TERM = 'אפשר לקצר: '
const ASSUMED_PAYMENT = 'החזר (הנחת עבודה)'

/**
 * The term question's card line. A term worked out from a payment leads with that payment, the
 * one figure most people come with, then the term; a term the person typed, or one that cannot
 * keep to the payment, leads with the term and its first payment. That payment is marked a
 * working assumption on the card of a typed term and of a suggested shorter one, where the
 * person chose no payment; the first card's title says it of the whole line. The card worked
 * out from the analyzer's own assumed payment is titled an initial calculation, and the card of
 * a shorter term the recommendation suggests is titled a possible shortening, so a card the
 * person did not ask for says what it is.
 */
export function termLine(termMonths: number, firstPayment: string, basis?: TermBasis): string {
  const term = termText(termMonths)
  const line =
    basis !== undefined &&
    basis.kind !== 'typed' &&
    (basis.kind === 'shorter' ? !nearMiss(basis) : basis.fits)
      ? `החזר חודשי עד ${formatShekels(basis.amount)} · ${term}`
      : basis?.kind === 'typed' || basis?.kind === 'shorter'
        ? `${term} · ${ASSUMED_PAYMENT} ${formatShekels(firstPayment)}`
        : `${term} · החזר מ-${formatShekels(firstPayment)}`
  if (basis?.kind === 'first_payment_target') return `${INITIAL_CALCULATION}${line}`
  return basis?.kind === 'shorter' ? `${SHORTER_TERM}${line}` : line
}

/** Whether a suggested shorter term passes the ceiling by a near miss. */
export function nearMiss(
  basis: Extract<TermBasis, { kind: 'shorter' }>,
): basis is typeof basis & { above: string } {
  return basis.above !== undefined && basis.above !== null
}

const TYPED_TERM = 'זה החישוב למספר החודשים שבחרת.'
/** On a typed term's card while the check has no ceiling: nothing limits the payment, and the
 * ceiling chip, or a message in the chat, sets a limit at any point. */
const noCeilingSet = () =>
  `לא נקבע ${CEILING_LABEL}: אפשר לקבוע אותו בכל שלב, בכפתור "${CEILING_CHIP.label}" או ${IN_CHAT_BELOW}.`
/** What the longest term of a regular loan is, as the term card's line names it; the card marks
 * these words while its ceiling box is empty. */
export const LONGEST_TERM = 'התקופה הארוכה ביותר שהעוזר מחשב בהלוואה רגילה'
const longestTerm = (maxMonths: number) => `גם ב-${termText(maxMonths)}, ${LONGEST_TERM},`

/**
 * The term card's line under its title: what the title alone does not say, or null when it says
 * it all. The payment the analyzer assumes before the person named one is its own starting
 * point, so a loan that cannot meet it even at the longest term is told what that term gives,
 * the lowest payment the loan allows, with no word of an amount nobody chose.
 */
export function termBasisLine(
  basis: TermBasis,
  firstPayment: string,
  maxMonths: number,
): string | null {
  if (basis.kind === 'typed') {
    return basis.ceiling_set === false ? `${TYPED_TERM} ${noCeilingSet()}` : TYPED_TERM
  }
  if (basis.kind === 'shorter') {
    return (
      `במקום ${termText(basis.from_term_months)}. ההחזר יהיה` +
      ` כ-${formatShekels(basis.worst_payment)} בחודש לפי החישוב היום, והסכום הכולל` +
      ` להחזר יקטן ב-${formatShekels(basis.saving)}.` +
      (nearMiss(basis)
        ? ` זה ${formatShekels(basis.above)} מעל ההחזר החודשי המרבי שלך, והאישור יעדכן אותו` +
          ` ל-${formatShekels(basis.worst_payment)}.`
        : '')
    )
  }
  if (basis.kind === 'first_payment_target') {
    return basis.fits
      ? null
      : `${termText(maxMonths)} היא ${LONGEST_TERM}, וההחזר בה מתחיל` +
          ` בכ-${formatShekels(firstPayment)}.`
  }
  return basis.fits
    ? 'לפי ההחזר המרבי שלך, זה מספר החודשים הקצר ביותר שמתאים.'
    : `${longestTerm(maxMonths)} ההחזר עולה על ההחזר החודשי המרבי שלך,` +
        ` ${formatShekels(basis.amount)}.`
}

/** The chips that ask for the terms card, shorter or longer than the recommended option's term.
 * A tap sends the sentence at once; the agent answers it with the card. */
export const SHORTER_TERMS_CHIP = {
  label: 'קיצור תקופה',
  text: 'אפשר לראות סימולציה בתקופה קצרה יותר, עם פחות תשלומים?',
  sendsAtOnce: true,
}
export const LONGER_TERMS_CHIP = {
  label: 'הארכת תקופה',
  text: 'אפשר לראות סימולציה בתקופה ארוכה יותר, עם החזר חודשי נמוך יותר?',
  sendsAtOnce: true,
}

/** Terms as a Hebrew list: "72, 66 ו-60 חודשים". */
function termsListText(terms: number[]): string {
  const last = terms.at(-1)
  if (last === undefined) throw new Error('a terms card lists at least one term')
  const head = terms.slice(0, -1).join(', ')
  return head === '' ? termText(last) : `${head} ו-${termText(last)}`
}

/** The terms card's title: the terms it priced, in the order of its rows. */
export function termsTitle(terms: number[]): string {
  return `חישבתי את ההמלצה ל-${termsListText(terms)}`
}

export const TERMS_HEADINGS = {
  term: 'חודשים',
  today: 'החזר היום',
  worst: 'בתקופה הגרועה בעבר',
} as const

/** The headings of the terms card of a balloon on the whole loan. An end sum that differs between
 * the terms, as on a linked track, has the balloonDue column, and the cost column, which then holds
 * the CPI's rise too, is headed interestLinked. */
export const BALLOON_TERMS_HEADINGS = {
  term: 'תקופה',
  interest: 'ריבית לכל התקופה',
  interestLinked: `${SCHEDULE_HEADINGS.interestLinked} לכל התקופה`,
  balloonDue: 'תשלום בסוף התקופה',
} as const

/** A term as that card names it: in years when it is a whole number of them. */
export function termInYearsText(months: number): string {
  if (months % 12 !== 0) return termText(months)
  const years = months / 12
  if (years === 1) return 'שנה'
  return years === 2 ? 'שנתיים' : `${years} שנים`
}

/** Above that card's rows: the payment of every term, called today's when it can change, and the
 * end sum when it is the same for all of them, null when each row states its own. */
export function balloonTermsLine(
  payment: string,
  canChange: boolean,
  balloonDue: string | null,
): string {
  const monthly = `${canChange ? TERMS_HEADINGS.today : 'תשלום חודשי'}: ${payment}`
  return balloonDue === null ? monthly : `${monthly} · ${balloonLine(balloonDue)}`
}

/** The worst-period cell of a payment that never changes. */
export const STEADY_PAYMENT = 'קבוע'
/** In place of a choice button on the row of the term the check already has. */
export const CURRENT_TERM = 'התקופה הנוכחית'
export const CHOOSE_TERM = 'לבחור'

/** Under the terms card's table: what a marked payment today means, and that choosing its row
 * raises the ceiling to that payment. */
export function termsTodayNote(ceiling: string): string {
  return (
    'מסומן בעמודת ההחזר היום: בחישוב של היום ההחזר עובר מעט את התקרה שלך,' +
    ` ${formatShekels(ceiling)}. הבחירה בשורה כזאת תעדכן את התקרה להחזר שלה.`
  )
}

/** Under the terms card's table: what a marked worst-period payment means. */
export function termsCeilingNote(ceiling: string): string {
  return `מסומן: ההחזר היה עובר את התקרה שלך, ${formatShekels(ceiling)}, בתקופה הגרועה בעבר.`
}

/** The question a bubble shows: a field's question, the term card's line, the title of the terms
 * card, the offer form, a scenario form or the prime average form, the clone offer, or the
 * model's own sentence. */
export function questionText(question: Question): string {
  if (question.kind === 'term') {
    return termLine(question.term_months, question.first_payment, question.basis)
  }
  if (question.kind === 'terms') return termsTitle(question.rows.map((row) => row.term_months))
  if (question.kind === 'offer') return OFFER_FORM_TITLE
  if (question.kind === 'scenario') return SCENARIO_FORM[question.movement].title
  if (question.kind === 'prime_average') return PRIME_AVERAGE_FORM.title
  if (question.offer_clone === true) return CLONE_QUESTION
  const { field } = question
  return field === null ? question.text : FIELD_COPY[field].text
}

/** A field's label, a card's title, the clone offer, or the model's own sentence. */
export function questionLabel(question: Question): string {
  if (question.kind !== undefined) return questionText(question)
  if (question.offer_clone === true) return CLONE_QUESTION
  return question.field === null ? question.text : fieldLabel(question.field)
}

/** A field's hint; a free question and the cards have none. */
export function questionHint(question: Question): string | null {
  if (question.kind !== undefined || question.field === null) return null
  return FIELD_COPY[question.field].hint
}

/** Under a reply that presents a recommendation and has none of the phrases that lead into the
 * card: the way to the card's table of every option's figures, named by its title. */
export const TO_CARD = `השוואת המספרים בכרטיס: ${FOLD_TITLE}`
/** The words that open the reply presenting a recommendation, or evaluating a check's only
 * option, as the agent's prompt writes them. */
export const REPLY_HEADINGS = ['ההמלצה שלי', 'ההצעה שבדקתי']
/** The words a reply compares totals with, which lead to the card's table of every option's
 * figures. */
export const REPLY_TOTAL = 'בסך הכול'
/** The tooltip of a reply's heading when the preferred option is an example: where a tap on
 * the heading leads. */
export const TO_TRACK = 'למסלול בכרטיס ההמלצה'

/** A phrase of a reply and where on the card it leads, which title says: the card of the option
 * with that id, the table of figures, the decision that opens the card, or its next step. */
export interface CardPhrase {
  phrase: string
  title: string
  leadsTo: { optionId: string } | 'figures' | 'decision' | 'next-step'
}

/** The lenders of the options, each leading to its offer. Two offers of one lender share its name,
 * which then leads to the first of them. */
function lenderPhrases(options: Pick<OptionData, 'option_id' | 'lender'>[]): CardPhrase[] {
  const named = options.flatMap(({ option_id: optionId, lender }) =>
    lender === null ? [] : [{ phrase: lender, title: TO_OFFER, leadsTo: { optionId } }],
  )
  return named.filter((link, index) => named.findIndex((l) => l.phrase === link.phrase) === index)
}

/**
 * The phrases of the reply presenting a recommendation that lead into its card: the heading to
 * the preferred option, each named lender to its offer, and the words that compare totals to the
 * table of figures.
 */
export function cardPhrases(recommendation: RecommendationPresented): CardPhrase[] {
  const { preferred, alternative } = recommendation
  const toPreferred = preferred.source === 'offer' ? TO_OFFER : TO_TRACK
  return [
    ...REPLY_HEADINGS.map((phrase) => ({
      phrase,
      title: toPreferred,
      leadsTo: { optionId: preferred.option_id },
    })),
    ...lenderPhrases(alternative === null ? [preferred] : [preferred, alternative]),
    { phrase: REPLY_TOTAL, title: TO_CARD, leadsTo: 'figures' },
  ]
}

/** The words a rolling check's replies name its plan and its card by, as the agent's prompt and its
 * opening reply write them. */
const ROLLING_PLAN_PHRASES = ['תכנית', 'התכנית', 'בכרטיס']
/** The sentence of a rolling check's opening reply on what the card says to ask of the lenders. */
const ROLLING_NEXT_STEP_PHRASE = 'בכרטיס מופיע מה לבקש מהגורמים המממנים'

/**
 * The phrases of a rolling check's replies that lead into its card: its plan, its card and its
 * recommendation, which is of two offers, to the decision that states the plan and the two payments
 * together; the opening reply's sentence on what to ask of the lenders to the card's next step; and
 * each recommended lender to its offer.
 */
export function rollingCardPhrases(
  recommended: Pick<OptionData, 'option_id' | 'lender'>[],
): CardPhrase[] {
  const headings = recommended.length === 0 ? [] : [...REPLY_HEADINGS, REPLY_TOTAL]
  return [
    ...[...ROLLING_PLAN_PHRASES, ...headings].map((phrase) => ({
      phrase,
      title: TO_CARD_PANE,
      leadsTo: 'decision' as const,
    })),
    { phrase: ROLLING_NEXT_STEP_PHRASE, title: TO_CARD_PANE, leadsTo: 'next-step' },
    ...lenderPhrases(recommended),
  ]
}

/** The words of a reply that open a new check; the agent's instructions tell the model to use
 * them when a person asks about a loan apart from the check's. */
export const NEW_CHECK_PHRASE = 'לפתוח בדיקה חדשה'

/** Under a status of a check that has a recommendation: the way to the recommendation card. */
export const TO_CARD_PANE = 'לכרטיס ההמלצה'
/** The hint of the check's thumbnail in a status: where a click on it leads. */
export const TO_CHECKS_LIST = 'לרשימת הבדיקות'
/** What opens the status a check shows when the person comes back to it after a quiet period. */
export const RETURN_STATUS_TITLE = 'איפה עצרנו:'

/** The chip in the status of a return that asks whether the person took the loan, and the line
 * it puts in the chat box for them to send: the report of the loan taken, naming the lender when
 * the check holds one offer and left for the person to name it when it holds several. The card
 * that follows asks for the day. */
export const TAKEN_ASK_CHIP = 'האם ההלוואה נלקחה?'
export function takenAskDraft(lender: string | null): string {
  return lender === null ? 'לקחתי את ההלוואה של' : `לקחתי את ההלוואה ${fromLender(lender)}.`
}

/** The offers a status names: those in the comparison, then those still waiting on the lender's
 * answer, which are real offers too even though the comparison does not hold them yet. */
function statusOffers(realOffers: number, awaitingOffers: number): string {
  const awaiting =
    awaitingOffers === 1
      ? 'הצעה אחת שמחכה לתשובת הגורם המממן'
      : `${awaitingOffers} הצעות שמחכות לתשובת הגורם המממן`
  if (realOffers === 0) {
    return awaitingOffers === 0 ? 'עדיין בלי הצעה אמיתית' : `עם ${awaiting}`
  }
  const real = realOffers === 1 ? 'עם הצעה אמיתית אחת' : `עם ${realOffers} הצעות אמיתיות`
  return awaitingOffers === 0 ? real : `${real} ועוד ${awaiting}`
}

/** The one step a status names. While the check has no term it is the term, unless the person put
 * the term card aside before setting a ceiling: no card then asks for a term, so the step is the
 * ceiling, which the chip sets. Then the offer that waits on its lender, and otherwise an offer to
 * bring, worded as a condition since the check cannot tell whether the person holds one. A track
 * loaded in a mortgage folder invites no offer, so its status then names no step. */
function statusNextStep(status: CheckStatus, loadedTrack: boolean): string | null {
  if (status.term_months === null) {
    return status.payment_ceiling === null && !status.term_card_open
      ? `הצעד הבא: לקבוע החזר חודשי מרבי, בלחיצה על "${CEILING_CHIP.label}" או ${IN_CHAT_BELOW}.`
      : 'הצעד הבא: לקבוע לכמה חודשים ההלוואה.'
  }
  if (status.awaiting_offers > 0) {
    return 'הצעד הבא: לענות בכרטיס של ההצעה שמחכה לתשובת הגורם המממן, כאן בשיחה.'
  }
  if (loadedTrack) return null
  const another = status.real_offers === 0 ? '' : ' נוספת'
  return `לכשתהיה הצעה${another} מגורם מממן, ${BRING_OFFER}`
}

const BRING_OFFER = `אפשר לתאר אותה ${IN_CHAT_BELOW} או ללחוץ על "${OFFER_SAMPLE.label}".`

/** The step to the offers a rolling check lacks, naming the part it is for; null once each part
 * has an offer, when its next step is a loan's. */
function missingPartStep(missing: Part[]): string | null {
  if (missing.length === 0) return null
  if (missing.length === 1) return `חסרה הצעה ${FOR_PART[missing[0]]}. לכשתהיה, ${BRING_OFFER}`
  return `לכשתהיה הצעה מגורם מממן, ${FOR_PART.regular} או ${FOR_PART.balloon}, ${BRING_OFFER}`
}

/** A rolling check's recommendation in a status: each part's lender, then the two payments. */
function rollingRecommendedLine(
  recommended: NonNullable<RollingStatus['recommended']>,
): string {
  const offers = recommended.offers.map(
    ({ part, lender }) => `${offerLender(lender, null)} ${FOR_PART[part]}`,
  )
  const together = rollingTogetherText(recommended.payment_together, recommended.example_parts)
  return `ההמלצה כרגע: ${offers.join(', ')}. ${together}`
}

/**
 * A status's lines: what the check held, the option it recommended, named as its card names it,
 * with its payment (a grace option's grace payment in parentheses after it), and the
 * next step. A check with no term says so in place of its offers, and that it has no ceiling
 * when it has none. The recommendation has a line only once the check holds a real offer: before
 * that it names an example, which the person did not bring. A rolling check's step names the part
 * that has no offer, after the step of an offer that waits on its lender. A status shown under
 * the check's thumbnail leaves the loan and its months to it (namesLoan false), and its first line
 * says only what the check still lacks or which offers it holds. A check whose person confirmed
 * the loan they took compares no more, so its status is that loan's two lines and nothing else.
 */
export function statusLines(
  status: CheckStatus,
  recommended: {
    track: string
    lender: string
    payment: string
    graceNote: string | null
  } | null,
  mortgage: boolean,
  loadedTrack: boolean,
  namesLoan: boolean,
  taken: { decision: string; standing: string | null } | null,
): string[] {
  if (taken !== null) {
    return taken.standing === null ? [taken.decision] : [taken.decision, taken.standing]
  }
  const { rolling } = status
  const noun = rolling === null ? loanNoun(mortgage) : ROLLING_LOAN
  const loan = `הבדיקה הנוכחית היא של ${noun} בסך ${formatShekels(status.loan_amount)}`
  const offers = statusOffers(status.real_offers, status.awaiting_offers)
  const noCeiling = status.payment_ceiling === null ? ' ובלי החזר חודשי מרבי' : ''
  const lacksTerm = `עדיין בלי מספר חודשים${noCeiling}`
  const named =
    status.term_months === null
      ? `${loan}, ${lacksTerm}`
      : `${loan} ל-${termText(status.term_months)}, ${offers}`
  const unnamed = status.term_months === null ? lacksTerm : offers
  const lines = [`${namesLoan ? named : unnamed}.`]
  if (recommended !== null && status.real_offers > 0) {
    const { track, lender, payment, graceNote } = recommended
    const paid = monthlyPayment(payment)
    const line = graceNote === null ? paid : `${paid} ${graceNote}`
    lines.push(`ההמלצה כרגע: ${track}, ${lender}, ${line}.`)
  }
  if (rolling !== null && rolling.recommended !== null) {
    lines.push(rollingRecommendedLine(rolling.recommended))
  }
  const missing = rolling === null ? null : missingPartStep(rolling.missing)
  const next =
    missing === null || status.awaiting_offers > 0 ? statusNextStep(status, loadedTrack) : null
  return [...lines, ...[next, missing].filter((line) => line !== null)]
}

/** Where a lender's chip in a scenario's table, or a lender named in the reply presenting the
 * recommendation, leads, as its tooltip. */
export const TO_OFFER = 'להצעה בכרטיס ההמלצה'

export const OFFER_FORM_TITLE = 'פרטי הצעה מגורם מממן'
/** The opening line of a form the chat can take the place of: this lead, then a link to the chat.
 * The offer form's link fills the chat box with a sample offer in words. */
export const FORM_INTRO_LEAD = 'אפשר למלא כאן, או '
export const OFFER_IN_WORDS_LINK = `לתאר במילים ${IN_CHAT_BELOW}`
/** An offer as lenders tend to quote it, by its amount, period and monthly payment with no
 * interest rate, each a blank for the person to fill in; the agent works the rate out of the
 * payment. */
export const OFFER_IN_WORDS_SAMPLE =
  'קיבלתי הצעה מ-___: הלוואה של ___ ₪ ל-___ חודשים, בהחזר חודשי של ___ ₪.'
const LOAN_AMOUNT = 'סכום ההלוואה'
/** Beside the amount an offer is priced at in a rolling check, shown under the form's intro. */
export const OFFER_AMOUNT_LABEL = LOAN_AMOUNT
/** The part of a rolling check something is for. */
export const FOR_PART: Record<Part, string> = { regular: 'עבור החלק הרגיל', balloon: 'עבור הבלון' }
/** The amount an offer for the part is priced at, ahead of the box that names the part:
 * "60,000 ₪ ·". */
export const offerAmountText = (plan: RollingPlan, part: Part) => `${formatShekels(plan[part])} ·`
export const OFFER_LENDER_LABEL = 'מי הגורם המממן?'
export const OFFER_MONTHS_LABEL = 'לכמה חודשים לכל היותר?'
/** What an empty box of the offer form shows, so the person sees what goes in it. */
export const OFFER_EXAMPLE = { lender: 'למשל: קרן ההשתלמות', underPrime: '0.5', months: '60' }
export const OFFER_MONTHS_UNIT = 'חודשים'
export const OFFER_METHOD_LABEL = 'איך מחזירים?'
/** The repayment methods the form offers, each by the two names lenders use for it. */
export const OFFER_METHOD_CHOICE: Record<FormMethod, string> = {
  spitzer: 'תשלום חודשי שווה (שפיצר)',
  equal_principal: 'תשלום חודשי יורד (קרן שווה/קבועה)',
  balloon: 'ריבית בלבד כל חודש, הקרן בסוף (בלון חלקי)',
}
export const FORM_METHODS = Object.keys(OFFER_METHOD_CHOICE) as FormMethod[]
/** How the form's line and its sentence say each method, after the period. */
const OFFER_METHOD_SAID: Record<FormMethod, string> = {
  spitzer: 'בתשלומים חודשיים שווים',
  equal_principal: 'בקרן שווה, כשהתשלום יורד עם הזמן',
  balloon: 'בבלון חלקי, כשמשלמים כל חודש ריבית בלבד ואת הקרן בסוף',
}
export const OFFER_GRACE_LABEL = 'כמה חודשי גרייס חלקי? (משלמים רק ריבית)'
/** What the empty grace box shows: an offer has no grace period unless one is typed. */
export const OFFER_GRACE_NONE = 'אין'
export const OFFER_GRACE_INVALID = 'צריך מספר חודשים שלם, קטן ממספר חודשי ההצעה'
/** The grace box's error when the check's term, shorter than the offer's months, bounds it. */
export const offerGracePastTerm = (termMonths: number) =>
  `צריך מספר חודשים שלם, קטן מתקופת ההלוואה של ${termText(termMonths)}`

/** The method and the grace period as the line and its sentence say them; `grace` is the months
 * as written, empty or zero for none. A part not given is left out, and null is neither. */
function repaidSaid(method: FormMethod | null, grace: string): string | null {
  const parts = method === null ? [] : [OFFER_METHOD_SAID[method]]
  if (Number(grace) !== 0) {
    parts.push(`עם גרייס חלקי ${firstMonthsText(grace)}`)
  }
  return parts.length === 0 ? null : parts.join(', ')
}
export const OFFER_LINKED = 'צמוד למדד'
/** The same, said of a rate (ריבית), which Hebrew makes feminine. */
export const LINKED_RATE = 'צמודה למדד'
export const OFFER_ADD_TRACK = '+ מסלול נוסף'
export const OFFER_REMOVE_TRACK = 'הסרת המסלול'

/** How a track of an offer prices its interest: a margin over or under prime, or a fixed rate. */
export type OfferKind = 'prime_plus' | 'prime_minus' | 'fixed'
export const OFFER_KIND_LABEL: Record<OfferKind, string> = {
  prime_plus: 'פריים פלוס',
  prime_minus: 'פריים מינוס',
  fixed: 'ריבית קבועה',
}

/** The names a screen reader gives the boxes of the form's track row, numbered from 1. */
export const offerKindBox = (row: number) => `סוג המסלול ${row}`
export const offerRateBox = (row: number) => `אחוז של מסלול ${row}`

export const OFFER_MAX_TRACKS = 4
export const OFFER_LENDER_MISSING = 'חסר שם הגורם המממן'
export const offerRateInvalid = (kind: OfferKind) => `צריך אחוז בין 0 ל-${OFFER_MAX_RATE[kind]}`
export const OFFER_FIX_ABOVE = 'צריך לתקן את המסומן למעלה'
export const OFFER_TRACK_REPEATED = 'המסלול הזה כבר מופיע למעלה'
export const offerMonthsInvalid = (range: TermRange) =>
  `צריך מספר חודשים שלם בין ${range.min} ל-${range.max}`

/** A track of the offer form once valid: `rate` is an unsigned decimal string. */
export interface OfferTrack {
  kind: OfferKind
  rate: string
  linked: boolean
}

/**
 * The line the chat shows for the offer form's offer, sent beside the offer's fields, which the
 * server saves: a complete offer in the words a typed offer uses, so the conversation the model
 * reads later says what was offered. The lender's name follows its own label, so no reader takes
 * "גורם מממן" for it. Every track says whether it is linked and names its kind by the form's own
 * label: a margin under prime written with a minus sign would read as a dash.
 */
export function offerLine(
  lender: string,
  tracks: OfferTrack[],
  months: number,
  method: FormMethod,
  graceMonths = 0,
): string {
  return offerLineOf(lender, tracksListed(tracks), String(months), method, String(graceMonths))
}

function tracksListed(tracks: OfferTrack[]): string {
  return tracks
    .map(
      (track, index) =>
        `(${index + 1}) ${OFFER_KIND_LABEL[track.kind]} ${track.rate}%, ` +
        (track.linked ? OFFER_LINKED : `לא ${OFFER_LINKED}`),
    )
    .join(' ')
}

/** The offer form's line around its tracks, already written out. */
export function offerLineOf(
  lender: string,
  tracks: string,
  months: string,
  method: FormMethod,
  grace: string,
): string {
  return offerWords(lender, tracks, months, method, grace)
}

/** An offer in the form's words, from the parts known; null is a part not given. The method and
 * the grace period follow the period, and with no period they are said on their own. */
function offerWords(
  lender: string | null,
  tracks: string | null,
  months: string | null,
  method: FormMethod | null,
  grace: string,
): string {
  const period = months === null ? null : `לתקופה של עד ${months} ${OFFER_MONTHS_UNIT}`
  const repaid = repaidSaid(method, grace)
  return [
    'קיבלתי הצעה.',
    ...(lender === null ? [] : [`הגורם המממן: ${lender}.`]),
    ...(tracks === null ? [] : [`${tracks}.`]),
    ...(period === null
      ? repaid === null
        ? []
        : [`ההחזר ${repaid}.`]
      : [`${[period, ...(repaid === null ? [] : [repaid])].join(', ')}.`]),
  ].join(' ')
}

/**
 * What an offer form holds before it is sent, as an offer in words for the person to paste in
 * the chat box: the parts typed so far, each as typed, since nothing has judged them yet. The
 * repayment method is null while it is the one the form opens with, which nobody chose, and
 * `grace` is empty while the form holds no grace period. Null when the form holds no lender, no
 * percentage, no period, no chosen method and no grace period.
 */
export function offerDraft(
  lender: string,
  tracks: OfferTrack[],
  months: string,
  method: FormMethod | null,
  grace: string,
): string | null {
  const unrepaid = repaidSaid(method, grace) === null
  if (lender === '' && tracks.length === 0 && months === '' && unrepaid) return null
  return offerWords(
    lender === '' ? null : lender,
    tracks.length === 0 ? null : tracksListed(tracks),
    months === '' ? null : months,
    method,
    grace,
  )
}

/**
 * The notice for an offer form that closed because the person sent something else: what opens
 * one again, which is the offer chip, or for a form that held something its offer in words,
 * quoted for the person to copy into the chat box.
 */
export function offerFormClosed(held: string | null): string {
  const reopen = 'טופס ההצעה הפתוח נסגר. אפשר לפתוח אותו שוב עם'
  return held === null ? `${reopen} "${OFFER_SAMPLE.label}".` : `${reopen} "${held}"`
}

/** A market chart's title, by series. */
export const CHART_TITLE: Record<ChartShown['series'], string> = {
  prime: 'ריבית הפריים, לפי חודש',
  cpi: 'השינוי החודשי במדד המחירים לצרכן',
}

/** Where a chart's figures come from and how recent they are. */
export function chartSource(series: ChartShown['series'], asOf: string): string {
  return series === 'prime'
    ? `לפי נתוני בנק ישראל, נכון ל-${formatDate(asOf)}`
    : `לפי נתוני הלשכה המרכזית לסטטיסטיקה, עד ${formatMonth(asOf)}`
}

/** A scenario table's headings: two figures, each in a column for today and one for the
 * scenario. */
export const SCENARIO_HEADINGS = {
  option: 'אפשרות',
  highest: 'החזר מרבי',
  total: 'סך התשלומים',
  today: 'היום',
  scenario: 'בתרחיש',
} as const

/** The hint of a total today the table of figures marks against the cheapest one. */
export const notableGapHint = (low: number, high: number) =>
  `יקר ב-${low}% עד ${high}% מסך התשלומים הזול ביותר בתנאי היום`
export const largeGapHint = (percent: number) =>
  `יקר ביותר מ-${percent}% מסך התשלומים הזול ביותר בתנאי היום`

/** The table of a mortgage folder's tracks priced at the bank average of their kind. */
/** The comparison's title, note and its "today" column, for a mortgage held and for a bank's
 * offer. */
export const REFINANCE_WORDING = {
  held: {
    title: 'מיחזור לריבית הממוצעת בבנקים',
    basis:
      'אומדן לפי הריבית הממוצעת ולא הצעה של בנק, ' +
      'לפני עמלת פירעון מוקדם ושאר עלויות המיחזור.',
    today: 'היום',
    difference: 'חיסכון בסך התשלומים',
  },
  offer: {
    title: 'ההצעה מול הריבית הממוצעת בבנקים',
    basis: 'אומדן לפי הריבית הממוצעת בבנקים, ולא הצעה של בנק אחר.',
    today: 'בהצעה',
    difference: 'הפרש בסך התשלומים',
  },
} as const
export const REFINANCE_HEADINGS = {
  track: 'מסלול',
  rate: 'ריבית',
  payment: 'החזר חודשי',
  average: 'ממוצע',
  atAverage: 'בממוצע',
  total: 'כל המשכנתא',
} as const

/** The mark on a difference that covers only the months up to a track's rate change, and the note
 * under the table that explains it, by the track's name and the month of the change. */
export const REFINANCE_UNTIL_CHANGE_MARK = ' *'
export function refinanceUntilChangeNote(name: string, month: string): string {
  return (
    `* ב${name} הריבית משתנה ב-${month}, והריבית אחריה אינה ידועה. ` +
    'ההפרש שלו הוא עד אז: מה שישולם ומה שיישאר לשלם.'
  )
}

/** What the difference's column shows where there is none: a track the average would not lower,
 * or a mortgage with no track above its average. */
export const REFINANCE_NO_DIFFERENCE = '—'

/** Where a track's rate stands when refinancing to the average would not lower it. */
export const REFINANCE_NOT_LOWER = { similar: 'דומה לממוצע', below: 'מתחת לממוצע' } as const

/** Why a track has no comparison: a prime track's average needs the entered margin. */
export function refinanceNotCompared(
  reason: 'rate_changes' | 'no_average',
  prime: boolean,
): string {
  const why =
    reason === 'rate_changes'
      ? 'הריבית משתנה'
      : prime
        ? 'לא הוזן מרווח ממוצע מהפריים'
        : 'אין ממוצע'
  return `לא הושווה: ${why}`
}

/** The hint of an average: a prime track's is prime plus the average margin. */
export function refinanceAverageHint(month: string, prime: boolean): string {
  return `${prime ? 'פריים ועוד המרווח הממוצע, ' : ''}נכון ל-${month}`
}

export const REFINANCE_RECALLED = 'ההשוואה הזאת כבר מוצגת בשיחה, והמספרים שלה לא השתנו.'
export const TO_REFINANCE = 'לטבלת ההשוואה'

/** In place of a scenario figure equal to today's, with the words a screen reader says. */
export const SCENARIO_SAME = { mark: '↔️', label: 'ללא שינוי' } as const

/** The scenario form of each movement: its title, its opening line, its box's label and the
 * line's subject. */
export const SCENARIO_FORM: Record<
  ScenarioMovement,
  { title: string; intro: string; label: string; subject: string }
> = {
  prime: {
    title: 'סימולציה למקרה שהפריים יעלה',
    intro:
      'הצעות בריבית פריים משתנות עם הפריים. כדי לראות מה יקרה להן, כתבו בכמה אחוזים הפריים יעלה בכל שנה, ונציג טבלה כמו זו שלמעלה.',
    label: 'עלייה בפריים בכל שנה',
    subject: 'הפריים',
  },
  cpi: {
    title: 'סימולציה למקרה שהמדד יעלה',
    intro:
      'הצעות צמודות למדד משתנות עם המדד. כדי לראות מה יקרה להן, כתבו בכמה אחוזים המדד יעלה בכל שנה, ונציג טבלה כמו זו שלמעלה.',
    label: 'עלייה במדד בכל שנה',
    subject: 'המדד',
  },
}
/** The form an admin enters the Bank of Israel's average margin on mortgage prime tracks in. */
export const PRIME_AVERAGE_FORM = {
  title: 'ממוצע המרווח במסלולי פריים במשכנתאות',
  intro:
    'הערך מהדוח החודשי של בנק ישראל על הלוואות לדיור: המרווח הממוצע מהפריים במסלול בריבית משתנה לא צמודה. מרווח מתחת לפריים נכתב עם מינוס, למשל ‎-0.59.',
  margin: 'מרווח מהפריים',
  month: 'החודש שהדוח מתאר',
  monthHint: 'הדוח מתפרסם בחודש שאחריו, כך שבדרך כלל זה החודש הקודם.',
  save: 'שמירה',
  marginRefused: 'יש לכתוב מספר עם עד שתי ספרות אחרי הנקודה, למשל ‎-0.59',
  monthRefused: 'יש לבחור את החודש שהדוח מתאר',
}

/** The line the prime average form sends: the margin with its sign, and the month as MM/YYYY. */
export function primeAverageLine(margin: string, month: string): string {
  const [year, monthOfYear] = month.split('-')
  const signed = margin.startsWith('-') ? margin : `+${margin}`
  return `ממוצע משכנתאות פריים: פריים ${signed}% לחודש ${monthOfYear}/${year}`
}

export const SCENARIO_RUN = 'בדיקה'
export const SCENARIO_RISE_REFUSED = 'יש לכתוב מספר, למשל 1 או 2.5'

/** The line a scenario form sends, which the agent prices as a scenario. */
export function scenarioLine(movement: ScenarioMovement, rise: string): string {
  return `סימולציה: ${SCENARIO_FORM[movement].subject} יעלה ${rise}% בשנה`
}

/** How a yearly change reads: a rise, a fall or none, its size to two decimals at most. */
function yearlyMove(change: string, rise: string, fall: string, none: string): string {
  const negative = change.startsWith('-')
  const magnitude = roundedPercent(negative ? change.slice(1) : change, 2)
  if (magnitude === '0') return none
  return `${negative ? fall : rise}${magnitude}% בשנה`
}

/**
 * A movement taken from the last years, with the yearly figure the engine computed from them:
 * "יעלה" for a rise, "ישתנה" with the figure's sign for a fall or none.
 */
function likeLastYears(subject: string, years: number, change: string): string {
  const rising = !change.startsWith('-') && roundedPercent(change, 2) !== '0'
  const figure = change.startsWith('-')
    ? `-${roundedPercent(change.slice(1), 2)}`
    : roundedPercent(change, 2)
  return `${subject} ${rising ? 'יעלה' : 'ישתנה'} כמו ב-${years} השנים האחרונות (${figure}% בשנה)`
}

/** A scenario's title, naming how it moves the CPI and prime. */
export function scenarioTitle(scenario: ScenarioShown['scenario']): string {
  const cpi =
    scenario.cpi_like_last_years === null
      ? yearlyMove(scenario.cpi_per_year, 'המדד יעלה ', 'המדד ירד ', 'המדד לא ישתנה')
      : likeLastYears('המדד', scenario.cpi_like_last_years, scenario.cpi_per_year)
  const prime =
    scenario.prime_like_last_years === null
      ? yearlyMove(scenario.prime_per_year, 'הפריים יעלה ב-', 'הפריים ירד ב-', 'הפריים לא ישתנה')
      : likeLastYears('הפריים', scenario.prime_like_last_years, scenario.prime_per_year)
  return `אם ${cpi} ו${prime}`
}

/** The column headings of a chart's table for screen readers. */
export const CHART_MONTH = 'חודש'
export const CHART_VALUE: Record<ChartShown['series'], string> = { prime: 'פריים', cpi: 'שינוי' }

/** The accessible name of the border that widens the card pane. */
export const RESIZE_CARD = 'שינוי רוחב חלונית ההמלצה'

export const ARCHIVED_TITLE = 'הבדיקה נסגרה והועברה לארכיון.'
export const CLONED_TITLE = 'הבדיקה שוכפלה לבדיקה נפרדת.'
export const OPEN_CLONE = 'מעבר לבדיקה החדשה'

/** The line over the checks created for the tracks of the person's existing mortgage. */
export const TRACKS_ADDED = 'מסלולי משכנתא נוספו:'
/** The hover text of a created track's link: what the check holds. */
export const createdTrackTitle = (name: string, amount: string, months: number) =>
  `${name}: ${amount}, ${termText(months)}`
const ROMAN_NUMERALS: [number, string][] = [
  [10, 'X'],
  [9, 'IX'],
  [5, 'V'],
  [4, 'IV'],
  [1, 'I'],
]
/** position is 1-based, and a call loads at most twelve tracks. */
const romanNumeral = (position: number) => {
  let rest = position
  let numeral = ''
  for (const [value, letters] of ROMAN_NUMERALS) {
    for (; rest >= value; rest -= value) numeral += letters
  }
  return numeral
}
/**
 * A loaded track's short label: the number in the bank's name for it ("מסלול 11" is 11), else its
 * place in the person's text in Roman numerals, which no bank's track number can be mistaken for.
 */
export const trackLabel = (name: string | null, position: number) =>
  name?.match(/\d+/)?.[0] ?? romanNumeral(position)
/** A skipped track by the person's name for it, else by its place in Roman numerals. */
export const trackSkipped = (name: string | null, position: number, why: string) =>
  `${name ?? `מסלול ${romanNumeral(position)}`} לא נוסף: ${why}`
export const SKIP_REASONS = {
  ended: 'המסלול הסתיים',
  amount: 'היתרה מחוץ לטווח 1,000 עד 10,000,000 ₪',
  rate: 'הריבית מחוץ לטווח שהמערכת מחשבת',
  term: 'נותרו יותר מ-360 חודשים',
  change: 'מועד שינוי הריבית חל עד התשלום הקרוב',
  failed: 'לא ניתן היה ליצור את הבדיקה',
} as const satisfies Record<Exclude<TrackSkipped['reason'], 'missing'>, string>
export const MISSING_FIELDS = {
  rate: 'ריבית',
  amount_left: 'יתרת קרן',
  end: 'מועד סיום',
  next_change_month: 'מועד שינוי הריבית',
} as const satisfies Record<TrackSkipped['missing'][number], string>
export const missingText = (fields: string[]) => `חסר: ${fields.join(', ')}`

/** Why a described track was not loaded: the figures it lacks, or the limit it passes. */
export function skipReasonText(track: TrackSkipped): string {
  if (track.reason === 'missing') return missingText(track.missing.map((f) => MISSING_FIELDS[f]))
  return SKIP_REASONS[track.reason]
}

/** A track loaded with no name of its own in the person's text. */
export const TRACK_LOADED_DEFAULT_NAME = 'מסלול משכנתא'
export const trackLoaded = (
  name: string,
  amount: string,
  months: number,
  rateText: string,
  linkedText: string | null,
) => {
  const linked = linkedText === null ? '' : `, ${linkedText}`
  return `נטען ${name}: ${amount}, ${termText(months)}, ${rateText}${linked}.`
}
export const rateChangesOn = (month: string) => ` הריבית תתעדכן ב-${month}.`
export const paymentDiffers = (computed: string, bank: string) =>
  ` ההחזר שחישבתי, ${computed} ₪, שונה מההחזר שמסר הבנק, ${bank} ₪; כדאי לבדוק את הנתונים שנקראו.`

/** The line under a loaded track's note naming the check it was pasted into; the page renders
 * the title after the prefix as a link to that check. */
export const TRACK_SOURCE_PREFIX = 'מתוך: '

export function trackSourceLine(title: string): string {
  return `${TRACK_SOURCE_PREFIX}${title}`
}

export const TRACK_SOURCE_DELETED = 'מתוך בדיקה שנמחקה'

/**
 * The opening line of a check loaded from a track of the person's mortgage: its rate in the
 * option card's words, a changing rate as the fixed rate it holds until its change month, and
 * both first payments when code's differs from the bank's.
 */
export function loadedTrackText(track: TrackLoaded): string {
  const rate =
    track.rate_kind === 'prime'
      ? `${RATE_KIND.prime}, ${rateTodayLine(track.rate_today)}`
      : `${RATE_KIND.fixed} ${decimalText(track.rate_today)}%`
  let text = trackLoaded(
    track.name ?? TRACK_LOADED_DEFAULT_NAME,
    formatShekels(track.amount),
    track.term_months,
    rate,
    // A prime track is unlinked as a rule, so only a linked one has its linkage said.
    track.cpi_linked ? CPI_LINKED : track.rate_kind === 'prime' ? null : NOT_LINKED,
  )
  if (track.rate_kind === 'changing') {
    if (track.next_change_month === null) throw new Error('a changing track has no change month')
    text += rateChangesOn(formatMonth(track.next_change_month))
  }
  if (track.payment !== null) {
    text += paymentDiffers(formatAmount(track.payment.computed), formatAmount(track.payment.bank))
  }
  return text
}

/** In place of a total, on the card of a track whose rate changes to one not known today. */
export const untilChangeLine = (months: number, paid: string, balance: string) =>
  `ב-${months} החודשים עד שינוי הריבית ישולמו ${paid} ₪, והיתרה אז ${balance} ₪. ` +
  'הריבית לאחר מכן אינה ידועה.'

/** The closing line of a check the person archived. */
export function manualArchiveLine(at: Date): string {
  return `ב-${formatDay(at)} הבדיקה הועברה לארכיון ידנית.`
}

/** Shown in an empty money field. */
export const NOT_COUNTED_YET = 'עוד לא הוזן'
/** The accessible name of the button that opens a field's hint. */
export const HINT_LABEL = 'הסבר'
export const NOT_A_NUMBER = 'אפשר להקליד רק מספר, למשל 12,500'
export const refused = (reason: string) => `הערך לא התקבל: ${reason}`
export const saveFailed = (message: string) => `השמירה לא הצליחה: ${message}`

/** Opens the check's two finances figures for editing. */
export const EDIT_FINANCES = 'עריכה'
export const CEILING_LABEL = 'החזר חודשי מרבי'
export const CEILING_NOT_SET = 'לא נקבע'

/** How a ceiling derived from the finances was reached: the lower of its two caps, in words. */
export function ceilingFormula(basis: CeilingBasis, finances: Finances): string {
  const { net_fixed_income: income, fixed_expenses: expenses } = finances
  if (income === null || expenses === null) {
    throw new Error('a derived ceiling needs both finances figures')
  }
  if (exceeds(basis.ceiling_by_disposable_income, basis.ceiling_by_income_share)) {
    return `(${roundedPercent(basis.income_percent, 1)}% מהכנסה של ${formatShekels(income)})`
  }
  return (
    `(${roundedPercent(basis.disposable_percent, 1)}% מההפרש בין הכנסה של ` +
    `${formatShekels(income)} להוצאות של ${formatShekels(expenses)})`
  )
}
export const CEILING_SOURCE = {
  stated: 'לפי מה שאמרת',
  finances: 'לפי ההכנסה וההוצאות',
} as const satisfies Record<CeilingSource, string>

/** The person's message for a figure edited in the finances panel; the agent's prompt quotes
 * it. */
export function updateLine(label: string, amount: string): string {
  return `עודכן: ${label} ${amountText(amount)}`
}

export const OPENING_TITLE = 'פרטי ההלוואה'
/** Under the opening card's title: what this card settles, and what the check does after it. */
export const OPENING_EXPLANATION =
  'קודם נגדיר את סוג ההלוואה ואת הסכום. בשלבים הבאים נשווה הצעות אמיתיות מגורמים מממנים, או' +
  ' נלמד מהצעות לדוגמא.'
export const OPENING_TYPE_LABEL = 'סוג ההלוואה'
export const OPENING_GOAL_LABEL = 'מטרה (לא חובה)'
export const OPENING_GOAL_HINT = GOAL_USE
/** Beside the goal's label: how many of the characters it may hold are typed. */
export const goalCount = (typed: number) => `${typed} / ${GOAL_MAX_LENGTH}`
export const OPENING_AMOUNT_LABEL = LOAN_AMOUNT

// The engine's MIN_PRINCIPAL and MAX_PRINCIPAL, in
// mcp-server/src/loan_engine/domain/limits.py.
export const LOAN_MIN_AMOUNT = '10000'
export const LOAN_MAX_AMOUNT = '10000000'

export const OPENING_AMOUNT_INVALID =
  `צריך סכום הלוואה בין ${formatAmount(LOAN_MIN_AMOUNT)} ל-${formatShekels(LOAN_MAX_AMOUNT)}`

/** The most the large banks publish for a loan with no collateral; a regular or rolling check
 * that borrows more is sent only once the person says to go on. */
export const LARGE_LOAN_AMOUNT = '250000'
export const LARGE_LOAN_WARNING =
  `גופים מממנים בדרך כלל לא נותנים יותר מ-${formatShekels(LARGE_LOAN_AMOUNT)} בהלוואה ללא ` +
  'מישכון נכס.'
export const LARGE_LOAN_GO_ON = 'להמשיך בכל זאת בסכום הזה'

/** The boxes of the opening card's rolling type. */
export const ROLLING_LABELS: Record<keyof RollingAmounts, string> = {
  price: 'כמה עולה הרכב המתוכנן לרכישה?',
  own_capital: 'כמה כסף יש לך לשים? (כולל תמורה מרכב נוכחי)',
  years: 'בעוד כמה שנים הרכב מתוכנן להימכר?',
  sale_price: 'בכמה הוא יימכר אז, להערכתך?',
}
/** In the empty box of the years, so the question above it stays on one line of a phone. */
export const ROLLING_YEARS_PLACEHOLDER = 'אפשר לשנות בהמשך'

/** The link of the line that opens those boxes: it sends ROLLING_CHAT_LINE. */
export const ROLLING_CHAT_LINK = `לבנות את התכנית יחד ${IN_CHAT_BELOW}`
/** The person's message that asks to build a rolling plan in the chat. */
export const ROLLING_CHAT_LINE = "אני רוצה לבנות הלוואה מתגלגלת יחד בצ'אט."

/** The two loans the opening card's amounts make, a line each under their heading, and what the
 * sale then leaves. */
export function rollingPreview(months: number, regular: string, balloon: string, own: string) {
  return {
    heading: `ייבדקו שתי הלוואות ל-${months} חודשים:`,
    regular: `רגילה של ${formatShekels(regular)}, שמחזירה את ירידת הערך.`,
    balloon: `בלון של ${formatShekels(balloon)}, שנפרע ממכירת הרכב.`,
    outcome: `אחרי המכירה ${keptAfterSale(own)}`,
  }
}

/** The agent's ROLLING_YEARS, in backend/src/loan_agent/domain/models.py. */
export const ROLLING_MIN_YEARS = 1
export const ROLLING_MAX_YEARS = 7
/** The least a rolling plan borrows, the smallest loan for each of its two parts. */
export const ROLLING_MIN_BORROWED = sumAmounts([LOAN_MIN_AMOUNT, LOAN_MIN_AMOUNT])

/** Under the box of a rolling plan's amount that breaks a limit: the limit it breaks. */
export const ROLLING_LIMITS = {
  years: `צריך מספר שנים שלם, בין ${ROLLING_MIN_YEARS} ל-${ROLLING_MAX_YEARS}`,
  notAnAmount: 'צריך סכום בספרות, גדול מאפס',
  borrowsTooLittle:
    `הסכום שיש לך לשים צריך להיות נמוך ממחיר הרכב ב-${formatShekels(ROLLING_MIN_BORROWED)} לפחות`,
  regularTooSmall:
    `מחיר המכירה צריך להיות נמוך ממחיר הרכב היום ב-${formatShekels(LOAN_MIN_AMOUNT)} לפחות`,
  noBalloon:
    'מחיר המכירה צריך להיות גבוה מהסכום שיש לך לשים. בלי זה אין בלון, ואפשר לבדוק הלוואה רגילה.',
  balloonTooSmall:
    `מחיר המכירה צריך להיות גבוה מהסכום שיש לך לשים ב-${formatShekels(LOAN_MIN_AMOUNT)} לפחות`,
  regularTooLarge:
    `מחיר הרכב יכול להיות גבוה ממחיר המכירה ב-${formatShekels(LOAN_MAX_AMOUNT)} לכל היותר`,
  balloonTooLarge:
    `מחיר המכירה יכול להיות גבוה מהסכום שיש לך לשים ב-${formatShekels(LOAN_MAX_AMOUNT)} לכל היותר`,
} as const
/** Under the box whose value the agent refused, though the card's own limits took it. */
export const ROLLING_VALUE_REFUSED = 'אי אפשר לבנות תכנית עם הערך הזה'
/** Under the boxes when the plan was refused with no value at fault. */
export const ROLLING_NOT_BUILT = 'התכנית לא נבנתה. אפשר לשנות את הסכומים או לנסות שוב.'

/** The person's message for the opening card, with the loan's goal when it has one; the agent's
 * prompt quotes this form. */
export function openingLine(purpose: string | null, amount: string, mortgage: boolean): string {
  const loan = `${loanNoun(mortgage)} בסך ${formatShekels(amount)}`
  return mortgage || purpose === null ? loan : `${purpose}: ${loan}`
}

/** The person's message for the opening card of a rolling check: its four amounts, with the
 * check's goal when it has one. */
export function rollingLine(plan: RollingAmounts, purpose: string | null): string {
  const amounts =
    `${ROLLING_LOAN}: מחיר הקנייה ${formatShekels(plan.price)}, ` +
    `הון עצמי ${formatShekels(plan.own_capital)}, מספר שנים ${plan.years}, ` +
    `שווי במכירה ${formatShekels(plan.sale_price)}`
  return purpose === null ? amounts : `${purpose}: ${amounts}`
}

/** Beside the term card's confirm button: its figures are a calculation, not an offer. The
 * first words are set apart in bold, so they are what the eye catches. */
export const NOT_AN_OFFER = 'לא הצעה:'
export function termMarketLine(market: TermMarket): string {
  const kind = market.mortgage === true ? 'למשכנתאות בריבית קבועה לא צמודה' : 'להלוואות'
  return (
    `חישוב לפי הריבית הממוצעת ${kind}, ${market.rate}% ` +
    `(בנק ישראל, ${formatMonth(market.month)})`
  )
}
/** The same note on a phone, where the confirm row leaves little beside its buttons: the source
 * and the rate alone, on the two lines the note stands in there, the first after NOT_AN_OFFER. */
export function termMarketShortLine(market: TermMarket): string {
  return `חושב לפי\nממוצע בנק ישראל, ${market.rate}%`
}

/** The control for a person who cannot name a comfortable payment, a button on the ceiling
 * question; sent as their message, as it is, it starts the help with the ceiling. */
export const PAYMENT_PLANNING = 'תכנון ההחזר'
const SAMPLES_LABEL = 'דוגמאות'
/** The chip that asks the model for example loans of the check's amount and term, naming the
 * examples a loan gets and the ones a track of a mortgage gets. */
const SAMPLES_CHIPS = {
  loan: {
    label: SAMPLES_LABEL,
    text:
      'אפשר לראות דוגמאות להלוואה כזו? פריים, ריבית קבועה לא צמודה, וריבית קבועה צמודה למדד כמו' +
      ' בהלוואה מקרן פנסיה או השתלמות',
  },
  mortgage: {
    label: SAMPLES_LABEL,
    text: 'אפשר לראות דוגמאות למסלול כזה? ריבית קבועה לא צמודה, וריבית קבועה צמודה למדד',
  },
}
export function samplesChipOf(mortgage: boolean): { label: string; text: string } {
  return mortgage ? SAMPLES_CHIPS.mortgage : SAMPLES_CHIPS.loan
}

/** The offer form's button for a person with no offer yet, and the line it answers the form with:
 * it draws the eye to the examples and offer chips, and the person decides which way to go. */
export const NO_OFFER_YET = 'אין לי עדיין הצעה'

/** The offer form's button where it has no no-offer button, and the line it answers the form
 * with: the way out for a person who opened the form by mistake. */
export const OFFER_CANCEL = 'ביטול'
/** The lines that close the offer form with no offer; nothing answers either. */
export const OFFER_FORM_CLOSING_LINES: readonly string[] = [NO_OFFER_YET, OFFER_CANCEL]

/** The chat's line for offer forms the person opened with the offer chip and declined, which
 * opens to their entries. */
export function declinedFormsLine(rounds: number): string {
  return rounds === 1 ? 'טופס ההצעה נפתח ונסגר' : `טופס ההצעה נפתח ונסגר ${rounds} פעמים`
}

/** The chip that lets a person with no ceiling yet state one; a tap fills the input for them to
 * finish with the amount. */
export const CEILING_CHIP = {
  label: 'החזר חודשי',
  text: 'ההחזר החודשי המקסימלי שלי הוא:',
}

/** The refinancing chip of a mortgage folder that holds tracks; a tap fills the input, for the
 * person to send or to narrow to some tracks, since the model answers it. */
export const REFINANCE_CHIP = {
  label: 'כדאיות מיחזור',
  text:
    'אם אמחזר את המסלולים שלי לריבית הממוצעת בשוק, מה יהיה ההחזר החודשי, ' +
    'וכמה אחסוך בסך התשלומים, אם בכלל?',
}

/** The margin of a prime reading; a prime reading always carries one. */
function primeSpread(reading: Reading): string {
  const { prime_spread: spread } = reading.track
  if (spread === null) throw new Error(`a ${reading.kind} reading has no prime spread`)
  return String(spread)
}

/** The decimals the chat shows of a reading's rate. A lender states a rate to three, and a rate
 * found from a typed payment on a large loan needs the third to give that payment back. */
const RATE_DECIMALS = 3

/** A margin over prime as a signed percent, "+ 5.83%"; a margin below prime reads "− 0.25%". */
function marginText(spread: string): string {
  const below = spread.startsWith('-')
  return `${below ? '−' : '+'} ${roundedPercent(below ? spread.slice(1) : spread, RATE_DECIMALS)}%`
}

/** How a reading prices the loan, by its kind; a rate fixed by the payment alone is approximate. */
export function readingText(reading: Reading): string {
  const rate = roundedPercent(reading.total_rate, RATE_DECIMALS)
  const about = reading.approximate ? 'כ-' : ''
  switch (reading.kind) {
    case 'prime_margin':
      return `ריבית פריים ${marginText(primeSpread(reading))}`
    case 'prime_total':
      return `ריבית כוללת ${rate}% היום (פריים ${marginText(primeSpread(reading))})`
    case 'fixed_unlinked':
      return `ריבית קבועה ${about}${rate}%, לא ${LINKED_RATE}`
    case 'fixed_linked':
      return `ריבית קבועה ${about}${rate}%, ${LINKED_RATE}`
  }
}

/** A reading as a choice on the card: a fixed reading leaves out a rate the card's first line
 * already states, the rate the payment amounts to. */
export function readingChoiceText(reading: Reading, paymentRate: string | null): string {
  const stated =
    paymentRate !== null &&
    roundedPercent(reading.total_rate, RATE_DECIMALS) === roundedPercent(paymentRate, RATE_DECIMALS)
  if (!stated) return readingText(reading)
  switch (reading.kind) {
    case 'fixed_unlinked':
      return `ריבית קבועה, לא ${LINKED_RATE}`
    case 'fixed_linked':
      return `ריבית קבועה, ${LINKED_RATE}`
    case 'prime_margin':
    case 'prime_total':
      return readingText(reading)
  }
}

/** How the balloon of a described offer is repaid, on the amount its lender quoted. */
export const balloonRepaymentText = (amount: string) =>
  `כל חודש ריבית בלבד, והקרן, ${formatShekels(amount)}, בסוף`

/** What a balloon's reading pays each month, for an offer that states no payment. */
export const readingPaymentText = (reading: Reading) =>
  monthlyPayment(formatShekels(reading.first_payment))

export const READING_BEHAVIOUR = {
  prime_margin: 'משתנה עם הפריים',
  prime_total: 'משתנה עם הפריים',
  fixed_unlinked: 'החזר קבוע',
  fixed_linked: 'עולה עם המדד',
} as const satisfies Record<ReadingKind, string>

/** The reading's loan and, for a prime reading, how its rate adds up to the total today. */
function readingSentences(
  lead: string,
  reading: Reading,
  prime: string,
  rateAsOf: string,
): string[] {
  const sentences = [`${lead} הלוואה ב${readingText(reading)}.`]
  if (reading.kind === 'prime_margin' || reading.kind === 'prime_total') {
    const sum = marginText(primeSpread(reading)).replace('%', '')
    sentences.push(
      `ריבית הפריים נכון ל-${formatDate(rateAsOf)} היא ${prime}%, כך שהריבית` +
        ` הכוללת היום היא ${roundedPercent(reading.total_rate, RATE_DECIMALS)}% (${prime} ${sum}).`,
    )
  }
  return sentences
}

/** How the quoted payment identified a reading: the loan, how a prime reading's rate adds up to
 * the total, and that the payment given matches. */
export function identificationText(
  reading: Reading,
  prime: string,
  rateAsOf: string,
  monthlyPayment: string,
): string {
  return [
    ...readingSentences('זיהיתי שזו', reading, prime, rateAsOf),
    `ההחזר שמסרת, ${formatShekels(monthlyPayment)}, תואם לחישוב הזה.`,
  ].join(' ')
}

/** The loan of an offer saved before the check's loan or term moved past its quote. */
export const heldOfferText = (reading: Reading, prime: string, rateAsOf: string) =>
  readingSentences('ההצעה היא', reading, prime, rateAsOf).join(' ')

/** The reply to an offer whose reading the agent identified and saved; an offer quoted on more
 * than the check's loan says which amount the check prices. */
export function identifiedText(offer: OfferIdentified): string {
  const sentences = [
    identificationText(offer.reading, offer.prime, offer.rate_as_of, offer.monthly_payment),
  ]
  const { quoted_amount: quoted, loan_amount: loan } = offer
  if (exceeds(quoted, loan) || exceeds(loan, quoted)) {
    sentences.push(
      `ההצעה ניתנה על ${formatShekels(quoted)}; בבדיקה היא מחושבת על סכום ההלוואה,` +
        ` ${formatShekels(loan)}.`,
    )
  }
  return sentences.join(' ')
}

export const OFFER_UNRECOGNIZED =
  'לא זיהיתי את סוג ההלוואה. בקשו יותר פרטים - האם ההלוואה מבוססת פריים? ריבית קבועה צמודה' +
  ' למדד?'

/** What a payment with no stated rate is worth as a fixed annual rate today. */
export function equivalentRateText(rate: string): string {
  return `ההחזר הזה שקול לריבית של כ-${roundedPercent(rate, RATE_DECIMALS)}% לשנה.`
}

/** The flag beside a rate above the bank average on consumer loans; null for a usual rate. */
export function rateFlagText(level: RateLevel, rate: string, average: string): string | null {
  const bank = `הממוצע בבנקים, כ-${roundedPercent(average, 1)}%`
  switch (level) {
    case 'usual':
      return null
    case 'high':
      return `מעל ${bank}`
    case 'veryHigh':
      return `פי ${timesOf(rate, average)} מ${bank}`
  }
}

/** What the lender's own words suggest about the loan; null when no word of theirs does. */
export function wordsSuggestText(
  likely: ReadingKind | null,
  typeWords: TypeWord[],
  lender: string,
): string | null {
  if (typeWords.includes('linked') && likely !== 'fixed_unlinked') {
    return (
      'בגלל המילה "צמוד", סביר שהריבית קבועה וההלוואה צמודה למדד, כך שההחזר יעלה עם המדד.' +
      ` כדאי לוודא זאת מול ${lender}.`
    )
  }
  if (typeWords.includes('fixed')) {
    return (
      'בגלל המילה "קבוע", סביר שההלוואה אינה צמודה למדד ושההחזר לא ישתנה. גורמים מממנים משתמשים' +
      ' במילה הזו גם כשרק הריבית קבועה וההחזר עדיין עולה עם המדד, ולכן כדאי לוודא זאת מול' +
      ` ${lender}.`
    )
  }
  return null
}

/** Leads the lender's name, which the card writes in bold after it. */
export const LENDER_QUESTION_LEAD = 'כדי להשוות את ההצעה הזאת לאחרות, צריך לשאול את'

const PRIME_READINGS: readonly ReadingKind[] = ['prime_margin', 'prime_total']

/** Asks only what tells the card's readings apart: the engine leaves out a reading it cannot
 * price, and an answer naming that loan type would match no choice. */
function lenderTypeQuestion(readings: Reading[]): string {
  const prime = readings.some((reading) => PRIME_READINGS.includes(reading.kind))
  const fixed = readings.some((reading) => !PRIME_READINGS.includes(reading.kind))
  if (prime && fixed) return 'האם הריבית קבועה או תלויה בריבית הפריים, והאם ההלוואה צמודה למדד?'
  if (fixed) return 'האם ההלוואה צמודה למדד?'
  if (prime) return 'האם הריבית תלויה בריבית הפריים?'
  throw new Error('an offer awaiting its type has no reading')
}

/** The question to put to the lender; it names the monthly payment when the person gave one. */
export function lenderQuestion(payment: string | null, readings: Reading[]): string {
  const type = lenderTypeQuestion(readings)
  if (payment === null) return type
  return `האם ההחזר החודשי של ${formatShekels(payment)} נשאר זהה עד סוף ההלוואה? ${type}`
}

export const COPY_QUESTION = 'העתקה'
export const SEND_BY_WHATSAPP = 'שליחה בוואטסאפ'
/** Open and fold the lender's question, which a phone's card shows folded to two lines. */
export const SHOW_WHOLE_QUESTION = '▾ הצג עוד'
export const FOLD_QUESTION = '▴ הצג פחות'
export function readingsTitle(lender: string): string {
  return `מה ענה ${lender}?`
}
export const MOST_LIKELY = 'הסביר ביותר'
export const READING_MISSING = 'צריך לבחור אחת מהאפשרויות'
/** A fixed line that older checks hold among the person's messages, asking for another offer. */
export const CONTINUE_TO_ANOTHER_OFFER = 'המשך להצעה נוספת עד לבירור השאלה'

export const READINGS_CLOSING =
  'אפשר להמשיך בינתיים בשיחה. כשתגיע התשובה, אפשר לחזור לכאן מהעיגול הצהוב שליד הבדיקה.'

/** The person's message for a confirmed reading; the agent's prompt reads its "אישור:". */
export const confirmedReadingLine = (reading: Reading) =>
  confirmedReadingLineOf(readingText(reading))
/** A confirmed reading's line around the reading, already written out. */
export const confirmedReadingLineOf = (reading: string) => `אישור: ${reading}`

/** A readings card's line once its awaiting offer became a saved offer by this reading. */
export const settledReadingText = (reading: Reading) => `אושר: ${readingText(reading)}.`

/** What of the check an awaiting offer's quote does not cover, so its lender is asked to lend it
 * on the same terms: the loan amount, the term, or both. */
export interface LenderGap {
  amount: boolean
  term: boolean
}

/** The part of the check the lender is asked to lend: "45,000 ₪", "54 חודשים" or
 * "45,000 ₪ ל-54 חודשים"; the check has a term whenever a quote's term does not reach it. */
export function askedText(gap: LenderGap, loan: string, termMonths: number | null): string {
  if (!gap.term) return formatShekels(loan)
  if (termMonths === null) throw new Error('a term gap on a check with no term')
  const term = termText(termMonths)
  return gap.amount ? `${formatShekels(loan)} ל-${term}` : term
}

/** How the amount or the term an offer quotes differs from the check's, naming only what
 * differs; an open-term quote states its longest term. */
export function gapText(
  gap: LenderGap,
  quoted: { amount: string; term_months: number; max_term_months?: number | null },
  loan: string,
  termMonths: number | null,
): string {
  const max = quoted.max_term_months
  const quotedTerm = max == null ? `ל-${termText(quoted.term_months)}` : `עד ${termText(max)}`
  const side = (amount: string, term: string | null) =>
    [gap.amount ? `על ${formatShekels(amount)}` : null, gap.term ? term : null]
      .filter((part) => part !== null)
      .join(' ')
  const checkTerm = termMonths === null ? null : `ל-${termText(termMonths)}`
  return `ההצעה ${side(quoted.amount, quotedTerm)}, הבדיקה ${side(loan, checkTerm)}.`
}

/** The question to put to a lender whose quote does not cover the check. */
export const lenderGapQuestion = (asked: string) => `האם תוכלו להציע ${asked} באותם תנאים?`

export const COVERS_SAME_TERMS = 'כן, באותם תנאים'
export const NOT_COVERED = 'לא'

/** The person's message once the lender covers the check on the same terms, naming the reading
 * of each track of its offer; the agent's prompt reads its "אישור:" and "באותם תנאים". */
export const coveredLine = (lender: string, asked: string, readings: Reading[]) =>
  coveredLineOf(lender, asked, readings.map(readingText).join('; '))
/** The covered check's line around what was asked and the reading, already written out. */
export const coveredLineOf = (lender: string, asked: string, reading: string) =>
  `אישור: ${asked} באותם תנאים אצל ${lender}, ${reading}`

/** The person's message once the lender does not cover the check; the agent's prompt reads its
 * "לא: אין הצעה של". */
export const declinedLine = (lender: string, asked: string) =>
  `לא: אין הצעה של ${lender} על ${asked}`

/** Why an offer whose grace period lasts the whole term cannot stay in the check. */
const graceReachesTermText = (graceMonths: number, termMonths: number) =>
  `בהצעה גרייס של ${termText(graceMonths)}, לא פחות מתקופת הבדיקה של ${termText(termMonths)},` +
  ' ולכן אי אפשר להשוות אותה בתקופה הזאת.'

/** The card's line on an offer that left the check: its grace period reaches the check's term, or
 * its lender does not cover the check; an event that holds no term names the loan amount alone. */
export function droppedText(dropped: OfferDropped): string {
  const term = dropped.term_months
  if (dropped.grace_months !== undefined) {
    if (term == null) throw new Error('a grace period reaches the term of a check with no term')
    return (
      `ההצעה של ${dropped.lender} יצאה מהבדיקה. ` +
      `${graceReachesTermText(dropped.grace_months, term)} אפשר להזין אותה שוב בתקופה ארוכה יותר.`
    )
  }
  const loan =
    formatShekels(dropped.loan_amount) + (term == null ? '' : ` ל-${termText(term)}`)
  return `ההצעה של ${dropped.lender} לא מכסה את ההלוואה של ${loan}, ולכן היא לא נכנסת להשוואה.`
}

export const AWAITING_ONLY = 'ההמלצה תופיע אחרי קבלת התשובה מהגורם המממן.'
export const awaitingNote = (lender: string) =>
  `${lender}: ממתינה לבירור סוג ההלוואה, לא נכללת בהשוואה`
const GAP_SUBJECT = { amount: LOAN_AMOUNT, term: 'תקופת ההלוואה', both: 'סכום ההלוואה ותקופתה' }
export const gapAwaitingNote = (lender: string, gap: LenderGap) =>
  `${lender}: ממתינה לתשובה על ${
    GAP_SUBJECT[gap.amount && gap.term ? 'both' : gap.amount ? 'amount' : 'term']
  }, לא נכללת בהשוואה`

/** How many tracks an offer of two or more names, as the spoken offer says it. */
const TRACK_COUNT: Record<number, string> = { 2: 'בשני', 3: 'בשלושה', 4: 'בארבעה' }

/**
 * The sentences the chat shows in place of the lines forms send in the person's name
 * (spokenLine.ts); the stored line is what the agent reads. They are in the first person, in
 * words that suit a man and a woman alike, and take their values already written out.
 */
export const SPOKEN = {
  opening: (purpose: string | null, amount: string) => {
    const goal = goalOf(purpose)
    return goal === null ? `אני רוצה הלוואה בסך ${amount}.` : `אני רוצה הלוואה ל${goal} בסך ${amount}.`
  },
  mortgageOpening: (amount: string) => `אני רוצה מסלול במשכנתא בסך ${amount}.`,
  /** The goal stays out: it only names the check in the checks list. */
  rolling: (price: string, ownCapital: string, years: number, salePrice: string) => {
    const period = termInYearsText(years * 12)
    // A count written in digits takes a hyphen after the "for"; one written as a word joins it.
    const lasting = /^\d/.test(period) ? `ל-${period}` : `ל${period}`
    return (
      `אני רוצה ${ROLLING_LOAN}: רכב ב-${price}, הון עצמי ${ownCapital}, ${lasting}, ` +
      `שווי במכירה ${salePrice}.`
    )
  },
  ceiling: (amount: string) => `אוכל להחזיר עד ${amount} בחודש.`,
  term: (term: string) => `מתאים לי: ${term}.`,
  termWithoutCeiling: (term: string) => `מתאים לי: ${term}. אקבע החזר מרבי בהמשך.`,
  termWithCeiling: (term: string, amount: string) =>
    `מתאים לי: ${term}, עם החזר חודשי של עד ${amount}.`,
  purpose: (purpose: string) => `אני רוצה לקנות ${purpose}.`,
  amount: (amount: string) => `אני רוצה ללוות ${amount}.`,
  ownCapital: (amount: string) => `מהכסף שכבר יש לי אשלם ${amount}.`,
  income: (amount: string) => `ההכנסה הקבועה שלי היא ${amount} בחודש, נטו.`,
  expenses: (amount: string) => `ההוצאות הקבועות שלי הן ${amount} בחודש.`,
  skipped: 'נדלג על זה בינתיים.',
  /** Key: a finances panel field's label; value: the field named with "the". */
  updatedField: { [INCOME_LABEL]: 'ההכנסה הקבועה', [EXPENSES_LABEL]: 'ההוצאות הקבועות' } as Record<
    string,
    string
  >,
  updated: (field: string, amount: string) => `עדכנתי את ${field} ל-${amount}.`,
  /** A fixed rate's linkage in the feminine its noun takes; a prime track keeps the form's own. */
  track: (track: string) =>
    track.startsWith(OFFER_KIND_LABEL.fixed) ? track.replace(OFFER_LINKED, LINKED_RATE) : track,
  offer: (
    lender: string,
    tracks: string[],
    months: string,
    method: FormMethod,
    grace: string,
  ) => {
    const period = `לעד ${months} ${OFFER_MONTHS_UNIT} ${repaidSaid(method, grace)}`
    if (tracks.length === 1) return `קיבלתי הצעה ${fromLender(lender)}: ${tracks[0]}, ${period}.`
    const count = TRACK_COUNT[tracks.length]
    if (count === undefined) throw new Error(`an offer of ${tracks.length} tracks has no wording`)
    return `קיבלתי הצעה ${fromLender(lender)}, ${period}, ${count} מסלולים: ${tracks.join('; ')}.`
  },
  paymentPlanning: 'אשמח לעזרה בתכנון ההחזר החודשי.',
  readingConfirmed: (reading: string) => `כן, זו ההצעה: ${reading}.`,
  anotherOffer: 'בינתיים אזין הצעה נוספת, עד שתגיע תשובה.',
  covered: (lender: string, asked: string, reading: string) =>
    `${lender} מציעים גם ${asked} באותם תנאים: ${reading}.`,
  declined: (lender: string, asked: string) => `${lender} לא מציעים ${asked}.`,
  clone: (request: string) => `נבדוק בנפרד: ${request}`,
  stay: 'נעדכן את הבדיקה הזאת.',
  scenario: (subject: string, rise: string) => `מה יקרה אם ${subject} יעלה ${rise}% בשנה?`,
}

const BALANCE_HINT =
  'יתרת הקרן עם הפרשי ההצמדה שלה. סכום הסילוק שבדוח גבוה ממנה, כי הוא כולל גם את הריבית שנצברה מאז התשלום האחרון.'

/** The card of a payoff statement the person uploaded, as read, waiting for their confirmation. */
export const STATEMENT_CARD = {
  title: 'המסלולים שנקראו מהדוח',
  issued: (date: string) => `דוח מיום ${date}`,
  tracks: (count: number) => `${count} מסלולים`,
  headings: ['מסלול', 'יתרה', 'ריבית', 'עד', 'החזר חודשי'],
  /** What the i beside a heading opens, where the heading's figure differs from one the statement
   * prints beside it. */
  headingHints: {
    יתרה: BALANCE_HINT,
  } as Partial<Record<string, string>>,
  /** The balance's explanation where the card shows no headings and the balance is each track's
   * bold figure. */
  boldBalanceHint: `הסכום המודגש בכל מסלול הוא ${BALANCE_HINT}`,
  total: 'סה"כ',
  confirm: 'טעינת המסלולים',
  /** A track the statement gives no number, named by its place as trackLabel marks it. */
  unnamed: (position: number) => `מסלול ${romanNumeral(position)}`,
  /** A track's computed first payment beside the statement's, when the two are far apart. */
  differs: (name: string, computed: string, printed: string) =>
    `${name}: לפי הריבית והתקופה שנקראו, ההחזר החודשי יוצא ${computed}, ובדוח ${printed}. כדאי לבדוק את הריבית ואת מועד הסיום מול הדוח.`,
  /** A track that cannot load as it stands, with the reason. */
  problem: (name: string, why: string) => `${name}: ${why}. המסלול לא ייטען כך.`,
  problems: {
    ...SKIP_REASONS,
    missing: 'חסר פרט של המסלול',
    refused: 'המערכת לא הצליחה לחשב את המסלול',
  },
  allMatch: 'החישוב של כל המסלולים תואם לדוח.',
  edited: '(תוקן)',
  edit: 'עריכה',
  /** The unit beside a payment where the card has no column headings, on a phone. */
  perMonth: 'לחודש',
  /** The edit link's accessible name, which tells the rows' links apart. */
  editOf: (name: string) => `עריכת ${name}`,
  form: {
    kind: 'סוג הריבית',
    kinds: { fixed: 'קבועה', prime: 'פריים', changing: 'משתנה' },
    linked: 'צמוד למדד',
    yes: 'כן',
    no: 'לא',
    amount: 'יתרת הקרן (₪)',
    rate: 'ריבית (%)',
    margin: 'מרווח מהפריים (%)',
    end: 'חודש אחרון',
    nextChange: 'מועד שינוי הריבית',
    month: '12/2044',
    payment: 'החזר חודשי בדוח (₪)',
    done: 'סיום',
    cancel: 'ביטול',
    remove: 'הסרת המסלול',
    failed: 'התיקון לא נשמר. אפשר לנסות שוב.',
  },
  invalid: {
    amount: 'יתרת הקרן היא סכום בשקלים, למשל 336,466.78.',
    rate: 'הריבית היא מספר באחוזים, למשל 3.99.',
    margin: 'המרווח מהפריים הוא מספר באחוזים, למשל -0.65.',
    month: 'חודש נכתב כך: 12/2044.',
    payment: 'ההחזר החודשי הוא סכום בשקלים, או ריק.',
  },
  missed: {
    payment: (printed: string) =>
      `סכום ההחזרים של המסלולים שנקראו שונה מסך ההחזר החודשי שבדוח (${printed}). כדאי להשוות את המסלולים לדוח לפני הטעינה.`,
    payoff: (printed: string) =>
      `סכומי הסילוק של המסלולים שנקראו אינם מסתכמים לסך הסילוק שבדוח (${printed}). כדאי להשוות את המסלולים לדוח לפני הטעינה.`,
  },
} as const

/** A statement track's kind beside its name: the rate's kind, and whether it is linked. */
export function statementKind(kind: 'fixed' | 'prime' | 'changing', linked: boolean): string {
  if (kind === 'prime') return linked ? 'פריים צמוד' : 'פריים'
  return `${kind === 'fixed' ? 'קבועה' : 'משתנה'} ${linked ? 'צמודה' : 'לא צמודה'}`
}

/** The chat box of an empty mortgage folder: its upload button, the chosen file's line and the
 * lines for a file the server refuses. */
export const STATEMENT_UPLOAD = {
  attach: 'העלאת דוח יתרות לסילוק (PDF)',
  placeholder: 'העלו דוח יתרות לסילוק, או שאלו שאלה',
  remove: 'הסרת הקובץ',
  privacy: 'הקובץ נשלח לקריאה אצל ספק הבינה המלאכותית, ואינו נשמר אצלנו.',
  refused: {
    not_pdf: 'הקובץ אינו PDF. אפשר להעלות את דוח היתרות לסילוק כפי שהורד מאתר הבנק.',
    protected: 'הקובץ מוגן בסיסמה. אפשר לשמור אותו בלי סיסמה ולהעלות שוב.',
    no_text: 'בקובץ אין טקסט לקריאה (נראה סרוק). אפשר להוריד את הדוח מאתר הבנק כ-PDF.',
    too_long: 'בקובץ יותר מדי עמודים. דוח יתרות לסילוק הוא עד כמה עשרות עמודים.',
    too_large: 'הקובץ גדול מדי. אפשר להעלות קובץ של עד 5MB.',
  },
} as const
