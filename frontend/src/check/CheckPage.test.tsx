import { SAMPLE_STATEMENT_PATH } from '../api/checks.ts'
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type {
  AwaitingOffer,
  CheckEvent,
  CheckSummary,
  Finances,
  MessageStatus,
  Question,
} from '../api/types.ts'
import { FakeEventSource } from '../test/fakeEventSource.ts'
import {
  assistantMessage,
  awaitingAvis,
  awaitingBalloonShort,
  awaitingMaxShort,
  ceilingSet,
  checkArchived,
  financesUpdated,
  loanSet,
  mortgageFolder,
  offerAwaiting,
  offerDropped,
  avisReading,
  offerSettled,
  optionFixed36,
  exampleBalloon,
  exampleRegular,
  optionsRemoved,
  optionBalloon,
  optionPrime36,
  optionRegular,
  optionRegularDearer,
  questionAsked,
  recommendationPrime,
  rollingRecommended,
  rollingSet,
  REFERENCE_DECISION,
  termSet,
  tracksAdded,
  statusShown,
  turnStatus,
  userMessage,
  withSeq,
  scenarioShown,
  scheduleShown,
  MARKET_RATES,
  PLAN_AVERAGES,
  listedCheck,
  listedFolder,
  listedRolling,
  typedBalloon,
} from '../test/fixtures.ts'
import { restoreScrollIntoView, stubScrollIntoView } from '../test/scrollIntoView.ts'
import type { AwaitingFocus } from './Chat.tsx'
import { CheckPage } from './CheckPage.tsx'
import {
  CONTINUE,
  NO_OFFER_YET,
  OFFER_CANCEL,
  OFFER_GRACE_LABEL,
  offerGracePastTerm,
  OFFER_LENDER_LABEL,
  OFFER_MONTHS_LABEL,
  OFFER_FORM_TITLE,
  offerLine,
  offerRateBox,
  TO_CARD,
  TO_SCHEDULE,
  RETURN_STATUS_TITLE,
  TO_CARD_PANE,
  FOLDER_NOTE,
  FOLDER_NOTE_SENTENCE,
  CEILING_CHIP,
  FOLDER_PLAN_LINK,
  TERM_BOX_LABEL,
  MORTGAGE_PLAN_FORM,
  CEILING_TERM_HINT,
  DECISION_TITLE,
  HINT_LABEL,
  EMPTY_CARD,
  SEND_BUTTON,
  STATEMENT_CARD,
  STATEMENT_UPLOAD,
  TERM_CARD_SKIP,
} from './copy.ts'
import { wholeText } from '../test/wholeText.ts'

const MESSAGES = '/api/checks/c1/messages'
const PLAN = '/api/checks/c1/mortgage-plan'
const FINANCES = '/api/checks/c1/finances'
const MARKET = '/api/checks/c1/market-sample'
const OFFER = '/api/checks/c1/offer-sample'
const TERM = '/api/checks/c1/term'
const TERM_CEILING = '/api/checks/c1/term-ceiling'
const AWAITING = '/api/checks/c1/awaiting-offers/a-1'
const MAX_AMOUNT = '/api/checks/c1/awaiting-offers/a-max/amount'
const BALLOON_AMOUNT = '/api/checks/c1/awaiting-offers/a-balloon/amount'
const OPENING = '/api/checks/c1/opening'
const TERM_CONFIRMATION = '/api/checks/c1/term-confirmation'
const UNANSWERED = '/api/checks/c1/unanswered'
const SCHEDULE = '/api/checks/c1/schedule'
const METHODS = '/api/checks/c1/methods-question'
const FOLDER = '/api/checks/c1/folder'
const ROLLING = '/api/checks/c1/rolling'
const ROLLING_CHAT = '/api/checks/c1/rolling-chat'
const STATEMENT = '/api/checks/c1/statement'
const STATEMENT_CONFIRMATION = '/api/checks/c1/statement-confirmation'

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status })
}

/** Stubs fetch: a finances PUT answers `onFinances`, the PUT of a reading or of an amount answer
 * `onReading`, a term PUT an empty 204, and every POST of a line `onMessage`. */
function stubApi(
  onMessage: () => Response | Promise<Response> = () => new Response(null, { status: 202 }),
  onFinances: () => Response | Promise<Response> = () => jsonResponse(200, {}),
  onReading: () => Response = () => new Response(null, { status: 204 }),
) {
  const fetchStub = vi.fn((path: string, init?: RequestInit) => {
    if (path === FINANCES && init?.method === 'PUT') return Promise.resolve(onFinances())
    if (path === MESSAGES && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === MARKET && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === OFFER && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === TERM_CEILING && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === OPENING && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === TERM_CONFIRMATION && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === UNANSWERED && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === SCHEDULE && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === METHODS && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === FOLDER && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === ROLLING && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === ROLLING_CHAT && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === PLAN && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === STATEMENT && init?.method === 'POST') return Promise.resolve(onMessage())
    if (path === STATEMENT && init?.method === 'PUT') return Promise.resolve(onReading())
    if (path === STATEMENT_CONFIRMATION && init?.method === 'POST') {
      return Promise.resolve(onMessage())
    }
    if (path === TERM && init?.method === 'PUT') return Promise.resolve(new Response(null, { status: 204 }))
    if (path === AWAITING && init?.method === 'PUT') return Promise.resolve(onReading())
    if (path === BALLOON_AMOUNT && init?.method === 'PUT') return Promise.resolve(onReading())
    if (path === MAX_AMOUNT && init?.method === 'PUT') return Promise.resolve(onReading())
    return Promise.reject(new Error(`unexpected request ${init?.method ?? 'GET'} ${path}`))
  })
  vi.stubGlobal('fetch', fetchStub)
  return fetchStub
}

function sentTexts(fetchStub: ReturnType<typeof stubApi>): string[] {
  return fetchStub.mock.calls
    .filter(([path]) => path === MESSAGES)
    .map(([, init]) => (JSON.parse(String(init?.body)) as { text: string }).text)
}

/** The bodies of the finances PUTs, in order. */
function financesPuts(fetchStub: ReturnType<typeof stubApi>): unknown[] {
  return fetchStub.mock.calls
    .filter(([path, init]) => path === FINANCES && init?.method === 'PUT')
    .map(([, init]) => JSON.parse(String(init?.body)))
}

function emit(...events: CheckEvent[]) {
  const source = FakeEventSource.last()
  act(() => {
    for (const event of events) {
      const id = event.seq === null ? '' : String(event.seq)
      source.emit(event.type, JSON.stringify(event.data), id)
    }
  })
}

/** A check as the checks list shows it once the person has written: no loan, no term, no
 * recommendation. */
const WRITTEN = { first_at: '2026-01-01T08:00:00Z', last_at: '2026-01-02T09:30:00Z' }
const NEW_CHECK = listedCheck('c1', '2026-11-15T10:00:00Z', { messages: WRITTEN })

function renderPage(
  onChecksChanged = vi.fn(),
  onClone = vi.fn(() => Promise.resolve()),
  listed: CheckSummary = NEW_CHECK,
  focusAwaiting: AwaitingFocus | null = null,
  showFinances = false,
  onTermCardLive = vi.fn(),
  onShowCard = vi.fn(),
  messages: MessageStatus | null = { limit: 20, left: 20, next_free: null },
  onMessagesChanged = vi.fn(),
  finances: Finances = { net_fixed_income: null, fixed_expenses: null },
) {
  const onShowChat = vi.fn()
  const onCardReady = vi.fn()
  render(
    <CheckPage
      checkId="c1"
      listed={listed}
      tracks={[]}
      marketRates={{
        market_rates: MARKET_RATES,
        mortgage_market_rates: MARKET_RATES,
        mortgage_plan_rates: PLAN_AVERAGES,
      }}
      finances={finances}
      sidebar={<nav>הבדיקות שלי</nav>}
      activePane="chat"
      onChecksChanged={onChecksChanged}
      onClone={onClone}
      onOpenCheck={vi.fn()}
      focusAwaiting={focusAwaiting}
      showFinances={showFinances}
      firstCheck={false}
      onTermCardLive={onTermCardLive}
      onCardReady={onCardReady}
      onShowCard={onShowCard}
      onShowChat={onShowChat}
      onShowList={vi.fn()}
      onNewCheck={vi.fn()}
      openingType={null}
      messages={messages}
      onMessagesChanged={onMessagesChanged}
    />,
  )
  return {
    onChecksChanged,
    onClone,
    onTermCardLive,
    onShowCard,
    onShowChat,
    onMessagesChanged,
    onCardReady,
  }
}

/** The page with this message status and every other argument at its default. */
function renderWithStatus(messages: MessageStatus | null) {
  const unset = undefined
  return renderPage(unset, unset, unset, unset, unset, unset, unset, messages)
}

/** The page with its finances line asked for, as the checks list's finances link does. */
function renderShowingFinances() {
  return renderPage(
    undefined,
    undefined,
    listedCheck('c1', NEW_CHECK.created_at, { messages: WRITTEN, has_finances: true }),
    null,
    true,
    undefined,
    undefined,
    undefined,
    undefined,
    financesUpdated.data.finances,
  )
}

beforeEach(() => {
  FakeEventSource.reset()
  vi.stubGlobal('EventSource', FakeEventSource)
})
// A page still mounting opens its check's stream, so it unmounts before the stubs go.
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  restoreScrollIntoView()
})

test('the examples chip shows only while the check holds no option and no awaiting offer', () => {
  stubApi()
  renderPage()
  const examplesChip = () => screen.queryByRole('button', { name: 'דוגמאות' })
  emit(userMessage(1, 'רכב, 45,000 ₪'), loanSet, withSeq(termSet, 4), turnStatus(5, 'idle'))
  expect(examplesChip()).toBeInTheDocument()
  emit(withSeq(optionPrime36, 6))
  expect(examplesChip()).not.toBeInTheDocument()
})

test('the monthly payment chip shows only while the check has no ceiling', () => {
  stubApi()
  renderPage()
  const ceilingChip = () => screen.queryByRole('button', { name: 'החזר חודשי' })
  emit(userMessage(1, 'רכב, 45,000 ₪'), loanSet, withSeq(termSet, 4), turnStatus(5, 'idle'))
  expect(ceilingChip()).toBeInTheDocument()
  emit(withSeq(ceilingSet, 6))
  expect(ceilingChip()).not.toBeInTheDocument()
})

test('the simulation chip shows once the check holds an option, example or offer', () => {
  stubApi()
  renderPage()
  const simulationChip = () => screen.queryByRole('button', { name: 'סימולציה' })
  emit(userMessage(1, 'רכב, 45,000 ₪'), loanSet, withSeq(termSet, 4), turnStatus(5, 'idle'))
  expect(simulationChip()).not.toBeInTheDocument()
  emit(withSeq(optionPrime36, 6))
  expect(simulationChip()).toBeInTheDocument()
})

test('replaying the reference events fills the panes', () => {
  stubApi()
  renderPage()
  expect(FakeEventSource.last().url).toBe('/api/checks/c1/events')
  emit(
    userMessage(1, 'רוצה לקנות רכב'),
    loanSet,
    optionPrime36,
    optionFixed36,
    recommendationPrime,
    assistantMessage(7, 'a1', 'הנה ההמלצה'),
    turnStatus(8, 'idle'),
  )

  const page = document.querySelector('.check-page')!
  expect(page).toHaveAttribute('data-active-pane', 'chat')
  expect(page.querySelector('.pane-side')).toHaveTextContent('הבדיקות שלי')
  expect(page.querySelector('.pane-chat')).toHaveTextContent('הנה ההמלצה')
  expect(screen.getByText(wholeText(REFERENCE_DECISION))).toBeInTheDocument()
  expect(screen.getByText('מועדפת')).toBeInTheDocument()
})

test('a check opened after a quiet period shows where it stopped', () => {
  renderPage()
  const longAgo = (event: CheckEvent): CheckEvent =>
    ({ ...event, data: { ...event.data, at: '2020-01-01T08:00:00Z' } }) as unknown as CheckEvent
  emit(
    ...[
      userMessage(1, 'רכב, 45,000 ₪'),
      loanSet,
      withSeq(termSet, 4),
      withSeq(optionPrime36, 5),
      withSeq(optionFixed36, 6),
      withSeq(recommendationPrime, 7),
      assistantMessage(8, 'a1', 'הנה ההמלצה'),
      turnStatus(9, 'idle'),
    ].map(longAgo),
  )

  const status = screen.getByText(RETURN_STATUS_TITLE).closest('.bubble')
  expect(status).toHaveTextContent('עדיין בלי הצעה אמיתית')
  expect(screen.getByRole('button', { name: TO_CARD_PANE })).toBeInTheDocument()

  const now = new Date().toISOString()
  emit({ type: 'message.user', data: { text: 'מהי ריבית הפריים?', at: now }, seq: 10 } as CheckEvent)

  const turns = [...document.querySelectorAll('.chat-turn')].map((turn) => turn.textContent)
  expect(turns.at(-2)).toContain(RETURN_STATUS_TITLE)
  expect(turns.at(-1)).toContain('מהי ריבית הפריים?')
})

test('a status of a recommended check leads to the recommendation pane', async () => {
  const { onShowCard } = renderPage()
  emit(
    withSeq(loanSet, 1),
    withSeq(optionPrime36, 2),
    withSeq(optionFixed36, 3),
    withSeq(recommendationPrime, 4),
    assistantMessage(5, 'a1', 'הנה ההמלצה'),
    userMessage(6, 'מה עכשיו?'),
    turnStatus(7, 'running'),
    statusShown(8),
    turnStatus(9, 'idle'),
  )

  await userEvent.setup().click(screen.getByRole('button', { name: TO_CARD_PANE }))

  expect(onShowCard).toHaveBeenCalledTimes(1)
})

test("the reply that presents the recommendation leads to the card's table", async () => {
  const scrolled = stubScrollIntoView()
  const { onShowCard } = renderPage()
  emit(
    userMessage(1, 'אפשר לראות דוגמאות?'),
    turnStatus(2, 'running'),
    withSeq(optionPrime36, 3),
    withSeq(optionFixed36, 4),
  )
  expect(screen.queryByRole('button', { name: TO_CARD })).toBeNull()

  emit(withSeq(recommendationPrime, 5), assistantMessage(6, 'a1', 'הנה ההמלצה'), turnStatus(7, 'idle'))
  const fold = document.querySelector('details.fold') as HTMLDetailsElement
  fold.open = false
  await userEvent.setup().click(screen.getByRole('button', { name: TO_CARD }))

  expect(onShowCard).toHaveBeenCalledTimes(1)
  await waitFor(() => expect(fold.open).toBe(true))
  expect(fold).toHaveClass('fold-flash')
  expect(scrolled.mock.contexts).toContain(fold)
  restoreScrollIntoView()
})

test("a scenario table's lender chip shows the card and brings its offer into view", async () => {
  const scrolled = stubScrollIntoView()
  const { onShowCard } = renderPage()
  emit(
    userMessage(1, 'ומה אם המדד יעלה?'),
    withSeq(optionPrime36, 2),
    withSeq(optionFixed36, 3),
    withSeq(recommendationPrime, 4),
    scenarioShown(5),
    turnStatus(6, 'idle'),
  )
  await userEvent.setup().click(screen.getByRole('button', { name: /פריסבי/ }))

  expect(onShowCard).toHaveBeenCalledTimes(1)
  const card = document.getElementById('option-prime-36')
  await waitFor(() => expect(card).toHaveClass('card-focus'))
  expect(scrolled.mock.contexts).toContain(card)
  restoreScrollIntoView()
})

test('a lender chip of an offer the card does not show still shows the card', async () => {
  const { onShowCard } = renderPage()
  emit(userMessage(1, 'ומה אם המדד יעלה?'), scenarioShown(2), turnStatus(3, 'idle'))
  await userEvent.setup().click(screen.getByRole('button', { name: /פריסבי/ }))

  expect(onShowCard).toHaveBeenCalledTimes(1)
})

test('sending posts the text to the check and clears the input', async () => {
  const fetchStub = stubApi()
  renderPage()
  const input = screen.getByRole('textbox')
  await userEvent.type(input, 'שלום{Enter}')

  await waitFor(() => expect(input).toHaveValue(''))
  expect(sentTexts(fetchStub)).toEqual(['שלום'])
})

test('the market sample goes to its own route, any other text to the model', async () => {
  const fetchStub = stubApi()
  renderPage()
  await userEvent.click(screen.getByRole('button', { name: 'פריים ומדדים' }))
  await userEvent.click(screen.getByRole('button', { name: 'שליחה' }))

  await waitFor(() => expect(screen.getByRole('textbox')).toHaveValue(''))
  expect(fetchStub.mock.calls.map(([path]) => path)).toEqual([MARKET])
  expect(sentTexts(fetchStub)).toEqual([])
})

test('the offer chip sentence goes to its own route, typed with more words to the model', async () => {
  const fetchStub = stubApi()
  renderPage()
  emit(loanSet)
  const input = screen.getByRole('textbox')
  await userEvent.type(input, 'קיבלתי הצעה להלוואה מגורם מממן{Enter}')
  await waitFor(() => expect(input).toHaveValue(''))
  await userEvent.type(input, 'קיבלתי הצעה להלוואה מגורם מממן, מהבנק{Enter}')
  await waitFor(() => expect(input).toHaveValue(''))

  expect(fetchStub.mock.calls.map(([path]) => path)).toEqual([OFFER, MESSAGES])
})

const chip = (name: string) => screen.queryByRole('button', { name })
const TERM_CARD: Question = { kind: 'term', term_months: 60, first_payment: '910.00' }

test('the offer chip shows once the term card is skipped, and opens the form', async () => {
  const fetchStub = stubApi()
  renderPage()
  emit(
    userMessage(1, 'רכב, 45,000 ₪'),
    withSeq(loanSet, 2),
    questionAsked(3, TERM_CARD),
    turnStatus(4, 'idle'),
  )
  expect(chip('קיבלתי הצעה')).not.toBeInTheDocument()
  expect(chip('דוגמאות')).not.toBeInTheDocument()

  emit(userMessage(5, TERM_CARD_SKIP))
  expect(chip('דוגמאות')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'קיבלתי הצעה' }))
  await waitFor(() => expect(fetchStub.mock.calls.map(([path]) => path)).toEqual([OFFER]))
})

test('a check with no loan yet has no offer chip and no examples chip', () => {
  stubApi()
  renderPage()
  emit(userMessage(1, 'שלום'), turnStatus(2, 'idle'))
  expect(chip('קיבלתי הצעה')).not.toBeInTheDocument()
  expect(chip('דוגמאות')).not.toBeInTheDocument()
})

test('the offer chip sentence on a check with no loan goes to the model, which asks for it', async () => {
  const fetchStub = stubApi()
  renderPage()
  const input = screen.getByRole('textbox')
  await userEvent.type(input, 'קיבלתי הצעה להלוואה מגורם מממן{Enter}')
  await waitFor(() => expect(input).toHaveValue(''))

  expect(fetchStub.mock.calls.map(([path]) => path)).toEqual([MESSAGES])
})

test('a 429 asks for the message status again and keeps the text', async () => {
  const today = new Date()
  const nextAllowed = new Date(
    today.getFullYear(),
    today.getMonth(),
    today.getDate() + 1,
    7,
    5,
  ).toISOString()
  stubApi(() =>
    jsonResponse(429, { detail: 'daily message cap reached', next_allowed: nextAllowed }),
  )
  const { onMessagesChanged } = renderPage()
  const input = screen.getByRole('textbox')
  await userEvent.type(input, 'שלום{Enter}')

  await waitFor(() => expect(onMessagesChanged).toHaveBeenCalledTimes(1))
  expect(input).toHaveValue('שלום')
  expect(screen.queryByText(/לא נשלחה/)).not.toBeInTheDocument()
})

test('the chat shows how many messages the model answers are left, and until when', () => {
  stubApi()
  const today = new Date()
  const nextFree = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1, 9, 5)
  renderWithStatus({ limit: 20, left: 14, next_free: nextFree.toISOString() })

  const status = screen.getByText('נותרו 14 מתוך 20 הודעות מבוססות AI עד 09:05 ביום הבא')
  expect(status).not.toHaveClass('low')
  expect(screen.getByRole('textbox')).toBeEnabled()
})

test('three messages left or fewer are emphasized', () => {
  stubApi()
  const today = new Date()
  const nextFree = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1, 9, 5)
  renderWithStatus({ limit: 20, left: 3, next_free: nextFree.toISOString() })

  expect(screen.getByText(/^נותרו 3 מתוך 20 הודעות מבוססות AI עד/)).toHaveClass('low')
})

test('with no message left the chat says when the next one frees and locks the box', () => {
  stubApi()
  const today = new Date()
  const nextFree = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1, 7, 5)
  renderWithStatus({ limit: 20, left: 0, next_free: nextFree.toISOString() })

  expect(
    screen.getByText('הגעתם למכסת ההודעות מבוססות ה-AI. אפשר להמשיך מחר ב-07:05'),
  ).toBeInTheDocument()
  expect(screen.getByRole('textbox')).toBeDisabled()
})

test('a page with no cap shows no message status', () => {
  stubApi()
  renderWithStatus(null)

  expect(screen.queryByText(/הודעות מבוססות/)).not.toBeInTheDocument()
  expect(screen.getByRole('textbox')).toBeEnabled()
})

test('an accepted send asks for the message status again', async () => {
  stubApi()
  const { onMessagesChanged } = renderPage()
  const input = screen.getByRole('textbox')
  await userEvent.type(input, 'שלום{Enter}')
  await waitFor(() => expect(input).toHaveValue(''))

  expect(onMessagesChanged).toHaveBeenCalledTimes(1)
})

test('another failure names it and keeps the text', async () => {
  stubApi(() => jsonResponse(500, { detail: 'boom' }))
  renderPage()
  const input = screen.getByRole('textbox')
  await userEvent.type(input, 'שלום{Enter}')

  expect(await screen.findByText('ההודעה לא נשלחה: boom')).toBeInTheDocument()
  expect(input).toHaveValue('שלום')
})

/** A check whose card compares the two examples, with the turn that presented them ended. */
function emitComparedExamples(status: 'idle' | 'running' = 'idle') {
  emit(
    userMessage(1, 'אפשר לראות דוגמאות?'),
    turnStatus(2, 'running'),
    withSeq(optionPrime36, 3),
    withSeq(optionFixed36, 4),
    withSeq(recommendationPrime, 5),
    turnStatus(6, status),
  )
}

test("a click on an option's total asks for its schedule and shows the conversation", async () => {
  const fetchStub = stubApi()
  const { onShowChat } = renderPage()
  emitComparedExamples()

  await userEvent.click(screen.getAllByTitle(TO_SCHEDULE)[0])

  const [[, init]] = fetchStub.mock.calls.filter(([path]) => path === SCHEDULE)
  expect(JSON.parse(String(init?.body))).toEqual({
    text: expect.stringMatching(/^אפשר לראות את לוח הסילוקין של מסלול פריים .*\(דוגמא\)\?$/),
    option_id: 'prime-36',
  })
  await waitFor(() => expect(onShowChat).toHaveBeenCalledTimes(1))
})

test('a second click on a total whose table is still current shows that table, sending nothing', async () => {
  const fetchStub = stubApi()
  const scrolled = stubScrollIntoView()
  const { onShowChat } = renderPage()
  emitComparedExamples()
  emit(userMessage(7, 'אפשר לראות את לוח הסילוקין?'), scheduleShown(8), turnStatus(9, 'idle'))

  await userEvent.click(screen.getAllByTitle(TO_SCHEDULE)[0])

  expect(fetchStub.mock.calls.filter(([path]) => path === SCHEDULE)).toEqual([])
  expect(onShowChat).toHaveBeenCalledTimes(1)
  const table = document.getElementById('schedule-l-8')
  await waitFor(() => expect(scrolled.mock.contexts).toContain(table))
  restoreScrollIntoView()
})

test('a schedule refused while a turn runs shows nothing and stays on the card', async () => {
  stubApi(() => jsonResponse(409, { detail: 'a turn is running', check_id: 'c1' }))
  const { onShowChat } = renderPage()
  emitComparedExamples()

  await userEvent.click(screen.getAllByTitle(TO_SCHEDULE)[0])

  expect(screen.queryByText(/ההודעה לא נשלחה/)).not.toBeInTheDocument()
  expect(onShowChat).not.toHaveBeenCalled()
})

test("the link under a method's name asks how the methods differ and shows the chat", async () => {
  const fetchStub = stubApi()
  const { onShowChat } = renderPage()
  emitComparedExamples()

  await userEvent.click(screen.getAllByRole('button', { name: 'שפיצר' })[0])
  await userEvent.click(
    screen.getByRole('button', { name: 'מה ההבדל בין שפיצר לקרן שווה? לשאול בשיחה' }),
  )

  const [[, init]] = fetchStub.mock.calls.filter(([path]) => path === METHODS)
  expect(JSON.parse(String(init?.body))).toEqual({ text: 'הסבר את ההבדל בין שפיצר לבין קרן שווה' })
  await waitFor(() => expect(onShowChat).toHaveBeenCalledTimes(1))
})

test('a methods question already answered shows that answer again, sending nothing', async () => {
  const fetchStub = stubApi()
  const scrolled = stubScrollIntoView()
  const { onShowChat } = renderPage()
  emitComparedExamples()
  emit(
    userMessage(7, 'הסבר את ההבדל בין שפיצר לבין קרן שווה'),
    assistantMessage(8, 'm-methods', 'בשתי השיטות מחזירים בכל חודש חלק מהקרן.'),
    turnStatus(9, 'idle'),
  )

  await userEvent.click(screen.getAllByRole('button', { name: 'שפיצר' })[0])
  await userEvent.click(
    screen.getByRole('button', { name: 'מה ההבדל בין שפיצר לקרן שווה? לשאול בשיחה' }),
  )

  expect(fetchStub.mock.calls.filter(([path]) => path === METHODS)).toEqual([])
  expect(onShowChat).toHaveBeenCalledTimes(1)
  const answer = document.getElementById('message-m-methods')
  expect(answer).toHaveTextContent('בשתי השיטות מחזירים בכל חודש חלק מהקרן.')
  await waitFor(() => expect(scrolled.mock.contexts).toContain(answer))
  restoreScrollIntoView()
})

test('the question on the methods, typed as given, goes to its own route', async () => {
  const fetchStub = stubApi()
  renderPage()

  await userEvent.type(screen.getByRole('textbox'), 'הסבר את ההבדל בין שפיצר לבין קרן שווה?{Enter}')

  await waitFor(() =>
    expect(fetchStub.mock.calls.filter(([path]) => path === METHODS)).toHaveLength(1),
  )
  expect(fetchStub.mock.calls.filter(([path]) => path === MESSAGES)).toEqual([])
})

test("an option's total takes no click while a turn runs", () => {
  stubApi()
  renderPage()
  emitComparedExamples('running')

  for (const total of screen.getAllByTitle(TO_SCHEDULE)) expect(total).toBeDisabled()
})

test('a 409 shows nothing', async () => {
  stubApi(() => jsonResponse(409, { detail: 'a turn is running', check_id: 'c1' }))
  renderPage()
  const input = screen.getByRole('textbox')
  await userEvent.type(input, 'שלום{Enter}')

  await waitFor(() => expect(input).toBeEnabled())
  expect(input).toHaveValue('שלום')
  expect(screen.queryByText(/ההודעה לא נשלחה/)).not.toBeInTheDocument()
})

test('replayed turns do not change the checks', async () => {
  stubApi()
  const { onChecksChanged } = renderPage()
  emit(
    turnStatus(1, 'running'),
    turnStatus(2, 'idle'),
    turnStatus(3, 'running'),
    turnStatus(4, 'idle'),
  )
  expect(onChecksChanged).not.toHaveBeenCalled()
})

async function sendHello() {
  const input = screen.getByRole('textbox', { name: 'הודעה לעוזר' })
  await userEvent.type(input, 'שלום{Enter}')
  await waitFor(() => expect(input).toHaveValue(''))
}

test('the checks change once when the turn a send started ends', async () => {
  stubApi()
  const { onChecksChanged } = renderPage()
  await sendHello()
  emit(userMessage(1, 'שלום'), turnStatus(2, 'running'))
  expect(onChecksChanged).not.toHaveBeenCalled()
  emit(turnStatus(3, 'idle'))
  expect(onChecksChanged).toHaveBeenCalledTimes(1)
  emit(turnStatus(4, 'running'), turnStatus(5, 'idle'))
  expect(onChecksChanged).toHaveBeenCalledTimes(1)
})

test('a turn that runs and ends in one batch after a send still counts', async () => {
  stubApi()
  const { onChecksChanged } = renderPage()
  await sendHello()
  emit(userMessage(1, 'שלום'), turnStatus(2, 'running'), turnStatus(3, 'idle'))
  expect(onChecksChanged).toHaveBeenCalledTimes(1)
})

test('a card that cannot be built shows a notice; the chat keeps working', async () => {
  const logged = vi.spyOn(console, 'error').mockImplementation(() => {})
  const fetchStub = stubApi()
  renderPage()
  const [track] = optionFixed36.data.loan.tracks
  const broken = {
    ...optionFixed36,
    data: { ...optionFixed36.data, loan: { tracks: [{ ...track, annual_rate: null }] } },
  }
  emit(broken)

  expect(screen.getByText('לא הצלחנו להציג את ההמלצה.')).toBeInTheDocument()
  expect(logged).toHaveBeenCalledWith(
    'the recommendation card failed',
    expect.any(Error),
    expect.anything(),
  )
  await userEvent.type(screen.getByLabelText('הודעה לעוזר'), 'שלום{Enter}')
  await waitFor(() => expect(sentTexts(fetchStub)).toEqual(['שלום']))
  logged.mockRestore()
})

const EXPENSES_QUESTION = questionAsked(3, {
  field: 'fixed_expenses',
  text: null,
  choices: null,
})

/** Renders the page with a live term card proposing 60 months. */
function askTerm() {
  renderPage()
  emit(
    userMessage(1, 'אני רוצה הלוואה בסך 60,000₪'),
    turnStatus(2, 'running'),
    questionAsked(3, { kind: 'term', term_months: 60, first_payment: '910.00' }),
  )
  emit(turnStatus(4, 'idle'))
}

/** The calls the page made, as "METHOD path", with each body that has one. */
function requests(fetchStub: ReturnType<typeof stubApi>): string[] {
  return fetchStub.mock.calls.map(
    ([path, init]) => `${init?.method ?? 'GET'} ${path} ${String(init?.body ?? '')}`.trim(),
  )
}

const CONFIRMED = [
  `PUT ${TERM} {"term_months":60,"payment_ceiling":null}`,
  `POST ${TERM_CONFIRMATION} {"text":"אישור: 60 חודשים"}`,
]

test('the term card\'s confirm by term saves the term, then asks for what follows it', async () => {
  const fetchStub = stubApi()
  askTerm()
  await userEvent.click(screen.getByRole('radio', { name: 'מספר חודשים' }))
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))
  await waitFor(() => expect(requests(fetchStub)).toEqual(CONFIRMED))
})

test('the card\'s term typed in the chat confirms it too', async () => {
  for (const typed of ['60', '60 חודשים']) {
    const fetchStub = stubApi()
    askTerm()
    await userEvent.type(screen.getByPlaceholderText(/אפשר לכתוב כאן/), `${typed}{Enter}`)
    await waitFor(() => expect(requests(fetchStub)).toEqual(CONFIRMED))
    cleanup()
  }
})

test('a new ceiling alone on the term card is one request with its line', async () => {
  const fetchStub = stubApi()
  askTerm()
  await userEvent.type(screen.getByRole('textbox', { name: 'החזר חודשי מרבי' }), '1000')
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `POST ${TERM_CEILING} {"text":"החזר חודשי מרבי: 1,000 ₪","payment_ceiling":"1000"}`,
    ]),
  )
})

test('another term chosen on the term card saves it alone, then confirms it', async () => {
  const fetchStub = stubApi()
  askTerm()
  await userEvent.click(screen.getByRole('radio', { name: 'מספר חודשים' }))
  const term = screen.getByRole('textbox', { name: 'מספר חודשים' })
  await userEvent.clear(term)
  await userEvent.type(term, '48')
  await userEvent.click(screen.getByRole('button', { name: 'אישור' }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `PUT ${TERM} {"term_months":48,"payment_ceiling":null}`,
      `POST ${TERM_CONFIRMATION} {"text":"אישור: 48 חודשים"}`,
    ]),
  )
})

test('another term typed in the chat goes to the model as text', async () => {
  const fetchStub = stubApi()
  askTerm()
  await userEvent.type(screen.getByPlaceholderText(/אפשר לכתוב כאן/), '48{Enter}')
  await waitFor(() => expect(requests(fetchStub)).toEqual([`POST ${MESSAGES} {"text":"48"}`]))
})

/** Renders the page with a live question for the fixed expenses. */
function askExpenses(onChecksChanged = vi.fn()) {
  renderPage(onChecksChanged)
  emit(userMessage(1, 'רוצה לקנות רכב'), turnStatus(2, 'running'), EXPENSES_QUESTION)
  emit(turnStatus(4, 'idle'))
  return document.querySelector<HTMLElement>('.bubble-question')!
}

async function answerExpenses(bubble: HTMLElement, amount: string) {
  const box = within(bubble).getByRole('textbox', { name: 'הוצאות קבועות' })
  await userEvent.clear(box)
  await userEvent.type(box, amount)
  await userEvent.click(within(bubble).getByRole('button', { name: 'אישור' }))
}

test('a finances answer is saved to the check, then sent as a line', async () => {
  const fetchStub = stubApi()
  const onChecksChanged = vi.fn()
  const bubble = askExpenses(onChecksChanged)
  await answerExpenses(bubble, '4500')

  await waitFor(() => expect(sentTexts(fetchStub)).toEqual(['הוצאות קבועות: 4,500 ₪']))
  expect(financesPuts(fetchStub)).toEqual([{ fixed_expenses: '4500' }])
  const paths = fetchStub.mock.calls.map(([path, init]) => `${init?.method ?? 'GET'} ${path}`)
  expect(paths.indexOf(`PUT ${FINANCES}`)).toBeLessThan(paths.indexOf(`POST ${MESSAGES}`))
  expect(onChecksChanged).toHaveBeenCalledTimes(1)
})

test('a refused finances save stays on the question and sends nothing', async () => {
  const fetchStub = stubApi(undefined, () => jsonResponse(422, { detail: 'negative expenses' }))
  const bubble = askExpenses()
  await answerExpenses(bubble, '4500')

  expect(await screen.findByText('הערך לא התקבל: negative expenses')).toBeInTheDocument()
  expect(sentTexts(fetchStub)).toEqual([])
  expect(within(bubble).getByRole('button', { name: 'אישור' })).toBeEnabled()
})

test('a capped send after a saved answer keeps the bubble', async () => {
  const today = new Date()
  const nextAllowed = new Date(
    today.getFullYear(),
    today.getMonth(),
    today.getDate() + 1,
    7,
    5,
  ).toISOString()
  const fetchStub = stubApi(() =>
    jsonResponse(429, { detail: 'daily message cap reached', next_allowed: nextAllowed }),
  )
  const bubble = askExpenses()
  await answerExpenses(bubble, '4500')

  await waitFor(() => expect(sentTexts(fetchStub)).toHaveLength(1))
  expect(financesPuts(fetchStub)).toEqual([{ fixed_expenses: '4500' }])
  expect(within(bubble).getByRole('textbox', { name: 'הוצאות קבועות' })).toBeInTheDocument()
  expect(within(bubble).getByRole('button', { name: 'אישור' })).toBeEnabled()
})

test('a skip sends its line without saving anything', async () => {
  const fetchStub = stubApi()
  const bubble = askExpenses()
  await userEvent.click(within(bubble).getByRole('button', { name: 'דילוג' }))

  await waitFor(() => expect(sentTexts(fetchStub)).toEqual(['דילוג על: הוצאות קבועות']))
  expect(financesPuts(fetchStub)).toEqual([])
})

test('a failed folder shows the failure and keeps the bubble', async () => {
  stubApi(() => jsonResponse(500, { detail: 'boom' }))
  const bubble = askExpenses()
  await userEvent.click(within(bubble).getByRole('button', { name: 'דילוג' }))

  expect(await screen.findByText('ההודעה לא נשלחה: boom')).toBeInTheDocument()
  expect(within(bubble).getByRole('button', { name: 'דילוג' })).toBeEnabled()
})

test('a typed message closes the live question', async () => {
  stubApi()
  const bubble = askExpenses()
  expect(within(bubble).getByRole('button', { name: 'דילוג' })).toBeInTheDocument()
  await userEvent.type(screen.getByRole('textbox', { name: 'הודעה לעוזר' }), 'יש לי 5000{Enter}')
  emit(userMessage(5, 'יש לי 5000'), turnStatus(6, 'running'))

  expect(within(bubble).queryByRole('button')).not.toBeInTheDocument()
  expect(bubble).toHaveTextContent('כמה יוצא כל חודש על הוצאות קבועות?')
})

const CLONE_OFFER = { field: null, text: null, choices: null, offer_clone: true } as const

test('a clone offer clones with its choice and the request, and answers this check with the other', async () => {
  const fetchStub = stubApi()
  const { onClone } = renderPage()
  emit(userMessage(1, 'ומה עם 1,000 בחודש?'), questionAsked(2, CLONE_OFFER))

  const question = screen.getByText(/לעדכן את הבדיקה הזאת\?/, { selector: '.question-label' })
  expect(question).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'דילוג' })).not.toBeInTheDocument()
  const choices = screen.getByText('לשכפל ולבדוק בנפרד').parentElement!
  const [update, clone] = within(choices).getAllByRole('button')
  expect([update.textContent, update.className]).toEqual(['לעדכן את הבדיקה הזאת', 'primary'])
  expect(clone.textContent).toBe('לשכפל ולבדוק בנפרד')
  await userEvent.click(screen.getByRole('button', { name: 'לשכפל ולבדוק בנפרד' }))
  expect(onClone).toHaveBeenCalledWith('לשכפל ולבדוק בנפרד: ומה עם 1,000 בחודש?')
  expect(sentTexts(fetchStub)).toEqual([])

  await userEvent.click(screen.getByRole('button', { name: 'לעדכן את הבדיקה הזאת' }))
  expect(sentTexts(fetchStub)).toEqual(['לעדכן את הבדיקה הזאת'])
})

test('an archived check shows the manual archive line only, with no stale banner', () => {
  stubApi()
  renderPage()
  emit(userMessage(1, 'א'), checkArchived(2))

  expect(screen.getByRole('note')).toHaveTextContent('הבדיקה הועברה לארכיון ידנית.')
  expect(screen.queryByRole('button', { name: 'מעבר לבדיקה המעודכנת' })).not.toBeInTheDocument()
  expect(screen.queryByText('ההמלצה חושבה לפי פרופיל קודם.')).not.toBeInTheDocument()
})

test('no stale banner exists', () => {
  stubApi()
  renderPage()
  expect(document.querySelector('.stale-banner')).toBeNull()
  expect(screen.queryByRole('button', { name: 'לחשב מחדש' })).not.toBeInTheDocument()
})

test('the figures panel stays hidden by default, even once the check has figures', () => {
  stubApi()
  renderPage()
  emit(financesUpdated, turnStatus(9, 'idle'))
  expect(document.querySelector('.finances-panel')).toBeNull()
})

test('the figures panel, when asked for, stays hidden while there is nothing to show', () => {
  stubApi()
  renderPage(undefined, undefined, NEW_CHECK, null, true)
  expect(document.querySelector('.finances-panel')).toBeNull()
  emit(financesUpdated, turnStatus(9, 'idle'))
  expect(document.querySelector('.finances-panel')).not.toBeNull()
})

test("a check that saved no figures shows the person's figures from the account", () => {
  stubApi()
  const { onChecksChanged } = renderShowingFinances()
  expect(document.querySelector('.finances-panel')).toHaveTextContent('4,500')
  emit(turnStatus(1, 'idle'))
  expect(onChecksChanged).not.toHaveBeenCalled()
})

test('a live term card hides the figures line and says so to the checks list', () => {
  stubApi()
  const { onTermCardLive } = renderShowingFinances()
  emit(financesUpdated, turnStatus(9, 'idle'))
  expect(document.querySelector('.finances-panel')).not.toBeNull()
  expect(onTermCardLive).toHaveBeenLastCalledWith(false)

  emit(questionAsked(10, { kind: 'term', term_months: 60, first_payment: '910.00' }))
  expect(document.querySelector('.finances-panel')).toBeNull()
  expect(onTermCardLive).toHaveBeenLastCalledWith(true)
})

test('an edited figure is saved, then followed by its update line', async () => {
  const fetchStub = stubApi()
  renderShowingFinances()
  emit(financesUpdated, turnStatus(9, 'idle'))
  await userEvent.click(screen.getByRole('button', { name: 'עריכה' }))
  const input = screen.getByRole('textbox', { name: 'הוצאות קבועות' })
  expect(input).toHaveValue('4,500')
  await userEvent.clear(input)
  await userEvent.type(input, '5000{Tab}')

  await waitFor(() => expect(sentTexts(fetchStub)).toEqual(['עודכן: הוצאות קבועות 5,000 ₪']))
  expect(financesPuts(fetchStub)).toEqual([{ fixed_expenses: '5000' }])
})

test('a running turn offers no edit of the figures', () => {
  stubApi()
  renderShowingFinances()
  emit(financesUpdated, turnStatus(9, 'running'))
  expect(document.querySelector('.finances-panel')).not.toBeNull()
  expect(screen.queryByRole('button', { name: 'עריכה' })).not.toBeInTheDocument()
})

test('an archived check shows the figures read-only', () => {
  const fetchStub = stubApi()
  renderShowingFinances()
  emit(financesUpdated, turnStatus(9, 'idle'), checkArchived(10))
  expect(document.querySelector('.finances-panel')).not.toBeNull()
  expect(screen.queryByRole('button', { name: 'עריכה' })).not.toBeInTheDocument()
  expect(financesPuts(fetchStub)).toEqual([])
})

test('mortgage tracks added while the check is open refresh the list once', () => {
  const onChecksChanged = vi.fn()
  renderPage(onChecksChanged)
  emit(userMessage(1, 'המסלולים שלי'), turnStatus(2, 'running'))
  const added = tracksAdded(3)
  emit({ ...added, data: { ...added.data, at: new Date().toISOString() } } as unknown as CheckEvent)
  expect(onChecksChanged).toHaveBeenCalledOnce()
})

test('mortgage tracks added before the check was opened leave the list as it is', () => {
  const onChecksChanged = vi.fn()
  renderPage(onChecksChanged)
  const added = tracksAdded(3)
  emit(
    userMessage(1, 'המסלולים שלי'),
    turnStatus(2, 'running'),
    { ...added, data: { ...added.data, at: '2020-01-01T08:00:00Z' } } as unknown as CheckEvent,
  )
  expect(onChecksChanged).not.toHaveBeenCalled()
})

test('figures the list does not show refresh the list once', () => {
  const onChecksChanged = vi.fn()
  renderPage(onChecksChanged)
  emit(financesUpdated, turnStatus(9, 'idle'))
  expect(onChecksChanged).toHaveBeenCalledOnce()
})

test('an idle check whose term the list shows otherwise refreshes the list once', async () => {
  const onChecksChanged = vi.fn()
  renderPage(
    onChecksChanged,
    undefined,
    listedCheck('c1', NEW_CHECK.created_at, {
      messages: WRITTEN,
      loan: loanSet.data,
      term_months: 24,
    }),
  )
  emit(userMessage(1, 'לשכפל ולבדוק בנפרד'), turnStatus(2, 'running'), loanSet)
  expect(onChecksChanged).not.toHaveBeenCalled()
  emit(withSeq(termSet, 4), turnStatus(5, 'idle'))
  await waitFor(() => expect(onChecksChanged).toHaveBeenCalledTimes(1))
})

/** An awaiting offer's card in an idle check, its likely reading the fixed unlinked one. */
function awaitCard() {
  renderPage()
  emit(
    userMessage(1, '969 שח קבוע'),
    loanSet,
    offerAwaiting(4, { ...awaitingAvis, likely: 'fixed_unlinked' }),
    turnStatus(5, 'idle'),
  )
  return document.getElementById('awaiting-a-1')!
}

test('confirming a reading saves it, then sends its line', async () => {
  const fetchStub = stubApi()
  const card = awaitCard()
  await userEvent.click(within(card).getByRole('button', { name: 'אישור' }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `PUT ${AWAITING} {"reading":"fixed_unlinked"}`,
      `POST ${MESSAGES} {"text":"אישור: ריבית קבועה 10.58%, לא צמודה למדד"}`,
    ]),
  )
})

test('a refused reading sends no line', async () => {
  const fetchStub = stubApi(undefined, undefined, () =>
    jsonResponse(422, { detail: 'the offer is refused' }),
  )
  const card = awaitCard()
  await userEvent.click(within(card).getByRole('button', { name: 'אישור' }))
  expect(await within(card).findByText('הערך לא התקבל: the offer is refused')).toBeInTheDocument()
  expect(sentTexts(fetchStub)).toEqual([])
})

/** Max's offer quoted on 20,000, awaiting Max's answer on the check's loan of 29,000. */
function maxShortCard() {
  renderPage()
  emit(
    userMessage(1, 'מקס, 20,000 ש"ח, 6.45 פריים, שנתיים, 934 בחודש'),
    loanSet,
    offerAwaiting(4, awaitingMaxShort),
    turnStatus(5, 'idle'),
  )
  return document.getElementById('awaiting-a-max')!
}

test('the lender lending the loan amount saves the offer, then sends its line', async () => {
  const fetchStub = stubApi()
  const card = maxShortCard()
  await userEvent.click(within(card).getByRole('button', { name: 'כן, באותם תנאים' }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `PUT ${MAX_AMOUNT} {"covers":true,"reading":"prime_margin"}`,
      `POST ${MESSAGES} {"text":"אישור: 29,000 ₪ באותם תנאים אצל מקס, ריבית פריים + 6.45%"}`,
    ]),
  )
})

test('the lender not lending the loan amount drops the offer, then sends its line', async () => {
  const fetchStub = stubApi()
  const card = maxShortCard()
  await userEvent.click(within(card).getByRole('button', { name: 'לא' }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `PUT ${MAX_AMOUNT} {"covers":false,"reading":null}`,
      `POST ${MESSAGES} {"text":"לא: אין הצעה של מקס על 29,000 ₪"}`,
    ]),
  )
  emit(offerDropped(6, awaitingMaxShort, '29000'))
  expect(card).toHaveTextContent(
    'ההצעה של מקס לא מכסה את ההלוואה של 29,000 ₪, ולכן היא לא נכנסת להשוואה.',
  )
})

/** A new check as the checks list shows it: nobody has written to it yet. */
const NOT_STARTED = listedCheck('c1', NEW_CHECK.created_at)
const EMPTY_FOLDER = listedFolder('c1', NEW_CHECK.created_at)

/** Fills the opening card with a car loan of 45,000 and presses המשך. */
async function fillOpening() {
  await userEvent.click(screen.getByRole('radio', { name: 'רגילה' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'סכום ההלוואה' }), '45000')
  await userEvent.click(screen.getByRole('button', { name: 'המשך' }))
}

test('a new check shows only the opening card: no input, no chips', () => {
  stubApi()
  renderPage(undefined, undefined, NOT_STARTED)
  expect(screen.getByText('פרטי ההלוואה')).toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: 'הודעה לעוזר' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'פריים ומדדים' })).not.toBeInTheDocument()
  expect(document.querySelector('.chat-samples')).toBeNull()
  expect(screen.getAllByRole('listitem')).toHaveLength(1)
})

test('the opening card sends the goal and the amount to its route', async () => {
  const fetchStub = stubApi()
  renderPage(undefined, undefined, NOT_STARTED)
  await fillOpening()
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `POST ${OPENING} {"text":"הלוואה בסך 45,000 ₪","purpose":null,"amount":"45000","mortgage":false}`,
    ]),
  )
})

/** Fills the opening card with rollingPlan's four figures and presses המשך. */
async function fillRolling() {
  await userEvent.click(screen.getByRole('radio', { name: 'מתגלגלת' }))
  for (const [box, text] of [
    ['כמה עולה הרכב המתוכנן לרכישה?', '150000'],
    ['כמה כסף יש לך לשים? (כולל תמורה מרכב נוכחי)', '50000'],
    ['בעוד כמה שנים הרכב מתוכנן להימכר?', '4'],
    ['בכמה הוא יימכר אז, להערכתך?', '90000'],
  ]) {
    await userEvent.type(screen.getByRole('textbox', { name: box }), text)
  }
}

async function sendRollingPlan() {
  await fillRolling()
  await userEvent.click(screen.getByRole('button', { name: 'המשך' }))
}

test('the rolling type sends the plan to its route, with its line', async () => {
  const fetchStub = stubApi()
  renderPage(undefined, undefined, NOT_STARTED)
  await sendRollingPlan()
  const line =
    'הלוואה מתגלגלת: מחיר הקנייה 150,000 ₪, הון עצמי 50,000 ₪, מספר שנים 4, שווי במכירה 90,000 ₪'
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `POST ${ROLLING} {"text":"${line}","price":"150000","own_capital":"50000","years":4,` +
        '"sale_price":"90000","purpose":null}',
    ]),
  )
})

test('the link of the rolling type builds the plan in the chat, beside the card', async () => {
  const fetchStub = stubApi()
  renderPage(undefined, undefined, NOT_STARTED)
  await userEvent.click(screen.getByRole('radio', { name: 'מתגלגלת' }))
  expect(screen.queryByRole('textbox', { name: 'הודעה לעוזר' })).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: "לבנות את התכנית יחד בצ'אט למטה" }))
  const line = "אני רוצה לבנות הלוואה מתגלגלת יחד בצ'אט."
  expect(fetchStub).toHaveBeenCalledExactlyOnceWith(
    ROLLING_CHAT,
    expect.objectContaining({ body: JSON.stringify({ text: line }) }),
  )

  const question = 'נבנה את התכנית יחד, שאלה אחת בכל פעם. כמה עולה הרכב המתוכנן לרכישה?'
  emit(
    { type: 'rolling.collecting', data: {}, seq: 1 },
    { type: 'message.user', data: { text: line }, seq: 2 },
    turnStatus(3, 'running'),
  )
  emit(
    { type: 'message.assistant', data: { message_id: 'm-1', text: question }, seq: 4 },
    turnStatus(5, 'idle'),
  )
  expect(screen.getByRole('textbox', { name: 'הודעה לעוזר' })).toHaveFocus()
  expect(document.querySelector('.chat-log')).toHaveTextContent(question)
  expect(document.querySelector('.opening-card')).toBeInTheDocument()
  expect(document.querySelector('.chat-samples')).toBeNull()
  await userEvent.type(screen.getByRole('textbox', { name: 'הודעה לעוזר' }), '150 אלף{Enter}')
  expect(sentTexts(fetchStub)).toEqual(['150 אלף'])
})

test('a check opened again while its plan is built leaves the cursor where it was', () => {
  stubApi()
  renderPage()
  emit({ type: 'rolling.collecting', data: {}, seq: 1 }, turnStatus(2, 'running'))
  emit(turnStatus(3, 'idle'))
  expect(screen.getByRole('textbox', { name: 'הודעה לעוזר' })).not.toHaveFocus()
})

test('the opening card is sent only while no turn of the chat beside it runs', async () => {
  stubApi()
  renderPage()
  emit({ type: 'rolling.collecting', data: {}, seq: 1 })
  await fillRolling()
  const proceed = screen.getByRole('button', { name: 'המשך' })

  emit(turnStatus(2, 'running'))
  expect(proceed).toBeDisabled()
  emit(turnStatus(3, 'idle'))
  expect(proceed).toBeEnabled()
})

test('an archived check shows no opening card for the chat that built its plan', () => {
  stubApi()
  renderPage()
  emit({ type: 'rolling.collecting', data: {}, seq: 1 }, checkArchived(2))
  expect(document.querySelector('.opening-card')).toBeNull()
})

test.each<CheckEvent>([
  {
    type: 'rolling.set',
    data: {
      price: '150000',
      own_capital: '50000',
      sale_price: '90000',
      months: 48,
      regular: '60000',
      balloon: '40000',
      purpose: null,
    },
    seq: 2,
  },
  { type: 'loan.set', data: { purpose: null, amount: '45000', mortgage: false }, seq: 2 },
  // The stream carries an event's time in its data.
  { type: 'mortgage.folder', data: { at: '2026-12-29T10:00:00Z' }, seq: 2 } as unknown as CheckEvent,
])('the opening card leaves the chat that builds a plan once $type settles the check', (settled) => {
  stubApi()
  renderPage()
  emit({ type: 'rolling.collecting', data: {}, seq: 1 })
  expect(document.querySelector('.opening-card')).toBeInTheDocument()
  emit(settled)
  expect(document.querySelector('.opening-card')).toBeNull()
  expect(screen.getByRole('textbox', { name: 'הודעה לעוזר' })).toBeInTheDocument()
})

test('a refused rolling plan is marked on the open card, with no notice', async () => {
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  stubApi(() => jsonResponse(422, { detail: 'too low', field: 'sale_price' }))
  renderPage(undefined, undefined, NOT_STARTED)
  await sendRollingPlan()
  const box = screen.getByRole('textbox', { name: 'בכמה הוא יימכר אז, להערכתך?' })
  await waitFor(() => expect(box).toBeInvalid())
  expect(box).toHaveValue('90,000')
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
  warn.mockRestore()
})

test('a refused opening shows the card\'s own line on the card, and no English', async () => {
  const reason = 'The engine refused the amount: too low; tell the person the range'
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  stubApi(() => jsonResponse(422, { detail: reason }))
  renderPage(undefined, undefined, NOT_STARTED)
  await fillOpening()
  const card = document.querySelector<HTMLElement>('.opening-card')!
  expect(
    await within(card).findByText('צריך סכום הלוואה בין 10,000 ל-10,000,000 ₪'),
  ).toBeInTheDocument()
  expect(document.body).not.toHaveTextContent(/engine/)
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
  expect(warn).toHaveBeenCalledWith(expect.stringContaining(reason))
  warn.mockRestore()
})

test('a second press of המשך after the card was accepted sends nothing', async () => {
  const fetchStub = stubApi()
  renderPage(undefined, undefined, NOT_STARTED)
  await fillOpening()
  await waitFor(() => expect(requests(fetchStub)).toHaveLength(1))
  const proceed = screen.getByRole('button', { name: 'המשך' })
  expect(proceed).toBeDisabled()
  await userEvent.click(proceed)
  expect(requests(fetchStub)).toHaveLength(1)
})

test('an opening that fails otherwise shows the page\'s notice', async () => {
  stubApi(() => jsonResponse(500, { detail: 'boom' }))
  renderPage(undefined, undefined, NOT_STARTED)
  await fillOpening()
  expect(await screen.findByRole('status')).toHaveTextContent('ההודעה לא נשלחה: boom')
})

test('once the check has events the card gives way to the conversation and its input', () => {
  stubApi()
  renderPage(undefined, undefined, NOT_STARTED)
  emit(userMessage(1, 'רכב: הלוואה בסך 45,000 ₪'), turnStatus(2, 'running'))
  expect(screen.queryByText('פרטי ההלוואה')).not.toBeInTheDocument()
  expect(screen.getByRole('textbox', { name: 'הודעה לעוזר' })).toBeInTheDocument()
  // The chat shows the opening card's line as the person's sentence (spokenLine.ts).
  expect(screen.getByText('אני רוצה הלוואה לרכב בסך 45,000 ₪.')).toBeInTheDocument()
})

/** The folder's mark as the stream sends it, its stored time in its data. */
const FOLDER_MARKED = {
  ...mortgageFolder,
  data: { at: mortgageFolder.at },
} as unknown as CheckEvent

test('the mortgage goal makes a folder: the card gives way to its note and the list is told', async () => {
  const fetchStub = stubApi(() => new Response(null, { status: 204 }))
  const { onChecksChanged } = renderPage(undefined, undefined, NOT_STARTED)
  await userEvent.click(screen.getByRole('radio', { name: 'משכנתא' }))
  await userEvent.click(screen.getByRole('button', { name: CONTINUE }))
  await waitFor(() => expect(requests(fetchStub)).toEqual([`POST ${FOLDER} {}`]))
  await waitFor(() => expect(onChecksChanged).toHaveBeenCalled())
  emit(FOLDER_MARKED)
  expect(screen.queryByText('פרטי ההלוואה')).not.toBeInTheDocument()
  expect(screen.getByRole('note')).toHaveTextContent(FOLDER_NOTE_SENTENCE)
  expect(screen.getByRole('textbox', { name: 'הודעה לעוזר' })).toBeInTheDocument()
})

test('a folder opens on its note with the plan form closed', async () => {
  stubApi(() => new Response(null, { status: 204 }))
  renderPage(undefined, undefined, NOT_STARTED)
  await userEvent.click(screen.getByRole('radio', { name: 'משכנתא' }))
  expect(screen.queryByRole('textbox', { name: 'סכום ההלוואה' })).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: CONTINUE }))
  emit(FOLDER_MARKED)
  expect(screen.getByRole('button', { name: FOLDER_PLAN_LINK })).toHaveAttribute(
    'aria-expanded',
    'false',
  )
})

test('a listed folder shows its note, no opening card and an empty card column', () => {
  stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  expect(screen.queryByText('פרטי ההלוואה')).not.toBeInTheDocument()
  emit(FOLDER_MARKED)
  expect(screen.getByRole('note')).toHaveTextContent(FOLDER_NOTE_SENTENCE)
  expect(screen.getByRole('note').querySelectorAll(':scope > p')).toHaveLength(1)
  expect(screen.queryByText('פרטי ההלוואה')).not.toBeInTheDocument()
  expect(document.querySelector('.pane-card')).toBeEmptyDOMElement()
  expect(screen.queryByText(EMPTY_CARD)).not.toBeInTheDocument()
})

/** The plan a folder's form asked for, as the stream sends it once its tracks load. */
const planned = (paymentCeiling: string | null, firstPayment: string) =>
  ({
    type: 'mortgage.planned',
    seq: 2,
    data: {
      amount: '1000000',
      term_months: 360,
      payment_ceiling: paymentCeiling,
      first_payment: firstPayment,
    },
  }) as unknown as CheckEvent

test("a planned folder whose first payment fits the ceiling shows no alert", () => {
  stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)
  emit(planned('5000', '4970.29'))
  expect(document.querySelector('.pane-card')).not.toHaveTextContent('מעל התקרה שלך')
})

test('a folder planned for a ceiling states it, then the term the ceiling gave', () => {
  stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)
  emit(planned('5000', '7193.12'))
  const card = document.querySelector('.pane-card')!
  expect(within(card as HTMLElement).getByText(DECISION_TITLE)).toBeVisible()
  expect(card).toHaveTextContent(
    'משכנתא של 1,000,000 ₪ בהחזר חודשי של עד 5,000 ₪.' +
      'מעל התקרה שלך: 7,193 ₪ מול 5,000 ₪' +
      'התקופה לפי ההחזר: 360 חודשים (עד',
  )
  expect(card).not.toHaveTextContent('ל-360 חודשים')
  expect(screen.queryByText(EMPTY_CARD)).not.toBeInTheDocument()
})

test("a folder's term line explains that the ceiling is held against the first payment", async () => {
  stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)
  emit(planned('5000', '4970.29'))
  const line = document.querySelector('.ceiling-line') as HTMLElement
  const hint = within(line).getByRole('button', { name: HINT_LABEL })
  expect(hint).toHaveAttribute('aria-expanded', 'false')
  await userEvent.click(hint)
  expect(hint).toHaveAttribute('aria-expanded', 'true')
  expect(within(line).getByRole('tooltip')).toHaveTextContent(CEILING_TERM_HINT)
})

test('a folder planned for a term has no hint about a ceiling', () => {
  stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)
  emit(planned(null, '4346.20'))
  expect(screen.queryByText(CEILING_TERM_HINT)).not.toBeInTheDocument()
})

test("a folder's card pane opens once its plan is in, though the folder holds no option", () => {
  stubApi()
  const { onCardReady } = renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)
  expect(onCardReady).toHaveBeenLastCalledWith(false)
  emit(planned(null, '4346.20'))
  expect(onCardReady).toHaveBeenLastCalledWith(true)
})

test('a folder planned for a term states it with no ceiling', () => {
  stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)
  emit(planned(null, '4346.20'))
  const card = document.querySelector('.pane-card')!
  expect(card).toHaveTextContent('משכנתא של 1,000,000 ₪ ל-360 חודשים (עד')
  expect(card).not.toHaveTextContent('בהחזר חודשי')
})

test('an empty folder offers, first, a form that plans a new mortgage and sends it', async () => {
  const fetchStub = stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)
  const plan = screen.getByRole('button', { name: FOLDER_PLAN_LINK })
  expect(screen.getByLabelText(MORTGAGE_PLAN_FORM.amount)).not.toBeVisible()
  // The plan form takes the ceiling, so the chat row offers no ceiling chip.
  expect(screen.queryByRole('button', { name: CEILING_CHIP.label })).not.toBeInTheDocument()

  await userEvent.click(plan)
  await userEvent.type(screen.getByLabelText(MORTGAGE_PLAN_FORM.amount), '900000')
  await userEvent.click(screen.getByRole('button', { name: CONTINUE }))
  await userEvent.click(screen.getByRole('radio', { name: TERM_BOX_LABEL }))
  await userEvent.type(screen.getByRole('textbox', { name: TERM_BOX_LABEL }), '240')
  await userEvent.click(screen.getByRole('button', { name: CONTINUE }))
  await userEvent.click(screen.getByRole('button', { name: MORTGAGE_PLAN_FORM.submit }))

  expect(requests(fetchStub)).toEqual([
    `POST ${PLAN} {"amount":"900000","prime_share":"33.33","term_months":240}`,
  ])
  const added = tracksAdded(3)
  emit({ ...added, data: { ...added.data, at: added.at } } as unknown as CheckEvent)
  expect(screen.queryByRole('button', { name: FOLDER_PLAN_LINK })).not.toBeInTheDocument()
  expect(screen.queryByLabelText(MORTGAGE_PLAN_FORM.amount)).not.toBeInTheDocument()
})

test('an empty folder\'s note is one sentence that links to the sample statement; it leaves with a track', () => {
  const fetchStub = stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)
  const sentence = screen.getByRole('note').querySelector(':scope > p')!
  expect(sentence).toHaveTextContent(FOLDER_NOTE_SENTENCE, { normalizeWhitespace: false })
  expect(within(screen.getByRole('note')).getAllByRole('button')).toHaveLength(1)
  const sample = screen.getByRole('link', { name: FOLDER_NOTE.sample })
  expect(sample).toHaveAttribute('href', SAMPLE_STATEMENT_PATH)
  expect(sample).toHaveAttribute('download')
  expect(requests(fetchStub)).toEqual([])

  const added = tracksAdded(2)
  emit({ ...added, data: { ...added.data, at: added.at } } as unknown as CheckEvent)
  expect(screen.queryByRole('link', { name: FOLDER_NOTE.sample })).not.toBeInTheDocument()
  expect(document.querySelector('.folder-note')).not.toBeInTheDocument()
})

test('the words that plan a new mortgage open and close its form, which keeps what was typed', async () => {
  stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)
  const plan = screen.getByRole('button', { name: FOLDER_PLAN_LINK })
  expect(plan).toHaveAttribute('aria-expanded', 'false')

  await userEvent.click(plan)
  expect(plan).toHaveAttribute('aria-expanded', 'true')
  await userEvent.type(screen.getByLabelText(MORTGAGE_PLAN_FORM.amount), '900000')
  await userEvent.click(plan)
  expect(screen.getByLabelText(MORTGAGE_PLAN_FORM.amount)).not.toBeVisible()

  await userEvent.click(plan)
  expect(screen.getByLabelText(MORTGAGE_PLAN_FORM.amount)).toBeVisible()
  expect(screen.getByLabelText(MORTGAGE_PLAN_FORM.amount)).toHaveValue('900,000')
})

test('a skip waits on no turn: the list is told once and the message status is untouched', async () => {
  stubApi(() => new Response(null, { status: 204 }))
  const onChecksChanged = vi.fn()
  const onMessagesChanged = vi.fn()
  const unset = undefined
  renderPage(
    onChecksChanged,
    unset,
    NOT_STARTED,
    unset,
    unset,
    unset,
    unset,
    unset,
    onMessagesChanged,
  )
  await userEvent.click(screen.getByRole('radio', { name: 'משכנתא' }))
  await userEvent.click(screen.getByRole('button', { name: CONTINUE }))
  await waitFor(() => expect(onChecksChanged).toHaveBeenCalledTimes(1))
  expect(onMessagesChanged).not.toHaveBeenCalled()
})

test('a failed folder shows the failure and leaves the card for another press', async () => {
  stubApi(() => jsonResponse(500, { detail: 'boom' }))
  const { onChecksChanged } = renderPage(undefined, undefined, NOT_STARTED)
  await userEvent.click(screen.getByRole('radio', { name: 'משכנתא' }))
  await userEvent.click(screen.getByRole('button', { name: CONTINUE }))
  expect(await screen.findByText('ההודעה לא נשלחה: boom')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: CONTINUE })).toBeEnabled()
  expect(onChecksChanged).not.toHaveBeenCalled()
})

test('a folder made in another tab refreshes a list that shows the check as new', async () => {
  stubApi()
  const { onChecksChanged } = renderPage(undefined, undefined, NOT_STARTED)
  emit(FOLDER_MARKED)
  await waitFor(() => expect(onChecksChanged).toHaveBeenCalledTimes(1))
})

test('a listed folder does not refresh the list', () => {
  stubApi()
  const { onChecksChanged } = renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)
  expect(onChecksChanged).not.toHaveBeenCalled()
})

test('a refused folder sends once and leaves the card for another press', async () => {
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  const fetchStub = stubApi(() => jsonResponse(409, { detail: 'not a fresh check' }))
  renderPage(undefined, undefined, NOT_STARTED)
  await userEvent.click(screen.getByRole('radio', { name: 'משכנתא' }))
  await userEvent.click(screen.getByRole('button', { name: CONTINUE }))
  await waitFor(() =>
    expect(screen.getByRole('button', { name: CONTINUE })).toBeEnabled(),
  )
  expect(requests(fetchStub)).toEqual([`POST ${FOLDER} {}`])
  expect(warn).toHaveBeenCalledWith(expect.stringContaining('not a fresh check'))
  warn.mockRestore()
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
})

test('a check with stored messages and no loan shows its conversation, not the card', () => {
  stubApi()
  renderPage()
  emit(
    userMessage(1, 'רוצה לקנות רכב'),
    assistantMessage(2, 'a1', 'כמה צריך?'),
    turnStatus(3, 'idle'),
  )
  expect(screen.queryByText('פרטי ההלוואה')).not.toBeInTheDocument()
  expect(screen.getByRole('textbox', { name: 'הודעה לעוזר' })).toBeInTheDocument()
})

const OFFER_FORM: Question = { kind: 'offer', lender: null, tracks: [], max_term_months: null }

test("the ceiling question's skip goes to its own route and gets no reply", async () => {
  const fetchStub = stubApi()
  renderPage()
  const ceiling: Question = { field: 'payment_ceiling', text: null, choices: null }
  emit(userMessage(1, 'רכב, 45,000 ₪'), withSeq(loanSet, 2), questionAsked(3, ceiling))
  emit(turnStatus(4, 'idle'))
  const bubble = document.querySelector<HTMLElement>('.bubble-question')!
  await userEvent.click(within(bubble).getByRole('button', { name: 'דילוג' }))
  await waitFor(() => expect(requests(fetchStub)).toHaveLength(1))
  expect(requests(fetchStub)[0]).toMatch(/^POST \/api\/checks\/c1\/unanswered /)
})

test("the term card's skip gets no reply and sweeps the chip that sets a maximum payment", async () => {
  const fetchStub = stubApi()
  renderPage()
  const term: Question = { kind: 'term', term_months: 60, first_payment: '910.00' }
  emit(userMessage(1, 'רכב, 45,000 ₪'), withSeq(loanSet, 2), questionAsked(3, term))
  emit(turnStatus(4, 'idle'))
  const bubble = document.querySelector<HTMLElement>('.bubble-question')!
  await userEvent.click(within(bubble).getByRole('button', { name: 'עדיין לא החלטתי' }))
  await waitFor(() => expect(requests(fetchStub)).toHaveLength(1))
  expect(requests(fetchStub)[0]).toMatch(/^POST \/api\/checks\/c1\/unanswered /)
  expect(requests(fetchStub)[0]).toContain('אקבע החזר חודשי מרבי בהמשך.')
  // The stored line ends the card's wait, and the chip, hidden beside a waiting card, returns.
  emit(userMessage(5, 'אקבע החזר חודשי מרבי בהמשך.'))
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'החזר חודשי' })).toHaveClass('border-sweep'),
  )
})

test("the offer form's cancel button stores its line with no reply", async () => {
  const fetchStub = stubApi()
  renderPage()
  emit(userMessage(1, 'קיבלתי הצעה'), withSeq(loanSet, 2))
  emit(questionAsked(3, OFFER_FORM), turnStatus(4, 'idle'))
  const form = document.querySelector<HTMLElement>('.bubble-question')!
  await userEvent.click(within(form).getByRole('button', { name: OFFER_CANCEL }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([`POST ${UNANSWERED} ${JSON.stringify({ text: OFFER_CANCEL })}`]),
  )
  expect(document.querySelector('.chat-notice')).toBeNull()
})

test('an offer form the person left for another message leaves the conversation', () => {
  stubApi()
  renderPage()
  emit(userMessage(1, 'קיבלתי הצעה'), withSeq(loanSet, 2))
  emit(questionAsked(3, OFFER_FORM), turnStatus(4, 'idle'))
  expect(document.querySelector('.bubble-question')).toHaveTextContent(OFFER_FORM_TITLE)

  emit(userMessage(5, 'מהי ריבית הפריים?'), turnStatus(6, 'running'))

  expect(document.querySelector('.bubble-question')).toBeNull()
  expect(screen.getByText('קיבלתי הצעה', { selector: '.bubble-user' })).toBeInTheDocument()
})

test('a message sent past an open offer form says the form closed, with what it held', async () => {
  stubApi()
  renderPage()
  emit(userMessage(1, 'אישור: 60 חודשים'), withSeq(loanSet, 2), withSeq(termSet, 3))
  emit(questionAsked(4, OFFER_FORM), turnStatus(5, 'idle'))
  const form = document.querySelector<HTMLElement>('.bubble-question')!
  await userEvent.type(within(form).getByRole('textbox', { name: OFFER_LENDER_LABEL }), 'הראל')
  await userEvent.type(within(form).getByRole('textbox', { name: offerRateBox(1) }), '1.5')

  await userEvent.type(screen.getByRole('textbox', { name: 'הודעה לעוזר' }), 'מהי ריבית הפריים?{Enter}')

  await waitFor(() =>
    expect(document.querySelector('.chat-notice')?.textContent).toBe(
      'טופס ההצעה הפתוח נסגר. אפשר לפתוח אותו שוב עם ' +
        '"קיבלתי הצעה. הגורם המממן: הראל. (1) פריים פלוס 1.5%, לא צמוד למדד."',
    ),
  )
})

test('an empty offer form left for a message is only said to have closed', async () => {
  stubApi()
  renderPage()
  emit(userMessage(1, 'אישור: 60 חודשים'), withSeq(loanSet, 2), withSeq(termSet, 3))
  emit(questionAsked(4, OFFER_FORM), turnStatus(5, 'idle'))

  await userEvent.type(screen.getByRole('textbox', { name: 'הודעה לעוזר' }), 'מהי ריבית הפריים?{Enter}')

  await waitFor(() =>
    expect(document.querySelector('.chat-notice')?.textContent).toBe(
      'טופס ההצעה הפתוח נסגר. אפשר לפתוח אותו שוב עם "קיבלתי הצעה".',
    ),
  )
})

test("the offer form's no-offer choice closes the form and sweeps both ways forward", async () => {
  const fetchStub = stubApi()
  renderPage()
  emit(userMessage(1, 'אישור: 60 חודשים'), withSeq(loanSet, 2), withSeq(termSet, 3))
  emit(questionAsked(4, OFFER_FORM), turnStatus(5, 'idle'))
  expect(screen.queryByRole('button', { name: 'דוגמאות' })).toBeNull()
  const form = document.querySelector<HTMLElement>('.bubble-question')!
  await userEvent.click(within(form).getByRole('button', { name: NO_OFFER_YET }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([`POST ${UNANSWERED} ${JSON.stringify({ text: NO_OFFER_YET })}`]),
  )
  emit(userMessage(6, NO_OFFER_YET))

  expect(screen.getByRole('button', { name: 'דוגמאות' })).toHaveClass('border-sweep')
  expect(screen.getByRole('button', { name: 'קיבלתי הצעה' })).toHaveClass('border-sweep')
})

test("the offer form's offer goes on the message route as fields with its line", async () => {
  const fetchStub = stubApi()
  renderPage()
  emit(userMessage(1, 'אישור: 60 חודשים'), withSeq(loanSet, 2), withSeq(termSet, 3))
  emit(questionAsked(4, OFFER_FORM), turnStatus(5, 'idle'))
  const form = document.querySelector<HTMLElement>('.bubble-question')!
  await userEvent.type(within(form).getByRole('textbox', { name: OFFER_LENDER_LABEL }), 'הראל')
  await userEvent.type(within(form).getByRole('textbox', { name: offerRateBox(1) }), '1.5')
  await userEvent.type(within(form).getByRole('textbox', { name: OFFER_MONTHS_LABEL }), '84')
  await userEvent.click(within(form).getByRole('button', { name: CONTINUE }))
  const offer = {
    line: offerLine('הראל', [{ kind: 'prime_plus', rate: '1.5', linked: false }], 84, 'spitzer'),
    lender: 'הראל',
    tracks: [{ rate_kind: 'prime', rate: '1.5', cpi_linked: false }],
    max_term_months: 84,
    method: 'spitzer',
    grace_months: 0,
  }
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([`POST ${MESSAGES} ${JSON.stringify({ offer })}`]),
  )
})

test('a link of the list brings its card into view', () => {
  stubApi()
  const scrolled = stubScrollIntoView()
  renderPage(undefined, undefined, NEW_CHECK, { id: 'a-1', request: 1 })
  emit(userMessage(1, '969 שח קבוע'), withSeq(loanSet, 2), offerAwaiting(3, awaitingAvis))
  emit(assistantMessage(4, 'a1', 'עוד משהו'), turnStatus(5, 'idle'))

  const card = document.getElementById('awaiting-a-1')!
  expect(scrolled).toHaveBeenCalledExactlyOnceWith({ block: 'center' })
  expect(scrolled.mock.contexts[0]).toBe(card)
  expect(card).toHaveClass('card-focus')
})

const AWAITING_REFRESH =
  'a settled or added awaiting offer the list does not show refreshes the list once'

test(AWAITING_REFRESH, async () => {
  const onChecksChanged = vi.fn()
  const AVIS = { id: 'a-1', lender: awaitingAvis.lender, monthly_payment: '969' }
  const listed = listedCheck('c1', NEW_CHECK.created_at, {
    messages: WRITTEN,
    loan: loanSet.data,
    awaiting_offers: [AVIS],
  })
  renderPage(onChecksChanged, undefined, listed)
  emit(
    userMessage(1, '969 שח קבוע'),
    withSeq(loanSet, 2),
    offerAwaiting(3, awaitingAvis),
    turnStatus(4, 'idle'),
  )
  expect(onChecksChanged).not.toHaveBeenCalled()
  emit(offerSettled(5, 'a-1', avisReading('fixed_unlinked')), turnStatus(6, 'idle'))
  await waitFor(() => expect(onChecksChanged).toHaveBeenCalledTimes(1))
})



function chooseStatement(): Promise<void> {
  const picker = document.querySelector<HTMLInputElement>('input[type="file"]')
  if (picker === null) throw new Error('the page holds no file input')
  const file = new File(['%PDF-1.4'], 'דוח.pdf', { type: 'application/pdf' })
  return userEvent.upload(picker, file)
}

test('an empty folder uploads the chosen statement as the request body', async () => {
  const fetchStub = stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)

  await chooseStatement()
  await userEvent.click(screen.getByRole('button', { name: SEND_BUTTON }))

  await waitFor(() => expect(fetchStub).toHaveBeenCalled())
  const [path, init] = fetchStub.mock.calls[0]
  expect([path, init?.method]).toEqual([STATEMENT, 'POST'])
  expect(init?.body).toBeInstanceOf(File)
  expect(new Headers(init?.headers).get('Content-Type')).toBe('application/pdf')
})

test.each([
  [jsonResponse(422, { detail: 'the file holds no text to read', reason: 'no_text' }), 'no_text'],
  [jsonResponse(422, { detail: 'the file holds no text to read', reason: 'protected' }), 'protected'],
  [new Response(null, { status: 413 }), 'too_large'],
] as const)('a refused statement says why under the box', async (response, reason) => {
  stubApi(() => response)
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED)

  await chooseStatement()
  await userEvent.click(screen.getByRole('button', { name: SEND_BUTTON }))

  expect(await screen.findByRole('status')).toHaveTextContent(STATEMENT_UPLOAD.refused[reason])
})

test('a check that is no folder offers no upload', () => {
  stubApi()
  renderPage()

  expect(screen.queryByRole('button', { name: STATEMENT_UPLOAD.attach })).not.toBeInTheDocument()
})

test("a read statement's button asks the server to load its tracks", async () => {
  const fetchStub = stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  emit(FOLDER_MARKED, {
    type: 'statement.read',
    seq: 7,
    data: {
      bank: null,
      issued: null,
      total_payoff: null,
      total_payment: null,
      fees: null,
      missed: [],
      tracks: [
        {
          name: 'מסלול 5',
          rate_kind: 'fixed',
          rate: '3.99',
          cpi_linked: false,
          amount: '117283.19',
          months: 144,
          end: '2038-12',
          linkage: null,
          next_payment: null,
          next_change: null,
        },
      ],
    },
  } as unknown as CheckEvent)

  await userEvent.click(screen.getByRole('button', { name: STATEMENT_CARD.confirm }))

  await waitFor(() => expect(requests(fetchStub)).toEqual([`POST ${STATEMENT_CONFIRMATION} {}`]))
})

test("a figure corrected on a read statement's card is saved with every track", async () => {
  const fetchStub = stubApi()
  renderPage(undefined, undefined, EMPTY_FOLDER)
  const track = {
    name: 'מסלול 5',
    rate_kind: 'fixed',
    rate: '3.99',
    cpi_linked: false,
    amount: '117283.19',
    end: '2038-12',
    linkage: null,
    next_payment: null,
    next_change: null,
    payoff: null,
    edited: false,
  }
  const read = {
    bank: null,
    issued: null,
    total_payoff: null,
    total_payment: null,
    fees: null,
    missed: [],
    revised: false,
    tracks: [{ ...track, months: 144, computed_payment: '1026.27', differs: false, problem: null }],
  }
  emit(FOLDER_MARKED, { type: 'statement.read', seq: 7, data: read } as unknown as CheckEvent)

  await userEvent.click(screen.getByRole('button', { name: STATEMENT_CARD.editOf('מסלול 5') }))
  await userEvent.clear(screen.getByLabelText(STATEMENT_CARD.form.rate))
  await userEvent.type(screen.getByLabelText(STATEMENT_CARD.form.rate), '4.1')
  await userEvent.click(screen.getByRole('button', { name: STATEMENT_CARD.form.done }))

  const sent = JSON.stringify({ tracks: [{ ...track, rate: '4.1', edited: true }] })
  await waitFor(() => expect(requests(fetchStub)).toEqual([`PUT ${STATEMENT} ${sent}`]))
})

/** An idle rolling check of rollingPlan for these months, holding these awaiting offers. */
function renderRolling(
  { months = 48, offers = [] }: { months?: number; offers?: AwaitingOffer[] },
  focusAwaiting: AwaitingFocus | null = null,
) {
  renderPage(undefined, undefined, listedRolling('c1', NEW_CHECK.created_at), focusAwaiting)
  emit(
    userMessage(1, 'הלוואה מתגלגלת'),
    { ...rollingSet, data: { ...rollingSet.data, months }, seq: 2 },
    ...offers.map((offer, at) => offerAwaiting(3 + at, offer)),
    turnStatus(20, 'idle'),
  )
}

const balloonCard = () => document.getElementById('awaiting-a-balloon')!

test.each([
  {
    gap: 'amount',
    offer: awaitingBalloonShort,
    months: 48,
    states: 'ההצעה על 30,000 ₪, הבדיקה על 40,000 ₪.',
    asked: '40,000 ₪',
  },
  {
    gap: 'term',
    offer: { ...awaitingBalloonShort, amount: '40000', max_term_months: 50 },
    months: 60,
    states: 'ההצעה עד 50 חודשים, הבדיקה ל-60 חודשים.',
    asked: '60 חודשים',
  },
  {
    gap: 'amount and term',
    offer: { ...awaitingBalloonShort, max_term_months: 50 },
    months: 60,
    states: 'ההצעה על 30,000 ₪ עד 50 חודשים, הבדיקה על 40,000 ₪ ל-60 חודשים.',
    asked: '40,000 ₪ ל-60 חודשים',
  },
])("a rolling check's balloon short of the $gap is put to its lender and saved", async (short) => {
  const fetchStub = stubApi()
  renderRolling({ months: short.months, offers: [short.offer] })
  expect(balloonCard()).toHaveTextContent(short.states)
  expect(balloonCard()).toHaveTextContent(`האם תוכלו להציע ${short.asked} באותם תנאים?`)
  await userEvent.click(within(balloonCard()).getByRole('button', { name: 'כן, באותם תנאים' }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `PUT ${BALLOON_AMOUNT} {"covers":true,"reading":"fixed_unlinked"}`,
      `POST ${MESSAGES} {"text":"אישור: ${short.asked} באותם תנאים אצל סוכנות הרכב,` +
        ' ריבית קבועה 6%, לא צמודה למדד"}',
    ]),
  )
})

test("a lender's no on a rolling check's balloon is sent with the part's amount", async () => {
  const fetchStub = stubApi()
  renderRolling({ offers: [awaitingBalloonShort] })
  await userEvent.click(within(balloonCard()).getByRole('button', { name: 'לא' }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `PUT ${BALLOON_AMOUNT} {"covers":false,"reading":null}`,
      `POST ${MESSAGES} {"text":"לא: אין הצעה של סוכנות הרכב על 40,000 ₪"}`,
    ]),
  )
})

test("a reading of a rolling check's regular offer is confirmed as a loan's is", async () => {
  const fetchStub = stubApi()
  const offer: AwaitingOffer = {
    ...awaitingAvis,
    amount: '60000',
    max_term_months: 60,
    likely: 'fixed_unlinked',
  }
  renderRolling({ offers: [offer] })
  const card = document.getElementById('awaiting-a-1')!
  expect(card).not.toHaveTextContent('באותם תנאים')
  await userEvent.click(within(card).getByRole('button', { name: 'אישור' }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `PUT ${AWAITING} {"reading":"fixed_unlinked"}`,
      `POST ${MESSAGES} {"text":"אישור: ריבית קבועה 10.58%, לא צמודה למדד"}`,
    ]),
  )
})

test("a rolling check's typed balloon is saved once its reading is confirmed", async () => {
  const fetchStub = stubApi()
  renderRolling({ offers: [{ ...typedBalloon, awaiting_id: 'a-1' }] })
  const card = document.getElementById('awaiting-a-1')!
  expect(card).toHaveTextContent('עבור הבלון')
  await userEvent.click(within(card).getByRole('radio', { name: /לא צמודה/ }))
  await userEvent.click(within(card).getByRole('button', { name: 'אישור' }))
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([
      `PUT ${AWAITING} {"reading":"fixed_unlinked"}`,
      `POST ${MESSAGES} {"text":"אישור: ריבית קבועה 6%, לא צמודה למדד"}`,
    ]),
  )
})

test("a lender's offers for the two parts of a rolling check each wait on their own card", () => {
  stubApi()
  const [reading] = awaitingBalloonShort.readings
  const regular: AwaitingOffer = {
    ...awaitingBalloonShort,
    awaiting_id: 'a-regular',
    readings: [{ ...reading, track: { ...reading.track, method: 'spitzer' } }],
  }
  renderRolling({ offers: [awaitingBalloonShort, regular] })
  expect(balloonCard()).toHaveTextContent('האם תוכלו להציע 40,000 ₪ באותם תנאים?')
  expect(document.getElementById('awaiting-a-regular')).toHaveTextContent(
    'האם תוכלו להציע 60,000 ₪ באותם תנאים?',
  )
})

test("a lender's two balloon offers share one card and stand under the balloon's group", () => {
  stubApi()
  const [reading] = awaitingBalloonShort.readings
  const second: AwaitingOffer = {
    ...awaitingBalloonShort,
    awaiting_id: 'a-second',
    readings: [{ ...reading, track: { ...reading.track, annual_rate: '7' }, total_rate: '7' }],
  }
  renderRolling({ offers: [awaitingBalloonShort, second] })
  expect(balloonCard()).toHaveTextContent('6%')
  expect(balloonCard()).toHaveTextContent('7%')
  expect(document.getElementById('awaiting-a-second')).toBeNull()

  const group = (name: string) => within(screen.getByRole('region', { name }))
  const note = /^סוכנות הרכב: ממתינה לתשובה על סכום ההלוואה/
  expect(group('הלוואת בלון · 40,000 ₪').getAllByText(note)).toHaveLength(2)
  expect(group('הלוואה רגילה · 60,000 ₪').queryByText(note)).not.toBeInTheDocument()
})

test("the list's link to a waiting offer brings its card into view in a rolling check", () => {
  stubApi()
  const scrolled = stubScrollIntoView()
  renderRolling({ offers: [awaitingBalloonShort] }, { id: 'a-balloon', request: 1 })
  expect(scrolled).toHaveBeenCalledExactlyOnceWith({ block: 'center' })
  expect(scrolled.mock.contexts[0]).toBe(balloonCard())
})

test('a rolling check with no offer has the offer chip, and no term card or examples chip', async () => {
  const fetchStub = stubApi()
  renderRolling({})
  expect(document.querySelector('.bubble-question')).toBeNull()
  expect(screen.queryByRole('button', { name: 'דוגמאות' })).not.toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'קיבלתי הצעה' }))
  await waitFor(() => expect(fetchStub.mock.calls.map(([path]) => path)).toEqual([OFFER]))
})

test("a rolling check's form sends a balloon offer as a loan's does", async () => {
  const fetchStub = stubApi()
  renderRolling({})
  emit(questionAsked(21, OFFER_FORM), turnStatus(22, 'idle'))
  const form = document.querySelector<HTMLElement>('.bubble-question')!
  expect(form).toHaveTextContent('60,000 ₪ ·')
  await userEvent.click(within(form).getByRole('combobox', { name: 'סכום ההלוואה' }))
  await userEvent.click(within(form).getByRole('option', { name: 'עבור הבלון' }))
  expect(form).toHaveTextContent('40,000 ₪ ·')
  await userEvent.type(within(form).getByRole('textbox', { name: OFFER_LENDER_LABEL }), 'הראל')
  await userEvent.type(within(form).getByRole('textbox', { name: offerRateBox(1) }), '1.5')
  await userEvent.type(within(form).getByRole('textbox', { name: OFFER_MONTHS_LABEL }), '48')
  await userEvent.click(within(form).getByRole('button', { name: CONTINUE }))
  const offer = {
    line: offerLine('הראל', [{ kind: 'prime_plus', rate: '1.5', linked: false }], 48, 'balloon'),
    lender: 'הראל',
    tracks: [{ rate_kind: 'prime', rate: '1.5', cpi_linked: false }],
    max_term_months: 48,
    method: 'balloon',
    grace_months: 0,
  }
  await waitFor(() =>
    expect(requests(fetchStub)).toEqual([`POST ${MESSAGES} ${JSON.stringify({ offer })}`]),
  )
})

test("a rolling check's form keeps the grace period below the plan's months", async () => {
  const fetchStub = stubApi()
  renderRolling({})
  emit(questionAsked(21, OFFER_FORM), turnStatus(22, 'idle'))
  const form = document.querySelector<HTMLElement>('.bubble-question')!
  await userEvent.type(within(form).getByRole('textbox', { name: OFFER_MONTHS_LABEL }), '60')
  await userEvent.type(within(form).getByRole('textbox', { name: OFFER_GRACE_LABEL }), '48')
  await userEvent.click(within(form).getByRole('button', { name: CONTINUE }))
  expect(within(form).getByText(offerGracePastTerm(48))).toBeInTheDocument()
  expect(requests(fetchStub)).toEqual([])
})

test("a rolling check's chips leave out the simulation, with examples and with offers", () => {
  stubApi()
  renderRolling({})
  const labels = () =>
    [...document.querySelectorAll('.sample-chip')].map((chip) => chip.textContent)
  const chips = ['קיבלתי הצעה', 'החזר חודשי', 'פריים ומדדים']
  expect(labels()).toEqual(chips)
  emit(withSeq(exampleRegular, 21), withSeq(exampleBalloon, 22))
  expect(labels()).toEqual(chips)
  emit(withSeq(optionRegular, 23))
  expect(labels()).toEqual(chips)
})

test("a rolling check's replies scroll the card to its plan and to an offer", async () => {
  stubApi()
  const scrolled = stubScrollIntoView()
  renderRolling({})
  emit(
    withSeq(optionRegular, 21),
    withSeq(optionBalloon, 22),
    withSeq(rollingRecommended, 23),
    assistantMessage(24, 'm1', 'ההמלצה שלי: קרן ההשתלמות עבור החלק הרגיל.'),
  )
  await userEvent.click(screen.getByRole('button', { name: 'ההמלצה שלי' }))
  await waitFor(() =>
    expect(scrolled.mock.contexts.at(-1)).toBe(document.querySelector('.decision')),
  )
  await userEvent.click(screen.getByRole('button', { name: 'קרן ההשתלמות' }))
  await waitFor(() =>
    expect(scrolled.mock.contexts.at(-1)).toBe(document.getElementById('option-rolling-regular')),
  )
})

test("a rolling check's card and status stand after its recommended offer is replaced", () => {
  stubApi()
  renderRolling({})
  emit(
    withSeq(optionRegular, 21),
    withSeq(optionBalloon, 22),
    withSeq(rollingRecommended, 23),
    withSeq(optionRegularDearer, 24),
    optionsRemoved(25, [], true),
    optionsRemoved(26, ['rolling-regular'], false),
    statusShown(27),
  )
  const card = document.querySelector('.pane-card')!
  expect(card).toHaveTextContent('בנק לאומי')
  expect(card).not.toHaveTextContent('קרן ההשתלמות')
  expect(document.querySelector('.bubble.status')).toHaveTextContent('הלוואה מתגלגלת')
})
