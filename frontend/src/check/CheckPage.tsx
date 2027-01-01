import { useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  answerAmount,
  confirmReading,
  makeFolder,
  saveFinances,
  type MortgagePlan,
  saveTerm,
  sendMarketSample,
  sendMethodsQuestion,
  sendMessage,
  sendMortgagePlan,
  sendStatement,
  confirmStatement,
  correctStatement,
  sendOffer,
  sendPrimeAverage,
  sendRolling,
  sendRollingChat,
  sendUnanswered,
  sendOfferSample,
  sendOpening,
  sendSchedule,
  sendTaken,
  withdrawTaken,
  sendTermCeiling,
  sendTermConfirmation,
} from '../api/checks.ts'
import { ApiException, isRecord } from '../api/client.ts'
import { buildCard, buildRollingCard, recommendedOffers, type OptionCard } from './card.ts'
import { CardBoundary } from './CardBoundary.tsx'
import { CardResizer, useCardWidth } from './CardResizer.tsx'
import { Chat, revealMessage } from './Chat.tsx'
import type { AwaitingFocus } from './Chat.tsx'
import type { StatementActions } from './StatementCard.tsx'
import { FolderCard, folderCardShows } from './FolderCard.tsx'
import {
  ASK_METHODS,
  askedText,
  coveredLine,
  declinedLine,
  offerFormClosed,
  cardPhrases,
  type CardPhrase,
  ceilingFormula,
  confirmedReadingLine,
  OFFER_FORM_CLOSING_LINES,
  openingLine,
  ROLLING_CHAT_LINE,
  rollingCardPhrases,
  rollingLine,
  questionLabel,
  SCENARIO_SAMPLES,
  scheduleRequest,
  takenConfirmLine,
  takenReport,
  sendFailed,
  skipLine,
  TERM_CARD_SKIP,
  STATEMENT_UPLOAD,
  REGULAR_TYPE,
  ROLLING_TYPE,
} from './copy.ts'
import { FinancesPanel, hasFinancialDetails } from './FinancesPanel.tsx'
import { OpeningCard } from './OpeningCard.tsx'
import { termConfirmation, typedTerm } from './QuestionBubble.tsx'
import { isRefusal } from './rejection.ts'
import type { Answer } from './QuestionBubble.tsx'
import {
  RecommendationCard,
  revealDecision,
  revealNextStep,
  revealFigures,
  revealOption,
  RollingRecommendationCard,
} from './RecommendationCard.tsx'
import { revealSchedule } from './ScheduleTable.tsx'
import {
  borrowingOf,
  holdsOption,
  isArchived,
  liveQuestion,
  replyTo,
  optionsKind,
  recommendationReplyId,
  returnStatus,
  storedSince,
  ceilingAlert,
  isMortgage,
  termComparisons,
  withoutClosedOfferForms,
  withoutSupersededStatuses,
} from './events.ts'
import { currentSchedule, lenderGap, loanAskedOf, type CheckState } from './events.ts'
import { withLoan, withOffers } from '../api/kinds.ts'
import type {
  AwaitingOffer,
  CheckSummary,
  TrackCheckSummary,
  Finances,
  MarketRatesByKind,
  MessageStatus,
  MortgagePlanned,
  Reading,
  RollingAmounts,
} from '../api/types.ts'
import { formatDate } from '../money.ts'
import { isoDay } from './taken.ts'
import { isMarketSample, isMethodsQuestion, isOfferSample } from './serverSamples.ts'
import { useCheckEvents } from './useCheckEvents.ts'

/** The notice for a refused send; anything that is not an Error propagates. */
function sendFailureText(error: unknown): string {
  if (error instanceof Error) return sendFailed(error.message)
  throw error
}

function isStatus(error: unknown, status: number): boolean {
  return error instanceof ApiException && error.status === status
}

/** The line for a statement the server will not read: a file with no text, by the reason the
 * server gives, or one over the size limit. Null for any other failure. */
function statementRefusal(error: unknown): string | null {
  if (isStatus(error, 413)) return STATEMENT_UPLOAD.refused.too_large
  if (!(error instanceof ApiException) || error.status !== 422) return null
  if (!isRecord(error.detail)) return null
  const reason = error.detail.reason
  return typeof reason === 'string' && reason in STATEMENT_UPLOAD.refused
    ? STATEMENT_UPLOAD.refused[reason as keyof typeof STATEMENT_UPLOAD.refused]
    : null
}

/** Builds the card while rendering, inside the boundary, so a throw from its builder is
 * contained. */
function BuiltCard({
  state,
  onShowSchedule,
  onAskMethods,
  onTake,
  onWithdraw,
}: {
  state: CheckState
  onShowSchedule: (option: OptionCard) => void
  onAskMethods: () => void
  onTake: (option: OptionCard) => void
  onWithdraw: () => void
}) {
  const takesRequests = state.turn !== 'running' && !isArchived(state)
  const requests = {
    onShowSchedule: takesRequests ? onShowSchedule : null,
    onAskMethods: takesRequests ? onAskMethods : null,
  }
  return state.rolling === null ? (
    <RecommendationCard
      model={buildCard(state)}
      {...requests}
      onTake={takesRequests ? onTake : null}
      onWithdraw={takesRequests ? onWithdraw : null}
    />
  ) : (
    <RollingRecommendationCard model={buildRollingCard(state)} {...requests} />
  )
}

/** Whether the check has a recommendation of its kind, a loan's or a rolling check's. */
function hasRecommendation(state: CheckState): boolean {
  return state.recommendation !== null || state.rollingRecommendation !== null
}

/** The type a new check opened from this one starts on: its own, but none from a mortgage check,
 * where a person asking about another loan seldom means another folder. */
function typeOf(state: CheckState): string | null {
  if (state.folder || isMortgage(state)) return null
  return state.rolling === null ? REGULAR_TYPE : ROLLING_TYPE
}

function cardPhrasesOf(state: CheckState): CardPhrase[] {
  if (state.rolling !== null) return rollingCardPhrases(recommendedOffers(state))
  return state.recommendation === null ? [] : cardPhrases(state.recommendation)
}

function ceilingAmountOf(state: CheckState): string | null {
  return state.ceiling === null ? null : state.ceiling.amount
}

/** Whether the checks list holds the check's loan and term, or its rolling plan, as its events
 * do. */
function borrowsAsShown(listed: CheckSummary, { loan, termMonths, rolling }: CheckState): boolean {
  if (listed.kind === 'rolling') {
    const { plan } = listed
    return (
      plan.price === rolling?.price &&
      plan.own_capital === rolling.own_capital &&
      plan.sale_price === rolling.sale_price &&
      plan.months === rolling.months
    )
  }
  const held = withLoan(listed)
  return (
    rolling === null &&
    held?.loan.amount === loan?.amount &&
    (held === null ? null : held.term_months) === termMonths
  )
}

/**
 * Whether the checks list shows the check as its own events do: whether it is a mortgage folder,
 * its loan and term or its rolling plan, whether it has a recommendation, a taken loan or financial
 * details, and how many offers await their lender. They differ after a change this page did not
 * make, such as the first turn of a clone, which the page that cloned it sends, or a folder made in
 * another tab.
 */
function listedAsShown(listed: CheckSummary, finances: Finances, state: CheckState): boolean {
  if (listed.kind === 'folder') return state.folder
  const held = withOffers(listed)
  return (
    !state.folder &&
    borrowsAsShown(listed, state) &&
    (held !== null && held.recommendation !== null) === hasRecommendation(state) &&
    (listed.kind === 'loan' && listed.taken !== null) === (state.taken !== null) &&
    listed.has_finances === hasFinancialDetails(finances, ceilingAmountOf(state)) &&
    (held === null ? 0 : held.awaiting_offers.length) === state.awaiting.size
  )
}

/** Whether the account's figures are the ones the check's last save of them stored; true for a
 * check that saved none. */
function figuresAsSaved(finances: Finances, state: CheckState): boolean {
  const { net_fixed_income: income, fixed_expenses: expenses } = state.finances
  if (income === null && expenses === null) return true
  return income === finances.net_fixed_income && expenses === finances.fixed_expenses
}

interface Props {
  checkId: string
  /** The check as the checks list shows it. */
  listed: CheckSummary
  /** A mortgage folder's tracks as the checks list shows them, by their numbers; empty for any
   * other check. */
  tracks: TrackCheckSummary[]
  marketRates: MarketRatesByKind
  /** The person's finances as the account holds them, the same in each of their checks. */
  finances: Finances
  sidebar: ReactNode
  /** Which pane a narrow screen shows; wide screens show all three. */
  activePane: 'chat' | 'card' | 'side'
  /** The checks list may have changed: a turn this page started ended, or figures were saved. */
  onChecksChanged: () => void
  /** Clones this check, sends the line to the copy and opens it. */
  onClone: (line: string) => Promise<void>
  /** Opens another of the person's checks. */
  onOpenCheck: (id: string) => void
  /** The awaiting offer whose card to bring into view: the checks list's link that opened it. */
  focusAwaiting: AwaitingFocus | null
  /** The person asked for the finances line with the checks list's finances link. */
  showFinances: boolean
  /** The account holds no other check, so its opening card explains itself. */
  firstCheck: boolean
  /** Told whenever the term card starts or stops taking an answer. */
  onTermCardLive: (live: boolean) => void
  /** Told whether the check holds an option or an offer awaiting its lender: until it does, the
   * recommendation pane has nothing to show. */
  onCardReady: (ready: boolean) => void
  /** Shows the recommendation's pane, on a screen that shows one pane at a time; the reply that
   * presents a recommendation links to its table of figures. */
  onShowCard: () => void
  /** Shows the conversation's pane, on a screen that shows one pane at a time: a schedule asked
   * for from the card's table arrives there. */
  onShowChat: () => void
  /** Shows the checks list's pane, on a screen that shows one pane at a time. */
  onShowList: () => void
  /** Opens a new check that starts on this type of loan; null for no type. */
  onNewCheck: (type: string | null) => void
  /** The type this check's opening card starts on; null for none. */
  openingType: string | null
  /** The person's standing against the message cap; null on a page with no cap. */
  messages: MessageStatus | null
  /** A send was accepted or refused over the cap, so the message status may have changed. */
  onMessagesChanged: () => void
}

/** Brings the recommendation's figures into view: the fold of totals, or on a mortgage track,
 * whose card has no fold, the preferred option's card, which ends with its total. */
function revealCardFigures(state: CheckState) {
  if (!isMortgage(state)) {
    revealFigures()
    return
  }
  if (state.recommendation === null) {
    throw new Error('a reply links to a card with no recommendation')
  }
  revealOption(state.recommendation.preferred.option_id)
}

/**
 * One check: the checks list, the conversation, and the recommendation card, all fed by the
 * check's single event stream. A check nobody has written to, and not made a mortgage folder,
 * opens on its opening card alone, which stays above the conversation while the person builds a
 * rolling plan in the chat. The finances line above the conversation shows the check's
 * figures only while the person asks for it with the checks list's finances link, and never while
 * the term card takes an answer: the card holds the ceiling then, and the line's edit would change
 * it from a second place. A mortgage folder's card column holds the folder card in place of the
 * recommendation card, since each of its tracks is a check with a recommendation card of its own.
 */
/** The bank a folder's plan was priced at; null for a plan at the averages and any other check. */
function offerLender(plan: MortgagePlanned | null): string | null {
  return plan === null || plan.offer === undefined ? null : plan.offer.lender
}

export function CheckPage({
  checkId,
  listed,
  tracks,
  marketRates,
  finances,
  sidebar,
  activePane,
  onChecksChanged,
  onClone,
  onOpenCheck,
  focusAwaiting,
  showFinances,
  firstCheck,
  onTermCardLive,
  onCardReady,
  onShowCard,
  onShowChat,
  onShowList,
  onNewCheck,
  openingType,
  messages,
  onMessagesChanged,
}: Props) {
  const { state } = useCheckEvents(checkId)
  const [notice, setNotice] = useState<string | null>(null)
  // The amount the opening card gave a mortgage, which the folder's plan form opens with.
  // The turn count when this page's last accepted send started; null once that turn has ended.
  // Turns that end in a replay or that another tab started do not pass it.
  const awaitedAfter = useRef<number | null>(null)
  // Bumped on each accepted send, so the check below also runs for a turn that ended mid-POST.
  const [accepted, setAccepted] = useState(0)
  const live = liveQuestion(state)
  // What the open offer form holds, as an offer in words; the form reports it as its boxes change.
  const offerDraft = useRef<string | null>(null)
  const keepOfferDraft = useCallback((words: string | null) => {
    offerDraft.current = words
  }, [])
  // The moment the check was opened, which its quiet period is measured to.
  const [openedAt] = useState(() => new Date())
  const ceilingAmount = ceilingAmountOf(state)
  const borrowing = borrowingOf(state)
  const isFolder = listed.kind === 'folder'
  const termCardLive = live !== null && live.question.kind === 'term'

  useEffect(() => onTermCardLive(termCardLive), [termCardLive, onTermCardLive])
  // A folder holds no option of its own: its card shows its plan and tracks.
  const cardReady = isFolder
    ? folderCardShows(state.mortgagePlan, tracks)
    : holdsOption(state)
  const scenarioKind = optionsKind(state)
  useEffect(() => onCardReady(cardReady), [cardReady, onCardReady])

  useEffect(() => {
    const after = awaitedAfter.current
    if (after === null || state.turnsEnded <= after) return
    awaitedAfter.current = null
    onChecksChanged()
  }, [accepted, state.turnsEnded, onChecksChanged])

  // Tracks of the person's mortgage added while the check is open created checks the list does not
  // show yet; ones replayed from before it opened are listed already.
  const tracksAddedLive = state.messages.filter(
    (entry) =>
      entry.role === 'tracksAdded' &&
      entry.added.created.length > 0 &&
      storedSince(entry.at, openedAt),
  ).length
  const tracksListed = useRef(0)
  useEffect(() => {
    if (tracksAddedLive <= tracksListed.current) return
    tracksListed.current = tracksAddedLive
    onChecksChanged()
  }, [tracksAddedLive, onChecksChanged])

  // Terms the folder's chat changed while it is open gave its tracks new payments, which the list
  // holds; changes replayed from before it opened are listed already.
  const termsChangedLive = state.termChanges.filter((at) => storedSince(at, openedAt)).length
  const termsListed = useRef(0)
  useEffect(() => {
    if (termsChangedLive <= termsListed.current) return
    termsListed.current = termsChangedLive
    onChecksChanged()
  }, [termsChangedLive, onChecksChanged])

  // Once the stream has events and no turn runs, a list that shows the check otherwise is stale.
  // So is account data whose figures are not the ones last saved in this check, by the person
  // or the agent: asking again brings the person's figures as they stand.
  const stale =
    state.lastSeq > 0 &&
    state.turn === 'idle' &&
    !(listedAsShown(listed, finances, state) && figuresAsSaved(finances, state))
  useEffect(() => {
    if (stale) onChecksChanged()
  }, [stale, onChecksChanged])

  /** A line nothing answers: the skip of a live ceiling question or term card, or the live offer
   * form's no-offer choice or its cancel. The server stores it with no reply, and the person goes
   * on as they choose. */
  function isUnanswered(text: string): boolean {
    if (live === null) return false
    const { question } = live
    if (question.kind === 'offer') return OFFER_FORM_CLOSING_LINES.includes(text)
    if (question.kind === 'term') return text === TERM_CARD_SKIP
    if (question.kind !== undefined) return false
    return question.field === 'payment_ceiling' && text === skipLine(questionLabel(question))
  }

  /** Resolves true when the server accepted the text, or its answer was already in the
   * conversation and is shown again; a 409 means a turn is already running. */
  function send(text: string): Promise<boolean> {
    // The methods question has one fixed answer, so an answer the conversation already holds is
    // shown again in place of a second copy.
    const answered = isMethodsQuestion(text) ? replyTo(state, isMethodsQuestion) : null
    if (answered !== null) {
      revealMessage(answered)
      return Promise.resolve(true)
    }
    // The offer form needs the check's loan or its rolling plan, so before either the sentence goes
    // to the model, which asks for the loan.
    const request = isMarketSample(text)
      ? sendMarketSample
      : isMethodsQuestion(text)
        ? sendMethodsQuestion
        : isOfferSample(text) && borrowing !== null
        ? sendOfferSample
        : isUnanswered(text)
          ? sendUnanswered
          : sendMessage
    // The form's own closing lines and the sentence that opens a form leave no form to tell of.
    return request === sendUnanswered || request === sendOfferSample
      ? deliver(() => request(checkId, text))
      : deliverPastOfferForm(() => request(checkId, text))
  }

  /** The person's click on an option's total. A table of its schedule the conversation already
   * holds, still true of the option, is brought into view; otherwise the line asking for it goes
   * to the server, which answers with a new table. Either way the conversation's pane shows. */
  async function showSchedule(option: OptionCard): Promise<void> {
    const shown = currentSchedule(state, option.id)
    if (shown !== null) {
      onShowChat()
      revealSchedule(shown)
      return
    }
    const text = scheduleRequest(option.track, option.lender, option.isExample)
    if (await deliverPastOfferForm(() => sendSchedule(checkId, text, option.id))) onShowChat()
  }

  /** The person's click on an offer's link that reports it as the loan they took: the line is
   * sent as if typed, and the conversation's pane shows the loan to confirm. */
  async function reportTaken(option: OptionCard): Promise<void> {
    if (await send(takenReport(option.track, option.lender))) onShowChat()
  }

  /** The day of the loan's first payment and, when the person gave it, the day its money was
   * received, confirmed on the reported loan's card: they go with their line in one request,
   * which the server answers with no model. */
  async function confirmTaken(startedOn: string, paidOutOn: string | null): Promise<void> {
    const line = takenConfirmLine(
      formatDate(startedOn),
      startedOn <= isoDay(new Date()),
      paidOutOn === null ? null : formatDate(paidOutOn),
    )
    await deliver(() => sendTaken(checkId, line, startedOn, paidOutOn))
  }

  /** Takes back the report of a taken loan, from its card in the conversation or the loan's card.
   * It starts no turn: the stream brings the change. A check busy meanwhile (409) keeps the
   * report, as its disabled control then shows. */
  async function withdrawReport(): Promise<void> {
    try {
      await withdrawTaken(checkId)
    } catch (error) {
      if (!isStatus(error, 409)) setNotice(sendFailureText(error))
    }
  }

  /** The person's click on the card's link about the repayment methods: the question is sent as
   * if typed, and the conversation's pane shows. */
  async function askMethods(): Promise<void> {
    if (await send(ASK_METHODS)) onShowChat()
  }

  /**
   * Runs a request that starts a turn, with a send's notices and its wait for the turn's end. An
   * error `propagates` accepts is rethrown to the control that asked, with no notice. A send the
   * cap refused (429) shows no notice either: the message status, asked for again, says it.
   */
  async function deliver(
    request: () => Promise<void>,
    propagates: (error: unknown) => boolean = () => false,
  ): Promise<boolean> {
    const turnsEndedBefore = state.turnsEnded
    try {
      await request()
    } catch (error) {
      if (propagates(error)) throw error
      if (isStatus(error, 429)) onMessagesChanged()
      else if (!isStatus(error, 409)) setNotice(sendFailureText(error))
      return false
    }
    onMessagesChanged()
    setNotice(null)
    awaitedAfter.current = turnsEndedBefore
    setAccepted((count) => count + 1)
    return true
  }

  /**
   * Delivers a message that is not the open offer form's own. Such a message closes the form, so
   * once it is accepted the notice says the form closed and shows what it held, for the person to
   * copy; with no offer form open it is a plain delivery.
   */
  async function deliverPastOfferForm(request: () => Promise<void>): Promise<boolean> {
    const closesForm = live?.question.kind === 'offer'
    const held = offerDraft.current
    const sent = await deliver(request)
    if (sent && closesForm) setNotice(offerFormClosed(held))
    return sent
  }

  /**
   * A finances answer, from a bubble or the finances panel, or a confirmed term with any ceiling
   * typed beside it is saved before its line is sent; a refused save propagates to the control
   * that asked. A new ceiling alone from the term card goes with its line in one request, which
   * the server answers with a new card. An offer from the offer form goes with its line in one
   * request too, and the server saves it before the turn.
   */
  async function answer(given: Answer): Promise<boolean> {
    if ('term' in given) {
      await saveTerm(checkId, given.term, given.ceiling)
      return deliver(() => sendTermConfirmation(checkId, given.line))
    } else if ('ceiling' in given) {
      return deliver(() => sendTermCeiling(checkId, given.line, given.ceiling))
    } else if ('offer' in given) {
      return deliver(() => sendOffer(checkId, given.line, given.offer))
    } else if ('primeAverage' in given) {
      const { margin, month } = given.primeAverage
      return deliver(() => sendPrimeAverage(checkId, given.line, margin, month))
    } else if (given.update !== null) {
      await saveFinances(checkId, given.update)
      onChecksChanged()
    }
    return send(given.line)
  }

  /** Typed text that names the open term card's own term confirms it, as its button does. */
  async function sendTyped(text: string): Promise<boolean> {
    const card = live?.question.kind === 'term' ? live.question : null
    if (card === null || typedTerm(text) !== card.term_months) return send(text)
    try {
      return await answer(termConfirmation(card.term_months, null))
    } catch (error) {
      setNotice(sendFailureText(error))
      return false
    }
  }

  /** A reading confirmed on an offer's card is saved, then sent as its line; a refused save
   * propagates to the card. */
  async function confirmOfferReading(awaitingId: string, reading: Reading): Promise<void> {
    await confirmReading(checkId, awaitingId, reading.kind)
    await deliver(() => sendMessage(checkId, confirmedReadingLine(reading)))
  }

  /** The lender's answer on covering the loan amount or term asked of it, for an offer whose quote
   * does not: the offer is saved for the check or dropped, with every other track of it, then
   * sent as its line naming each track's reading; a refused answer propagates to the card. */
  async function answerOfferAmount(
    offer: AwaitingOffer,
    covers: boolean,
    readings: Reading[] | null,
  ): Promise<void> {
    const { amount, termMonths } = loanAskedOf(state, offer)
    if (amount === null) throw new Error('an offer awaits its lender on a check with no loan')
    const asked = askedText(lenderGap(offer, amount, termMonths), amount, termMonths)
    const kind = readings === null ? null : readings[0].kind
    await answerAmount(checkId, offer.awaiting_id, covers, kind)
    const line =
      readings === null
        ? declinedLine(offer.lender, asked)
        : coveredLine(offer.lender, asked, readings)
    await deliver(() => sendMessage(checkId, line))
  }

  /** The opening card's loan; resolves true when it was sent, and a refused one rejects to the
   * card. */
  function submitOpening(purpose: string | null, amount: string): Promise<boolean> {
    const text = openingLine(purpose, amount, false)
    return deliver(() => sendOpening(checkId, text, purpose, amount, false), isRefusal)
  }

  /** The opening card's rolling plan; resolves true when it was sent, and a refused one rejects to
   * the card. */
  function submitRolling(plan: RollingAmounts, purpose: string | null): Promise<boolean> {
    return deliver(
      () => sendRolling(checkId, rollingLine(plan, purpose), plan, purpose),
      isRefusal,
    )
  }

  // The person asked for the chat here, unlike in a check opened again while its plan is built.
  const [chatAsked, setChatAsked] = useState(false)

  /** The opening card's request to build a rolling plan in the chat. */
  async function startRollingChat(): Promise<boolean> {
    const sent = await deliver(() => sendRollingChat(checkId, ROLLING_CHAT_LINE))
    if (sent) setChatAsked(true)
    return sent
  }

  /** The folder's plan form; resolves true when it was sent, and a refused plan rejects to the
   * form. */
  function planMortgage(plan: MortgagePlan): Promise<boolean> {
    return deliver(() => sendMortgagePlan(checkId, plan), isRefusal)
  }

  /** The chat box's statement, a PDF: resolves true once the server accepted it for reading. A
   * file the server will not read leaves its reason under the box. */
  async function uploadStatement(file: File): Promise<boolean> {
    try {
      return await deliver(
        () => sendStatement(checkId, file),
        (error) => statementRefusal(error) !== null,
      )
    } catch (error) {
      setNotice(statementRefusal(error))
      return false
    }
  }

  // The statement card's button loads the tracks read as the folder's turn. A correction is
  // saved with no turn, and a refusal of it is the card's to say.
  const statementActions: StatementActions = {
    onConfirm: async () => {
      await deliver(() => confirmStatement(checkId))
    },
    onCorrect: (corrected) => correctStatement(checkId, corrected),
  }

  /** The opening card's mortgage: the check becomes a mortgage folder, which the checks list then
   * titles and counts as one. No turn starts, so nothing waits on one. A 409 rejects to the card;
   * any other failure shows the send's notice. */
  async function openFolder(): Promise<boolean> {
    try {
      await makeFolder(checkId)
    } catch (error) {
      if (isStatus(error, 409)) throw error
      setNotice(sendFailureText(error))
      return false
    }
    onChecksChanged()
    return true
  }

  const cardWidth = useCardWidth(isFolder)
  const fresh = listed.messages === null && !isFolder && state.messages.length === 0
  // Until the check is of some type, the card stays above the chat that builds its rolling plan.
  const rollingChat =
    state.rollingChat && borrowing === null && !state.folder && !isArchived(state)
  const hasTerm = borrowing !== null && borrowing.termMonths !== null
  // An offer may be brought before the term is confirmed, but not beside the card that asks for it,
  // which is then the one step on screen, and not once the person took a loan.
  const offersOpen = borrowing !== null && (hasTerm || !termCardLive) && state.taken === null

  return (
    <div
      className="check-page"
      data-active-pane={activePane}
      style={cardWidth.style}
    >
      <aside className="pane-side">
        {sidebar}
      </aside>
      <section className="pane-chat">
        {showFinances && !termCardLive && hasFinancialDetails(finances, ceilingAmount) && (
          <FinancesPanel
            finances={finances}
            ceiling={state.ceiling}
            readOnly={state.turn === 'running' || isArchived(state)}
            onAnswer={answer}
          />
        )}
        <div className="pane-chat-body">
          <Chat
            messages={withoutClosedOfferForms(withoutSupersededStatuses(state.messages), live)}
            liveQuestionId={live === null ? null : live.id}
            finances={finances}
            ceiling={ceilingAmount}
            ceilingFormula={
              state.ceiling === null || state.ceiling.basis === null
                ? null
                : ceilingFormula(state.ceiling.basis, state.finances)
            }
            turn={state.turn}
            steps={state.steps}
            turnStartedAt={state.turnStartedAt}
            failure={state.failure}
            notice={notice}
            messageStatus={messages}
            onSend={sendTyped}
            onAnswer={answer}
            onSkip={send}
            onOfferDraft={keepOfferDraft}
            onClone={onClone}
            onOpenCheck={onOpenCheck}
            onMortgagePlan={planMortgage}
            onUpload={isFolder && tracks.length === 0 ? uploadStatement : undefined}
            statementActions={statementActions}
            onConfirmReading={confirmOfferReading}
            onConfirmTaken={confirmTaken}
            onCorrectTaken={withdrawReport}
            onAnswerAmount={answerOfferAmount}
            loanAskedOf={(offer) => loanAskedOf(state, offer)}
            mortgage={isMortgage(state)}
            termMonths={state.rolling === null ? state.termMonths : state.rolling.months}
            plan={state.rolling ?? undefined}
            marketRates={
              isMortgage(state) ? marketRates.mortgage_market_rates : marketRates.market_rates
            }
            planAverages={marketRates.mortgage_plan_rates}
            offerLender={offerLender(state.mortgagePlan)}
            cardReplyId={recommendationReplyId(state)}
            cardPhrases={cardPhrasesOf(state)}
            onShowCard={() => {
              onShowCard()
              revealCardFigures(state)
            }}
            onShowDecision={() => {
              onShowCard()
              revealDecision()
            }}
            onShowNextStep={() => {
              onShowCard()
              revealNextStep()
            }}
            cardShown={hasRecommendation(state)}
            ceilingAlert={ceilingAlert(state)}
            returnStatus={returnStatus(state, openedAt)}
            takenStart={
              state.taken === null
                ? null
                : { offerId: state.taken.offer_id, startedOn: state.taken.started_on }
            }
            listed={withOffers(listed)}
            onShowCardPane={onShowCard}
            onShowListPane={onShowList}
            onNewCheck={() => onNewCheck(typeOf(state))}
            onShowOption={(optionId) => {
              onShowCard()
              revealOption(optionId)
            }}
            opening={
              fresh || rollingChat ? (
                <OpeningCard
                  onSubmit={submitOpening}
                  onRolling={submitRolling}
                  onRollingChat={startRollingChat}
                  rollingChat={rollingChat}
                  initialType={openingType}
                  turnRunning={state.turn === 'running'}
                  onFolder={openFolder}
                  explained={firstCheck}
                />
              ) : null
            }
            openingChat={rollingChat}
            openingChatAsked={chatAsked && state.turnsEnded > 0}
            loadedTrack={listed.kind === 'track'}
            offersOpen={offersOpen}
            // A rolling check's examples come with its plan, so none are left to ask for.
            samplesOffered={state.rolling === null && hasTerm && !holdsOption(state)}
            // A rolling check's chips are its next steps alone; a simulation is asked for in words.
            scenarioSample={
              scenarioKind === null || state.rolling !== null
                ? null
                : SCENARIO_SAMPLES[scenarioKind]
            }
            ceilingOffered={state.ceiling === null && state.taken === null}
            termChips={termComparisons(state)}
            focusAwaiting={focusAwaiting}
          />
        </div>
      </section>
      <section className="pane-card">
        <CardBoundary>
          {listed.kind === 'folder' ? (
            <FolderCard
              plan={state.mortgagePlan}
              tracks={tracks}
              totals={listed.totals}
              ceiling={state.ceiling === null ? null : state.ceiling.amount}
              termsChanged={state.termChanges.length > 0}
              onOpenTrack={onOpenCheck}
            />
          ) : (
            <BuiltCard
              state={state}
              onShowSchedule={(option) => void showSchedule(option)}
              onAskMethods={() => void askMethods()}
              onTake={(option) => void reportTaken(option)}
              onWithdraw={() => void withdrawReport()}
            />
          )}
        </CardBoundary>
      </section>
      <CardResizer width={cardWidth.width} resize={cardWidth.resize} />
    </div>
  )
}
