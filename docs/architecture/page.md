# The page

This document details the page that [Architecture](../architecture.md#the-page) summarizes: how
it shows a conversation and its recommendation, and how the agent serves it. It is the React app
in `frontend/`: Hebrew, right to left, in TypeScript, built with Vite. It reads the agent's HTTP
API ([the agent](agent.md)) and holds no data the agent does not hold; the sign-in is in
[sign-in.md](../sign-in.md).

**Contents:** [Layout](#layout) · [Data flow](#data-flow) ·
[The opening card and the chips](#the-opening-card-and-the-chips) ·
[The question bubble](#the-question-bubble) ·
[Offers described in words](#offers-described-in-words) · [The card](#the-card) ·
[Offers awaiting a lender](#offers-awaiting-a-lender) ·
[Refreshing the checks list](#refreshing-the-checks-list) ·
[Archiving and deleting a check](#archiving-and-deleting-a-check) · [Serving](#serving)

## Layout

A signed-out visitor sees the product name and the "התחברות עם Google" button
(`frontend/src/auth/`), which sends the browser to Google and receives the ID token back in the URL
fragment ([sign-in.md](../sign-in.md)). Under the button, "למה להתחבר עם Google?"
(`auth/SignInReasons.tsx`) opens a short explanation for a visitor wary of signing in to an
unfamiliar site: Google approves the sign-in and passes only an identity, and the visitor can
disconnect the analyzer at any time. While it is open, the button and the explanation share a pale
green panel, a ✕ on the toggle's line closes it, and its last link marks that it opens Google's own
help page in a new tab. Under the name a line gives the build: its version, which is the release tag
the checkout descends from (`vMAJOR.MINOR`) and the commits since it, and its last commit's date.
`scripts/lib/build-info.sh` reads both from git and the image build receives them as build
arguments, since its context has no `.git`. The demo's link, "הדגמה", sits inside the card, on the
line that asks why to sign in with Google, so a phone's first screen shows it: at the line's end on
a phone, right after the question on a wider screen; it gives way to the ✕ while that explanation is
open. Two elements flash when the page opens, in an order the visit decides (`firstVisit.ts` keeps
in the browser whether it has opened the page before): on a first visit the demo link flashes twice
after 5 seconds and the sign-in button once after 9; on a later visit the button flashes once after
3 seconds and the demo link once after 6. The demo link's tooltip gives the number of steps the
visitor drives and the length of watching it in seconds at 1×. Under the card, one line of links
holds a WhatsApp invite, then the GitHub source. The invite is three paragraphs: the pitch, the
demo's address and then the page's own, so a reader sees the demo before being asked to sign in.
Under the card's steps a small muted line says what is new and what is due next: a mortgage track
today, a whole mix later.

A signed-in person sees a header whose account menu (`shell/AccountMenu.tsx`) names the account and
holds sign-out, and one open check. The open check is kept in the URL hash as `#check=<id>`; a hash
that names no check of theirs, or no hash, as after sign-in, opens the newest live check (its
folder, folded, when that check is a track of a live folder; an archived check only when every
check is archived) and is rewritten to match. A person with no
check, on a first visit or after deleting the last one, gets a new check created and opened, whose
opening card says what a check does; if the creation fails, the page shows the error and a
"פתיחת בדיקה חדשה" button to try again.

The demo, `/demo.html`, is the same app over a recorded check (`frontend/src/demo/`), one per
demo, `recording.<demo>.json`, loaded only when that demo is chosen. Before the app renders, it
replaces `fetch` and `EventSource` with a backend that replays the check's stored events on a demo
clock (`demo/clock.ts`). The address names the demo (`demo=loan`, the default, a car loan's check,
or `demo=mortgage`, a mortgage folder planned from a bank's offer) and the mode (`mode=drive`, the
default, or `mode=watch`).

The landing page's link opens the demo on the landing page itself (`demo/opening.ts`), which the
visitor only watches: after a second a tap opens why to sign in with Google, whose explanation stays
a second so the visitor learns it is there; then a tap sign lands on the Google sign-in button, and
the demo signs in without leaving for Google. A bar under the header (`demo/DemoControls.tsx`) then
holds a restart and a full-width progress bar under its buttons, coloured anew at every quarter. A
first visit waits, paused, under a start panel that hangs from the bar over a shaded page, light
blue like the end panel so neither reads as one of the app's forms: what to show (the loan or the
mortgage; a choice loads that demo), how ("לנסות בעצמי", driving, or "רק לצפות", watching), a button
that starts the replay, and under it a text link, "דילוג ומעבר לעוזר האישי", that leaves the demo
for the analyzer as the end panel's button does. Driving, it gives the number of steps and says the
demo waits at each; watching, it adds two speed buttons that set the bar's speed and ring its
control, the length at the chosen speed and how to pause and jump. On a touch screen a muted line
above the start button says the demo works on a phone but is best met first on a computer. On an
address that names no mode, while the visitor has not touched the panel, a tap sign lands on one of
its choices every second from the first, and that choice shows as selected until the next: the other
demo, the loaded one, the other mode, the loaded one; the taps choose nothing, so the panel ends as
it opened. The start button then holds the waiting sign from 5 seconds for 5 while the visitor has
not started. A panel that a choice of the visitor loaded shows no such taps, and its start button
holds the sign from 2 seconds. A mode chosen there, a jump or a restart reloads the page with the
address naming it, past the opening and, apart from the mode, past the panel. The speed preset is 1×
(`DEMO_START_RATE` of `copy.ts`), and driving always plays at it; the clock carries a wait in
progress across a pause or a change of speed.

Watching, the replay plays on the clock alone, and the bar adds pause and resume, 1× or 2×, jumps of
ten seconds back or ahead and the time played; its progress is that time. Driving, the replay stops
at every box, choice and button the person used before each send, and at the send itself
(`demo/gate.ts`): it scrolls the control into view and waits for the visitor's gesture there, under
the pulsing yellow sign a watched replay shows over a tap. A box also carries a line above it saying
that any key, or on a touch screen a tap, types into it; on a computer the box holds the cursor, and
a click in it counts as well. The first click of the whole replay carries a line too, "לחצו כאן כדי
להמשיך", since its sign alone looks as it does when watched. While the demo waits on the chat box
with a term card open, a note over the dimmed card says the card can be left and offers written in
the chat. The demo takes the gesture and performs the recorded action itself, so the page behaves as
when watched: the first key or click in a box types the whole recorded value quickly, a click
presses the button, and nothing is sent before the click on the send button. A click that would
change another control or send something is taken too, and the waiting control's sign swells again;
a list a phone's own picker changed, with no press to cancel, gets its value back. The tab bar,
toggles and links stay free, and a control on another tab is reached through its tab button, marked
first. The progress is the gestures made of all the replay asks for. Since the replay waits on the
visitor at every step, the bar has no pause, no speed and no jumps of ten seconds, and neither a
tap nor the space bar pauses it. It moves by steps instead, a step being one message the person
sent: "צעד קודם" and "צעד הבא" reload the page at the start of the step before or after, its earlier
events already played and its gestures counted in the progress, and "צעד N מתוך 9" names the step.
"צעד הבא" on the last step, and "לסיום" on any step, play the last step twenty times faster, its
gestures made for the visitor and no tap marked, so the end panel opens at once over the screen the
replay ends on. Watching, "לסיום" jumps to the replay's end. Once the replay ends, "לסיום" is
disabled in both modes, and driving, a step back returns to the start of the last step.

Two figures are circled in both modes (`demo/emphasis.ts`), each derived from the events: after the
turn that first marks a total far above the cheapest, a red ellipse around each such total; after
the turn whose shorter term lowered the recommended offer's interest, a green ellipse around that
interest and a popup saying by how much, from the two figures the card shows in whole shekels. On a
phone each first opens the recommendation's tab. A circle holds the replay for 3 seconds and follows
its figure on scroll and resize, and leaves when the replay moves on: watching, after its hold;
driving, at the next step. A circle the replay ends on stays.

The loan demo's last three steps follow the loan taken: the person types that they took the
pension fund's offer and that the loan will start on the coming 10th, confirms it with the button
of the card that shows it, and asks what happens if prime falls a quarter of a percent every
quarter for two years. A recording holds the day it was made, and the page counts a taken loan's
payments from the day it starts, so the demo starts the recorded loan on the 10th that follows the
day of the replay, the next month's on a 10th itself (`datedNow` of `demo/fills.ts`), in the
report, its confirmation and each line that states the day; no payment has then fallen due, so the
whole term and amount are left, as the recorded reply states. The reply about prime names the
month of each move as MM/YYYY, and those months move by as many months as the start did, so each
move stays at the same payment of the loan and the recorded amounts hold.

An event waits the full pause only when it adds to the conversation, as the page's own reducer
decides; one that only updates the card or the page's state waits a short one. Watching, a tap on
the conversation's surface, or the space bar, also pauses and resumes it, with a sign in the
conversation's middle for a moment; a tap on a button, a link or a box does what it does. It types
each reply out as deltas, since the server stores replies whole. Before each message the person
sent, it types the value into its box, where it stays a moment: an answer in its question's box,
any other message in the chat's composer. It answers the checks list from the events played so
far. A recorded clone names the last event it shares with its source, and the demo rebuilds the
source from those shared events and its clone note: once the replay passes the clone, the list
shows both, and the source opens on its whole conversation. `sql-helper.sh --demo-check <id>
[loan|mortgage [<earlier-id>]]` writes a demo's recording from the stack's database.

The mortgage demo's recording is a folder with the tracks loaded in it, each a check with its own
events, and an earlier folder: the same mortgage and offer planned under a lower ceiling, finished,
with its own tracks. The earlier folder is in the checks list from the replay's start, dated a day
before it, so the list shows both plans' payments and totals one under the other. The replay has
four steps. The opening card makes the folder: the mortgage type and "המשך". The folder's note
then opens the plan form, which is filled step by step, the amount first and the bank's offer last,
and "שמירה" brings the tracks and their comparison with the averages; the plan's send is read from
the turn's `mortgage.planned` event (`demo/fills.ts`). The third step opens
the earlier folder from its row in the list (on a phone, through the list's tab), and the last
returns to the planned folder from its row, each shown for a pause, so the replay ends on the folder
it planned, and then presses the list's tab again, so a phone ends on the list rather than on the
chat a folder opens: the two rows and the two folders' comparisons hold the figures the end panel
names. The tracks join the checks list once the replay has loaded them, each with the figures of its
line, and a track's stream is its whole history. A recording holds no times, so the demo dates the
events whose time the page reads, a folder's and a track's opening notes, by the replay's start.
`turn-timing.sh --scenario demo-mortgage` makes the folder the recording is written from and
`--scenario demo-mortgage-earlier` the earlier one, with no model call.

A visitor may click anything in the demo, and no server is there to carry an action out. Every
request but a read counts as the visitor's action: the demo's banner (`demo/DemoBanner.tsx`) then
shows a notice that the action is unavailable in the demo, with a link into the analyzer, and an
action the demo has no answer for never settles, so the page shows no failure of its own. The link
closes the demo's tab when the tab it was opened from still shows the analyzer, which returns the
visitor there; otherwise it loads the analyzer in the demo's tab. Until the replay ends, the button
that opens a new check is disabled, so a visitor is not led out of the recording midway. When it
ends, a panel says "ההדגמה הסתיימה. מה למדנו?" and, in one short paragraph, what that demo showed:
for the loan, the rate hidden behind the dealer's monthly payment, the cheapest offer in total
within the ceiling, the shorter term; for the mortgage, what each monthly payment makes of the term
and the total paid, and how the offer's gap from the averages grows with the term. Each claim names
the steps that show it, such as "(צעדים 2–3)", which after five seconds, once the summary has been
read, restarts the replay at its first step. Under it is the same link, drawn as a full-width
primary button, "חזרה לעוזר האישי"; its ✕ closes the panel, leaving the replay's last screen in
view. On a computer it floats in the window's bottom corner on the side of the checks list, clear
of the last reply; on a phone it is a card in the page, right under the recommendation, so it
covers neither the recommendation nor the gain's popup, and in the mortgage demo right under the
checks list, whose two rows it compares.

From 900px wide the open check is three columns: the side column (the checks list), the
conversation, and the recommendation card; a mortgage folder has the first two only. A check that
holds a payment ceiling, stated or derived, or a finances figure (its income or fixed expenses; the
list's `has_finances` flag) has a "פרטים כספיים" link on its entry's months row. Tapping it opens
the check on its conversation with a one-line summary above it: the two figures and the ceiling,
marked "לפי מה שאמרת" when stated, with an "עריכה" link that opens the two fields in place; tapping
it again hides the summary, and every check opens with it hidden. While the open check's term card
takes an answer, the link and the summary are both hidden, so the card is the one place the ceiling
is set. The entry is a container rather than one button, so the link is a button of its own: the
entry's select button holds the title, takes the entry's text as its name, and stretches its click
area over the entry beneath the link. The side column is 300px, so an entry's title fits its first
line and its term its second. The card starts at 470px, and a mortgage folder's at 560px, for
its table's seven columns; dragging the border between it and the
conversation, or the arrow keys on that border, narrows it to 380px or widens it up to what leaves
the conversation 360px (`check/CardResizer.tsx`), and the browser keeps the width. The conversation
takes the rest. Below 900px a tab bar ("בדיקות", "שיחה", "המלצה") shows one of the three at a time
(`frontend/src/styles/global.css`). A sideways swipe moves to the next pane in Hebrew reading order,
a finger moving right bringing in the tab on the left, and wraps around from "המלצה" to "בדיקות"
(`shell/useTabSwipe.ts`). Scrolling wins: a mostly vertical move, a move that starts in a text field
or in something that scrolls sideways, such as a scenario's table, and one that starts at a screen
edge, where the phone has its own back gesture, switch nothing. Until the check holds an option or
an offer awaiting its lender, the recommendation pane has nothing to show, so the "המלצה" tab is
greyed and takes no tap, and a swipe passes over it.

The reply that presents the check's recommendation, the first finished one after it in its own
turn, leads into the card from its own words on every screen width (`cardPhrases` of
`check/copy.ts`). Its heading, "ההמלצה שלי" or "ההצעה שבדקתי", leads to the preferred option's
card, a lender's name to that lender's offer, and the words "בסך הכול" to the table "סך התשלומים
לכל אפשרות". Each phrase is a link where it first appears. A link switches to the "המלצה" pane
where there are tabs, then scrolls its target into view and highlights it for a moment; the table
is also opened, since on a wide screen it sits low on the card beside the chat. A reply with none
of these phrases carries one link under its bubble instead, "השוואת המספרים בכרטיס: סך התשלומים
לכל אפשרות", to the table. The link stands on the line that says when the reply was said
(`BubbleFoot`), so that time is always right under its bubble.

A reply is plain text with its line breaks kept. The page reads two marks in it
(`check/emphasis.tsx`): a span between double asterisks shows in bold, and a Markdown table (a
heading line, a line of dashes, then rows) shows as a table that scrolls sideways where the
bubble is narrower than it. Amounts, percentages and numbers of months show in the accent
colour, inside a table too.

Every other reply leads into the card by the same phrases, so an answer to a later question points
at the card's figures in place of repeating them; only the link under the bubble belongs to the
recommendation's reply alone. The words "לפתוח בדיקה חדשה" in a reply that holds them
(`NEW_CHECK_PHRASE`) are a link that opens a new check as the list's plus icon does; the agent's
instructions use those words when a person asks about a loan apart from the check's. The new check's
opening card starts on the type of the check the person came from, regular or rolling, and on no
type from a mortgage check. The reply after a simulation "like the last n years" uses it to point at
the worst period's figures on the card ("בכרטיס, ליד ההמלצה שלי, מסומן מה שהיה קורה בתקופה הגרועה
ביותר."), with no numbers in the chat.

A status (`check/StatusBubble.tsx`) is an entry of its own kind, placed by a `status.shown` event
the agent stores when the person asks what to do now. The event holds no data: the page composes the
status from the check's state at that point of its events (`statusOf` of `check/events.ts`) and
words it (`statusLines` of `check/copy.ts`): the loan with its term and its count of real offers,
the recommended option as its card names it with the card's payment line (a grace option's later
payment, then its grace payment in parentheses), once the check holds a real offer (before that the
recommendation names an example), and one next step. A check with no term says so in place of its
offers, and that it has no ceiling when it has none. The step is the term while the check has none,
unless the person put the term card aside before setting a ceiling: no card then asks for a term, so
the step is the ceiling, set with the "החזר חודשי" chip or in the chat. Then it is the offer that
waits on its lender, and otherwise an offer to bring, worded as a condition ("לכשתהיה הצעה מגורם
מממן…"), since the check cannot tell whether the person holds one; a track loaded in a mortgage
folder is invited to bring none, so its status then names no step. A check whose person confirmed
the loan they took compares no more, so its status is that loan alone: the chip its card carries
("הלוואה נלקחה", or "הלוואה הסתיימה" once every payment fell due) and the card's opening lines
(`takenLines` of `check/card.ts`: the loan as approved, and where it stands today while payments
are ahead), with no offers, no recommendation and no step. Under a status of
a check that had a recommendation, while the check still has one and no loan was taken, the link
"לכרטיס ההמלצה" switches to the "המלצה" pane; it shows only where there are tabs, since a wide
screen shows the card beside the chat. A status asked for again with only the person's messages
since the one before replaces it (`withoutSupersededStatuses`), so asking several times in a row
leaves one status. A status has a light amber background, on return and when asked for alike, which
sets the page's own report apart from the replies the model writes. Under it stands the time it came
up: when the person asked, or when they opened the check on a return.

A check opened 6 hours or more after its latest stored event shows the same status, composed by
the same function, under the line "איפה עצרנו:" (`returnStatus`). Nothing is stored and no model
runs. Until the person acts it is the check as it stands, under the conversation; it does not
show while a turn runs, on an archived check, or when the conversation already ends on a status.
After 24 hours or more, in a check of a regular loan that holds a real offer and no report of a
taken loan, the status ends with the chip "האם ההלוואה נלקחה?" (`takenAskOf` of `check/events.ts`).
A click puts "לקחתי את ההלוואה מ<lender>." in the chat box for the person to send, or "לקחתי את
ההלוואה של" for them to name the lender when the check holds several offers; the card that follows
asks for the day. The chip sends nothing itself, and it leaves once the conversation resumes.
Under that line it opens with a thumbnail of the check's item in the checks list (`CheckThumb`):
the title, a loaded track's kind and rate, and the months, two pixels smaller, with none of the
item's links, chips or icons, so the person recognises which check they came back to. A click
anywhere on it switches to the "בדיקות" pane, where there are tabs. The status's first sentence
then says only which offers the check holds, or that it has no months yet. The list's item and
the thumbnail take their lines from one function (`borrowingLines`). While the checks list holds
no loan or plan for the check yet, the status names the loan in words, as a status the person
asked for does.
Once an event ends the quiet period, the status stays for that visit where the conversation
resumed, as the check stood then: the reducer records the point whenever two stored events are
6 hours or more apart, and the page shows it while the later event belongs to the visit.

## Data flow

```mermaid
flowchart LR
  S["Session<br/>GET /api/auth/me"] --> L["Checks list, market rates<br/>GET /api/account-data"]
  L -->|"open check"| H["useCheckEvents:<br/>one event stream"]
  H --> R["Reducer<br/>events.ts"]
  R --> B["card.ts"] --> C[Recommendation card]
  R --> T[Conversation]
  R --> F[Figures panel]
  F -->|"PUT finances, then POST message"| A[Agent API]
  Q[Question bubble] -->|"PUT finances, then POST message"| A
  H <-->|"SSE"| A
  T -->|"POST message"| A
  R -.->|"turn ended"| L
  F -.->|"saved"| L
```

The page asks for the session first. With a session it loads the account's data in one request (`GET
/api/account-data`): the live checks, newest first, of which it opens one, the count of the archived
checks, and the market rates every check's offers are set against. The archived checks come from a
request of their own (`GET /api/archived-checks`), made the first time the page shows them and with
every refresh of the list after that, so a load does not pay for checks kept folded away.
`useCheckEvents` opens one event stream (`/api/checks/<id>/events`) for the open check and closes it
when another check opens. The stream replays the check's stored events and then continues live; the
browser reconnects by itself and the agent replays only what followed. The reducer
(`check/events.ts`) folds each event into one state: the messages, the options by id, the latest
recommendation, the loan, the confirmed term, the ceiling with its source, the figures the check
last saved, the offers awaiting their lender, and whether a turn is running. A `question.asked`
event becomes a question entry in the messages, and a `chart.shown` event a chart entry, which
`check/MarketChart.tsx` draws as steps (the prime, with its first, highest and latest values
printed) or as bars around zero (the CPI's monthly change), over a grid labelled at every round
value and at each January, with a hidden table of the values for screen readers. A `scenario.shown`
event becomes a scenario entry, which `check/ScenarioTable.tsx` draws as a table titled with the
scenario ("אם המדד יעלה 5% בשנה והפריים לא ישתנה"), one row per option named as its card names it,
an example marked "דוגמא", with its highest payment and its total, each today and then on the
scenario. A scenario figure is red when higher than today's, green when lower, and only "↔️" when it
rounds to the same shekel. Amounts never wrap; below 900px an option is named by its source alone,
on one line cut with "…", with the full track in the cell's title. A real offer's lender chip in the
table is a button: a tap shows the recommendation pane, scrolls that offer's card into view and
outlines it for a moment (`revealOption` in `check/RecommendationCard.tsx`); when the card does not
show that offer, the pane opens as it is. A `scenario.recalled` event, stored when a scenario is
asked for again while its table holds the same rows, becomes a link entry (`check/TableLink.tsx`):
one line saying the simulation is already in the conversation, with the link "לטבלת הסימולציה",
which scrolls to the latest table of that scenario and outlines it for a moment. A `refinance.shown`
event becomes a refinance entry, which `check/RefinanceTable.tsx` draws on the scenario table's
layout, titled "מיחזור לריבית הממוצעת בבנקים" over a line of fine print saying the figures are an
estimate before the cost of refinancing. In a folder planned from a bank's offer (the event's
`offer`) it is titled "ההצעה מול הריבית הממוצעת בבנקים", its line says the figures are an estimate
from the averages and not another bank's offer, and its columns of today read "בהצעה". A row per
named track gives its rate today, red with "מעל הריבית הממוצעת" in its title when above the average,
and the average, whose title names its month and, for a prime track, that it is prime plus the
average margin; then its monthly payment today and, above the average, at the average with the
difference in the total paid. Such a track's payment today is red like its rate, and a refinancing
shows its average and those two in green, the difference under the heading "חיסכון בסך התשלומים"; a
bank's offer heads it "הפרש בסך התשלומים", shows it in the rate's red and leaves the average's
figures plain. A track the average would not lower says "דומה לממוצע", or "מתחת לממוצע" in green, in
place of a payment at the average, with a dash for its difference, and a track with no comparison
says why across the row ("לא הושווה: הריבית משתנה"). The closing row, "כל המשכנתא", gives the
monthly payment of all the folder's open tracks today and at the average, with the sum of the
differences, in bold and, in a refinancing, green; an offer that costs more than the averages has
its payment and the sum in red. A track compared only up to its rate change (the row's
`rate_changes_month`) has a star after its difference and after the sum, and a line under the table
names the track and the month, and says the difference covers what is paid until then and what is
left to pay. The heading of the differences breaks into two lines, and a window narrower than 600px
leaves the track column's heading to screen readers. A `refinance.recalled` event becomes the same
kind of link entry, "לטבלת ההשוואה", to the latest refinance table. A question of kind `scenario` is
the form `check/ScenarioForm.tsx` draws: one box for the yearly rise of the movement offered, sent
as "סימולציה: הפריים יעלה X% בשנה". A question of kind `prime_average`, which only an admin's
request brings, is the form `check/PrimeAverageForm.tsx` draws: the average margin on mortgage prime
tracks and the month its report describes, starting at the question's ones and offering no month
after the question's `latest_month`, sent to `POST /api/checks/{check_id}/prime-average`. A
`schedule.shown` event becomes a schedule entry, which `check/ScheduleTable.tsx` draws as an
option's repayment schedule titled "לוח סילוקין בתנאי היום" with its track, its lender under the
title (a real offer's chip opens its card, as in a scenario table), and a row per month: payment,
interest, principal and balance. In a schedule of the offer the person's loan was taken on, a
wide screen follows each row's number with the month its payment falls in, as MM/YY, the first
in the month of the day the person gave; any other schedule has the numbers alone, since its
loan has no first payment day. A phone shows the numbers alone, in closer columns and smaller
figures, so the balance is in view. A linked track's interest column is headed
"ריבית והצמדה", since it holds the CPI's rise too. The figures are to the agora, the one place the
page shows agorot: in whole shekels the rows would visibly miss their total. Every column aligns
right, so the decimal points line up under the headings. A one-time fee has its own row above the
totals row, "סה״כ ל-48 חודשים", whose payments total is the total the person clicked; a monthly fee
is a note under the table. The table scrolls inside a box of about 18rem with its heading and totals
row in view, so a second option's schedule below it stays readable; a heavy rule and a shadow above
the totals row show the months scrolling beneath it. A `taken.proposed` event becomes the card
`check/TakenCard.tsx` draws: the loan the person reports taking, with its lender, amount and term,
then its terms, monthly payment and interest; where the lender approved other terms, the offer's
figures stand beside them under "בהצעה" and "כפי שאושר", each changed figure on an amber ground.
While it waits it asks for two days, in the order they fall, each in a date box
(`check/DateBox.tsx`, React Aria's date picker set to Israel's order): the day, the month and the
year are typed part by part, or picked from the month its calendar button opens, and read
"14.02.2022" from left to right whatever language the browser is set to, where the browser's own
date box follows the browser's language. "תאריך קבלת הכסף (לא חובה)" takes the
day the money was received; a day that is not before the first payment's holds the confirmation
with a line that says so. "תאריך התשלום הראשון" holds the day the person stated or none, with the
line "יש לבחור תאריך כדי לאשר." until a day is typed, and takes a day ahead. "אישור" sends the
days with the line "ההלוואה שלקחתי התחילה ב-<day>." ("תתחיל" for a day ahead), followed by "הכסף
התקבל ב-<day>." when that day was given, to `POST /api/checks/{check_id}/taken`, and "ביטול"
discards the report with `DELETE` on the same path. A
`taken.confirmed` leaves the card with no box or buttons and no line of its own, since the person's
line under it states the day. A `taken.withdrawn` of a report not yet confirmed, or a later report,
settles it with "בוטל: ההלוואה לא נרשמה."; one of a confirmed loan leaves its card as confirmed and
ends the conversation with the line "ההלוואה סומנה כלא נלקחה. הבדיקה חזרה להשוואת ההצעות.", where
and when it happened. The `offer.*` events add an entry for an offer or mark its card settled, as
[offers described in words](#offers-described-in-words) describes. The question is live while it is
the last entry and no turn runs. Only the person's next message closes it; a running turn hides its
controls until the turn ends. A closed question stays in the conversation as text. Stored events
carry a sequence number and are applied once; a partial reply (`message.delta`) carries the whole
reply so far and is dropped when its complete message has already arrived, and `message.retracted`
removes a partial reply the assistant is rewriting. The conversation and the card both render from
that state. A 401 on any call returns the page to sign-in. The browser retries a dropped stream by
itself but closes it for good on a response it will not retry; the page treats any such close, a 401
among them, as signed out.

A form sends a labelled line in the person's name ("רכב: הלוואה בסך 45,000 ₪", "אישור: 48 חודשים"),
which is what the agent reads. The conversation shows it as the sentence the person could have typed
("אני רוצה הלוואה לרכב בסך 45,000 ₪."), through `check/spokenLine.ts`. The page's code, not the
model, recognises a line: each pattern comes from the composer in `check/copy.ts` that writes it,
called with sample values, so the two cannot drift apart. A stored message keeps no mark of the form
that sent it, so the line's shape identifies it, in old checks and in the demo's recording alike; an
answer to the agent's own question shows as the answer alone, and anything typed shows as typed. A
term confirmed on a card shown while the check held no ceiling reads "מתאים לי: 84 חודשים. אקבע
החזר מרבי בהמשך.", told from the question above the line.

The figures belong to the person, so the page takes them from the account data and shows the same
pair in every check; the ceiling belongs to the check and comes with its stream, as each
`finances.updated` carries it after the save. Account data whose figures are not the ones the
check last saved is fetched again. The figures panel (`check/FinancesPanel.tsx`) shows net fixed
income and fixed expenses, each with its hint, and the
check's ceiling with its source when there is one. It starts closed, and only the person opens it,
so the conversation keeps the focus. A figure is saved when its field loses focus, and a value equal
to the stored one sends nothing. The save is `PUT /api/checks/<id>/finances`, then the page posts
"עודכן: <label> <value>" as the person's own message, so the agent explains the ceiling the figures
give. A refused save shows its message under the field and sends nothing. While a turn runs, or once
the check is archived, the fields show but take no edit.

## The opening card and the chips

A check the person has not started, with nothing in its conversation, shows only the opening card
(`check/OpeningCard.tsx`), titled "פרטי ההלוואה": no chat box and no chips. In the account's only
check, a grey line under the title says that the card settles the type of loan and its amount, and
that the next steps compare real offers or learn from sample ones; a person who has another check
has read it. The card has one panel per thing the person gives. The first, "סוג ההלוואה", asks for
the type of loan, one tap between רגילה (whose hover tooltip says it is one loan for any goal),
מתגלגלת (a car replaced every few years, financed by a regular loan and a balloon the car's sale
repays) and משכנתא (whose hover tooltip offers planning a new mortgage or checking the tracks of one
already held). The panel's label carries a dotted line and a tooltip that lists the three types,
each with its name in bold before its own hint (`OPENING_TYPE_HINTS` of `check/copy.ts`), which a
tap opens on a touch screen, where a type's own hover tooltip never shows. For a regular loan two
more panels, with המשך under them, show once the type is
chosen and stay. One asks for the amount in one box, "סכום ההלוואה". The other, "מטרה (לא חובה)",
takes the loan's goal: up to 12 characters that only name the check in the checks list, with a count
of the characters typed, and it may stay empty. Each type is a button as wide as its share of the
row, filled when chosen; its radio input stays in the page, out of sight, for the keyboard and
screen readers. Enter in a box sends a card whose figures are valid, and on a card not yet
valid moves to the next box, since a form with a disabled button takes no Enter. An amount box
groups its digits by thousands as the person types (`check/GroupedAmountInput.tsx`), keeping the
caret after the digit it followed. The card is as wide as the chat allows, up to 30rem. המשך is
enabled only while the amount is valid: an amount outside 10,000 to 10,000,000 ₪ is marked once the
person leaves its box. A regular loan above 250,000 ₪ (`LARGE_LOAN_AMOUNT`), or a rolling plan whose
two loans together pass it, shows an amber panel saying lenders rarely give that much with no
collateral, and המשך waits for its checkbox, "להמשיך בכל זאת בסכום הזה"; the tick holds for that
amount alone. A valid card goes once to `POST /api/checks/<id>/opening` with the goal or
null, the amount as a decimal string and the line "רכב: הלוואה בסך 45,000 ₪", or "הלוואה בסך 45,000
₪" with no goal; the agent saves the loan and answers with the term card. A refused loan shows the
card's own Hebrew line and keeps the card; any other failure shows the page's notice. With the
משכנתא type chosen the card asks for no amount, since a mortgage the person holds has none to ask
for, and המשך makes the check a mortgage folder (`POST /api/checks/<id>/folder`), a check with no
loan where the person loads the mortgage they hold from its payoff statement or plans a new one. The
checks list is refreshed after it. A check that is no longer new, as another tab may have made it,
is refused with a 409, which is logged and leaves the button enabled. Once the check has messages,
the conversation and its chat box take the card's place, except while the person builds a rolling
plan in the chat (below); a check the list marks as a folder never shows the card.

With the מתגלגלת type chosen, one panel of four boxes (`check/RollingPanel.tsx`) takes the amount's
place: "כמה עולה הרכב המתוכנן לרכישה?", "כמה כסף יש לך לשים? (כולל תמורה מרכב נוכחי)", "בעוד כמה
שנים הרכב מתוכנן להימכר?" (its empty box says "אפשר לשנות בהמשך") and "בכמה הוא יימכר אז,
להערכתך?". The panel opens with
"אפשר למלא כאן, או לבנות את התכנית יחד בצ'אט למטה.", for a person who does not know what to type:
the link sends "אני רוצה לבנות הלוואה מתגלגלת יחד בצ'אט." to `POST /api/checks/<id>/rolling-chat`,
and the chat asks for the four figures one by one ([the agent](agent.md#the-loop)). The chat box
then shows without its chips and takes the cursor once the first question has come, and the card
stays above the conversation until the check has a plan from either, a regular loan or a mortgage
folder (`rollingChat` of `CheckPage`). It stays usable, though its המשך is disabled while the
assistant answers, as the chat's send is. The goal's panel stays. A figure that breaks a limit of
the plan ([domain rules](../domain-rules.md#a-rolling-check)) is marked under its box with that
limit, once the person has left the boxes the limit compares. While the four make a plan, a green
panel states the two loans ("רגילה של 60,000 ₪, שמחזירה את ירידת הערך.", "בלון של 40,000 ₪, שנפרע
ממכירת הרכב.") and then what stays in hand ("אחרי המכירה נשארים בידך 50,000 ₪, ההון העצמי שהתחלת
איתו."), and המשך is enabled. The preview's text is a pixel smaller than the card's, and its figures
take the colour figures take elsewhere. The card goes once to `POST /api/checks/<id>/rolling` with
the four figures, the goal or null, and a line the conversation shows as "אני רוצה הלוואה מתגלגלת:
רכב ב-150,000 ₪, הון עצמי 50,000 ₪, ל-4 שנים, שווי במכירה 90,000 ₪.". The agent answers with a fixed
reply. A figure the server refuses is marked at its box, and any other refusal of the plan shows one
line under the boxes. While the plan is being sent, and once it is sent, the four boxes and the goal
box are disabled, so a refusal marks the figure that was sent.

The chat box is one rounded box: the text on top and, under it, a row that ends in the round
send button. The text is two rows tall when empty and grows up to five, so a chip's sentence
shows whole on a phone; a longer text scrolls inside it. It is disabled while a turn
runs, and once the reply to a message sent from it has come, it takes the cursor back, so the
person types on with no click.

Above the chat box sits one line of at most five chips, in the order of the list below, with
"דוגמאות" last, after every chip about the person's own loan. "פריים ומדדים" gives way when the
others fill the line, since the person can still ask for market data in the chat. "דוגמאות",
"סימולציה", "החזר חודשי", "כדאיות מיחזור" and "פריים ומדדים" fill the chat box with their
sentence for the person to send as it is or change first; the terms chips send theirs at once;
"קיבלתי הצעה" opens the empty offer form at once, while an offer in the person's own words goes
through the chat box. A chip that sends at once clears the chat box once its sentence is accepted,
since it starts a step of its own. While the offer form waits for an answer, no chip puts a
different request in the chat box beside the form: "פריים ומדדים" stays, and so does "קיבלתי הצעה"
while the form shows its "אין לי עדיין הצעה" button, where the chip shows pressed (filled,
`aria-pressed`) and a tap on it makes that button's choice:

- "כדאיות מיחזור", in a mortgage folder that holds tracks: its sentence asks the model what
  refinancing the tracks to the market's average would change in the monthly payment and in
  the total paid, which the model answers from `refinance_at_average` in a few sentences, ending
  with a question whether to show the comparison as a table; a yes, or a request for a table,
  shows the refinance table. A folder planned from a bank's offer has no such chip: the agent
  draws the comparison's table in the conversation, with no model call, once the offer's tracks
  load. A typed question whether the offer is good is answered from the same tool, and the bubble
  shown while it runs says "משווה את ההצעה לריבית הממוצעת".
- "קיצור תקופה" and "הארכת תקופה", once a recommendation names an option whose term can move, an
  example or an offer that leaves its term open (`termComparisons` in `check/events.ts`): the
  first while a term above 6 months remains, the second below the longest term the option's
  lender allows. The sentence goes to the model, which answers with the terms card.
- "קיבלתי הצעה", once the check has a loan, with or without a term, though not while the term card
  waits for the first one: a tap sends "קיבלתי הצעה להלוואה מגורם מממן" to `POST
  /api/checks/<id>/offer-sample`, answered with the empty offer form and no model call. The same
  sentence typed by hand goes the same way; any other wording goes to the model.
- "סימולציה", once the check holds an option, example or offer: its sentence asks the model for
  a scenario table of every option of the check's term, with the CPI and prime moving as over the
  last two years. The sentence names what the check holds (`optionsKind` of `check/events.ts`):
  "הדוגמאות" while it holds examples alone, "ההצעות שקיבלתי" once it holds a real offer.
- "החזר חודשי", while the check has no ceiling: "ההחזר החודשי המקסימלי שלי הוא:", for the person
  to finish with the amount, which the model saves as the ceiling.
- "פריים ומדדים", whenever the line has room for it: the market-data question.
- A track loaded in a mortgage folder offers neither "קיבלתי הצעה" nor "החזר חודשי": its bank set
  its terms and its payment.
- "דוגמאות", while the check has a loan, a term, no option, example or offer, and no awaiting
  offer: its sentence goes to the model, which prices the example tracks.
- A rolling check offers "קיבלתי הצעה" from its start, "החזר חודשי" while it has no ceiling, and
  "פריים ומדדים". Its examples come with its plan and its years give its term, so it has neither
  "דוגמאות" nor the terms chips, and a simulation is asked for in words.

On the recommendation card the recommended option is labelled "מועדפת" and its alternative "חלופה",
and only when the card shows more than one option: a label ranks options against each other, and one
option alone is evaluated, not recommended. The preferred option's card has the accent frame in both
cases, and the reasoning under the options opens with "למה המועדפת:" only when the options are
labelled. In the checks list, a check with a recommendation has a green chip: "המלצה מוכנה" when the
recommendation compares more than one option, "הצעה נבדקה" when its card holds one real offer alone;
or only the "דוגמא" chip while the recommendation rests on examples, which nobody can take. Both
follow one rule, `comparesOptions` in `check/card.ts`, which the server mirrors as the checks list's
`compares_options` and the demo backend computes from the replayed events.
A track of a mortgage planned at the market's averages has no chip while its recommendation names
the track alone (the list's `recommends_plan_only`): no bank offered it, so no offer was evaluated.
A track of a plan priced at a bank's offer, or loaded from a statement, keeps the chip.

## The question bubble

When the model asks a question, `check/QuestionBubble.tsx` renders it as an assistant bubble with
the lead-in and the field's label. While the question is live it also shows a hint, a control fitted
to the field (a box for an amount, a text box of up to 12 characters for a goal), a confirm button
for typed answers and a skip button. The ceiling question also has a "תכנון ההחזר" button, which the
agent takes as a request for help: it asks for the two finances figures instead. The ceiling
question the runner asks after the person's change to the loan left the recommendation above the
ceiling opens with a line naming the new highest payment and the ceiling, and its box starts at that
payment. Its skip goes to `POST /api/checks/<id>/unanswered`, which stores it and answers nothing,
so the person goes on in the chat as they choose. A question with choices of its own (a free
question the model gave choices, or the clone offer) has no skip, since the chat box takes any other
answer and a skip only gets the question asked again. A closed question shows only the text.

The term card is a question of its own kind, a calculation the person tunes. Its title leads with
the payment a term was worked out from, the figure most people come with, then the term ("החזר חודשי
עד 1,000 ₪ · 48 חודשים"); a term the person typed, or one that cannot keep to the payment even at
120 months, leads with the term and its first payment ("120 חודשים · החזר מ-1,150 ₪"). On the card
of a term the person typed, and of a suggested shorter term, the payment is marked a working
assumption, since the person chose no payment there ("60 חודשים · החזר (הנחת עבודה) 2,023 ₪"). It is
titled "הנחת עבודה ראשונית" when the term was worked out from the analyzer's own assumed first
payment, and "אפשר לקצר" on a shorter term a recommendation suggests. The question's `basis` carries
what the term was worked out from, and a line under the title adds what the title does not say: none
for the first calculation, that the term is the shortest that fits the person's ceiling, that even
120 months does not, the term a suggested shorter one replaces with its payment today and what it
saves in total, or that the term is the one the person typed, and, while the check has no ceiling,
that no maximum payment is set and the "החזר חודשי" chip or a message in the chat sets one. On a
near miss, the line adds how far the payment passes the ceiling and that confirming raises the
ceiling to it; the card's maximum payment box starts at that payment, and confirming sends the term
with it as the new ceiling. When the person named no ceiling and 120 months cannot meet the assumed
payment, the title and line name no assumed amount, since the person never chose one: the line says
120 months is the longest term and gives the payment it starts at. A card stored before the basis
was sent shows the title alone. Beside its אישור button, where the person looks before confirming, a
short note says the figures are a calculation, not an offer: "לא הצעה: חישוב לפי הריבית הממוצעת
להלוואות, 7.9% (בנק ישראל, 08/2026)", with the rate and month the question's `market` carries from
the engine's market data; a window narrower than 600px shows a short form in smaller letters, "לא
הצעה: חושב לפי" over "ממוצע בנק ישראל, 7.9%", at the far end of the buttons' row. A button beside
אישור, "עדיין לא החלטתי" on two lines of smaller letters, closes the card with the term unset: its
line, "אקבע החזר חודשי מרבי בהמשך.", goes to `POST /api/checks/<id>/unanswered`, which stores it and
answers nothing, and the person goes on in the chat. An arc then sweeps the edge of the "החזר חודשי"
chip for 2 seconds, when the check shows it, since that chip sets the maximum payment the line
speaks of.

The form asks "לפי מה לחשב בפועל?" with two choices, the opening card's choice buttons, and shows
only the field of the chosen one, so the person never gives two figures that disagree. The maximum
payment is chosen when the card opens, its box starting at the check's ceiling or empty. With the
box empty, אישור turns the form to "מספר חודשים" with the card's term in its box, and a second אישור
confirms that term, so a person who names no maximum payment goes on without one; once anything is
typed, אישור waits for an amount of at least three digits. A ceiling derived from the finances shows
its calculation beside the box while the box holds it: the lower of the engine's two caps, as
`finances.updated` carries them, such as "(50% מההפרש בין הכנסה של 10,000 ₪ להוצאות של 6,500 ₪)".
Choosing "מספר חודשים" shows the term box instead, starting at the card's term. A person who cannot
name a payment asks in the chat, and the agent starts the help with the ceiling from their words. On
אישור:

- A new maximum payment goes with its line to `POST /api/checks/<id>/term-ceiling`, and decides
  the term with no second confirmation. The agent saves it as the stated ceiling, shows the card
  worked out from it (the shortest term whose payment today fits the ceiling, or 120 months),
  which the next question closes, and saves that term. A check with no offer goes on to the offer
  form with no model call; for one with offers the model recommends at the new term. A ceiling
  the person writes in the chat while the card is open does the same, through `set_ceiling`.
- The check's own ceiling left as it is confirms the card's term, and the term box confirms the
  term typed. The page saves it (`PUT /api/checks/<id>/term`) and sends "אישור: 48 חודשים" to
  `POST /api/checks/<id>/term-confirmation`. A check with no offer is answered with the offer form
  and no model call, after the card of a typed term, which shows its first payment and which the
  form closes; for one with offers the model reads the term as set rather than judging the
  line, and recommends on its offers.

The terms card is a question of its own kind too: a table with the recommended option's own term
first and the next terms shorter or longer under it, each row with its payment today and the
highest the worst past window would have raised it to, marked in amber when that passes the
ceiling, with a line under the table saying what the mark means. While the card is live, the
first row is labelled "התקופה הנוכחית" and each other row has a "לבחור" button, which confirms
that term exactly as the term card's אישור does; a marked term stays a choice. A row whose
payment today is marked confirms its term with that payment, rounded up, as the new ceiling, as
the note under the table says. A closed card keeps its table without the buttons.

For a balloon on the whole loan the terms card compares what each term costs: one row per whole year
up to the longest term, plus the current term when it falls between years, in ascending order, each
with its cost over that term. The payment, the same in every row, stands once above the table: as
"החזר היום" when the agent says it can change, on a track at prime or linked to the CPI, or whose
fixed rate changes on a set date, and as "תשלום חודשי" otherwise. The sum due at the end stands
there too, and the cost column is headed "ריבית לכל התקופה". On a CPI-linked track that sum grows
with the term: each row then states its own in a column, and the cost, which holds the CPI's rise
too, is headed "ריבית והצמדה לכל התקופה". No row is recommended or marked against the ceiling. The
current term's row carries the same label and every other row the same button, which confirms the
term with no new ceiling.

A term outside 6 to 120 months, or 1 to 360 for a mortgage check (`termRange` of `check/copy.ts`),
is refused in the bubble. The card's own term typed in the chat ("60" or "60 חודשים") while the card
is open confirms it the same way; another number typed there goes to the model, which answers with a
card for that term.

The offer form (`check/OfferForm.tsx`), titled "פרטי הצעה מגורם מממן", is in the conversation only
while it is open, as its last message: once the person sends an offer from it or any other message,
it leaves the conversation (`withoutClosedOfferForms` of `check/events.ts`), since an offer sent is
the person's own line and an empty form is opened again with the offer chip. A message other than
the form's own (typed, a chip's, a link's on the card) closes the form, so once it is accepted the
notice above the chat box says "טופס ההצעה הפתוח נסגר" and what opens one again: the offer chip, or,
when the form held a lender, a percentage, a period or a repayment method the person picked, what it
held as an offer in words (`offerDraft` of `check/copy.ts`), quoted for the person to copy into the
chat box; the method the form opens with is left out, since nobody chose it. The form's own "ביטול"
and "אין לי עדיין הצעה" show no notice. The form opens with a line saying the offer may be filled in
there or described in words in the chat. The line's "לתאר במילים בצ'אט למטה" is a link that fills
the chat box, as a chip does, with a sample offer quoted the way lenders tend to quote one, by its
amount, period and monthly payment with no rate, each a blank for the person to fill in before
sending ([Offers described in words](#offers-described-in-words)). It asks for the lender, up to
four tracks, each a margin over or under prime or a fixed rate, linked to the CPI or not, the
longest term the lender allows, how the loan is repaid (equal monthly payments, equal principal, or
interest alone each month with the principal at the end) and, optionally, the months at the start
that pay interest alone. The grace box is hidden while the last way is chosen, and takes a whole
number of months below both the offer's longest term and the check's term, its error naming the
check's term when that is the shorter. It refuses what the engine does not price: a period outside
the check's terms, a margin over prime above 20, one under prime above 1.5, or a fixed rate above
30%. An empty box shows an example of what goes in it. A rate box's example follows the market, from
the `market_rates` of `GET /api/account-data`: the average bank rate rounded down to half a percent
for fixed interest (7.9% gives 7.5), and that average less today's prime, rounded down the same way,
for a margin over prime; a margin under prime shows 0.5. A mortgage check takes them from
`mortgage_market_rates`, the average on fixed unlinked mortgage tracks. המשך sends the offer's
fields beside the worded line the chat shows (`offerLine` of `check/copy.ts`), and the server saves
the fields with no model call, so the model reads the line only as part of the conversation. In the
line, the lender's name follows its own label ("הגורם המממן: מקס"), and the agent refuses "גורם
מממן" and its like as a name. In a rolling check a row above the boxes, "סכום ההלוואה", states the
amount the offer is priced at, followed by a drop-down of the part the offer is for, "עבור החלק
הרגיל" (which it opens on) or "עבור הבלון"; the amount is that part's. For the regular part "איך
מחזירים?" leaves out the balloon. For the balloon part the form shows neither that question nor the
grace period, and sends the offer as a balloon with no grace months. Back on the regular part, the
method and the grace period the person gave there return. The form has no skip. Its "אין לי עדיין
הצעה" button answers the form with that line, which `POST /api/checks/<id>/unanswered` stores with
no reply. The line closes the form, the chips return, and an arc sweeps the edges of the "דוגמאות"
and "קיבלתי הצעה" chips for 2 seconds, so the person decides which way to go. The button shows only
while "דוגמאות" is offered, and while it shows, a tap on the "קיבלתי הצעה" chip does the same. Where
"דוגמאות" is not offered, a "ביטול" button stands in its place: it answers the form with that line,
stored the same way, so a person who opened the form by mistake can close it.

A form the person opened with the chip and declined leaves three stored entries that changed
nothing in the check: the chip's sentence, the form and the "אין לי עדיין הצעה" or "ביטול"
line. The chat draws a run of such rounds as one muted line, "טופס ההצעה נפתח ונסגר" with the
count when there are several, which opens to the entries (`check/declinedForms.ts`). The form
that answered a confirmed term stays in the flow, declined or not.

`check/CheckPage.tsx` handles the answer in this order. A typed answer to a finances field is
saved first (`PUT /api/checks/<id>/finances`), the checks list is refreshed, and then the
page-built line "<label>: <value>" is posted as the person's own message; a label that ends in
"?" takes its value after a space instead. A refused save shows its message in the bubble and
sends nothing. An answer to a loan or ceiling field or a free question posts the line alone, and
the agent saves it with its own tool. A skip posts "דילוג על: <label>" without a save. The
agent's side of the question is in [the agent](agent.md).

Money is never a JavaScript number. The API sends amounts as decimal strings, and
`frontend/src/money.ts` formats them from the text, rounding half up on the digits.

## Offers described in words

An offer the person describes in the chat comes back as one of three entries, each rendered from
its `offer.*` event:

- **Identified** (`check/OfferReplies.tsx`): a short reply that names the loan, how a prime
  reading's rate adds up ("ריבית הפריים נכון ל-15.11.2026 היא 4.75%, כך שהריבית הכוללת היום היא
  11.2% (4.75 + 6.45)"), and that the payment given matches; an offer quoted on more than
  the check's loan adds which amount the check prices. A "פריים ומדדים" chip in the reply
  fills the chat box as the chip above it does.
- **Not recognized**: one line asking the person to get more details from the lender, whether the
  loan is based on prime and whether it is a fixed rate linked to the CPI.
- **The readings card** (`check/ReadingsCard.tsx`), for an offer that awaits its lender: the rate
  the payment amounts to today, when a payment was given; what the lender's words suggest, when
  "קבוע" or "צמוד" was said, with the warning that lenders say "קבוע" also when only the rate is
  fixed; the question to ask the lender, which asks only what tells the card's readings apart, as
  a grey quote under a caption that names the lender in bold, with a copy icon and a WhatsApp
  icon that opens WhatsApp with the question typed, and on a phone folded to two lines, with a
  small "הצג עוד" under it that opens it and "הצג פחות" that folds it back; the readings as radio
  buttons, each with a half-line on how its payment behaves, the likely one chosen and tagged
  "הסביר ביותר", a fixed reading without its rate when the card's first line already states it;
  then the buttons in two rows at most, "המשך להצעה נוספת עד לבירור השאלה" first, as the likely
  next step while the lender's answer is awaited, and "אישור" beside it; and a closing line, in
  smaller type on a phone, that the person may keep entering offers and come back from the yellow
  bubble beside the check. A rate above the bank average on consumer loans shows in dark red, and
  one at least twice the average in bright red (`check/rateLevel.ts`); the card's first line then
  ends with one flag in the same colour for its highest rate, "מעל הממוצע בבנקים, כ-7.9%" or
  "פי 3.7 מהממוצע בבנקים, כ-7.9%". A linked rate is set against the same average here, since the
  linkage only adds to it. The average is the `market_rates` of `GET /api/account-data`, the
  engine's latest each time the checks list loads.
- **The part of a rolling check** the offer is for opens the card, also once it is settled, and the
  identified reply (`check/PartLine.tsx`): "עבור החלק הרגיל", or "עבור הבלון", whose words carry a
  dotted line and a tooltip that opens on hover, focus or a tap: "כל חודש ריבית בלבד, והקרן, 40,000
  ₪, בסוף", with the amount its lender quoted. When a balloon was described with no payment, each
  reading also states what it pays, "ריבית קבועה 6%, לא צמודה למדד · 200 ₪ בחודש". The part is told
  by the readings' repayment method (`check/part.ts`), since the event does not name it.
- **The question on the amount and the term**, on the readings card of an offer whose quote does not
  cover the check: less than its loan, a fixed term other than its term, or a longest term below it
  (`lenderGap` in `check/events.ts`). A line names what differs, "ההצעה על 20,000 ₪, הבדיקה על
  45,000 ₪.", "ההצעה ל-60 חודשים, הבדיקה ל-54 חודשים." or both at once, and the question to the
  lender opens with "האם תוכלו להציע 45,000 ₪ באותם תנאים?", "... 54 חודשים ..." or "... 45,000 ₪
  ל-54 חודשים ...". Its "כן, באותם תנאים" takes the place of אישור, above "לא", both beside "המשך
  להצעה נוספת עד לבירור השאלה". An offer its payment identified shows that identification, as the
  identified reply words it, in place of the rate, the words' advice and the radio buttons, and its
  question asks only for what the quote lacks. The other tracks of the same lender's offer, awaiting
  the same answer, join its card as lines of their own, and its answer settles them all; the line it
  sends names each track's reading. The loan amount and term the card measures against are the
  check's current ones, in a rolling check the amount of the offer's part and the plan's months
  (`loanAskedOf` in `check/events.ts`). One lender's offers for the two parts wait on separate
  cards, since an answer is about one part.

אישור without a chosen reading asks for one. With one, the page saves it (`PUT
/api/checks/<id>/awaiting-offers/<awaiting_id>`) and then sends "אישור: <reading>" as the person's
message, so the model recommends on a saved offer; a refused save shows its reason on the card and
sends nothing, and the card stays locked from a confirmation that went through until its
`offer.settled` arrives. On the amount question, "כן, באותם תנאים" sends the chosen reading, or the
identified one, with `covers` true to `PUT /api/checks/<id>/awaiting-offers/<awaiting_id>/amount`
and then the line "אישור: 45,000 ₪ באותם תנאים אצל מקס, <reading>"; "לא" sends `covers` false and
then "לא: אין הצעה של מקס על 45,000 ₪". Each line names what was asked: the amount, the term ("54
חודשים") or both ("45,000 ₪ ל-54 חודשים"). Both lines go to the model, as a confirmation does. המשך
להצעה נוספת עד לבירור השאלה asks for the offer form for another offer and leaves the card open. A
card stays answerable after later messages, unlike a question, until its offer is settled; a turn
running or an archived check only locks it, and its question can still be copied. A later
`offer.awaiting` of the same offer replaces the card where it stands, and its choice starts over
from the new likely reading. An offer that waits again after its card was answered, as one a
shortened term moves out of the comparison does, gets a new card at the conversation's end, which
the checks list's link scrolls to; the answered card stays where it stands, as history. A settled
card shows the reading its `offer.settled` carries in place of its choices and of the advice to
check the type with the lender; that reading may be one the card never offered, when a later detail
identified the offer. A card whose `offer.dropped` arrived says "ההצעה של מקס לא מכסה את ההלוואה של
45,000 ₪, ולכן היא לא נכנסת להשוואה." in place of its questions.

An `offer.dropped` with `grace_months` takes out an offer whose grace period is at least the check's
new term, and its card says "ההצעה של מקס יצאה מהבדיקה. בהצעה גרייס של 24 חודשים, לא פחות מתקופת
הבדיקה של 12 חודשים, ולכן אי אפשר להשוות אותה בתקופה הזאת. אפשר להזין אותה שוב בתקופה ארוכה יותר."
An offer that waited on a card of its own says it there. A saved offer, which has no waiting card,
gets a card at the conversation's end, one for the tracks of an offer that leave together. So does a
track that waited on a card with others, which goes on waiting for the rest; when the rest leave
with it for the same reason, the card at the end states it once and the waiting card is removed.

## The card

Every figure on the recommendation card comes from the check's stored engine results; none comes
from the model's text. `check/card.ts` maps the state to a model the card renders, and
`check/copy.ts` holds each Hebrew sentence.

| On the card | Comes from |
|---|---|
| Decision sentence: loan amount, term and today's payment | The recommendation's loan amount; the term and today's payment from the preferred option |
| The check line under it: unchecked, or above the ceiling with both payments | The recommendation's ceiling, or none, and the preferred option's highest payment today against the ceiling the check holds now |
| Ceiling line: the amount and its source | The check's ceiling, from `ceiling.set` or `finances.updated`; absent while the check has none |
| Track line and source (published average, a pension fund's published terms, or a lender and date); a balloon reads "בלון (חלק מהקרן נדחה לסוף)", or on the whole loan "בלון" alone, with a dotted line and the tooltip "תשלום הקרן כולה נדחה לסוף ההלוואה", on the card and in the fold; plain text and the conversation's tables keep those words in brackets | The option's loan and source; an example linked to the CPI is the pension fund's |
| Filled chip "דוגמא", a dashed outline and one line above the options | The option is an example, so nobody can take it |
| The payment in red, its tooltip "מעל התקרה שלך: 1,055 ₪ מול 1,000 ₪" | The option's first payment, or for a grace option its payment after the grace period, passes the check's ceiling; its worst-case payment alone never marks it |
| Beside a grace option's payment, which is the one after the grace period, in the same line: "(288 ₪ ב-12 החודשים הראשונים)", never red | The option's first payment and the track's grace months; an option stored without a payment after the grace period shows its first payment alone |
| Green chip beside the lender: "תשלום חודשי שווה", or "תשלום חודשי יורד" for equal principal (with a yellow border); in place of those words "ריבית בלבד כל חודש" for a balloon on the whole loan; a pin in it when the rate is fixed and nothing is linked to the index, so every payment is known in advance, and an equals sign beside the pin when that payment is the same amount every month, which a falling payment, a grace period and a balloon rule out; each of the two icons has a tooltip that says what it alone means. The chip's words, and the method's name in the track line ("שפיצר", "קרן שווה"), open a tooltip whose one link sends the question on how the two methods differ to `POST /api/checks/{check_id}/methods-question`, which answers it in the conversation with a fixed text and no model call; the link takes no click during a turn or on an archived check | How the track's method pays month by month, whatever the prime rate or the index does; what either can add is the amber chip's subject. The track line names the method alone ("שפיצר", "קרן שווה"); in a table, which has no such chip, a method carries its meaning in brackets |
| Amber chip: the worst-case payment and its period, the amount in bold when it is more than 10% above the payment today, or for a grace option above its payment after the grace period | The option's worst peak payment and the start and end of its worst window, and its first payment or its payment after the grace period |
| Balloon line | The option's balloon due |
| A real offer's price under its payment: "ריבית: כ-13,368 ₪ על 45,000 ₪", and its rate today against the market ("10.75% היום — מעל הריבית הממוצעת בבנקים להלוואה צרכנית, כ-7.9% (נכון ל-08/2026)", or "4% מעל המדד" for a linked one). The rate is dark red when the comparison is "מעל" and bright red from twice the average, a linked rate included | The option's total paid minus its principal, and its stored price: the rate today, the comparison and the average with its month; an offer stored before the engine priced rates has the interest line alone |
| Total cost today, and the range across history | The option's total paid, and the range of its simulation's historical windows with their count |
| For a mortgage track whose rate changes to one not known today, in place of its total, its interest line and its row's totals in the fold (shown as "—"): "ב-28 החודשים עד שינוי הריבית ישולמו 24,920 ₪, והיתרה אז 5,000 ₪. הריבית לאחר מכן אינה ידועה." | The option's `until_change` figures: the months up to the change, what they pay and the balance then |
| Data dates and assumptions | The dates the option's figures rest on |
| A line per awaiting offer: its lender, and that it is not in the comparison | The offers awaiting their lender |

**The check line.** A recommendation is in one of three states. Made while the check had no
ceiling, it is unchecked, and the card says so: "ההמלצה לפי ההלוואות עצמן; עוד לא נבדקה מול ההחזר
שנוח לך", with the ceiling line "החזר חודשי מרבי: לא נקבע". Made against a ceiling, it fits,
and the card shows the ceiling line alone, with the ceiling and its source. When the
preferred option's highest payment today is above the ceiling the check holds now, for instance
just after the person gave one, the card marks it above, "מעל התקרה שלך: <payment> מול <ceiling>",
in red, until the agent recommends again. The conversation shows the same line in red where a
recommendation above the ceiling it was checked against was presented, under the entry before it
(`ceilingAlert` in `check/events.ts`). Both are computed from the recommendation's figures, never
from the reply's words, so the line stands whatever the model wrote.

A recommended option missing from the saved options, or an amber chip without a worst window,
throws, so a card never shows a quietly wrong figure. An error boundary around the card pane
(`check/CardBoundary.tsx`) logs the throw and shows "לא הצלחנו להציג את ההמלצה." in the pane,
while the conversation and the figures panel keep working.

**Options after the latest recommendation.** The reducer keeps the ids of options saved after the
latest recommendation that it does not name. The card lists the recommended and alternative options
first. The remaining options form one group, real offers before samples and each cheapest in total
first, titled "הצעות חדשות, עוד לא נכללו בהמלצה" when every one of them was saved after the latest
recommendation and "אפשרויות נוספות" when any is older. Before any recommendation every option sits
in that group under "האפשרויות שנבדקו", and the card has no decision sentence. The group leaves out
a sample made for a term other than the check's confirmed one: after the term changes, in the check
or in its clone, the old samples measure nothing the person is deciding. So does a real offer saved
for another term, since payments over different terms do not compare. The decision sentence names
the check's term.

**A rolling check's card** (`buildRollingCard` of `check/card.ts`, `RollingRecommendationCard`) is
built from the same pieces around the plan's two loans. The decision states what is borrowed in all
and until when, then the whole plan in one sentence ("רגילה 60,000 ₪ ועוד בלון 40,000 ₪. אחרי מכירת
הרכב ב-90,000 ₪ נשארים בידך 50,000 ₪, ההון העצמי איתו התחלת."), then the two payments together
("ביחד: 1,582 ₪ בחודש."), saying which part's payment is an example's. The ceiling is tested against
that sum, as the card states it in whole shekels, so no option is marked red alone. The options
stand under a heading per part ("הלוואה רגילה · 60,000 ₪", "הלוואת בלון · 40,000 ₪"), labelled and
colored among their own part's options, with that part's offers awaiting their lender. While the
card holds examples alone, "הצעד הבא" says which two offers to ask lenders for. The fold ends in a
bold row, "שתי המועדפות יחד", with the total of the two preferred offers, once each part has one.
The page drops the recommendation as soon as an offer it names is removed and when the plan changes,
and shows the next one when it arrives. In the conversation, the words "תכנית", "בכרטיס", "ההמלצה
שלי" and "בסך הכול" lead to the decision, and a recommended lender's name to its offer. The opening
reply's sentence "בכרטיס מופיע מה לבקש מהגורמים המממנים" leads to "הצעד הבא" while the card shows
it, and to the decision afterwards. A status names the part that has no offer yet.

**The fold.** "סך התשלומים לכל אפשרות" is open when the card first renders and the person may close
it. It holds a table of total cost today and the range across history for each listed option, and
the assumptions. A row names a real offer's lender and date, and a pension fund's example by the terms
it follows; an example at the banks' average has its "דוגמא" chip and track line alone. A range
reads "108,763 עד 119,225 ₪", with the word rather than a dash, which beside a number reads as a
minus sign. The heading of the range column carries a hint on hover: a range may start under the
total today, because today's figure assumes the index rises 2% a year and prime stays where it is,
while some past periods had a smaller rise or a falling prime.
A total today far above the cheapest one is colored, with the gap in words in its hint
(`totalGapsOf` of `check/card.ts`): purple past 2.5% and red past 5%.
Each total today is an underlined link to that option's repayment schedule: a
click sends "אפשר לראות את לוח הסילוקין של <track>, <lender>?" (with "(דוגמא)" for an example) to
`POST /api/checks/{check_id}/schedule`, and the server answers with the schedule entry, with no
model call and no counted message. On a narrow screen an accepted click shows the chat pane, where
the table arrives. While the chat already holds that option's schedule for the option's current
loan and figures (`currentSchedule` of `check/events.ts`), a click sends nothing: it shows the chat
and scrolls to that table, so repeated clicks add no copies. The links take no click while a turn
runs or on an archived check.

**A taken loan.** Each real offer's card on a loan that is no mortgage ends with the link "סימון
כהלוואה שנלקחה", which sends "לקחתי את ה<lender>: <track>." as if typed, so the model shows the loan
to confirm; a person may also say it in their own words, with what the lender approved. Once the
check's `taken.confirmed` stands (`taken` of the state), `takenCard` of `check/card.ts` builds the
card in place of the comparison: under "ההלוואה שלי", the amount, the lender, the day the loan
started and its last month, then the balance today, the months left and the day of the next payment,
counted on the device's day (`check/taken.ts`); the loan's card in a green frame under the chip the
checks list shows for it, the solid purple "הלוואה נלקחה" with a check mark, with an amber line of
what the offer stated when the approval differed, and the link "ביטול הסימון "הלוואה נלקחה": חזרה
להשוואה"; once every payment fell due, the chip is the dark gray "הלוואה הסתיימה" with two check
marks, and the link is gone, since the agent no longer takes that report back; and every other offer
dimmed under "לא נבחרה", after a note that they stay as they were and can no longer be taken. The
comparison's fold stays under them, with each offer's total and its link to the repayment schedule.
The chips that would change the comparison (the terms, a new offer, the ceiling) are not offered
then.

**The cap.** A line under the chat box shows the person's message status, which arrives with the
signed-in person from `GET /api/auth/me` (`useSession`): "נותרו 14 מתוך 20 הודעות מבוססות AI עד
09:05 ביום הבא", the messages left of the limit and, once one is used, the time a used message
frees and the count rises, emphasized at 3 or fewer. The cap counts only the messages the model
answers, and the line's wording says so. Once none is left the line reads "הגעתם למכסת ההודעות
מבוססות ה-AI. אפשר להמשיך" with the time the next message frees, in the viewer's local time: the
time alone for today, "tomorrow" with the time, or the date and time when it is later, since the
cap counts a rolling window. The chat box is locked then, because typed text always reaches the
model; the chips and cards code answers stay usable. The demo page has no cap and no line.

The page asks for the status again after each send the server accepts or refuses over the cap (429),
when the time the line names passes, and when the tab is shown again
(`shell/useMessageStatusRefresh.ts`), so a message sent from another tab or one that left the window
shows. A 429 keeps the typed text and shows no notice of its own, since the status line says it. Any
other refusal shows its message; a 409, a turn already running, shows nothing. A message the page
shows is Hebrew: a server-given detail text passes through, while an English validation list or an
answer without a detail becomes a Hebrew sentence of the page's own, and the English is logged with
`console.error`.

**A reply cut short.** A reply still streaming when its turn goes idle was never stored, so the
reducer drops it, as a reload would. A screen reader hears each reply once, when it is complete:
a visually hidden live region carries the latest complete reply, not the log itself.

**Following the conversation.** The conversation scrolls to its end as messages and streamed text
arrive, unless the person has scrolled up; it follows again when they return to the end.

## Offers awaiting a lender

An offer that awaits its lender's answer counts as a real offer everywhere on the page but in the
recommendation: it removes the "דוגמאות" chip, and the card lists it by lender under the options,
"<lender>: ממתינה לבירור סוג ההלוואה, לא נכללת בהשוואה", or, for an offer quoted for less than the
loan, "<lender>: ממתינה לתשובה על סכום ההלוואה, לא נכללת בהשוואה". A check whose only offers await
shows, in place of a recommendation, "ההמלצה תופיע אחרי קבלת התשובה מהגורם המממן."

The checks list's answer gives each check in the shape of its kind (`api/types.ts`: a new check, a
loan's check, a track's check, a rolling check and a mortgage folder, told apart by `kind`), so a
part only one kind has, a folder's totals or a track's line, exists only on that kind's type. One
function of the list (`partsOf` in `shell/ChecksList.tsx`) picks what a check's item holds from its
kind, and the rest of the item is the same for every kind.

In the checks list (`shell/ChecksList.tsx`), a check the person has written to has its dates under
its card, in the small grey type of the chat's times (`datesText` of `shell/copy.ts`): the day of
their first message, a middle dot, and the day and minute of the latest message, as in "15.12.2026
· 16.12.2026 12:52". The list is ordered by that latest message, newest first, a check with no
message taking its creation time, and "the newest check" on this page means the first in that
order. A live check with awaiting offers has a yellow bubble with their count beside its clone and
archive icons;
its tooltip reads "הצעה אחת ממתינה לבירור מול הגורם המממן", or the count of offers for more than
one. The list carries each check's awaiting offers, oldest first, with their lender and payment.
Clicking the bubble unfolds a list of links under the check, one per offer: the lender, then "· 969
₪ בחודש" when a payment was given. A link opens the check on its conversation and brings that
offer's readings card into view. Confirming the card removes the offer from the list, and the bubble
goes with the last one.

## Refreshing the checks list

The list titles each check by its loan, "<goal> · הלוואה רגילה · <amount> ₪", or "הלוואה רגילה ·
<amount> ₪" for a loan with no goal (or with "אחר" or "כללי", which a check opened while the card
asked for a goal may hold), the same with "הלוואה מתגלגלת" and what its two loans borrow together
for a rolling check, "משכנתא · מסלול · <amount> ₪" for a mortgage check, "משכנתא · <bank>" for a
mortgage folder, or "משכנתא" until its tracks name a bank (`listedTitle` of `check/copy.ts`), and
"בדיקה חדשה" before the loan is known. It marks whether the check has a recommendation, with a
"דוגמא" chip when that recommendation names only examples, or, once the person confirmed the loan
they took, the solid purple chip "הלוואה נלקחה" with "נותרו N חודשים" in place of the term, or, once
every payment fell due, the dark gray chip "הלוואה הסתיימה" with two check marks and no months row,
whether it holds a ceiling or the person told a figure, and whether it is archived, so a turn can
change it.
The page loads it on start and after it creates a check. It refetches it when a turn this page
started has ended, and after a finances save. The reducer counts a turn end when a running turn goes
idle. The page records that count when a send is accepted and refetches once when the count passes
it, so the replay of old turns on opening a check, and a turn another tab started, change nothing. A
turn the page did not start, such as a clone's first turn, which the shell sends before it opens the
clone, is caught by a second rule: once the stream has events and no turn runs, a list entry whose
loan, term, recommendation, taken loan, finances flag or number of awaiting offers differs from the
check's own events is refetched. A third rule refetches the list once when the tracks of the
person's existing mortgage were added to checks of their own while the check is open, by a
`mortgage_tracks.added` stored after the page opened (`storedSince` of `check/events.ts`); one
replayed from before is already listed. Refetches are numbered when sent, and an answer older than
one already applied is dropped.

A person who holds both mortgage checks and others has a "משכנתאות" checkbox beside the list's
heading, with the hover hint "הצגת המשכנתאות בלבד". Ticked, it leaves only the mortgage checks in
the list, mortgage folders among them, live and archived, with any check that has no loan yet; the
open check stays open. Ticking it fetches the archived checks, and the archived group then shows
only when one of them is a mortgage check, counting those. The tick lasts until the page reloads.

## Archiving and deleting a check

An entry in the checks list the person has sent a message to (the list's `started` flag) has a
duplicate icon, which clones the check beside it, and when live an archive icon. An entry's icons
stand under its card, at the far end of the line that holds its dates, so the card has the list's
whole width. A mortgage folder has the archive icon from the moment it is made, and neither it nor a
track loaded in one has the duplicate icon: a copy of a folder would hold none of its tracks, and a
track's terms come from the bank. A rolling check has none either, since the server clones none. A
live check not yet started, which shows only its opening card and holds no finances, has neither,
since it has nothing to copy or keep; it has a cancel icon ("ביטול הבדיקה החדשה") that deletes it at
once through `DELETE /api/checks/<id>`, unless it is the person's only check, and while one exists
the plus icon at the far end of the heading's row, which opens a new check, is disabled, since that
check is already a new one, so unused checks do not pile up. The list does not wait for its next
load to show either change: a new check is listed and opened when its creation answers, and a
cancelled one leaves the list at the click. One creation runs at a time, and the plus icon is
disabled until the one it started is listed. An entry shows its loan as its title and, once
confirmed, its term on a second line. A clone, from the icon or the clone offer, adds a handoff note
to the source's conversation ("הבדיקה שוכפלה לבדיקה נפרדת.") with a button to the copy; the source
stays open. The clone offer's choice sends the copy its first line with the request that brought the
offer ("לשכפל ולבדוק בנפרד: ננסה עם 24"), so the copy carries out that request rather than reading
it back from the copied conversation.

A mortgage folder lists the checks of the tracks loaded in it under it (the `folder_id` the checks
list gives each), set in from it and joined by a line, in the order of their `position`, which the
agent assigns ([Data model](../data-model.md#postgres)). Each track is one line of five columns that
never wraps, a value too long for its column cut with an ellipsis: the number its name ends with (5
for "מסלול 5"), which the assistant calls it by, with the whole name in a tooltip, and nothing for a
name that ends with no number; its kind as banks abbreviate it (קל"צ for a fixed rate not linked to
the CPI, ק"צ linked, מל"צ and מ"צ for a rate that changes, פריים), with the full words ("קבועה לא
צמודה") in a tooltip; its rate today; its amount; and the month it ends ("עד 12/2038", the term's
months after the month its check was made), with its months in a tooltip. The list's `track` of the
check gives the name, the kind, the rate and the linkage. A row of the folder shows the `totals` the
list gives it, which the agent adds over the folder's tracks, so the page adds no amounts: what its
tracks owe and what they pay a month ("1,500,000₪ · 7,552₪ חודשי"), and its last row counts them ("3
מסלולים"). The track that is open shows in place as a check's usual entry, with its chip, its dates
and its archive icon; a row of its own gives the kind in full with the rate ("קל"צ (קבועה לא צמודה)
· 4.27%"), and its months row gives the end month with the months ("עד 12/2039 (156 חודשים)"), so
one track at most is unfolded. A folder starts with its tracks hidden, unless one of them is open; a
click on that count or on the chevron before it shows them and hides them again, and hiding them
while one is open opens the folder in its place. Archiving a folder archives its tracks and
restoring it restores them, so a track under an archived folder has no restore icon; a track
archived on its own stands among the archived checks as an entry of its own. The fold of the live
checks past the pinned ones counts a folder with its tracks as one.

The tracks of a mortgage the person already holds, described in a mortgage folder's chat, each
become a mortgage check of their own. The folder shows a note (`TracksAddedNote` in
`check/`): "מסלולי משכנתא נוספו: 4, 8, 11", each label a button to the track's check. A label is
the number in the bank's name for the track ("מסלול 11" is 11), else the track's place in the
description in Roman numerals (II), which no bank's number can be mistaken for. A line follows
per track not loaded with its reason, named by the person's name for it or else by its place
("מסלול IV לא נוסף: חסר: מועד סיום"); with no check created only those lines show.
Each created check opens with a note of
what was loaded (`TrackLoadedNote`): "נטען מסלול 9: 617,517 ₪, 144 חודשים, ריבית קבועה 3.99%, לא
צמוד.", with the month a changing rate is updated and, when code's first payment differs from the
bank's, both payments and a suggestion to check what was read. Under it a line links back to the
check the track was loaded into, titled as the checks list titles it ("מתוך: משכנתא" for a
mortgage folder); the note requests that check (`GET /api/checks/{check_id}`), and shows the line
once it answers. An archived source still links; a deleted one shows "מתוך בדיקה שנמחקה" with no
link, and a track loaded before its source was kept shows no line.

An empty mortgage folder's conversation opens with a note (`FolderNote` in `check/`) on its
`mortgage.folder` event, one sentence with a link in each of its two ways to start: "תיק משכנתא:
לתכנן חדשה, או לבדוק קיימת: העלו בתיבה למטה (📎) דוח יתרות לסילוק, שלכם או דוח לדוגמא." The brackets
hold the paperclip of the chat box's upload button. The note leaves once the folder holds a loaded
track, and it opens on the first way's form, its amount filled, when the opening card gave one. The
last words, "דוח לדוגמא", download the sample payoff statement among the page's own files
(`public/sample-payoff-statement.pdf`), for a person with no statement of their own; uploaded as any
statement is, the agent shows it with no model call ([agent](agent.md)). The first link, "לתכנן
חדשה", opens and closes a form in the note (`MortgagePlanForm`) of three steps: the mortgage's
amount and the largest part of it at a prime rate (a percent up to 66.66, starting at 33.33); either
the largest monthly payment or the number of months; and a bank's offer. The share has one line
under its box, "עד 66.66%: לפי בנק ישראל, לפחות שליש מהמשכנתא בריבית קבועה.", which turns red while
the box holds a share the server would refuse; the step waits for a share it takes. A step's "המשך",
or Enter, checks it and folds it into one line of its figures with a chevron, which opens it again;
"המשך" then returns to the step the person was at, and the plan button shows only with the last step
open. The form is built from the term card's rows and its choice of what to calculate by
(`CalculateBy`, which both render), under the term form's classes. The last step's panel, opened by
the tick "יש לי הצעה מבנק", takes a bank's offer: the bank's name and a rate per track, the prime
one as a margin typed with either minus sign. Its boxes open empty, a rate's box with its market
average of the account data (`mortgage_plan_rates`) as a faint placeholder, and while it is open the
button reads "שמירה" and waits for every box. A box outside the engine's range or with more than two
decimals shows one line and sends nothing; closed, a line says the tracks are priced at the
averages. It sends `POST /api/checks/{check_id}/mortgage-plan`, with `offer` when the panel is open.
When no term keeps the first payment within the ceiling, the plan runs the longest term and the
conversation says so, with that payment. A plan the server refuses shows one line in the form, that
every track needs 1,000 ₪ at least; the server's own reason goes to the console. The agent loads the
plan's tracks with no model call ([agent](agent.md)).

An empty folder's chat box also takes the bank's payoff statement as a PDF. A paperclip at the start
of the box's row of buttons opens the file picker; the chosen file shows above the box with its name
and a button that removes it. The name's hint, and an i beside it that a tap opens, since a phone
shows no hint, say the file goes to the model provider for reading and is not kept. Send then posts
the file as the body of `POST /api/checks/{check_id}/statement`. A file the server will not read
leaves its reason under the box: not a PDF, protected by a password, no text (a scan), too many
pages, or too large. The tracks read arrive as `statement.read` and show as a card in the
conversation (`StatementCard`): the bank and the statement's date, a row per track, under the bank's
number for it and its kind ("5 · קבועה לא צמודה"), with what it owes, its rate, its last month and
its payment, and the totals. What a track owes is its principal with the principal's linkage; an i
beside the balance heading opens a line saying the statement's payoff amount is higher by the
interest since the last payment. In the two-line form, which has no headings, the i stands beside
the card's title and its line says the balance is each track's bold figure. A prime track's rate is
its margin with the sign before the digits ("פריים −0.65%"). The server prices each track, so a
track whose statement payment is not the one code computes ([domain rules](../domain-rules.md)) is
shaded, with both payments said under the table, as is a track that cannot load, with the reason;
when every track's payment matches, one line says so. A total the statement prints that the tracks
do not add up to is said above the button.

While the statement waits, "עריכה" on a row opens the track's figures as boxes under it: the
rate's kind, whether it is linked, the principal, the rate or the margin over prime, the last
month, a changing track's month of change, and the statement's payment. "סיום" sends every
track with `PUT /api/checks/{check_id}/statement`, the changed one marked `edited`, and
"הסרת המסלול" sends the tracks without it; the only track left cannot be removed. The server
answers with a `statement.read` marked `revised`, which takes the card's place where it sits
(the reducer of `check/events.ts`), and a corrected track says "(תוקן)" beside its name. A box
typed wrong, or a correction the server refuses, is said in the form and nothing changes. The
button, "טעינת המסלולים", posts `POST /api/checks/{check_id}/statement-confirmation`, and shows
only on the statement read last, until tracks load; it is disabled while a track is open for
editing. Five columns need a conversation about 480 pixels wide, which a phone never gives and a
computer gives only in a window of about 1,400 pixels or more. In a narrower one the card shows no
table: each track takes two lines, its number and kind with what it owes, then its rate with its
payment ("לחודש"), the edit link is a pencil beside them, and the last month is dropped. A folder's
card column holds no recommendation, since each of its tracks is a check with a card of its own.
A planned folder's card states what the plan form asked for, from its `mortgage.planned` event,
in the decision section a loan's card opens with. A plan for a term states the amount over it
("משכנתא של 1,000,000 ₪ ל-360 חודשים (עד 12/2056)."); a plan for a payment ceiling states
the amount at that ceiling, then the term it gave ("התקופה לפי ההחזר: 336 חודשים (עד 12/2054)"),
with a red line between them when the tracks' first payments together pass it. An i beside the
term opens a line saying the ceiling is held against the first payment, since a linked track's
payment rises with the index and income is assumed to rise with it. Once the folder's chat stated
a ceiling (`ceiling.set`) or changed a track's term (`mortgage.terms_changed`), the section states
what holds now in place of what the form asked: the form's amount when there is one, the ceiling,
the chat's or else the form's ("משכנתא של 1,000,000 ₪ בהחזר חודשי של עד 9,000 ₪.", or "החזר חודשי
של עד 9,000 ₪ לכל המסלולים יחד." for a folder loaded from a statement), with the red line when the
tracks' first payments together pass it now, and no term, since each track has its own. A term
change stored while the folder is open refetches the checks list, which holds the tracks'
payments. Under it, a folder
with tracks tables them as the checks list lines them up under the folder, each with its first
payment after its end and then, under "כולל ריבית", everything it repays with its interest, and a
totals row of what they owe, pay a month and repay together; a click on a row opens the track.
A folder planned from a bank's offer heads the tracks' amounts "סכום", not "יתרה", since
nothing is owed yet. A folder with neither a plan nor tracks has an empty card column.

Two kinds of live check are pinned, so they always show: the newest one the person has used, and a
check not yet started. The other live checks show on every load, and a chevron under the live checks
folds them away and shows them again. Folding them while the open check is one of them opens the
first pinned check in its place. Archived checks follow the live ones in a group of their own,
folded until the person opens it. The group's heading counts them from the load's `archived_count`,
and its items are fetched when it first unfolds, when the check the address names is not a live one,
or when the person has no live check. An archived check is read-only, with a note closing its
conversation. An archived check, with a folder's tracks, moves to the group at the click, ahead of
the server's answer, and the list's loads answered before it are dropped. Archiving the open check
opens the newest live check in its place at once, or a new check when none is left, so the open
check is never one hidden in the folded group. A refused archive brings the check back, reopens it
and says why; a new check opened meanwhile stays, unused, with its cancel icon. An archived check
has a restore icon. A check the person has used is never deleted from the page, since its events
feed the dashboard's past days; a check not yet started has no events.

## Serving

The agent serves the built page. When `AGENT_FRONTEND_DIST` names a folder, `_mount_frontend` in
`platform/app.py` mounts it at `/` after the API routers, so API paths win, and refuses to start
when the folder has no `index.html`. Its HTML goes
out with `Cache-Control: no-cache`, so the first load after a deploy gets the new copy; the
scripts and styles the build makes carry a content hash in their names, so a cached copy is never
stale, and the icon is left to the browser's own caching. The page and the API share one origin,
which the sign-in cookie needs ([sign-in.md](../sign-in.md)).

`backend/Dockerfile` has a Node stage that installs the lockfile and runs the build, and copies the
result into the agent image at `/app/frontend`, where `ENV AGENT_FRONTEND_DIST` points. The stage
runs on the build machine's own processor even when the image is built for the instance's, since its
output is static files and an emulated type check takes minutes; compose does not pass the key from
the settings files, so a host path there cannot replace the image's copy. An agent started on the
host sets it in `scripts/lib/stack-params.sh` to `frontend/dist`, or leaves it unset to serve the
API only.

In development `npm run dev` in `frontend/` starts Vite, which proxies `/api` to the agent at
`http://localhost:8101` (`frontend/vite.config.ts`). The page is then at `http://localhost:5173`,
which Google sign-in needs as a second authorized redirect URI (`http://localhost:5173/`)
([sign-in.md](../sign-in.md)).