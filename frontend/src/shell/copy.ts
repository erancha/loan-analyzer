import type { BorrowingSummary } from '../api/kinds.ts'
import type { ListedTrack, TakenSummary } from '../api/types.ts'
/** Every Hebrew label and sentence of the signed-in shell (header, checks list and tabs), and of
 * a mortgage folder's tracks table, which lines its tracks up as the checks list does. */
import {
  monthlyPayment as monthlyPaymentText,
  monthsLeftText,
  termText,
} from '../check/copy.ts'
import { loanEnded, paymentsMade } from '../check/taken.ts'
import {
  decimalText,
  formatAmount,
  formatDayOf,
  formatMinute,
  formatMonthAfter,
  formatShekels,
} from '../money.ts'

export const SIGN_OUT = 'התנתקות'
export const MENU_LABEL = 'תפריט חשבון'
/** Hover texts of the account menu: what each line reaches. */
export const ACCOUNT_HINT = 'החשבון שאיתו התחברת'
export const SIGN_OUT_HINT = 'יציאה מהחשבון'
/** The name of the plus icon beside the checks list's heading, which opens a new check, and the
 * text of the button a person with no check sees when creating one failed. */
export const NEW_CHECK = 'פתיחת בדיקה חדשה'
export const ARCHIVE_WHILE_ANSWERING =
  'אי אפשר להעביר בדיקה לארכיון בזמן שהעוזר עונה. נסו שוב בעוד רגע.'
export const RECOMMENDATION_READY = 'המלצה מוכנה'
/** The chip of a check whose card holds one real offer alone, evaluated rather than ranked. */
export const OFFER_EVALUATED = 'הצעה נבדקה'
export const ARCHIVED = 'בארכיון'
/** A check's dates in the list: the day of the person's first message, and the day and minute of
 * the latest message. */
export function datesText(firstAt: string, lastAt: string): string {
  return `${formatDayOf(firstAt)} · ${formatMinute(lastAt)}`
}
export const CHECKS_HEADING = 'הבדיקות שלי'
/** The link on a check's months row that shows or hides its finances line above the chat. */
export const FINANCES_LINK = 'פרטים כספיים'
export const TABS_LABEL = 'חלקי העמוד'

export const TABS = [
  { pane: 'side', label: 'בדיקות' },
  { pane: 'chat', label: 'שיחה' },
  { pane: 'card', label: 'המלצה' },
] as const

export const loadFailed = (message: string) => `לא הצלחנו לטעון את הבדיקות: ${message}`
export const createFailed = (message: string) => `לא הצלחנו לפתוח בדיקה חדשה: ${message}`
/** The names of the chevron under the live checks: it shows the checks folded away, by their
 * count, or folds them again. */
export const showMoreChecks = (count: number) =>
  count === 1 ? 'הצגת בדיקה נוספת' : `הצגת ${count} בדיקות נוספות`
export const SHOW_FEWER_CHECKS = 'הצגת פחות בדיקות'
/** How many tracks a mortgage folder holds, on the last row of its item. */
export const tracksCount = (count: number) => (count === 1 ? 'מסלול אחד' : `${count} מסלולים`)
/** A folder's monthly payment under its totals in the checks list. */
export const perMonth = (amount: string) => `${trackAmount(amount)} לחודש`
/** The tooltips of a folder's two totals in the checks list: what its tracks owe together, and
 * what they repay together with their interest. */
export const FOLDER_OWED_HINT = 'סכום המשכנתא'
export const FOLDER_REPAID_HINT = 'סך התשלומים, כולל ריבית'
/** A loaded track's kind on its line under its folder, in the abbreviation banks use for it, and
 * in full for the line's tooltip. Key: the rate kind, then whether the track is linked to the
 * CPI. */
const TRACK_KIND = {
  fixed: {
    linked: ['ק"צ', 'קבועה צמודה'],
    unlinked: ['קל"צ', 'קבועה לא צמודה'],
  },
  changing: {
    linked: ['מ"צ', 'משתנה צמודה'],
    unlinked: ['מל"צ', 'משתנה לא צמודה'],
  },
  prime: {
    linked: ['פריים', 'פריים צמודה'],
    unlinked: ['פריים', 'פריים'],
  },
} as const
const trackKindNames = (track: ListedTrack) =>
  TRACK_KIND[track.rate_kind][track.cpi_linked ? 'linked' : 'unlinked']
export const trackKind = (track: ListedTrack) => trackKindNames(track)[0]
export const trackKindFull = (track: ListedTrack) => trackKindNames(track)[1]
/** The number a track's name ends with ("מסלול 5"), which the assistant calls the track by;
 * empty for a name that ends with none. */
export const nameNumber = (name: string) => /\d+$/.exec(name)?.[0] ?? ''
/** A loaded track's number by its name; empty for a track with no name. */
export const trackNumber = (track: ListedTrack) =>
  track.name === null ? '' : nameNumber(track.name)
export const trackRate = (track: ListedTrack) => `${decimalText(track.rate_today)}%`
/** A loaded track's kind on its card: the abbreviation with the full words after it where they
 * differ, then its rate. */
export function trackKindLine(track: ListedTrack): string {
  const [short, full] = trackKindNames(track)
  return `${short === full ? short : `${short} (${full})`} · ${trackRate(track)}`
}
/** A loaded track's amount on its line under its folder. */
export const trackAmount = (amount: string) => `${formatAmount(amount)}₪`
/** The word before a track's last month on its line, and the heading over it on a table. */
export const TRACK_ENDS = 'עד'
/** A loaded track's last month, MM/YYYY: a track is loaded as one that starts on the day its
 * check was made, so it ends its term's months after that month. */
export const trackEndMonth = (createdAt: string, termMonths: number) =>
  formatMonthAfter(createdAt, termMonths)
/** A loaded track's end on its card, with its months after it. */
export const trackEndsLine = (createdAt: string, termMonths: number) =>
  `${TRACK_ENDS} ${trackEndMonth(createdAt, termMonths)} (${termText(termMonths)})`
/** The months left to pay today on the loan a check's person took. */
export function takenMonthsLeft({ started_on, term_months }: TakenSummary): number {
  return term_months - paymentsMade(started_on, new Date(), term_months)
}

/** What a borrowing check's item in the checks list says under its title, each null when the check
 * holds none: the kind and rate of a track loaded in a folder, and the check's months, which such
 * a track gives after the month it ends, and a loan the person took as the months left on today,
 * or nothing once every payment fell due. */
export function borrowingLines(check: BorrowingSummary): {
  kind: string | null
  term: string | null
} {
  switch (check.kind) {
    case 'loan': {
      if (check.taken !== null) {
        const left = takenMonthsLeft(check.taken)
        return { kind: null, term: loanEnded(left) ? null : monthsLeftText(left) }
      }
      return { kind: null, term: check.term_months === null ? null : termText(check.term_months) }
    }
    case 'rolling':
      return { kind: null, term: termText(check.plan.months) }
    case 'track': {
      const { track, term_months: months } = check
      if (track === null) return { kind: null, term: months === null ? null : termText(months) }
      return {
        kind: trackKindLine(track),
        term: months === null ? null : trackEndsLine(check.created_at, months),
      }
    }
  }
}
/** A mortgage folder's table of its tracks, on its card: its title and its column headings. */
export const FOLDER_TRACKS_TITLE = 'מסלולי המשכנתא'
/** The folder table's columns; a bank's offer is not yet owed, so its tracks' amounts are not
 * balances. */
export const folderTracksColumns = (offer: boolean) => [
  '#',
  'מסלול',
  'ריבית',
  offer ? 'סכום' : 'יתרה',
  TRACK_ENDS,
  'החזר חודשי',
  'כולל ריבית',
]
export const FOLDER_TRACKS_TOTAL = 'סה״כ'
/** The name of a track's button on its folder's table, which opens the track's own check: by its
 * number, else by its name, else as the track. */
export const openTrack = (track: string) =>
  track === '' ? 'פתיחת המסלול' : `פתיחת מסלול ${track}`
/** The names of the chevron that shows or hides a mortgage folder's tracks. */
export const showTracks = (title: string) => `הצגת המסלולים: ${title}`
export const hideTracks = (title: string) => `הסתרת המסלולים: ${title}`
/** The name of the icon that removes a new check the person has done nothing in. */
export const CANCEL_NEW_CHECK = 'ביטול הבדיקה החדשה'
export const cancelFailed = (message: string) => `לא הצלחנו לבטל את הבדיקה החדשה: ${message}`
export const ARCHIVED_GROUP = (count: number) => `בדיקות בארכיון (${count})`
/** The checkbox beside the list's heading that leaves only the mortgage checks in the list. */
export const MORTGAGES_ONLY = 'משכנתאות'
export const MORTGAGES_ONLY_HINT = 'הצגת המשכנתאות בלבד'
export const archiveLabel = (title: string) => `העברה לארכיון: ${title}`
export const restoreLabel = (title: string) => `שחזור מהארכיון: ${title}`
export const archiveFailed = (message: string) => `לא הצלחנו להעביר את הבדיקה לארכיון: ${message}`
export const restoreFailed = (message: string) => `לא הצלחנו לשחזר את הבדיקה: ${message}`
export const cloneLabel = (title: string) => `שכפול הבדיקה: ${title}`
/** The tooltip and accessible name of a check's yellow bubble: how many of its offers wait on
 * the lender's answer. */
export const awaitingLabel = (count: number) =>
  count === 1
    ? 'הצעה אחת ממתינה לבירור מול הגורם המממן'
    : `${count} הצעות ממתינות לבירור מול הגורם המממן`
export const AWAITING_LIST_TITLE = 'ממתינות לבירור מול הגורם המממן'
/** One awaiting offer's link: its lender, then the monthly payment when the person gave one. */
export const awaitingLink = (lender: string, monthlyPayment: string | null) =>
  monthlyPayment === null
    ? lender
    : `${lender} · ${monthlyPaymentText(formatShekels(monthlyPayment))}`
export const cloneFailed = (message: string) => `לא הצלחנו לשכפל את הבדיקה: ${message}`
export const signOutFailed = (message: string) => `היציאה לא הצליחה: ${message}`
