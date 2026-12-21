/** The Hebrew of the page outside a check: the landing page's pitch, links and sign-in, the demo's
 * banner and playback bar, the invite message, session states and failed API calls. */

export const APP_TITLE = 'ניתוח הלוואות'
/** The signed-in header's title, and the browser tab's in index.html: what the product is. */
export const APP_HEADER = 'עוזר אישי לניתוח ותכנון הלוואות'
/** The line under the title: what sets the analyzer apart from a loan calculator. */
export const APP_TAGLINE = 'עוזר אישי מבוסס בינה מלאכותית'
export const CHECKING_SESSION = 'בודקים מי מחובר…'
/** Where real offers can come from; the one place the page and its card name them. The system
 * prompt carries the same list, and a backend test holds the two equal. */
export const OFFER_SOURCES = 'בנקים, קרן השתלמות, קרן פנסיה, חברות אשראי, או גורמים אחרים'
/** The signed-out pitch's opening paragraph; **marked** words show in bold. It asks the questions
 * the analyzer answers, a loan's and a mortgage's, which a loan calculator's payment table does
 * not. It is the one paragraph above the steps, so the card stays short enough for a phone's
 * first screen to reach the demo link at its end. */
export const LANDING_LEAD =
  '**קיבלתם הצעות להלוואה ולא ברור איזו משתלמת? רוצים להגיע מוכנים לפגישה בבנק למשכנתאות?**'
/** The detail that names where real offers come from, and that example loans need none; the
 * lender words of the offers step open the details at it, so the step itself stays one line of
 * what to do. It flashes whenever the details open. */
export const LANDING_SOURCES_DETAIL =
  `הצעות להלוואות אפשר לבקש **מגורמים מממנים**, לדוגמא ${OFFER_SOURCES}. אפשר גם להתאמן עם` +
  ' הלוואות דוגמא.'
/** A step of the signed-out pitch. Its tail, when set, follows the bold title in plain weight; the
 * tail's link is the words of it that open the details at the sources detail. */
type LandingStep = { title: string; tail?: { text: string; link: string }; text: string }
/** The signed-out pitch as numbered steps, since visitors skim prose but follow steps. The person
 * gives the personal assistant the loan, then the offers they already hold, and the assistant
 * answers with what each offer really is and takes follow-up questions; the person's finances
 * come up only if they choose to bring them. A step's text shows **marked** words in bold. */
export const LANDING_STEPS: LandingStep[] = [
  { title: 'מתארים לעוזר האישי את ההלוואה המבוקשת', text: 'מטרה, סכום והחזר חודשי מרבי.' },
  {
    title: 'מעבירים לעוזר האישי הצעות שקיבלתם',
    tail: { text: 'מגורמים מממנים', link: 'גורמים מממנים' },
    text: "בצ'אט או בטופס.",
  },
  {
    title: 'העוזר האישי מנתח ומסביר את המחיר האמיתי של כל הצעה',
    text:
      'כמה ריבית תשלמו בסה"כ, איך היא ביחס לממוצע בבנקים, ואיזו הצעה זולה יותר.' +
      " **אפשר לשאול אותו שאלות המשך בצ'אט.**",
  },
]

/** The line under the steps on what the analyzer gained lately and what it is due to gain;
 * **marked** words show in bold. */
export const LANDING_NEW =
  '🏠 **חדש:** תיק משכנתא עם מסלולים. בקרוב: השוואת תמהילים, עמלת פירעון מוקדם וכדאיות מיחזור.'

/** What the "more" toggle adds under the pitch; **marked** words show in bold. The first says
 * it is a conversation that needs no financial knowledge. */
export const LANDING_DETAILS = [
  "**הכל בצ'אט, במילים שלכם, בלי ידע מוקדם:** העוזר שואל מה שצריך, ואפשר לשאול אותו כל דבר" +
    ' בדרך.',
  'החישובים נשענים על **נתונים אמיתיים** שמתעדכנים כל יום: **הריבית הממוצעת על הלוואות שמפרסם' +
    ' בנק ישראל**, **ריבית הפריים** הנגזרת מריבית בנק ישראל, והמדד.',
  LANDING_SOURCES_DETAIL,
  'כדי לדעת כמה ההחזר החודשי עלול לעלות במסלול משתנה או צמוד, כל מסלול נבדק גם לפי **התקופה' +
    ' הקשה ביותר** בעשר השנים האחרונות: כמה ההחזר היה עולה אם הריבית או המדד היו זזים כמו אז.',
]

/** The line under the title that names the running build, so a report can name it too. */
export const versionLine = (version: string, commitDate: string) =>
  `גירסה ${version}, ${commitDate}`

/** How long the recorded check on demo.html replays at 1×, to the nearest ten seconds; a test
 * holds it to the recording. */
export const DEMO_SECONDS = 150
/** The speed the demo's start panel presets: the recording's own pace, so a first-time visitor
 * can read along; the panel and the playback bar switch to 2×. */
export const DEMO_START_RATE = 1
/** Each speed's name, by its rate: the bar's tooltips, the start panel's buttons and the demo
 * link's hint. */
export const DEMO_SPEED_HINTS = { 1: 'מהירות רגילה', 2: 'מהירות כפולה' } as const
/** The recorded check replayed in the real page, built beside it from demo.html. */
export const DEMO_PATH = '/demo.html'
/** How far the demo's playback bar jumps back or ahead. */
export const DEMO_JUMP_SECONDS = 10
/** The landing card's link to the demo: the bare word, so it shares a phone's line with the
 * sign-in question. */
export const DEMO_LINK = 'הדגמה'
/** The marks before the demo and invite links; the demo's is the one the invite message gives
 * it. */
export const DEMO_MARK = '▶️'
export const INVITE_MARK = '💬'
/** The demo link's tooltip, which only a computer shows: the demo's length at the speed its start
 * panel presets, named, and a recommendation of a computer, where the chat and the card show side
 * by side. */
export const DEMO_HINT =
  `שיחה מוקלטת של ${DEMO_SECONDS / DEMO_START_RATE} שניות ב${DEMO_SPEED_HINTS[DEMO_START_RATE]},` +
  ' מהשאלה הראשונה ועד ההמלצה; מומלץ לראות במסך מחשב'
/** The banner over the replayed check on demo.html. */
export const DEMO_BANNER = 'הדגמה מוקלטת'
/** The demo's playback bar: pause and resume, the restart, the jumps back and ahead, and the
 * speed group's name. The speeds name themselves (1×, 2×). */
export const DEMO_PAUSE = 'השהיה'
export const DEMO_RESUME = 'המשך'
/** The pause button's tooltip: the two ways to pause and resume without reaching for the bar. */
export const DEMO_PAUSE_HINT = 'אפשר גם בלחיצה על אזור ריק בשיחה, או במקש הרווח'
export const DEMO_RESTART = 'מההתחלה'
export const DEMO_BACK = `${DEMO_JUMP_SECONDS} שניות אחורה`
export const DEMO_AHEAD = `${DEMO_JUMP_SECONDS} שניות קדימה`
/** The signs on the jump buttons, which the start panel names too. */
export const DEMO_JUMP_SIGNS = { back: `−${DEMO_JUMP_SECONDS}`, ahead: `+${DEMO_JUMP_SECONDS}` }
export const DEMO_SPEED = 'מהירות'
/** The panel a first visit to demo.html opens over the waiting replay: its title, the speed
 * question its buttons answer, the length at the chosen speed, the ways to pause, the jump
 * buttons' line around their two signs, and the button that starts the replay. */
export const DEMO_START = {
  title: 'לפני שמתחילים',
  speed: 'באיזו מהירות לצפות?',
  length: (time: string) => `ההדגמה נמשכת ${time} דקות`,
  pause:
    'אפשר לעצור ולהמשיך בכל רגע: בכפתור ⏸ בסרגל שלמעלה, בהקשה על מקום ריק בהדגמה, או במקש' +
    ' הרווח במחשב.',
  jumps: {
    lead: 'הכפתורים',
    join: 'ו-',
    rest:
      `בסרגל מחזירים את ההדגמה ${DEMO_JUMP_SECONDS} שניות אחורה או מקדמים אותה` +
      ` ${DEMO_JUMP_SECONDS} שניות קדימה.`,
  },
  start: 'התחלת ההדגמה',
}
/** The notice on demo.html when the visitor's action needs a server: the sentence, then its link
 * into the analyzer, which ends it. */
export const DEMO_UNAVAILABLE = 'הפעולה הזאת לא זמינה בהדגמה. כדי לנסות בעצמך,'
export const DEMO_ENTER = 'נכנסים לניתוח הלוואות'
export const DEMO_NOTICE_CLOSE = 'סגירת ההודעה'
/** The panel the end of the replay brings: its title, and the line before the link into the
 * analyzer. */
export const DEMO_ENDED = { title: 'ההדגמה הסתיימה', enter: 'חזרה לעוזר האישי' } as const
export const INVITE_LINK = 'הזמנת חברים ב-WhatsApp'
/** The invite message's three paragraphs, in the voice of the friend who sends it. pitch says
 * who the analyzer is for and how it works; site leads into the page's own address; demo leads
 * into the demo's address, which needs no sign-in. */
export const INVITE_MESSAGE = {
  pitch:
    'היי! 👋 מתלבטים בין הצעות להלוואה? כותבים בצ\'אט מה הציעו לכם, ועוזר אישי מבוסס בינה מלאכותית' +
    ' משווה ביניהן, מסביר וממליץ. 🏠 חדש: תיק משכנתא עם מסלולים.',
  site: '🎁 השימוש בחינם:',
  demo: `${DEMO_MARK} יש גם הדגמה קצרה, בלי להירשם:`,
}
export const SOURCE_LINK = 'קוד המקור ב-GitHub'

export const SIGN_IN = 'התחברות עם Google'
export const SIGN_IN_REFUSED = 'הכניסה עם Google לא הושלמה. אפשר לנסות שוב.'
/** The toggle under the sign-in button, for a visitor wary of signing in to an unfamiliar site
 * with a Google account. */
export const SIGN_IN_WHY = 'למה להתחבר עם Google?'
/** The opening line of what the toggle shows; **marked** words show in bold. */
export const SIGN_IN_WHY_LEAD = 'כניסה עם Google **בטוחה ונוחה יותר** מפתיחת חשבון עם סיסמה חדשה.'
/** The points under that line. The first two answer the fear of handing the analyzer access to a
 * Google account, since a worried reader discounts advantages until then; the last two argue the
 * advantages. */
export const SIGN_IN_WHY_POINTS = [
  '**ההתחברות מאושרת על ידי Google.\u200F** Google מוסרת לאפליקציה רק אימות' +
    ' לגבי הזהות שלכם, ללא גישה לנתונים שלכם (מיילים, אנשי קשר ועוד).',
  '**השליטה אצלכם:** אפשר לנתק את האפליקציה בכל רגע, בהגדרות חשבון Google שלכם.',
  '**אין עוד סיסמה לזכור,** ואין סיסמה שיכולה לדלוף מכאן: האפליקציה לא שומרת סיסמאות בכלל.',
  '**ההגנות של Google עובדות בשבילכם:** אימות דו-שלבי והתראה על כניסה חשודה שומרים גם על' +
    ' הכניסה לכאן.',
]
export const SIGN_IN_WHY_LINK = 'ההסבר המלא של Google'
/** The button that closes the explanation; its name, since it shows only a ✕. */
export const SIGN_IN_WHY_CLOSE = 'סגירת ההסבר'
/** What a link that opens a new tab adds to its name, where the eye sees ↗. */
export const NEW_TAB = '(נפתח בכרטיסייה חדשה)'

export const MORE = 'יותר'
export const LESS = 'פחות'
export const serverUnreachable = (message: string) => `לא הצלחנו להגיע לשרת: ${message}`

export function requestFailed(status: number): string {
  return `הבקשה נכשלה (קוד ${status})`
}

export const REQUEST_DATA_REFUSED = 'הנתונים לא התקבלו'
