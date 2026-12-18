/** Every Hebrew label and sentence of the signed-in shell: header, checks list and tabs. */
import { monthlyPayment as monthlyPaymentText } from '../check/copy.ts'
import { formatDayOf, formatMinute, formatShekels } from '../money.ts'

export const SIGN_OUT = 'התנתקות'
export const MENU_LABEL = 'תפריט חשבון'
/** Hover texts of the account menu: what each line reaches. */
export const ACCOUNT_HINT = 'החשבון שאיתו התחברת'
export const SIGN_OUT_HINT = 'יציאה מהחשבון'
/** The name of the plus icon beside the checks list's heading, which opens a new check, and the
 * text of the button a person with no check sees when creating one failed. */
export const NEW_CHECK = 'פתיחת בדיקה חדשה'
export const UNTITLED_CHECK = 'בדיקה חדשה'
export const ARCHIVE_WHILE_ANSWERING =
  'אי אפשר להעביר בדיקה לארכיון בזמן שהעוזר עונה. נסו שוב בעוד רגע.'
export const RECOMMENDATION_READY = 'המלצה מוכנה'
/** The chip of a check whose card holds one real offer alone, evaluated rather than ranked. */
export const OFFER_EVALUATED = 'הצעה נבדקה'
export const ARCHIVED = 'בארכיון'
/** A check's dates in the list: the day of the person's first message, and the day and minute of
 * the latest message. */
export function datesText(firstAt: string, lastAt: string): string {
  return `${formatDayOf(firstAt)} עד ${formatMinute(lastAt)}`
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
/** The name of the icon that removes a new check the person has done nothing in. */
export const CANCEL_NEW_CHECK = 'ביטול הבדיקה החדשה'
export const cancelFailed = (message: string) => `לא הצלחנו לבטל את הבדיקה החדשה: ${message}`
/** The archived group's heading; the count is absent while the list shows only mortgage checks
 * and the archived ones are not fetched, since nothing then tells how many of them are. */
export const ARCHIVED_GROUP = (count: number | null) =>
  count === null ? 'בדיקות בארכיון' : `בדיקות בארכיון (${count})`
/** The checkbox beside the list's heading that leaves only the mortgage checks in the list. */
export const MORTGAGES_ONLY = 'משכנתאות'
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
