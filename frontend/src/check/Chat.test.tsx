import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, test, vi } from 'vitest'
import { Chat } from './Chat.tsx'
import {
  answerLine,
  CLEAR_INPUT,
  MARKET_SAMPLE,
  OFFER_IN_WORDS_LINK,
  OFFER_IN_WORDS_SAMPLE,
  openingLine,
  rollingCardPhrases,
  SCENARIO_SAMPLES,
  SHORTER_TERMS_CHIP,
  TO_CARD,
  TO_CARD_PANE,
  TO_OFFER,
  SEND_BUTTON,
  STATEMENT_CARD,
  HINT_LABEL,
  STATEMENT_UPLOAD,
} from './copy.ts'
import {
  awaitingAvis,
  awaitingMaxShort,
  checkArchived,
  cpiChart,
  graceDropped,
  scheduleOf,
  identifiedMax,
  optionGrace,
  refinanceThree,
  scenarioCpi5,
  optionBalloon,
  optionRegular,
  rollingPlan,
  statusPrime,
} from '../test/fixtures.ts'
import { restoreScrollIntoView, stubScrollIntoView } from '../test/scrollIntoView.ts'
import {
  MARKET_RATES,
  PLAN_AVERAGES,
  listedCheck,
  loan,
  trackLoaded,
  tracksAdded,
} from '../test/fixtures.ts'
import type { ChatEntry, ChatMessage, CheckState, CheckStatus, QuestionEntry } from './events.ts'

const AT = '2026-12-18T09:30:00+00:00'

const exchange: ChatMessage[] = [
  { id: 'u-1', role: 'user', text: 'רוצה לקנות רכב', complete: true },
  { id: 'a1', role: 'assistant', text: 'בשמחה, כמה הוא עולה?', complete: true },
]

/** Every Chat prop but the messages, the turn, its failure, the notice and onSend, as a chat has
 * them with no live question, no chip beyond the market one and no card to show. */
const noQuestion = {
  liveQuestionId: null,
  messageStatus: null,
  steps: [],
  turnStartedAt: null,
  finances: null,
  ceiling: null,
  ceilingFormula: null,
  onAnswer: vi.fn(),
  onSkip: vi.fn(),
  onOfferDraft: vi.fn(),
  onClone: vi.fn(),
  onOpenCheck: vi.fn(),
  onMortgagePlan: vi.fn(),
  folderPlanAmount: null,
  onConfirmReading: vi.fn(() => Promise.resolve()),
  onConfirmTaken: vi.fn(() => Promise.resolve()),
  onCorrectTaken: vi.fn(() => Promise.resolve()),
  onAnswerAmount: vi.fn(() => Promise.resolve()),
  loanAskedOf: () => ({ amount: '45000', termMonths: null }),
  termMonths: null,
  marketRates: MARKET_RATES,
  planAverages: PLAN_AVERAGES,
  offerLender: null,
  opening: null,
  openingChat: false,
  openingChatAsked: false,
  mortgage: false,
  loadedTrack: false,
  offersOpen: false,
  samplesOffered: false,
  scenarioSample: null,
  ceilingOffered: false,
  termChips: { shorter: false, longer: false },
  focusAwaiting: null,
  cardReplyId: null,
  cardPhrases: [],
  onShowCard: vi.fn(),
  onShowDecision: vi.fn(),
  onShowNextStep: vi.fn(),
  cardShown: false,
  ceilingAlert: null,
  returnStatus: null,
  takenStart: null,
  listed: null,
  onShowCardPane: vi.fn(),
  onShowListPane: vi.fn(),
  onShowOption: vi.fn(),
  onNewCheck: vi.fn(),
}

interface Options {
  messages?: ChatEntry[]
  liveQuestionId?: string | null
  turn?: CheckState['turn']
  failure?: string | null
  notice?: string | null
  onSend?: (text: string) => Promise<boolean>
  offersOpen?: boolean
  samplesOffered?: boolean
  scenarioSample?: typeof SCENARIO_SAMPLES.offers | null
  ceilingOffered?: boolean
  loadedTrack?: boolean
  onShowOption?: (optionId: string) => void
  termChips?: { shorter: boolean; longer: boolean }
}

function renderChat({
  messages = exchange,
  liveQuestionId = null,
  turn = 'idle',
  failure = null,
  notice = null,
  onSend = vi.fn(() => Promise.resolve(true)),
  offersOpen = false,
  samplesOffered = false,
  scenarioSample = null,
  ceilingOffered = false,
  loadedTrack = false,
  onShowOption = vi.fn(),
  termChips = { shorter: false, longer: false },
}: Options = {}) {
  const chat = (turnNow: typeof turn) => (
    <Chat
      {...noQuestion}
      messages={messages}
      liveQuestionId={liveQuestionId}
      turn={turnNow}
      failure={failure}
      notice={notice}
      onSend={onSend}
      offersOpen={offersOpen}
      samplesOffered={samplesOffered}
      scenarioSample={scenarioSample}
      ceilingOffered={ceilingOffered}
      loadedTrack={loadedTrack}
      onShowOption={onShowOption}
      termChips={termChips}
    />
  )
  const { unmount, rerender } = render(chat(turn))
  /** The same chat with its turn moved on, as the stream moves it. */
  const moveTurn = (turnNow: typeof turn) => rerender(chat(turnNow))
  return { onSend, unmount, moveTurn }
}

test('a recommendation above its ceiling is marked in red where it was presented', () => {
  render(
    <Chat
      {...noQuestion}
      messages={[
        { id: 'u-1', role: 'user', text: '3500', complete: true },
        { id: 'a-1', role: 'assistant', text: 'בנק הפועלים, צמוד למדד', complete: true },
      ]}
      turn="idle"
      failure={null}
      notice={null}
      onSend={vi.fn()}
      ceilingAlert={{ text: 'מעל התקרה שלך: 6,637 ₪ מול 3,500 ₪', afterId: 'u-1' }}
    />,
  )
  const alert = screen.getByRole('note')
  expect(alert).toHaveTextContent('מעל התקרה שלך: 6,637 ₪ מול 3,500 ₪')
  expect(alert).toHaveClass('ceiling-alert')
  const person = screen.getByText('3500')
  // The live region repeats the latest reply; the conversation's copy is the one placed.
  const [reply] = screen
    .getAllByText('בנק הפועלים, צמוד למדד')
    .filter((element) => element.closest('.chat-messages') !== null)
  expect(person.compareDocumentPosition(alert)).toBe(Node.DOCUMENT_POSITION_FOLLOWING)
  expect(alert.compareDocumentPosition(reply)).toBe(Node.DOCUMENT_POSITION_FOLLOWING)
})

test("a form's line shows as the person's sentence; what they typed shows as typed", () => {
  renderChat({
    messages: [
      { id: 'u-1', role: 'user', text: openingLine('רכב', '45000', false), complete: true },
      { id: 'u-2', role: 'user', text: 'רוצה לקנות רכב', complete: true },
    ],
  })
  expect(screen.getByText('אני רוצה הלוואה לרכב בסך 45,000 ₪.')).toHaveClass('bubble-user')
  expect(screen.queryByText(openingLine('רכב', '45000', false))).not.toBeInTheDocument()
  expect(screen.getByText('רוצה לקנות רכב')).toHaveClass('bubble-user')
})

test("an answer to the agent's own question shows as the answer alone", () => {
  const asked: QuestionEntry = {
    id: 'q-1',
    role: 'question',
    question: { field: null, text: 'האם ההצעה צמודה למדד?', choices: ['כן', 'לא'] },
    leadIn: null,
    answered: true,
  }
  renderChat({
    messages: [
      asked,
      { id: 'u-1', role: 'user', text: answerLine('האם ההצעה צמודה למדד?', 'כן'), complete: true },
    ],
  })
  expect(screen.getByText('כן', { selector: '.bubble-user' })).toBeInTheDocument()
})

test('user and assistant bubbles sit on opposite sides', () => {
  renderChat()
  expect(screen.getByText('רוצה לקנות רכב')).toHaveClass('bubble', 'bubble-user')
  expect(screen.getByText('בשמחה, כמה הוא עולה?', { selector: '.bubble' })).toHaveClass(
    'bubble-assistant',
  )
})

test('the reply that presents the recommendation links to the recommendation pane', async () => {
  const onShowCard = vi.fn()
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  const { rerender } = render(<Chat {...props} messages={exchange} onShowCard={onShowCard} />)
  expect(screen.queryByRole('button', { name: TO_CARD })).toBeNull()

  rerender(<Chat {...props} messages={exchange} cardReplyId="a1" onShowCard={onShowCard} />)
  await userEvent.setup().click(screen.getByRole('button', { name: TO_CARD }))
  expect(onShowCard).toHaveBeenCalledTimes(1)
})

test("the recommendation reply's own words lead into the card, in place of the link under it", async () => {
  const onShowCard = vi.fn()
  const onShowOption = vi.fn()
  const messages: ChatMessage[] = [
    { id: 'a1', role: 'assistant', text: '**ההמלצה שלי:** בנק לאומי.\nזולה בסך הכול.', complete: true },
  ]
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  render(
    <Chat
      {...props}
      messages={messages}
      cardReplyId="a1"
      cardPhrases={[
        { phrase: 'ההמלצה שלי', title: TO_OFFER, leadsTo: { optionId: 'fixed-36' } },
        { phrase: 'בסך הכול', title: TO_CARD, leadsTo: 'figures' },
      ]}
      onShowCard={onShowCard}
      onShowOption={onShowOption}
    />,
  )
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: 'ההמלצה שלי' }))
  await user.click(screen.getByRole('button', { name: 'בסך הכול' }))

  expect(onShowOption).toHaveBeenCalledExactlyOnceWith('fixed-36')
  expect(onShowCard).toHaveBeenCalledTimes(1)
  expect(screen.queryByRole('button', { name: TO_CARD })).toBeNull()
})

test('a later reply leads into the card from its own words too', async () => {
  const onShowCard = vi.fn()
  const onShowOption = vi.fn()
  const messages: ChatMessage[] = [
    { id: 'a1', role: 'assistant', text: '**ההמלצה שלי:** בנק לאומי.', complete: true },
    {
      id: 'a2',
      role: 'assistant',
      text: 'בכרטיס, ליד ההמלצה שלי, מסומן מה שהיה קורה בתקופה הגרועה ביותר, ובסך הכול כך.',
      complete: true,
    },
  ]
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  render(
    <Chat
      {...props}
      messages={messages}
      cardReplyId="a1"
      cardPhrases={[
        { phrase: 'ההמלצה שלי', title: TO_OFFER, leadsTo: { optionId: 'fixed-36' } },
        { phrase: 'בסך הכול', title: TO_CARD, leadsTo: 'figures' },
      ]}
      onShowCard={onShowCard}
      onShowOption={onShowOption}
    />,
  )
  const user = userEvent.setup()
  await user.click(screen.getAllByRole('button', { name: 'ההמלצה שלי' })[1])
  await user.click(screen.getByRole('button', { name: 'בסך הכול' }))

  expect(onShowOption).toHaveBeenCalledExactlyOnceWith('fixed-36')
  expect(onShowCard).toHaveBeenCalledTimes(1)
  expect(screen.queryByRole('button', { name: TO_CARD })).toBeNull()
})

test('a status says what the check holds and the next step, with the way to the card', async () => {
  const onShowCardPane = vi.fn()
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  const entries = [...exchange, { id: 's-9', role: 'status' as const, status: statusPrime }]
  const { rerender } = render(<Chat {...props} messages={entries} onShowCardPane={onShowCardPane} />)

  const status = statusLine('הבדיקה הנוכחית היא של הלוואה בסך 29,000 ₪ ל-36 חודשים, עדיין בלי הצעה אמיתית.').closest('.bubble')
  expect(status).not.toHaveTextContent('ההמלצה כרגע:')
  expect(status).toHaveTextContent('לכשתהיה הצעה מגורם מממן, אפשר לתאר אותה בצ\'אט למטה או ללחוץ על "קיבלתי הצעה".')
  expect(screen.queryByRole('button', { name: TO_CARD_PANE })).toBeNull()

  rerender(<Chat {...props} messages={entries} cardShown onShowCardPane={onShowCardPane} />)
  await userEvent.setup().click(screen.getByRole('button', { name: TO_CARD_PANE }))
  expect(onShowCardPane).toHaveBeenCalledTimes(1)
})

test('a status names the recommendation only once the check holds a real offer', () => {
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  const status = { ...statusPrime, real_offers: 1 }
  render(<Chat {...props} messages={[{ id: 's-1', role: 'status', status }]} />)

  const bubble = screen.getByText(/עם הצעה אמיתית אחת/).closest('.bubble')
  expect(bubble).toHaveTextContent('ההמלצה כרגע:')
  expect(bubble).toHaveTextContent('904 ₪ בחודש')
})

test('a status gives a grace option its later payment, then the grace payment beside it', () => {
  const idle = { turn: 'idle' as const, failure: null, notice: null }
  const props = { ...noQuestion, ...idle, onSend: vi.fn() }
  const { option_id, source, lender, offer_date, loan, figures } = optionGrace.data
  const recommended = {
    option_id,
    source,
    lender,
    offer_date,
    loan,
    first_payment: figures.first_payment,
    payment_after_grace: figures.payment_after_grace,
  }
  const status = { ...statusPrime, real_offers: 1, recommended }
  render(<Chat {...props} messages={[{ id: 's-1', role: 'status', status }]} />)

  const bubble = screen.getByText(/עם הצעה אמיתית אחת/).closest('.bubble')
  expect(bubble).toHaveTextContent('2,349 ₪ בחודש (167 ₪ ב-12 החודשים הראשונים).')
})

test('a status counts an offer waiting on its lender as an offer the check holds', () => {
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  const status = { ...statusPrime, awaiting_offers: 1 }
  const { rerender } = render(<Chat {...props} messages={[{ id: 's-1', role: 'status', status }]} />)

  expect(
    statusLine(
      'הבדיקה הנוכחית היא של הלוואה בסך 29,000 ₪ ל-36 חודשים, עם הצעה אחת שמחכה לתשובת הגורם המממן.',
    ),
  ).toBeInTheDocument()

  const both = { ...status, real_offers: 1, awaiting_offers: 2 }
  rerender(<Chat {...props} messages={[{ id: 's-1', role: 'status', status: both }]} />)
  expect(
    screen.getByText(/עם הצעה אמיתית אחת ועוד 2 הצעות שמחכות לתשובת הגורם המממן\./),
  ).toBeInTheDocument()
})

test('a status with no term, while its term card takes an answer, says the next step is the number of months', () => {
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  const status = { ...statusPrime, term_months: null, recommended: null, payment_ceiling: '1900', term_card_open: true }
  render(<Chat {...props} messages={[{ id: 's-1', role: 'status', status }]} />)

  expect(statusLine('הבדיקה הנוכחית היא של הלוואה בסך 29,000 ₪, עדיין בלי מספר חודשים.')).toBeInTheDocument()
  expect(screen.getByText('הצעד הבא: לקבוע לכמה חודשים ההלוואה.')).toBeInTheDocument()
})

test('a status with no term and no ceiling, once the term card was put aside, says the next step is the ceiling', () => {
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  const status = { ...statusPrime, term_months: null, recommended: null }
  render(<Chat {...props} messages={[{ id: 's-1', role: 'status', status }]} />)

  expect(
    statusLine('הבדיקה הנוכחית היא של הלוואה בסך 29,000 ₪, עדיין בלי מספר חודשים ובלי החזר חודשי מרבי.'),
  ).toBeInTheDocument()
  expect(
    screen.getByText('הצעד הבא: לקבוע החזר חודשי מרבי, בלחיצה על "החזר חודשי" או בצ\'אט למטה.'),
  ).toBeInTheDocument()
})

test('a running turn shows the thinking bubble until the reply streams', () => {
  const { rerender } = render(
    <Chat
      {...noQuestion}
      messages={exchange.slice(0, 1)}
      turn="running"
      failure={null}
      notice={null}
      onSend={vi.fn()}
    />,
  )
  expect(document.querySelector('.bubble-thinking')).toHaveTextContent(/^העוזר חושב/)

  rerender(
    <Chat
      {...noQuestion}
      messages={[exchange[0], { id: 'a1', role: 'assistant', text: 'בשמ', complete: false }]}
      turn="running"
      failure={null}
      notice={null}
      onSend={vi.fn()}
    />,
  )
  expect(document.querySelector('.bubble-thinking')).toBeNull()
  const streaming = screen.getByText('בשמ')
  expect(streaming.querySelector('.caret')).toBeInTheDocument()
})

test('the input is disabled while a turn runs', () => {
  renderChat({ turn: 'running' })
  const input = screen.getByRole('textbox')
  expect(input).toBeDisabled()
  expect(input).toHaveAttribute('placeholder', 'העוזר חושב…')
  expect(screen.getByRole('button', { name: 'שליחה' })).toBeDisabled()
})

test('Enter sends and clears; Shift+Enter breaks a line', async () => {
  const { onSend } = renderChat()
  const input = screen.getByPlaceholderText('אפשר לכתוב כאן…')

  await userEvent.type(input, 'שורה אחת{Shift>}{Enter}{/Shift}שורה שתיים')
  expect(onSend).not.toHaveBeenCalled()
  await userEvent.keyboard('{Enter}')

  expect(onSend).toHaveBeenCalledExactlyOnceWith('שורה אחת\nשורה שתיים')
  await waitFor(() => expect(input).toHaveValue(''))
})

test('the chat box takes the cursor back once the reply to what it sent has come', async () => {
  const { moveTurn } = renderChat()
  const input = screen.getByRole('textbox')

  await userEvent.type(input, 'שלום{Enter}')
  // A browser drops the focus of a box that turns disabled; jsdom keeps it, and blurs only an
  // enabled one.
  act(() => input.blur())
  moveTurn('running')
  expect(input).toBeDisabled()
  expect(input).not.toHaveFocus()
  moveTurn('idle')

  expect(input).toHaveFocus()
})

test('the text stays when the send is refused', async () => {
  const onSend = vi.fn(() => Promise.resolve(false))
  renderChat({ onSend, notice: 'ההודעה לא נשלחה: boom' })
  const input = screen.getByRole('textbox')

  await userEvent.type(input, 'שלום')
  await userEvent.click(screen.getByRole('button', { name: 'שליחה' }))

  expect(onSend).toHaveBeenCalledExactlyOnceWith('שלום')
  await waitFor(() => expect(input).toBeEnabled())
  expect(input).toHaveValue('שלום')
  expect(screen.getByText('ההודעה לא נשלחה: boom')).toBeInTheDocument()
})

test('a failed turn shows its message as an alert', () => {
  renderChat({ failure: 'the engine did not answer' })
  expect(screen.getByRole('alert')).toHaveTextContent('the engine did not answer')
})

test('the input is labelled; only completed replies are announced', () => {
  const streaming: ChatMessage = { id: 'a2', role: 'assistant', text: 'חצי', complete: false }
  render(
    <Chat
      {...noQuestion}
      messages={[...exchange, streaming]}
      turn="running"
      failure={null}
      notice={null}
      onSend={vi.fn()}
    />,
  )
  expect(screen.getByRole('textbox', { name: 'הודעה לעוזר' })).toBeInTheDocument()
  expect(screen.getByRole('list')).not.toHaveAttribute('aria-live')
  const announced = document.querySelectorAll('[aria-live]')
  expect(announced).toHaveLength(1)
  expect(announced[0]).toHaveClass('visually-hidden')
  expect(announced[0]).toHaveAttribute('aria-live', 'polite')
  expect(announced[0]).toHaveTextContent('בשמחה, כמה הוא עולה?')
})

test('each new message scrolls to the end; streamed text follows until the reader scrolls up', () => {
  const props = {
    ...noQuestion,
    turn: 'idle' as const,
    failure: null,
    notice: null,
    onSend: vi.fn(),
  }
  const { rerender } = render(<Chat {...props} messages={exchange} />)
  const log = document.querySelector<HTMLElement>('.chat-log')!
  const size = (scrollHeight: number) => {
    Object.defineProperty(log, 'scrollHeight', { configurable: true, value: scrollHeight })
    Object.defineProperty(log, 'clientHeight', { configurable: true, value: 300 })
  }
  const message = (id: string) => ({ id, role: 'user' as const, text: id, complete: true })
  size(1000)

  const more = [...exchange, message('u-2')]
  rerender(<Chat {...props} messages={more} />)
  expect(log.scrollTop).toBe(1000)

  // The scroll event of the code's own scroll arrives after the log has grown further.
  size(1400)
  fireEvent.scroll(log)
  const evenMore = [...more, message('u-3')]
  rerender(<Chat {...props} messages={evenMore} />)
  expect(log.scrollTop).toBe(1400)

  // Scrolled up, the reader keeps their place while a reply's text streams in.
  log.scrollTop = 100
  fireEvent.scroll(log)
  size(1600)
  const reply = (text: string) => ({ id: 'a2', role: 'assistant' as const, text, complete: false })
  const streaming = [...evenMore, reply('א')]
  rerender(<Chat {...props} messages={streaming} />)
  log.scrollTop = 100
  fireEvent.scroll(log)
  size(1800)
  rerender(<Chat {...props} messages={[...evenMore, reply('אבג')]} />)
  expect(log.scrollTop).toBe(100)

  // A new message brings the end of the log back into view.
  size(2000)
  rerender(<Chat {...props} messages={[...evenMore, reply('אבג'), message('u-4')]} />)
  expect(log.scrollTop).toBe(2000)
})

test('a note, a failure or a notice under the last message is brought into view', () => {
  const props = { ...noQuestion, messages: exchange, turn: 'idle' as const, onSend: vi.fn() }
  const { rerender } = render(<Chat {...props} failure={null} notice={null} />)
  const log = document.querySelector<HTMLElement>('.chat-log')!
  Object.defineProperty(log, 'scrollHeight', { configurable: true, value: 900 })
  rerender(<Chat {...props} failure={null} notice="לא נשלח" />)
  expect(log.scrollTop).toBe(900)
})

test('growth without a new message re-pins the log unless the reader scrolled up', () => {
  const callbacks: Array<() => void> = []
  const observed: Element[] = []
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(callback: () => void) {
        callbacks.push(callback)
      }
      observe(element: Element) {
        observed.push(element)
      }
      disconnect() {}
    },
  )
  const { unmount } = render(
    <Chat
      {...noQuestion}
      messages={exchange}
      turn="idle"
      failure={null}
      notice={null}
      onSend={vi.fn()}
    />,
  )
  const log = document.querySelector<HTMLElement>('.chat-log')!
  expect(observed).toEqual([log, log.firstElementChild])
  const grow = (scrollHeight: number) =>
    Object.defineProperty(log, 'scrollHeight', { configurable: true, value: scrollHeight })

  grow(1744)
  callbacks[0]()
  expect(log.scrollTop).toBe(1744)

  log.scrollTop = 100
  fireEvent.scroll(log)
  grow(2000)
  callbacks[0]()
  expect(log.scrollTop).toBe(100)
  unmount()
  vi.unstubAllGlobals()
})

const question: QuestionEntry = {
  id: 'q-3',
  role: 'question',
  question: { field: 'amount', text: null, choices: null },
  leadIn: null,
  answered: false,
}

test('a question shows as its own turn, with a control only while it is live', () => {
  const props = {
    ...noQuestion,
    messages: [...exchange, question],
    turn: 'idle' as const,
    failure: null,
    notice: null,
    onSend: vi.fn(),
  }
  const { rerender } = render(
    <Chat
      {...props}
      liveQuestionId="q-3"
    />,
  )
  const turn = screen.getAllByRole('listitem')[2]
  expect(turn).toHaveClass('chat-turn')
  expect(turn.querySelector('.bubble-question')).toHaveTextContent('כמה צריך ללוות?')
  expect(screen.getByRole('button', { name: 'דילוג' })).toBeInTheDocument()

  rerender(<Chat {...props} liveQuestionId={null} />)
  expect(screen.queryByRole('button', { name: 'דילוג' })).not.toBeInTheDocument()
  expect(document.querySelector('.bubble-question')).toHaveTextContent('כמה צריך ללוות?')
})

test('a question that ends the conversation is announced with its lead-in and question', () => {
  renderChat({
    messages: [...exchange, { ...question, leadIn: 'כדי להמשיך' }],
    liveQuestionId: 'q-3',
  })
  const announced = document.querySelector('[aria-live="polite"]')
  expect(announced).toHaveTextContent(/^כדי להמשיך כמה צריך ללוות\?$/)
})

test('a scenario pairs each figure today with the scenario, marking how it moved', () => {
  renderChat({ messages: [{ id: 's-2', role: 'scenario', scenario: scenarioCpi5 }] })

  const table = screen.getByRole('table', { name: 'אם המדד יעלה 5% בשנה והפריים לא ישתנה' })
  const [groups, columns, linked, prime] = within(table).getAllByRole('row')
  expect(groups).toHaveTextContent('החזר מרביסך התשלומים')
  expect(columns).toHaveTextContent('היוםבתרחישהיוםבתרחיש')
  const cells = (row: HTMLElement) => within(row).getAllByRole('cell')
  expect(cells(linked).map((cell) => cell.textContent)).toEqual([
    '1,985 ₪',
    '2,210 ₪',
    '113,424 ₪',
    '121,005 ₪',
  ])
  expect(cells(linked)[3]).toHaveClass('scenario-higher')
  expect(cells(prime).map((cell) => cell.textContent)).toEqual(['1,899 ₪', '↔️', '113,916 ₪', '↔️'])
  expect(cells(prime)[1]).toHaveAccessibleName('ללא שינוי')
})

test('a scenario names each option by its lender, with the full track on its title', () => {
  renderChat({ messages: [{ id: 's-2', role: 'scenario', scenario: scenarioCpi5 }] })

  const name = within(screen.getByRole('table')).getAllByRole('rowheader')[0]
  expect(name.querySelector('.scenario-lender .chip-lender')).toHaveTextContent('הצעה מבנק הפועלים')
  expect(name.querySelector('.scenario-track')).not.toBeNull()
  expect(name.getAttribute('title')).toMatch(/^ריבית קבועה 6.9%.*\nהצעה מבנק הפועלים/s)
})

test('a chart shows its title, its source and a table of every month', () => {
  renderChat({ messages: [{ id: 'c-3', role: 'chart', chart: cpiChart }] })

  const figure = screen.getByRole('figure', { name: /השינוי החודשי במדד המחירים לצרכן/ })
  expect(figure).toHaveTextContent('לפי נתוני הלשכה המרכזית לסטטיסטיקה, עד 09/2026')
  const rows = within(figure).getAllByRole('row')
  expect(rows).toHaveLength(4)
  expect(rows[3]).toHaveTextContent('09/2026-0.5%')
})

test('a multi-line sample keeps its line breaks in the input', async () => {
  renderChat({ messages: [] })
  await userEvent.click(screen.getByRole('button', { name: 'פריים ומדדים' }))

  const lines = (screen.getByRole('textbox') as HTMLTextAreaElement).value.split('\n')
  expect(lines).toHaveLength(2)
  expect(lines[1]).toBe('מה היו המדדים לצרכן ב-12 החודשים האחרונים? ')
})

test('the market sample stays after the first question and after a tap', async () => {
  const question: QuestionEntry = {
    id: 'q-2',
    role: 'question',
    question: { field: 'amount', text: null, choices: null },
    leadIn: null,
    answered: false,
  }
  renderChat({ messages: [...exchange, question], liveQuestionId: 'q-2' })
  await userEvent.click(screen.getByRole('button', { name: 'פריים ומדדים' }))
  expect(screen.getByRole('button', { name: 'פריים ומדדים' })).toBeInTheDocument()
})

test('an archived check ends with the manual archive line and no input', () => {
  render(
    <Chat
      {...noQuestion}
      messages={[...exchange, { id: 'x-3', role: 'archived', archive: checkArchived(3).data }]}
      turn="idle"
      failure={null}
      notice={null}
      onSend={vi.fn()}
    />,
  )

  const note = screen.getByRole('note')
  expect(note).toHaveTextContent('הבדיקה נסגרה והועברה לארכיון.')
  expect(note).toHaveTextContent('ב-14.11.2026 הבדיקה הועברה לארכיון ידנית.')
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
})

describe('added mortgage tracks', () => {
  const added = tracksAdded(3).data

  function renderAdded(data: typeof added, onOpenCheck = vi.fn()) {
    render(
      <Chat
        {...noQuestion}
        messages={[...exchange, { id: 'ta-3', role: 'tracksAdded', added: data, at: AT }]}
        turn="idle"
        failure={null}
        notice={null}
        onSend={vi.fn()}
        onOpenCheck={onOpenCheck}
      />,
    )
    return onOpenCheck
  }

  test('offer the refinancing chip, which fills the box with its question', async () => {
    renderAdded(added)
    expect(chipLabels()).toEqual(['כדאיות מיחזור', 'פריים ומדדים'])

    await userEvent.click(screen.getByRole('button', { name: 'כדאיות מיחזור' }))

    expect(screen.getByRole('textbox')).toHaveValue(
      'אם אמחזר את המסלולים שלי לריבית הממוצעת בשוק, מה יהיה ההחזר החודשי, ' +
        'וכמה אחסוך בסך התשלומים, אם בכלל? ',
    )
  })

  test("offer no refinancing chip in a folder planned from a bank's offer", () => {
    render(
      <Chat
        {...noQuestion}
        messages={[...exchange, { id: 'ta-3', role: 'tracksAdded', added, at: AT }]}
        offerLender="בנק א'"
        turn="idle"
        failure={null}
        notice={null}
        onSend={vi.fn()}
      />,
    )
    expect(chipLabels()).toEqual(['פריים ומדדים'])
  })

  test('offer no refinancing chip while no track was created', () => {
    renderAdded({ ...added, created: [] })
    expect(chipLabels()).toEqual(['פריים ומדדים'])
  })

  test('name the checks created, each a button that opens its check', async () => {
    const onOpenCheck = renderAdded(added)
    const note = screen.getByRole('note')
    expect(note).toHaveTextContent('מסלולי משכנתא נוספו: 1, 2, 3')
    const buttons = within(note).getAllByRole('button')
    expect(buttons.map((button) => button.textContent)).toEqual(['1', '2', '3'])
    await userEvent.click(buttons[1])
    expect(onOpenCheck).toHaveBeenCalledWith('track-2')
  })

  test("label a check by the number in its track's name, else in Roman numerals", () => {
    const [first, second, third] = added.created
    renderAdded({
      created: [
        { ...first, name: 'מסלול 11' },
        { ...second, name: 'פריים' },
        { ...third, name: null },
      ],
      skipped: [],
    })
    const buttons = within(screen.getByRole('note')).getAllByRole('button')
    expect(buttons.map((button) => button.textContent)).toEqual(['11', 'II', 'III'])
  })

  test('name each track skipped with its reason', () => {
    renderAdded(added)
    expect(screen.getByRole('note')).toHaveTextContent('מסלול IV לא נוסף: חסר: מועד סיום')
  })

  test("name a skipped track by the person's name for it", () => {
    renderAdded({
      created: added.created,
      skipped: [{ position: 4, name: 'פריים', reason: 'ended', missing: [] }],
    })
    const note = screen.getByRole('note')
    expect(note).toHaveTextContent('פריים לא נוסף: המסלול הסתיים')
    expect(note).toHaveTextContent('מסלולי משכנתא נוספו: 1, 2, 3')
  })

  test('with no check created show only the skipped tracks', () => {
    renderAdded({ created: [], skipped: added.skipped })
    const note = screen.getByRole('note')
    expect(note).not.toHaveTextContent('מסלולי משכנתא נוספו:')
    expect(note).toHaveTextContent('מסלול IV לא נוסף: חסר: מועד סיום')
    expect(within(note).queryByRole('button')).toBeNull()
  })
})

test("a loaded track's check opens with the line of what was loaded", () => {
  render(
    <Chat
      {...noQuestion}
      messages={[{ id: 'tl-1', role: 'trackLoaded', track: trackLoaded.data, at: AT }]}
      turn="idle"
      failure={null}
      notice={null}
      onSend={vi.fn()}
    />,
  )
  expect(screen.getByRole('note')).toHaveTextContent(
    'נטען מסלול 9: 617,517 ₪, 144 חודשים, ריבית קבועה 3.99%, לא צמוד.',
  )
})

test('a cloned check ends with the handoff note, whose button opens the copy', async () => {
  const onOpenCheck = vi.fn()
  render(
    <Chat
      {...noQuestion}
      messages={[...exchange, { id: 'c-3', role: 'cloned', cloneId: 'copy' }]}
      turn="idle"
      failure={null}
      notice={null}
      onSend={vi.fn()}
      onOpenCheck={onOpenCheck}
    />,
  )

  expect(screen.getByRole('note')).toHaveTextContent('הבדיקה שוכפלה לבדיקה נפרדת.')
  await userEvent.click(screen.getByRole('button', { name: 'מעבר לבדיקה החדשה' }))
  expect(onOpenCheck).toHaveBeenCalledWith('copy')
})

/** The line of a status that reads text, its values' spans read through. */
function statusLine(text: string): Element {
  const line = [...document.querySelectorAll('.status > p')].find((p) => p.textContent === text)
  if (line === undefined) throw new Error(`no status line reads: ${text}`)
  return line
}

/** The labels of the chips above the input, in their order. */
function chipLabels(): string[] {
  return [...document.querySelectorAll('.chat-samples button')].map((chip) => chip.textContent)
}

test('a scenario asked for again shows a link that brings its table into view', async () => {
  renderChat({
    messages: [
      { id: 's-2', role: 'scenario', scenario: scenarioCpi5 },
      { id: 'sl-6', role: 'scenario-link', tableId: 's-2' },
    ],
  })
  const table = document.querySelector<HTMLElement>('.scenario')!
  table.scrollIntoView = vi.fn()

  await userEvent.click(screen.getByRole('button', { name: 'לטבלת הסימולציה' }))

  expect(table.scrollIntoView).toHaveBeenCalled()
  expect(table).toHaveClass('card-focus')
})

test('a refinancing comparison asked for again links to its table', async () => {
  renderChat({
    messages: [
      { id: 'r-2', role: 'refinance', refinance: refinanceThree },
      { id: 'rl-6', role: 'refinance-link', tableId: 'r-2' },
    ],
  })
  const table = screen.getByRole('table', { name: /מיחזור לריבית הממוצעת/ }).parentElement!
  table.scrollIntoView = vi.fn()

  await userEvent.click(screen.getByRole('button', { name: 'לטבלת ההשוואה' }))

  expect(table.scrollIntoView).toHaveBeenCalled()
  expect(table).toHaveClass('card-focus')
})

test("a scenario table's lender chip asks for its offer's card", async () => {
  const onShowOption = vi.fn()
  renderChat({ messages: [{ id: 's-2', role: 'scenario', scenario: scenarioCpi5 }], onShowOption })
  await userEvent.click(screen.getByRole('button', { name: /פריסבי/ }))

  expect(onShowOption).toHaveBeenCalledExactlyOnceWith('prime-36')
})

test("an example's lender in a scenario table is plain text, with nothing to open", () => {
  const [offer] = scenarioCpi5.rows
  const example = { ...offer, source: 'example' as const, lender: null, offer_date: null }
  renderChat({
    messages: [{ id: 's-2', role: 'scenario', scenario: { ...scenarioCpi5, rows: [example] } }],
  })

  expect(document.querySelector('.scenario button')).toBeNull()
  expect(document.querySelector('.scenario-name .chip-example')).toHaveTextContent('דוגמא')
})

test('the chat box takes the height its text needs, borders included', async () => {
  renderChat({ offersOpen: true, scenarioSample: SCENARIO_SAMPLES.offers })
  const box = screen.getByRole('textbox')
  // jsdom lays nothing out: the text needs 70px with the padding, and the borders take 2px.
  Object.defineProperty(box, 'scrollHeight', { configurable: true, get: () => 70 })
  Object.defineProperty(box, 'offsetHeight', { configurable: true, get: () => 54 })
  Object.defineProperty(box, 'clientHeight', { configurable: true, get: () => 52 })
  await userEvent.click(screen.getByRole('button', { name: 'סימולציה' }))

  expect(box.style.height).toBe('72px')
})

test('the samples chip shows with a loan and a term and no offer, and fills the input', async () => {
  const { onSend } = renderChat({ offersOpen: true, samplesOffered: true })
  expect(chipLabels()).toEqual(['קיבלתי הצעה', 'פריים ומדדים', 'דוגמאות'])
  await userEvent.click(screen.getByRole('button', { name: 'דוגמאות' }))

  expect(onSend).not.toHaveBeenCalled()
  expect(screen.getByRole('textbox')).toHaveValue(
    'אפשר לראות דוגמאות להלוואה כזו? פריים, ריבית קבועה לא צמודה, וריבית קבועה צמודה למדד כמו' +
      ' בהלוואה מקרן פנסיה או השתלמות ',
  )
  expect(screen.getByRole('textbox')).toHaveFocus()
})

const offerForm: QuestionEntry = {
  id: 'q-3',
  role: 'question',
  question: { kind: 'offer', lender: null, tracks: [], max_term_months: null },
  leadIn: null,
  answered: false,
}

test("the offer form's in-words link fills the chat box with a sample offer and sends nothing", async () => {
  const { onSend } = renderChat({ messages: [...exchange, offerForm], liveQuestionId: 'q-3' })
  await userEvent.click(screen.getByRole('button', { name: OFFER_IN_WORDS_LINK }))

  const chatBox = screen.getByPlaceholderText(/אפשר לכתוב כאן/)
  expect(chatBox).toHaveValue(`${OFFER_IN_WORDS_SAMPLE} `)
  expect(chatBox).toHaveFocus()
  expect(onSend).not.toHaveBeenCalled()
})

test('the chat box has a clear button only while it holds text, which empties it', async () => {
  renderChat()
  const chatBox = screen.getByRole('textbox')
  expect(screen.queryByRole('button', { name: CLEAR_INPUT })).toBeNull()
  await userEvent.type(chatBox, 'קיבלתי הצעה')
  await userEvent.click(screen.getByRole('button', { name: CLEAR_INPUT }))

  expect(chatBox).toHaveValue('')
  expect(chatBox).toHaveFocus()
  expect(screen.queryByRole('button', { name: CLEAR_INPUT })).toBeNull()
})

test('while the offer form waits with no way to decline it, the market chip is the only chip', () => {
  renderChat({
    messages: [...exchange, offerForm],
    liveQuestionId: 'q-3',
    offersOpen: true,
    scenarioSample: SCENARIO_SAMPLES.offers,
    ceilingOffered: true,
    termChips: { shorter: true, longer: true },
  })
  expect(chipLabels()).toEqual(['פריים ומדדים'])
})

test('while the offer form waits and can be declined, the offer chip stays pressed and declines it', async () => {
  noQuestion.onSkip.mockClear()
  noQuestion.onSkip.mockReturnValueOnce(Promise.resolve(false))
  const { onSend } = renderChat({
    messages: [...exchange, offerForm],
    liveQuestionId: 'q-3',
    offersOpen: true,
    samplesOffered: true,
    ceilingOffered: true,
  })
  expect(chipLabels()).toEqual(['קיבלתי הצעה', 'פריים ומדדים'])
  const chip = screen.getByRole('button', { name: 'קיבלתי הצעה' })
  expect(chip).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByRole('button', { name: 'פריים ומדדים' })).not.toHaveAttribute('aria-pressed')
  await userEvent.click(chip)

  expect(noQuestion.onSkip).toHaveBeenCalledExactlyOnceWith('אין לי עדיין הצעה')
  expect(onSend).not.toHaveBeenCalled()
})

test('forms the offer chip opened and the person declined show as one line that opens to them', async () => {
  const round = (n: number): ChatEntry[] => [
    { id: `u-${n}`, role: 'user', text: 'קיבלתי הצעה להלוואה מגורם מממן', complete: true },
    { ...offerForm, id: `q-${n}`, answered: true },
    { id: `d-${n}`, role: 'user', text: 'אין לי עדיין הצעה', complete: true },
  ]
  renderChat({ messages: [...exchange, ...round(1), ...round(2)] })

  const line = screen.getByText('טופס ההצעה נפתח ונסגר 2 פעמים')
  expect(screen.getAllByText('אין לי עדיין הצעה')[0]).not.toBeVisible()
  expect(screen.getByText('רוצה לקנות רכב')).toBeVisible()
  await userEvent.click(line)

  expect(screen.getAllByText('אין לי עדיין הצעה')).toHaveLength(2)
  expect(screen.getAllByText('אין לי עדיין הצעה')[0]).toBeVisible()
  expect(screen.getAllByText('קיבלתי הצעה להלוואה מגורם מממן')[1]).toBeVisible()
})

test('no samples chip once an offer is saved or awaits', () => {
  renderChat({ offersOpen: true, samplesOffered: false })
  expect(chipLabels()).toEqual(['קיבלתי הצעה', 'פריים ומדדים'])
})

test('a track loaded in a mortgage folder has no offer chip and no monthly payment chip', () => {
  const scenarioSample = SCENARIO_SAMPLES.offers
  renderChat({ loadedTrack: true, offersOpen: true, ceilingOffered: true, scenarioSample })
  expect(chipLabels()).toEqual([scenarioSample.label, 'פריים ומדדים'])
})

test('the status of a track loaded in a mortgage folder invites no offer', () => {
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  const status = { ...statusPrime, real_offers: 1 }
  render(<Chat {...props} loadedTrack messages={[{ id: 's-1', role: 'status', status }]} />)

  const bubble = screen.getByText(/עם הצעה אמיתית אחת/).closest('.bubble')
  expect(bubble).toHaveTextContent('ההמלצה כרגע:')
  expect(bubble).not.toHaveTextContent('קיבלתי הצעה')
})

test('with no ceiling yet, a monthly payment chip sits beside the market chip and fills the input', async () => {
  const { onSend } = renderChat({ ceilingOffered: true })
  expect(chipLabels()).toEqual(['החזר חודשי', 'פריים ומדדים'])
  await userEvent.click(screen.getByRole('button', { name: 'החזר חודשי' }))

  expect(onSend).not.toHaveBeenCalled()
  expect(screen.getByRole('textbox')).toHaveValue('ההחזר החודשי המקסימלי שלי הוא: ')
  expect(screen.getByRole('textbox')).toHaveFocus()
})

test('while the term card waits, which asks for the payment itself, the monthly payment chip is not offered', () => {
  const termCard: QuestionEntry = {
    ...question,
    question: { kind: 'term', term_months: 60, first_payment: '910.00' },
  }
  renderChat({ messages: [...exchange, termCard], liveQuestionId: 'q-3', ceilingOffered: true })
  expect(chipLabels()).toEqual(['פריים ומדדים'])
})

test('with every step chip and the monthly payment chip, the market chip gives way', () => {
  renderChat({
    offersOpen: true,
    scenarioSample: SCENARIO_SAMPLES.offers,
    ceilingOffered: true,
    termChips: { shorter: true, longer: true },
  })
  expect(chipLabels()).toEqual([
    'קיצור תקופה',
    'הארכת תקופה',
    'קיבלתי הצעה',
    'סימולציה',
    'החזר חודשי',
  ])
})

test('with the monthly payment chip and one step chip fewer, the market chip stays', () => {
  renderChat({
    offersOpen: true,
    scenarioSample: SCENARIO_SAMPLES.offers,
    ceilingOffered: true,
    termChips: { shorter: false, longer: true },
  })
  expect(chipLabels()).toEqual([
    'הארכת תקופה',
    'קיבלתי הצעה',
    'סימולציה',
    'החזר חודשי',
    'פריים ומדדים',
  ])
})

test('the simulation chip shows between the offer and market chips, and fills the input', async () => {
  const { onSend } = renderChat({ offersOpen: true, scenarioSample: SCENARIO_SAMPLES.offers })
  expect(chipLabels()).toEqual(['קיבלתי הצעה', 'סימולציה', 'פריים ומדדים'])
  await userEvent.click(screen.getByRole('button', { name: 'סימולציה' }))

  expect(onSend).not.toHaveBeenCalled()
  expect(screen.getByRole('textbox')).toHaveValue(
    'אני רוצה סימולציה של ההצעות שקיבלתי למקרה שהמדד לצרכן וריבית הפריים ישתנו כמו בשנתיים' +
      ' האחרונות. ',
  )
  expect(screen.getByRole('textbox')).toHaveFocus()
})

test('the simulation chip of a check that holds examples alone asks about the examples', async () => {
  renderChat({ offersOpen: true, scenarioSample: SCENARIO_SAMPLES.examples })
  await userEvent.click(screen.getByRole('button', { name: 'סימולציה' }))

  expect(screen.getByRole('textbox')).toHaveValue(
    'אני רוצה סימולציה של הדוגמאות למקרה שהמדד לצרכן וריבית הפריים ישתנו כמו בשנתיים האחרונות. ',
  )
})

test('the terms chips show as offered and send their sentence at once', async () => {
  const { onSend } = renderChat({ offersOpen: true, termChips: { shorter: true, longer: true } })
  expect(chipLabels()).toEqual(['קיצור תקופה', 'הארכת תקופה', 'קיבלתי הצעה', 'פריים ומדדים'])
  await userEvent.click(screen.getByRole('button', { name: 'קיצור תקופה' }))

  expect(onSend).toHaveBeenCalledExactlyOnceWith(SHORTER_TERMS_CHIP.text)
})

test('only the terms chips the recommendation allows show', () => {
  renderChat({ offersOpen: true, termChips: { shorter: true, longer: false } })
  expect(chipLabels()).toEqual(['קיצור תקופה', 'קיבלתי הצעה', 'פריים ומדדים'])
})

test('the offer chip sends its sentence at once, which opens the empty offer form', async () => {
  const { onSend } = renderChat({ offersOpen: true })
  const chip = screen.getByRole('button', { name: 'קיבלתי הצעה' })
  expect(chip).not.toHaveAttribute('aria-pressed')
  await userEvent.click(chip)

  expect(onSend).toHaveBeenCalledExactlyOnceWith('קיבלתי הצעה להלוואה מגורם מממן')
  expect(screen.getByRole('textbox')).toHaveValue('')
})

test('a chip that sends at once clears a sentence another chip left in the chat box', async () => {
  const { onSend } = renderChat({ offersOpen: true, samplesOffered: true })
  await userEvent.click(screen.getByRole('button', { name: 'דוגמאות' }))
  await userEvent.click(screen.getByRole('button', { name: 'קיבלתי הצעה' }))

  expect(onSend).toHaveBeenCalledExactlyOnceWith('קיבלתי הצעה להלוואה מגורם מממן')
  await waitFor(() => expect(screen.getByRole('textbox')).toHaveValue(''))
})

test('a refused chip send keeps the chat box as it was', async () => {
  renderChat({ offersOpen: true, samplesOffered: true, onSend: vi.fn(() => Promise.resolve(false)) })
  await userEvent.click(screen.getByRole('button', { name: 'דוגמאות' }))
  await userEvent.click(screen.getByRole('button', { name: 'קיבלתי הצעה' }))

  expect((screen.getByRole('textbox') as HTMLTextAreaElement).value).toContain('דוגמאות')
})

test('the market chip stays at every stage', () => {
  for (const stage of [{}, { offersOpen: true }, { offersOpen: true, samplesOffered: true }]) {
    const { unmount } = renderChat(stage)
    expect(chipLabels()).toContain('פריים ומדדים')
    unmount()
  }
  renderChat({ messages: [] })
  expect(chipLabels()).toEqual(['פריים ומדדים'])
})

test('the market sample fills the input and waits for the person to send', async () => {
  const { onSend } = renderChat({ offersOpen: true })
  await userEvent.click(screen.getByRole('button', { name: 'פריים ומדדים' }))

  expect(onSend).not.toHaveBeenCalled()
  expect((screen.getByRole('textbox') as HTMLTextAreaElement).value).toContain('ריבית הפריים')
})

test('a message with ?? in it sends without asking', async () => {
  const { onSend } = renderChat()
  await userEvent.type(screen.getByRole('textbox'), 'פריים + ??%{Enter}')
  expect(onSend).toHaveBeenCalledWith('פריים + ??%')
})

test('a single question mark sends without asking', async () => {
  const { onSend } = renderChat()
  await userEvent.type(screen.getByRole('textbox'), 'כמה זה עולה?{Enter}')
  expect(onSend).toHaveBeenCalledWith('כמה זה עולה?')
})

test('a message and a question show when they were said; one without a time shows none', () => {
  const at = new Date(2026, 10, 14, 9, 30, 5).toISOString()
  const question: QuestionEntry = {
    id: 'q-3',
    role: 'question',
    question: { field: 'amount', text: null, choices: null },
    leadIn: null,
    answered: false,
    at,
  }
  renderChat({ messages: [{ ...exchange[0], at }, exchange[1], question] })

  const times = document.querySelectorAll('time.bubble-time')
  expect(times).toHaveLength(2)
  expect(times[0]).toHaveTextContent('14.11.2026 09:30:05')
  expect(times[0]).toHaveAttribute('datetime', at)
})

test('a time stands on the line of its entry\'s link; a status shows when it came up', () => {
  const at = new Date(2026, 10, 19, 11, 28, 10).toISOString()
  const shownAt = new Date(2026, 11, 17, 8, 0, 0).toISOString()
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  render(
    <Chat
      {...props}
      messages={[
        exchange[0],
        { ...exchange[1], at },
        { id: 's-9', role: 'status', status: statusPrime, at },
      ]}
      cardReplyId={exchange[1].id}
      returnStatus={{ status: statusPrime, at: shownAt, afterId: 's-9' }}
    />,
  )

  const link = screen.getByRole('button', { name: TO_CARD })
  expect(link.parentElement).toHaveClass('bubble-foot')
  expect(link.parentElement).toHaveTextContent('19.11.2026 11:28:10')

  const times = [...document.querySelectorAll('time.bubble-time')].map((time) => time.textContent)
  expect(times).toEqual(['19.11.2026 11:28:10', '19.11.2026 11:28:10', '17.12.2026 08:00:00'])
})

/** A chat of the exchange with no turn running, for a test that sets the rest itself. */
const IDLE_CHAT = {
  ...noQuestion,
  messages: exchange,
  turn: 'idle' as const,
  failure: null,
  notice: null,
  onSend: vi.fn(),
}

test('the status of a return opens with the check as the checks list names it', () => {
  const onShowListPane = vi.fn()
  const shownAt = new Date(2026, 11, 17, 8, 0, 0).toISOString()
  const listed = listedCheck('c1', '2026-11-15T10:00:00Z', { loan, term_months: 36 })
  if (listed.kind !== 'loan') throw new Error('the fixture gives a loan a loan check')
  render(
    <Chat
      {...IDLE_CHAT}
      returnStatus={{
        status: { ...statusPrime, real_offers: 1 },
        at: shownAt,
        afterId: exchange[1].id,
      }}
      listed={listed}
      onShowListPane={onShowListPane}
    />,
  )

  const status = screen.getByText('איפה עצרנו:').closest('.bubble')!
  const thumb = status.querySelector('.check-thumb')!
  expect([...thumb.children].map((row) => row.textContent)).toEqual([
    'רכב · הלוואה רגילה · 29,000 ₪',
    '36 חודשים',
  ])
  const lines = [...status.querySelectorAll('p')].map((line) => line.textContent)
  expect(lines.slice(0, 2)).toEqual(['איפה עצרנו:', 'עם הצעה אמיתית אחת.'])

  const title = 'רכב · הלוואה רגילה · 29,000 ₪'
  fireEvent.click(within(thumb as HTMLElement).getByRole('button', { name: title }))
  expect(onShowListPane).toHaveBeenCalledTimes(1)
})

test('the chip that asks whether the loan was taken fills the chat box and sends nothing', () => {
  const shownAt = new Date(2026, 11, 17, 8, 0, 0).toISOString()
  const onSend = vi.fn(() => Promise.resolve(true))
  render(
    <Chat
      {...IDLE_CHAT}
      onSend={onSend}
      returnStatus={{
        status: { ...statusPrime, real_offers: 1 },
        at: shownAt,
        afterId: exchange[1].id,
        takenAsk: { lender: 'בנק הפועלים' },
      }}
    />,
  )

  const status = screen.getByText('איפה עצרנו:').closest('.bubble') as HTMLElement
  fireEvent.click(within(status).getByRole('button', { name: 'האם ההלוואה נלקחה?' }))

  expect(screen.getByRole('textbox')).toHaveValue('לקחתי את ההלוואה מבנק הפועלים. ')
  expect(screen.getByRole('textbox')).toHaveFocus()
  expect(onSend).not.toHaveBeenCalled()
})

test('the status of a return names the loan in words while the checks list holds none', () => {
  const shownAt = new Date(2026, 11, 17, 8, 0, 0).toISOString()
  render(
    <Chat
      {...IDLE_CHAT}
      returnStatus={{ status: statusPrime, at: shownAt, afterId: exchange[1].id }}
    />,
  )

  const status = screen.getByText('איפה עצרנו:').closest('.bubble')!
  expect(status.querySelector('.check-thumb')).toBeNull()
  expect(status).toHaveTextContent(
    'הבדיקה הנוכחית היא של הלוואה בסך 29,000 ₪ ל-36 חודשים, עדיין בלי הצעה אמיתית.',
  )
})

test('a table the reply wrote renders as a table, its amounts marked like the rest', () => {
  const text = [
    '**בנק הפועלים זול יותר:** בכל החישובים.',
    '',
    '| הצעה | הטוב ביותר | הנחות היום |',
    '|---|---:|---:|',
    '| בנק הפועלים | 108,763 ₪ | 113,424 ₪ |',
    '| בנק לאומי | 121,658 ₪ | 121,658 ₪ |',
    '',
    'אלה סכומים כוללים להחזר.',
  ].join('\n')
  renderChat({ messages: [exchange[0], { ...exchange[1], text }] })

  const table = screen.getByRole('table')
  expect(within(table).getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual([
    'הצעה',
    'הטוב ביותר',
    'הנחות היום',
  ])
  const rows = within(table).getAllByRole('row')
  expect(rows).toHaveLength(3)
  expect(rows[2]).toHaveTextContent('בנק לאומי121,658 ₪121,658 ₪')
  expect(within(table).getByText('108,763 ₪')).toHaveClass('reply-value')

  const bubble = table.closest('.bubble')
  expect(bubble).not.toHaveTextContent('|')
  expect(bubble).toHaveTextContent('בכל החישובים.')
  expect(bubble).toHaveTextContent('אלה סכומים כוללים להחזר.')
})

test('a readings card stays answerable after later messages', () => {
  renderChat({
    messages: [
      {
        id: 'r-a-1',
        role: 'readings',
        offer: awaitingAvis,
        settled: null,
        dropped: null,
        tracks: [],
        tracksSettled: [],
        retired: false,
      },
      ...exchange,
    ],
  })
  const card = document.getElementById('awaiting-a-1')!
  for (const radio of within(card).getAllByRole('radio')) expect(radio).toBeEnabled()
  expect(within(card).getByRole('button', { name: 'אישור' })).toBeEnabled()
})

const IDENTIFIED =
  'an identified offer shows its short reply with the market chip, which fills the input'

test(IDENTIFIED, async () => {
  renderChat({ messages: [{ id: 'i-1', role: 'identified', offer: identifiedMax }] })
  const reply = screen.getByText(/זיהיתי שזו הלוואה/).closest('.bubble')!
  expect(reply).toHaveTextContent(
    'זיהיתי שזו הלוואה בריבית פריים + 6.45%. ריבית הפריים נכון ל-15.11.2026 היא 4.75%, כך' +
      ' שהריבית הכוללת היום היא 11.2% (4.75 + 6.45). ההחזר שמסרת, 934 ₪, תואם לחישוב הזה.',
  )
  await userEvent.click(within(reply as HTMLElement).getByRole('button', { name: 'פריים ומדדים' }))
  const input = screen.getByRole('textbox')
  expect(input).toHaveValue(`${MARKET_SAMPLE.text} `)
  expect(input).toHaveFocus()
})

test('an identified offer of a rolling check names its part', () => {
  const messages = [{ id: 'i-1', role: 'identified' as const, offer: identifiedMax }]
  render(
    <Chat
      {...noQuestion}
      messages={messages}
      plan={rollingPlan}
      turn="idle"
      failure={null}
      notice={null}
      onSend={vi.fn()}
    />,
  )
  expect(screen.getByText('עבור החלק הרגיל')).toBeInTheDocument()
})

test("an identified balloon of a rolling check tells how it is repaid in a tooltip", async () => {
  const reading = { ...identifiedMax.reading, track: { ...identifiedMax.reading.track } }
  reading.track.method = 'balloon'
  reading.track.balloon_amount = reading.track.principal
  const offer = { ...identifiedMax, reading, quoted_amount: '40000' }
  render(
    <Chat
      {...noQuestion}
      messages={[{ id: 'i-1', role: 'identified' as const, offer }]}
      plan={rollingPlan}
      turn="idle"
      failure={null}
      notice={null}
      onSend={vi.fn()}
    />,
  )
  expect(screen.queryByText(/ריבית בלבד, והקרן/)).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'עבור הבלון' }))
  expect(screen.getByRole('tooltip')).toHaveTextContent(
    'כל חודש ריבית בלבד, והקרן, 40,000 ₪, בסוף',
  )
})

test('an unrecognized offer shows what to ask the lender', () => {
  renderChat({ messages: [{ id: 'n-1', role: 'unrecognized', lender: 'מקס' }] })
  expect(
    screen.getByText(
      'לא זיהיתי את סוג ההלוואה. בקשו יותר פרטים - האם ההלוואה מבוססת פריים? ריבית קבועה צמודה' +
        ' למדד?',
    ),
  ).toHaveClass('bubble-assistant')
})

test('an offer that left with the new term shows its card, with nothing to answer', () => {
  const dropped = graceDropped(3, awaitingMaxShort, 24, 12).data
  renderChat({ messages: [{ id: 'd-3', role: 'dropped', dropped }] })
  const card = screen.getByText(/ההצעה של מקס יצאה מהבדיקה/).closest('.bubble')!
  expect(card).toHaveClass('bubble-assistant')
  expect(within(card as HTMLElement).queryAllByRole('button')).toEqual([])
})

describe('a card the checks list asks to focus', () => {
  afterEach(restoreScrollIntoView)

  const readings: ChatEntry = {
    id: 'r-a-1',
    role: 'readings',
    offer: awaitingAvis,
    settled: null,
    dropped: null,
    tracks: [],
    tracksSettled: [],
    retired: false,
  }
  const message = (id: string): ChatMessage => ({ id, role: 'user', text: id, complete: true })
  const reply = (id: string): ChatMessage => ({ id, role: 'assistant', text: id, complete: true })
  const props = {
    ...noQuestion,
    turn: 'idle' as const,
    failure: null,
    notice: null,
    onSend: vi.fn(() => Promise.resolve(true)),
  }
  const entries = [...exchange, readings]
  const focus = { id: 'a-1', request: 1 }

  /** The log, sized so pinning it to the end sets its scrollTop to 1000. */
  function sizedLog(): HTMLElement {
    const log = document.querySelector<HTMLElement>('.chat-log')!
    Object.defineProperty(log, 'scrollHeight', { configurable: true, value: 1000 })
    Object.defineProperty(log, 'clientHeight', { configurable: true, value: 300 })
    return log
  }

  test('is centred and highlighted once, and stays in view while later entries arrive', () => {
    const scrolled = stubScrollIntoView()
    const { rerender } = render(<Chat {...props} messages={entries} focusAwaiting={focus} />)
    const card = document.getElementById('awaiting-a-1')!
    expect(scrolled).toHaveBeenCalledExactlyOnceWith({ block: 'center' })
    expect(scrolled.mock.contexts[0]).toBe(card)
    expect(card).toHaveClass('card-focus')
    expect(card).not.toHaveClass('attention-flash')

    const log = sizedLog()
    fireEvent.scroll(log)
    const later = [...entries, reply('a-2')]
    rerender(<Chat {...props} messages={later} focusAwaiting={focus} />)
    rerender(<Chat {...props} messages={[...later, reply('a-3')]} focusAwaiting={focus} />)
    expect(log.scrollTop).toBe(0)
    expect(scrolled).toHaveBeenCalledOnce()
  })

  test('lets the log follow the end again once a line of the person arrives, as a card answer does', () => {
    stubScrollIntoView()
    const { rerender } = render(<Chat {...props} messages={entries} focusAwaiting={focus} />)
    const log = sizedLog()
    fireEvent.scroll(log)
    rerender(<Chat {...props} messages={[...entries, message('u-2')]} focusAwaiting={focus} />)
    expect(log.scrollTop).toBe(1000)
  })

  test('lets the log follow the end again once the person scrolls', () => {
    stubScrollIntoView()
    const { rerender } = render(<Chat {...props} messages={entries} focusAwaiting={focus} />)
    const log = sizedLog()
    log.scrollTop = 50
    fireEvent.scroll(log)
    rerender(<Chat {...props} messages={[...entries, reply('a-2')]} focusAwaiting={focus} />)
    expect(log.scrollTop).toBe(1000)
  })

  test('lets the log follow the end again once the person sends', async () => {
    stubScrollIntoView()
    const { rerender } = render(<Chat {...props} messages={entries} focusAwaiting={focus} />)
    const log = sizedLog()
    await userEvent.type(screen.getByRole('textbox'), 'שלום{Enter}')
    rerender(<Chat {...props} messages={[...entries, message('שלום')]} focusAwaiting={focus} />)
    expect(log.scrollTop).toBe(1000)
  })

  test('is focused again by a second request for the same card', () => {
    const scrolled = stubScrollIntoView()
    const { rerender } = render(<Chat {...props} messages={entries} focusAwaiting={focus} />)
    rerender(<Chat {...props} messages={entries} focusAwaiting={{ id: 'a-1', request: 2 }} />)
    expect(scrolled).toHaveBeenCalledTimes(2)
    expect(document.getElementById('awaiting-a-1')).toHaveClass('card-focus')
  })
})

test('a schedule entry shows its table in the conversation', () => {
  renderChat({ messages: [{ id: 'l-2', role: 'schedule', schedule: scheduleOf() }] })

  expect(screen.getByRole('region', { name: /^לוח סילוקין בתנאי היום/ })).toBeInTheDocument()
})

const statementEntry: ChatEntry = {
  id: 'st-5',
  role: 'statement',
  statement: {
    bank: "בנק א'",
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
        next_payment: '1026.27',
        next_change: null,
      },
    ],
  },
}

function renderUploadChat(messages: ChatEntry[] = exchange) {
  const onUpload = vi.fn((_file: File) => Promise.resolve(true))
  const onConfirmStatement = vi.fn(() => Promise.resolve())
  render(
    <Chat
      {...noQuestion}
      messages={messages}
      turn="idle"
      failure={null}
      notice={null}
      onSend={vi.fn()}
      onUpload={onUpload}
      statementActions={{ onConfirm: onConfirmStatement, onCorrect: vi.fn() }}
    />,
  )
  return { onUpload, onConfirmStatement }
}

/** The file input the upload button opens. */
function filePicker(): HTMLInputElement {
  const picker = document.querySelector<HTMLInputElement>('input[type="file"]')
  if (picker === null) throw new Error('the chat holds no file input')
  return picker
}

const statementFile = () => new File(['%PDF-1.4'], 'נתונים לסילוק.pdf', { type: 'application/pdf' })

test('a chat with no upload offers no file button', () => {
  renderChat()

  expect(screen.queryByRole('button', { name: STATEMENT_UPLOAD.attach })).not.toBeInTheDocument()
})

test('a chosen statement shows in the box with what happens to it, and send uploads it', async () => {
  const { onUpload } = renderUploadChat()
  expect(screen.getByRole('textbox')).toHaveAttribute('placeholder', STATEMENT_UPLOAD.placeholder)
  expect(screen.getByRole('button', { name: STATEMENT_UPLOAD.attach })).toBeEnabled()
  const file = statementFile()

  await userEvent.upload(filePicker(), file)

  expect(screen.getByText('נתונים לסילוק.pdf')).toBeInTheDocument()
  expect(screen.getByText('נתונים לסילוק.pdf')).toHaveAttribute('title', STATEMENT_UPLOAD.privacy)
  // A phone shows no title, so an i beside the name opens the same line on a tap.
  const hint = screen.getByRole('button', { name: HINT_LABEL })
  expect(hint).toHaveAttribute('aria-expanded', 'false')
  await userEvent.click(hint)
  expect(hint).toHaveAttribute('aria-expanded', 'true')
  expect(screen.getByRole('tooltip')).toHaveTextContent(STATEMENT_UPLOAD.privacy)
  await userEvent.click(screen.getByRole('button', { name: SEND_BUTTON }))
  expect(onUpload).toHaveBeenCalledWith(file)
  expect(screen.queryByText('נתונים לסילוק.pdf')).not.toBeInTheDocument()
})

test('a chosen statement can be taken out of the box before it is sent', async () => {
  const { onUpload } = renderUploadChat()
  await userEvent.upload(filePicker(), statementFile())

  await userEvent.click(screen.getByRole('button', { name: STATEMENT_UPLOAD.remove }))

  expect(screen.queryByText('נתונים לסילוק.pdf')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: SEND_BUTTON })).toBeDisabled()
  expect(onUpload).not.toHaveBeenCalled()
})

test('a read statement waits on its card, and its button confirms it', async () => {
  const { onConfirmStatement } = renderUploadChat([...exchange, statementEntry])

  await userEvent.click(screen.getByRole('button', { name: STATEMENT_CARD.confirm }))

  expect(onConfirmStatement).toHaveBeenCalledOnce()
})

test('a statement whose tracks loaded keeps its card without the button', () => {
  const added = { created: [], skipped: [] }
  renderUploadChat([
    ...exchange,
    statementEntry,
    { id: 'ta-9', role: 'tracksAdded', added, at: AT },
  ])

  expect(screen.getByText(STATEMENT_CARD.title)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: STATEMENT_CARD.confirm })).not.toBeInTheDocument()
})

test('only the statement read last waits for a confirmation', () => {
  renderUploadChat([...exchange, statementEntry, { ...statementEntry, id: 'st-8' }])

  expect(screen.getAllByRole('button', { name: STATEMENT_CARD.confirm })).toHaveLength(1)
})

describe("a rolling check's status", () => {
  const rollingStatus = (
    fields: Partial<CheckStatus>,
    rolling: NonNullable<CheckStatus['rolling']>,
  ): ChatEntry => ({
    id: 's-1',
    role: 'status',
    status: {
      ...statusPrime,
      loan_amount: '100000',
      term_months: 48,
      recommended: null,
      ...fields,
      rolling,
    },
  })

  const linesOf = (entry: ChatEntry) => {
    renderChat({ messages: [entry] })
    return [...document.querySelectorAll('.bubble.status p')].map((line) => line.textContent)
  }

  const HOW = 'אפשר לתאר אותה בצ\'אט למטה או ללחוץ על "קיבלתי הצעה".'
  const HELD = 'הבדיקה הנוכחית היא של הלוואה מתגלגלת בסך 100,000 ₪ ל-48 חודשים, '

  test('with no offer names both parts', () => {
    const entry = rollingStatus({}, { missing: ['regular', 'balloon'], recommended: null })
    expect(linesOf(entry)).toEqual([
      `${HELD}עדיין בלי הצעה אמיתית.`,
      `לכשתהיה הצעה מגורם מממן, עבור החלק הרגיל או עבור הבלון, ${HOW}`,
    ])
  })

  test.each([
    { missing: 'balloon', offered: 'regular', lacks: 'עבור הבלון', has: 'עבור החלק הרגיל' },
    { missing: 'regular', offered: 'balloon', lacks: 'עבור החלק הרגיל', has: 'עבור הבלון' },
  ] as const)('with an offer for one part names the missing $missing', (part) => {
    const recommended = {
      offers: [{ part: part.offered, lender: 'קרן ההשתלמות' }],
      payment_together: '1599.09',
      example_parts: [part.missing],
    }
    const entry = rollingStatus({ real_offers: 1 }, { missing: [part.missing], recommended })
    expect(linesOf(entry)).toEqual([
      `${HELD}עם הצעה אמיתית אחת.`,
      `ההמלצה כרגע: הצעה מקרן ההשתלמות ${part.has}. ` +
        `ביחד: 1,599 ₪ בחודש, עם דוגמא ${part.lacks}.`,
      `חסרה הצעה ${part.lacks}. לכשתהיה, ${HOW}`,
    ])
  })

  test('with an offer for each part names both lenders and their sum, and links to the card', () => {
    const recommended = {
      offers: [
        { part: 'regular' as const, lender: 'קרן ההשתלמות' },
        { part: 'balloon' as const, lender: 'חברת מימון' },
      ],
      payment_together: '1581.76',
      example_parts: [],
    }
    const entry = rollingStatus({ real_offers: 2 }, { missing: [], recommended })
    expect(linesOf(entry).slice(1)).toEqual([
      'ההמלצה כרגע: הצעה מקרן ההשתלמות עבור החלק הרגיל, הצעה מחברת מימון עבור הבלון. ' +
        'ביחד: 1,582 ₪ בחודש.',
      `לכשתהיה הצעה נוספת מגורם מממן, ${HOW}`,
    ])
    render(
      <Chat
        {...noQuestion}
        messages={[entry]}
        turn="idle"
        failure={null}
        notice={null}
        onSend={vi.fn()}
        cardShown
      />,
    )
    expect(screen.getByRole('button', { name: TO_CARD_PANE })).toBeInTheDocument()
  })

  test('puts an offer that waits on its lender before the part with no offer', () => {
    const entry = rollingStatus({ awaiting_offers: 1 }, { missing: ['balloon'], recommended: null })
    expect(linesOf(entry).slice(1)).toEqual([
      'הצעד הבא: לענות בכרטיס של ההצעה שמחכה לתשובת הגורם המממן, כאן בשיחה.',
      `חסרה הצעה עבור הבלון. לכשתהיה, ${HOW}`,
    ])
  })
})

test("a rolling check's replies lead from their words into the card", async () => {
  const onShowDecision = vi.fn()
  const onShowNextStep = vi.fn()
  const onShowOption = vi.fn()
  const reply = (id: string, text: string): ChatMessage => ({
    id,
    role: 'assistant',
    text,
    complete: true,
  })
  const messages = [
    reply('a1', 'בניתי תכנית של שתי הלוואות. בכרטיס מופיע מה לבקש מהגורמים המממנים.'),
    reply('a2', 'ההמלצה שלי: קרן ההשתלמות עבור החלק הרגיל וחברת מימון עבור הבלון.'),
  ]
  render(
    <Chat
      {...noQuestion}
      messages={messages}
      turn="idle"
      failure={null}
      notice={null}
      onSend={vi.fn()}
      cardPhrases={rollingCardPhrases([optionRegular.data, optionBalloon.data])}
      onShowDecision={onShowDecision}
      onShowNextStep={onShowNextStep}
      onShowOption={onShowOption}
    />,
  )
  for (const name of ['תכנית', 'ההמלצה שלי']) {
    await userEvent.click(screen.getByRole('button', { name }))
  }
  expect(onShowDecision).toHaveBeenCalledTimes(2)
  await userEvent.click(
    screen.getByRole('button', { name: 'בכרטיס מופיע מה לבקש מהגורמים המממנים' }),
  )
  expect(onShowNextStep).toHaveBeenCalledTimes(1)
  expect(onShowDecision).toHaveBeenCalledTimes(2)
  await userEvent.click(screen.getByRole('button', { name: 'קרן ההשתלמות' }))
  await userEvent.click(screen.getByRole('button', { name: 'חברת מימון' }))
  expect(onShowOption.mock.calls).toEqual([['rolling-regular'], ['rolling-balloon']])
})

test("the words 'לפתוח בדיקה חדשה' in a reply open a new check", async () => {
  const onNewCheck = vi.fn()
  const text = 'כדי לבדוק הלוואה אחרת, אפשר לפתוח בדיקה חדשה.'
  const props = { ...noQuestion, turn: 'idle' as const, failure: null, notice: null, onSend: vi.fn() }
  render(
    <Chat
      {...props}
      messages={[{ id: 'a1', role: 'assistant', text, complete: true }]}
      onNewCheck={onNewCheck}
    />,
  )

  await userEvent.click(screen.getByRole('button', { name: 'לפתוח בדיקה חדשה' }))

  expect(onNewCheck).toHaveBeenCalledOnce()
  expect(screen.getByRole('button', { name: 'לפתוח בדיקה חדשה' })).toHaveAttribute(
    'title',
    'פתיחת בדיקה חדשה',
  )
})
