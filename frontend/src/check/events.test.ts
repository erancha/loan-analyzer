import { expect, test } from 'vitest'
import {
  assistantMessage,
  awaitingAvis,
  awaitingBalloonShort,
  checkArchived,
  chartShown,
  cpiChart,
  scenarioCpi5,
  refinanceRecalled,
  refinanceShown,
  refinanceThree,
  scenarioRecalled,
  scenarioShown,
  scheduleOf,
  scheduleShown,
  delta,
  ceilingSet,
  examplesRemoved,
  optionsRemoved,
  finances,
  financesUpdated,
  identifiedMax,
  loan,
  loanSet,
  optionFixed36,
  optionOfferFixed,
  optionPrime36,
  takenConfirmed,
  takenProposed,
  takenWithdrawn,
  offerAwaiting,
  offerIdentified,
  avisReading,
  offerSettled,
  offerDropped,
  awaitingMaxShort,
  graceDropped,
  offerUnrecognized,
  questionAsked,
  statusShown,
  statusPrime,
  recommendationPrime,
  exampleBalloon,
  exampleRegular,
  optionBalloon,
  optionRegular,
  optionRegularDearer,
  rollingPlan,
  rollingRecommended,
  rollingSet,
  turnFailed,
  termSet,
  mortgageFolder,
  trackLoaded,
  tracksAdded,
  turnStatus,
  userMessage,
  withSeq,
} from '../test/fixtures.ts'
import type { CheckEvent } from '../api/types.ts'
import { buildRollingCard, recommendedOffers } from './card.ts'
import {
  currentSchedule,
  holdsOption,
  initialState,
  isArchived,
  liveQuestion,
  lenderGap,
  recommendationReplyId,
  ceilingAlert,
  reduce,
  returnStatus,
  termComparisons,
  withoutSupersededStatuses,
} from './events.ts'

const play = (events: CheckEvent[]) => events.reduce(reduce, initialState)

test('replay builds the conversation in order', () => {
  const state = play([
    userMessage(1, 'שלום'),
    assistantMessage(2, 'a1', 'היי'),
    userMessage(3, 'עוד שאלה'),
  ])
  expect(state.messages).toEqual([
    { id: 'u-1', role: 'user', text: 'שלום', complete: true },
    { id: 'a1', role: 'assistant', text: 'היי', complete: true },
    { id: 'u-3', role: 'user', text: 'עוד שאלה', complete: true },
  ])
  expect(state.lastSeq).toBe(3)
})

test('delta then complete: one message, text replaced, complete flips', () => {
  const streaming = play([delta('a1', 'ה'), delta('a1', 'היי')])
  expect(streaming.messages).toEqual([
    { id: 'a1', role: 'assistant', text: 'היי', complete: false },
  ])
  const done = reduce(streaming, assistantMessage(5, 'a1', 'היי שם'))
  expect(done.messages).toEqual([{ id: 'a1', role: 'assistant', text: 'היי שם', complete: true }])
})

test('a retracted draft leaves the conversation', () => {
  const retracted: CheckEvent = { type: 'message.retracted', data: { message_id: 'a1' }, seq: null }
  expect(play([delta('a1', 'ההפרש'), retracted]).messages).toEqual([])
})

test('delta after complete is ignored', () => {
  const state = play([assistantMessage(1, 'a1', 'סופי'), delta('a1', 'ס')])
  expect(state.messages).toEqual([{ id: 'a1', role: 'assistant', text: 'סופי', complete: true }])
})

test('a duplicate seq is ignored', () => {
  const once = play([userMessage(1, 'שלום')])
  const twice = reduce(once, userMessage(1, 'שלום'))
  expect(twice).toBe(once)
  expect(play([userMessage(2, 'x'), userMessage(1, 'y')]).messages).toHaveLength(1)
})

test('option.saved twice for one id keeps the latest and its place', () => {
  const resaved = withSeq({ ...optionPrime36, data: { ...optionPrime36.data, lender: 'עדכון' } }, 9)
  const state = play([optionPrime36, optionFixed36, resaved])
  expect([...state.options.keys()]).toEqual(['prime-36', 'fixed-36'])
  expect(state.options.get('prime-36')?.lender).toBe('עדכון')
})

test('options saved after the recommendation are listed separately', () => {
  const state = play([optionPrime36, optionFixed36, recommendationPrime, optionOfferFixed])
  expect(state.recommendation).toBe(recommendationPrime.data)
  expect(state.optionsSinceRecommendation).toEqual(['offer-hapoalim'])
  const resaved = reduce(state, withSeq(optionPrime36, 20))
  expect(resaved.optionsSinceRecommendation).toEqual(['offer-hapoalim'])
})

test('a new recommendation clears optionsSinceRecommendation', () => {
  const state = play([
    optionPrime36,
    recommendationPrime,
    optionOfferFixed,
    withSeq(recommendationPrime, 20),
  ])
  expect(state.optionsSinceRecommendation).toEqual([])
})

test('a recommendation above its ceiling by less than shows in whole shekels is not alerted', () => {
  // The preferred option's payment is 904.08.
  const checkedAt = (payment_ceiling: string): CheckEvent => ({
    ...recommendationPrime,
    seq: 2,
    data: { ...recommendationPrime.data, payment_ceiling },
  })
  expect(ceilingAlert(play([userMessage(1, '904'), checkedAt('904')]))).toBeNull()
  expect(ceilingAlert(play([userMessage(1, '903'), checkedAt('903')]))).toMatchObject({
    text: 'מעל התקרה שלך: 904 ₪ מול 903 ₪',
  })
})

test('a recommendation above its ceiling is alerted under the entry before it', () => {
  const above: CheckEvent = {
    ...recommendationPrime,
    seq: 2,
    data: { ...recommendationPrime.data, payment_ceiling: '900' },
  }
  const state = play([userMessage(1, '900'), above, assistantMessage(3, 'm1', 'ההמלצה שלי')])
  expect(ceilingAlert(state)).toEqual({ text: 'מעל התקרה שלך: 904 ₪ מול 900 ₪', afterId: 'u-1' })
  expect(ceilingAlert(play([userMessage(1, 'שלום'), withSeq(recommendationPrime, 2)]))).toBeNull()
})

test('the reply that presents a recommendation is the first one after it, in its turn', () => {
  const presented: CheckEvent[] = [
    userMessage(1, 'אפשר לראות דוגמאות?'),
    turnStatus(2, 'running'),
    withSeq(optionPrime36, 3),
    withSeq(recommendationPrime, 4),
  ]
  expect(recommendationReplyId(play(presented))).toBeNull()
  const draft: CheckEvent = {
    type: 'message.delta',
    data: { message_id: 'm1', text: 'ההמ' },
    seq: null,
  }
  expect(recommendationReplyId(play([...presented, draft]))).toBeNull()

  const replied = [...presented, assistantMessage(5, 'm1', 'ההמלצה שלי'), turnStatus(6, 'idle')]
  expect(recommendationReplyId(play(replied))).toBe('m1')
  const later = [
    ...replied,
    userMessage(7, 'מהי ריבית הפריים?'),
    turnStatus(8, 'running'),
    assistantMessage(9, 'm2', 'ריבית הפריים היא 4.75%'),
  ]
  expect(recommendationReplyId(play(later))).toBe('m1')
})

test('a status the agent showed holds the check as it stood, where it was shown', () => {
  const state = play([
    loanSet,
    withSeq(termSet, 4),
    withSeq(optionPrime36, 5),
    withSeq(recommendationPrime, 6),
    userMessage(7, 'מה עכשיו?'),
    statusShown(8),
    withSeq(termSet, 9),
  ])
  expect(state.messages.at(-1)).toEqual({ id: 's-8', role: 'status', status: statusPrime })
})

test('a status asked for again in a row replaces the one before it', () => {
  const twice = play([
    withSeq(loanSet, 1),
    userMessage(2, 'מה עכשיו?'),
    statusShown(3),
    userMessage(4, 'מה עכשיו?'),
    statusShown(5),
  ])
  expect(withoutSupersededStatuses(twice.messages).map((entry) => entry.id)).toEqual([
    'u-2',
    'u-4',
    's-5',
  ])

  const apart = play([
    withSeq(loanSet, 1),
    userMessage(2, 'מה עכשיו?'),
    statusShown(3),
    userMessage(4, 'מהי ריבית הפריים?'),
    assistantMessage(5, 'm1', 'ריבית הפריים היא 4.75%'),
    userMessage(6, 'מה עכשיו?'),
    statusShown(7),
  ])
  expect(withoutSupersededStatuses(apart.messages).map((entry) => entry.id)).toEqual([
    'u-2',
    's-3',
    'u-4',
    'm1',
    'u-6',
    's-7',
  ])
})

const at = (event: CheckEvent, time: string) => ({ ...event, at: time }) as CheckEvent
const QUIET_CHECK: CheckEvent[] = [
  at(loanSet, '2026-12-01T08:00:00Z'),
  at(withSeq(termSet, 4), '2026-12-01T08:01:00Z'),
  at(withSeq(optionPrime36, 5), '2026-12-01T08:02:00Z'),
  at(withSeq(recommendationPrime, 6), '2026-12-01T08:02:01Z'),
  at(turnStatus(7, 'idle'), '2026-12-01T08:02:30Z'),
]

test('a check opened after a quiet period shows its status as it stands', () => {
  const state = play(QUIET_CHECK)
  expect(returnStatus(state, new Date('2026-12-01T20:00:00Z'))).toEqual({
    status: statusPrime,
    at: '2026-12-01T20:00:00.000Z',
    afterId: null,
  })
})

test('a check with a real offer, quiet for a day, asks on return whether the loan was taken', () => {
  const offered = [
    ...QUIET_CHECK,
    at(withSeq(optionOfferFixed, 8), '2026-12-01T08:03:00Z'),
    at(turnStatus(9, 'idle'), '2026-12-01T08:03:30Z'),
  ]
  const nextDay = new Date('2026-12-02T08:03:30Z')
  expect(returnStatus(play(offered), nextDay)?.takenAsk).toEqual({ lender: 'בנק הפועלים' })

  const sameDay = new Date('2026-12-02T08:03:29Z')
  expect(returnStatus(play(offered), sameDay)).not.toHaveProperty('takenAsk')
  expect(returnStatus(play(QUIET_CHECK), nextDay)).not.toHaveProperty('takenAsk')

  const reported = [...offered, at(takenProposed(10, false), '2026-12-01T08:04:00Z')]
  const later = new Date('2026-12-03T09:00:00Z')
  expect(returnStatus(play(reported), later)).not.toHaveProperty('takenAsk')
  const confirmedAt = '2026-12-01T08:05:00Z'
  const confirmed = [...reported, at(takenConfirmed(11, '2026-12-01', false), confirmedAt)]
  expect(returnStatus(play(confirmed), later)).not.toHaveProperty('takenAsk')
})

test('the status of a return stays where the conversation resumed, for that visit', () => {
  const quiet = [...QUIET_CHECK, at(assistantMessage(8, 'm1', 'ההמלצה שלי'), '2026-12-01T08:02:40Z')]
  const openedAt = new Date('2026-12-01T20:00:00Z')
  const resumed = play([
    ...quiet,
    at(userMessage(9, 'אין לי עדיין הצעה'), '2026-12-01T20:00:30Z'),
    at(withSeq(termSet, 10), '2026-12-01T20:00:31Z'),
  ])
  expect(returnStatus(resumed, openedAt)).toEqual({
    status: statusPrime,
    at: openedAt.toISOString(),
    afterId: 'm1',
  })

  expect(returnStatus(resumed, new Date('2026-12-01T21:00:00Z'))).toBeNull()
})

test('a status holds the ceiling, and whether a term card still takes an answer', () => {
  const later = new Date('2026-12-01T20:00:00Z')
  const asked = [
    at(loanSet, '2026-12-01T08:00:00Z'),
    at(questionAsked(4, { kind: 'term', term_months: 60, first_payment: '910.00' }), '2026-12-01T08:01:00Z'),
    at(turnStatus(5, 'idle'), '2026-12-01T08:01:30Z'),
  ]
  expect(returnStatus(play(asked), later)?.status).toMatchObject({
    term_months: null,
    payment_ceiling: null,
    term_card_open: true,
  })

  const putAside = [...asked, at(userMessage(6, 'אקבע החזר חודשי מרבי בהמשך.'), '2026-12-01T08:02:00Z')]
  expect(returnStatus(play(putAside), later)?.status).toMatchObject({
    payment_ceiling: null,
    term_card_open: false,
  })

  const withCeiling = [...putAside, at(withSeq(ceilingSet, 7), '2026-12-01T08:03:00Z')]
  expect(returnStatus(play(withCeiling), later)?.status).toMatchObject({
    payment_ceiling: '1900',
    term_card_open: false,
  })
})

test('no status on return while the check is fresh, running, archived or ends on a status', () => {
  const later = new Date('2026-12-01T20:00:00Z')
  expect(returnStatus(play(QUIET_CHECK), new Date('2026-12-01T09:00:00Z'))).toBeNull()
  expect(returnStatus(play([...QUIET_CHECK, turnStatus(8, 'running')]), later)).toBeNull()
  expect(returnStatus(play([...QUIET_CHECK, statusShown(8)]), later)).toBeNull()
  expect(returnStatus(play([...QUIET_CHECK, checkArchived(8)]), later)).toBeNull()
  expect(returnStatus(initialState, later)).toBeNull()
})

test('a recommendation whose turn ended with no reply has no presenting reply', () => {
  const state = play([
    userMessage(1, 'אפשר לראות דוגמאות?'),
    turnStatus(2, 'running'),
    withSeq(optionPrime36, 3),
    withSeq(recommendationPrime, 4),
    turnStatus(5, 'idle'),
    userMessage(6, 'מהי ריבית הפריים?'),
    assistantMessage(7, 'm2', 'ריבית הפריים היא 4.75%'),
  ])
  expect(recommendationReplyId(state)).toBeNull()
})

test('a removed recommendation has no presenting reply', () => {
  const state = play([
    withSeq(optionPrime36, 1),
    withSeq(recommendationPrime, 2),
    assistantMessage(3, 'm1', 'ההמלצה שלי'),
    examplesRemoved(4, ['prime-36'], true),
  ])
  expect(recommendationReplyId(state)).toBeNull()
})

test('a real offer removes the examples and the recommendation that named one', () => {
  const state = play([
    optionPrime36,
    optionFixed36,
    recommendationPrime,
    optionOfferFixed,
    examplesRemoved(20, ['prime-36', 'fixed-36'], true),
  ])
  expect([...state.options.keys()]).toEqual(['offer-hapoalim'])
  expect(state.recommendation).toBeNull()
  expect(state.optionsSinceRecommendation).toEqual(['offer-hapoalim'])
})

test('a new loan amount removes the options and the recommendation of another amount', () => {
  const state = play([
    optionPrime36,
    recommendationPrime,
    optionsRemoved(20, ['prime-36'], true),
  ])
  expect([...state.options.keys()]).toEqual([])
  expect(state.recommendation).toBeNull()
})

test('a turn keeps its steps, each with the tools it chose, until a turn starts or ends', () => {
  const step = (number: number, tools: string[]): CheckEvent => ({
    type: 'turn.step',
    data: { step: number, tools },
    seq: null,
  })
  const running = play([
    turnStatus(1, 'running'),
    step(1, []),
    step(1, ['set_loan']),
    step(2, []),
  ])
  expect(running.steps).toEqual([
    { step: 1, tools: ['set_loan'] },
    { step: 2, tools: [] },
  ])
  expect(running.lastSeq).toBe(1)
  expect(reduce(running, turnStatus(2, 'idle')).steps).toEqual([])
  const timed = reduce(initialState, { ...turnStatus(1, 'running'), at: '2026-11-22T09:52:31Z' })
  expect(timed.turnStartedAt).toBe('2026-11-22T09:52:31Z')
  expect(reduce(timed, turnStatus(2, 'idle')).turnStartedAt).toBeNull()
  expect(reduce(running, turnStatus(2, 'running')).steps).toEqual([])
})

test('removing examples keeps a recommendation that names none of them', () => {
  const state = play([optionPrime36, recommendationPrime, examplesRemoved(20, ['fixed-36'], false)])
  expect(state.recommendation).toBe(recommendationPrime.data)
})

test('status follows the last turn.status; turn.failed sets failure; message.user clears it', () => {
  const running = play([userMessage(1, 'שלום'), turnStatus(2, 'running')])
  expect(running.turn).toBe('running')
  const failed = reduce(reduce(running, turnFailed(3, 'boom')), turnStatus(4, 'idle'))
  expect(failed.turn).toBe('idle')
  expect(failed.failure).toBe('boom')
  expect(reduce(failed, userMessage(5, 'שוב')).failure).toBeNull()
})

test('a turn end is counted only when a running turn goes idle', () => {
  const state = play([
    turnStatus(1, 'idle'),
    turnStatus(2, 'running'),
    turnStatus(3, 'idle'),
    turnStatus(4, 'idle'),
    turnStatus(5, 'running'),
    turnStatus(6, 'idle'),
  ])
  expect(initialState.turnsEnded).toBe(0)
  expect(state.turnsEnded).toBe(2)
})

test('a turn that goes idle drops its half-written reply, as a reload would', () => {
  const state = play([
    userMessage(1, 'חשב'),
    turnStatus(2, 'running'),
    withSeq(loanSet, 3),
    delta('a1', 'חצי תשו'),
    turnFailed(4, 'boom'),
    turnStatus(5, 'idle'),
  ])
  expect(state.messages).toEqual([{ id: 'u-1', role: 'user', text: 'חשב', complete: true }])
})

test('a question becomes an entry and is live once the turn is idle', () => {
  const state = play([
    userMessage(1, 'מכונית'),
    turnStatus(2, 'running'),
    questionAsked(3, { field: 'net_fixed_income', text: null, choices: null }, 'קודם ההכנסה'),
    turnStatus(4, 'idle'),
  ])
  expect(state.messages.at(-1)).toMatchObject({ id: 'q-3', role: 'question', answered: false })
  expect(liveQuestion(state)?.id).toBe('q-3')
})

test('status and finances events after a question do not close it; a user message does', () => {
  const asked = questionAsked(3, { field: 'amount', text: null, choices: null })
  const open = play([
    userMessage(1, 'x'),
    turnStatus(2, 'running'),
    asked,
    withSeq(financesUpdated, 4),
    turnStatus(5, 'idle'),
  ])
  expect(liveQuestion(open)?.id).toBe('q-3')
  const closed = reduce(open, userMessage(6, 'כמה צריך ללוות? 12,000 ₪'))
  expect(closed.messages.find((m) => m.id === 'q-3')).toMatchObject({ answered: true })
  expect(liveQuestion(closed)).toBeNull()
})

test('a chart becomes an entry where it was shown and survives its turn ending', () => {
  const state = play([
    userMessage(1, 'מה המדד?'),
    turnStatus(2, 'running'),
    chartShown(3),
    delta('a1', 'הנה'),
    turnStatus(4, 'idle'),
  ])
  expect(state.messages).toEqual([
    { id: 'u-1', role: 'user', text: 'מה המדד?', complete: true },
    { id: 'c-3', role: 'chart', chart: cpiChart },
  ])
})

test('a scenario table becomes an entry where it was shown', () => {
  const state = play([userMessage(1, 'ואם המדד יעלה 5%?'), scenarioShown(2)])
  expect(state.messages.at(-1)).toEqual({ id: 's-2', role: 'scenario', scenario: scenarioCpi5 })
})

test('a schedule becomes an entry after the line that asked for it, once per stored event', () => {
  const asked = userMessage(1, 'אפשר לראות את לוח הסילוקין?')
  const state = play([asked, scheduleShown(2), asked, scheduleShown(2)])
  expect(state.messages).toEqual([
    { id: 'u-1', role: 'user', text: 'אפשר לראות את לוח הסילוקין?', complete: true },
    { id: 'l-2', role: 'schedule', schedule: scheduleOf() },
  ])
})

test('a scenario asked for again becomes a link to its latest table', () => {
  const state = play([scenarioShown(2), scenarioShown(4), scenarioRecalled(6)])
  expect(state.messages.at(-1)).toEqual({ id: 'sl-6', role: 'scenario-link', tableId: 's-4' })
})

test("a folder's refinancing comparison becomes a table entry where it was shown", () => {
  const state = play([userMessage(1, 'כן'), refinanceShown(2)])
  expect(state.messages.at(-1)).toEqual({ id: 'r-2', role: 'refinance', refinance: refinanceThree })
})

test('a refinancing comparison asked for again becomes a link to the latest table', () => {
  const state = play([refinanceShown(2), refinanceShown(4), refinanceRecalled(6)])
  expect(state.messages.at(-1)).toEqual({ id: 'rl-6', role: 'refinance-link', tableId: 'r-4' })
})

test('a question is not live while a turn runs', () => {
  const state = play([
    userMessage(1, 'x'),
    turnStatus(2, 'running'),
    questionAsked(3, { field: null, text: 'מה המטרה?', choices: ['רכב', 'דירה'] }),
    turnStatus(4, 'running'),
  ])
  expect(liveQuestion(state)).toBeNull()
})


test('the loan, term and ceiling events set the check\'s figures', () => {
  const state = play([
    userMessage(1, 'רכב ב-29,000'),
    turnStatus(2, 'running'),
    withSeq(loanSet, 3),
    withSeq(termSet, 4),
    withSeq(ceilingSet, 5),
    turnStatus(6, 'idle'),
  ])
  expect(state.loan).toBe(loan)
  expect(state.termMonths).toBe(36)
  expect(state.ceiling).toEqual({ amount: '1900', source: 'stated', basis: null })
})

test('a finances save that derives the ceiling keeps the caps behind it', () => {
  const basis = {
    income_percent: '30.00',
    ceiling_by_income_share: '3000.00',
    disposable_percent: '50.00',
    ceiling_by_disposable_income: '1900.00',
  }
  const derived = { ...financesUpdated, data: { ...financesUpdated.data, ceiling_basis: basis } }
  const state = play([withSeq(derived, 1)])
  expect(state.ceiling).toEqual({ amount: '1900', source: 'finances', basis })
})

test('a finances save sets the figures and the ceiling that follows from them', () => {
  const state = play([withSeq(financesUpdated, 1)])
  expect(state.finances).toBe(finances)
  expect(state.ceiling).toEqual({ amount: '1900', source: 'finances', basis: null })
})

test('an archive closes the conversation with its note', () => {
  const archived = checkArchived(2)
  const state = play([userMessage(1, 'טעיתי'), archived])
  expect(state.messages.at(-1)).toEqual({ id: 'x-2', role: 'archived', archive: archived.data })
  expect(isArchived(state)).toBe(true)
  expect(isArchived(play([userMessage(1, 'שלום')]))).toBe(false)
})

test('a restore reopens the conversation and drops the closing note', () => {
  const state = play([
    userMessage(1, 'שלום'),
    checkArchived(2),
    { type: 'check.restored', data: {}, seq: 3 },
  ])
  expect(isArchived(state)).toBe(false)
  expect(state.messages).toHaveLength(1)
})

test('a clone hands the conversation over with a note naming the copy, which closes a question', () => {
  const state = play([
    questionAsked(1, { field: null, text: null, choices: null, offer_clone: true }),
    { type: 'check.cloned', data: { clone_id: 'copy' }, seq: 2 },
  ])
  expect(state.messages.at(-1)).toEqual({ id: 'c-2', role: 'cloned', cloneId: 'copy' })
  expect(liveQuestion(state)).toBeNull()
})

test('added mortgage tracks become one entry of the checks created and tracks skipped', () => {
  const added = tracksAdded(5)
  const state = play([userMessage(4, 'המסלולים שלי'), added])
  expect(state.messages.at(-1)).toEqual({
    id: 'ta-5',
    role: 'tracksAdded',
    added: added.data,
    at: added.at,
  })
})

test("a loaded track's opening becomes an entry of its own", () => {
  const state = play([trackLoaded])
  expect(state.messages).toEqual([
    { id: 'tl-1', role: 'trackLoaded', track: trackLoaded.data, at: trackLoaded.at },
  ])
})

test("a folder's mark becomes the note that opens its conversation", () => {
  const state = play([mortgageFolder])
  expect(state.messages).toEqual([{ id: 'mf-1', role: 'folder', at: mortgageFolder.at }])
  expect(state.folder).toBe(true)
  expect(play([]).folder).toBe(false)
})

test('a stored track event without its time fails loudly', () => {
  expect(() => play([{ ...trackLoaded, at: undefined }])).toThrow('track.loaded')
  expect(() => play([{ ...tracksAdded(5), at: undefined }])).toThrow('mortgage_tracks.added')
  expect(() => play([{ ...mortgageFolder, at: undefined }])).toThrow('mortgage.folder')
})

test('messages and questions keep the time of their stored event; a streaming reply has none', () => {
  const at = '2026-11-14T09:30:05+00:00'
  const state = play([
    { ...userMessage(1, 'שלום'), at },
    { ...assistantMessage(2, 'a1', 'היי'), at },
    { ...questionAsked(3, { field: 'amount', text: null, choices: null }), at },
    delta('a2', 'ע'),
  ])
  expect(state.messages.map((entry) => ('at' in entry ? entry.at : 'none'))).toEqual([
    at,
    at,
    at,
    undefined,
  ])
})

test('an awaiting offer becomes a card entry and is counted as awaiting', () => {
  const at = '2026-11-16T09:30:05+00:00'
  const state = play([userMessage(1, '969 שח קבוע'), { ...offerAwaiting(2, awaitingAvis), at }])
  expect(state.messages.at(-1)).toEqual({
    id: 'r-a-1',
    role: 'readings',
    offer: awaitingAvis,
    settled: null,
    dropped: null,
    tracks: [],
    tracksSettled: [],
    retired: false,
    at,
  })
  expect([...state.awaiting.values()]).toEqual([awaitingAvis])
})

test('the same offer emitted again replaces its card where it stands', () => {
  const likely = { ...awaitingAvis, likely: 'fixed_unlinked' as const }
  const state = play([
    offerAwaiting(1, awaitingAvis),
    userMessage(2, 'וגם 60 חודשים'),
    offerAwaiting(3, likely),
  ])
  expect(state.messages.map((entry) => entry.id)).toEqual(['r-a-1', 'u-2'])
  expect(state.messages[0]).toMatchObject({ role: 'readings', offer: { likely: 'fixed_unlinked' } })
  expect([...state.awaiting.values()]).toEqual([likely])
})

test('an answered offer that waits again gets a new card; the answered one stays as history', () => {
  const reading = avisReading('fixed_unlinked')
  const state = play([
    offerAwaiting(1, awaitingAvis),
    offerSettled(2, 'a-1', reading),
    userMessage(3, 'אישור: 54 חודשים'),
    offerAwaiting(4, awaitingAvis),
  ])
  expect(state.messages.map((entry) => entry.id)).toEqual(['r-a-1-4', 'u-3', 'r-a-1'])
  expect(state.messages[0]).toMatchObject({ settled: reading, retired: true })
  expect(state.messages[2]).toMatchObject({ settled: null, retired: false })
  expect([...state.awaiting.values()]).toEqual([awaitingAvis])

  const answered = play([
    offerAwaiting(1, awaitingAvis),
    offerSettled(2, 'a-1', reading),
    offerAwaiting(4, awaitingAvis),
    offerSettled(5, 'a-1', avisReading('prime_margin')),
  ])
  expect(answered.messages[0]).toMatchObject({ settled: reading })
  expect(answered.messages[1]).toMatchObject({ settled: avisReading('prime_margin') })
})

test('a settled offer marks its card and leaves the awaiting offers', () => {
  const other = { ...awaitingAvis, awaiting_id: 'a-2' }
  const state = play([
    offerAwaiting(1, awaitingAvis),
    offerAwaiting(2, other),
    offerSettled(3, 'a-1', avisReading('prime_margin')),
  ])
  expect(state.messages[0]).toMatchObject({ id: 'r-a-1', settled: avisReading('prime_margin') })
  expect(state.messages[1]).toMatchObject({ id: 'r-a-2', settled: null })
  expect([...state.awaiting.keys()]).toEqual(['a-2'])
})

test('a dropped offer marks its card and leaves the awaiting offers', () => {
  const state = play([
    offerAwaiting(1, awaitingMaxShort),
    offerDropped(2, awaitingMaxShort, '45000'),
  ])
  expect(state.messages[0]).toMatchObject({
    id: 'r-a-max',
    settled: null,
    dropped: { lender: 'מקס', quoted_amount: '20000', loan_amount: '45000' },
  })
  expect(state.awaiting.size).toBe(0)
})

test("the tracks of one lender's offer share a card, which one answer settles", () => {
  const fixed = { ...awaitingMaxShort, awaiting_id: 'a-max-2' }
  const reading = awaitingMaxShort.readings[0]
  const waiting = play([offerAwaiting(1, awaitingMaxShort), offerAwaiting(2, fixed)])
  expect(waiting.messages).toHaveLength(1)
  expect(waiting.messages[0]).toMatchObject({ id: 'r-a-max', tracks: [fixed] })
  expect(waiting.awaiting.size).toBe(2)

  const settled = play([
    offerAwaiting(1, awaitingMaxShort),
    offerAwaiting(2, fixed),
    offerSettled(3, 'a-max', reading),
    offerSettled(4, 'a-max-2', reading),
  ])
  expect(settled.messages[0]).toMatchObject({ settled: reading, tracksSettled: [reading] })
  expect(settled.awaiting.size).toBe(0)
})

test('an offer dropped with no card is a broken stream', () => {
  expect(() => play([offerDropped(1, awaitingMaxShort, '45000')])).toThrow(
    'offer.dropped for a-max, which no offer.awaiting showed',
  )
})

const GRACE_DROP = graceDropped(3, awaitingMaxShort, 24, 12)

test('a saved offer dropped for its grace period gets a card at the end', () => {
  const state = play([userMessage(1, 'א'), GRACE_DROP])
  expect(state.messages).toHaveLength(2)
  expect(state.messages[1]).toMatchObject({ id: 'd-3', role: 'dropped', dropped: GRACE_DROP.data })
})

test('a waiting offer dropped for its grace period says so on its own card', () => {
  const state = play([offerAwaiting(1, awaitingMaxShort), GRACE_DROP])
  expect(state.messages).toHaveLength(1)
  expect(state.messages[0]).toMatchObject({ id: 'r-a-max', dropped: GRACE_DROP.data })
  expect(state.awaiting.size).toBe(0)
})

test('an offer dropped after its answered card keeps that card as history', () => {
  const reading = awaitingMaxShort.readings[0]
  const state = play([
    offerAwaiting(1, awaitingMaxShort),
    offerSettled(2, 'a-max', reading),
    GRACE_DROP,
  ])
  expect(state.messages[0]).toMatchObject({ id: 'r-a-max', settled: reading, dropped: null })
  expect(state.messages[1]).toMatchObject({ id: 'd-3', dropped: GRACE_DROP.data })
})

test('a track dropped for its grace period leaves its card to the tracks still waiting', () => {
  const other = { ...awaitingMaxShort, awaiting_id: 'a-max-2' }
  const waiting = [offerAwaiting(1, awaitingMaxShort), offerAwaiting(2, other)]

  const first = play([...waiting, GRACE_DROP])
  expect(first.messages[0]).toMatchObject({
    id: 'r-a-max-2',
    offer: other,
    tracks: [],
    dropped: null,
  })
  expect(first.messages[1]).toMatchObject({ id: 'd-3', dropped: GRACE_DROP.data })
  expect([...first.awaiting.keys()]).toEqual(['a-max-2'])

  const second = play([...waiting, graceDropped(3, other, 24, 12)])
  expect(second.messages[0]).toMatchObject({ id: 'r-a-max', offer: awaitingMaxShort, tracks: [] })
  expect(second.messages[1]).toMatchObject({ id: 'd-3', role: 'dropped' })
  expect([...second.awaiting.keys()]).toEqual(['a-max'])
})

test('the tracks of a shared card that leave together state the reason once', () => {
  const at = '2026-12-01T10:00:00Z'
  const back = '2026-12-01T18:00:00Z'
  const other = { ...awaitingMaxShort, awaiting_id: 'a-max-2' }
  const state = play([
    { ...loanSet, seq: 1, at },
    { ...userMessage(2, 'א'), at },
    { ...offerAwaiting(3, awaitingMaxShort), at },
    { ...offerAwaiting(4, other), at },
    { type: 'term.set', data: { term_months: 12 }, seq: 5, at: back },
    { ...graceDropped(6, awaitingMaxShort, 24, 12), at: back },
    { ...graceDropped(7, other, 24, 12), at: back },
  ])
  expect(state.messages.map((entry) => entry.id)).toEqual(['u-2', 'd-6'])
  expect(state.awaiting.size).toBe(0)
  // The status of the return stays above the reason, with the waiting card gone from before it.
  expect(returnStatus(state, new Date(back))?.afterId).toBe('u-2')
})

test("the tracks of one offer dropped for the same grace period share a card", () => {
  const other = { ...awaitingMaxShort, awaiting_id: 'a-max-2' }
  const state = play([GRACE_DROP, graceDropped(4, other, 24, 12)])
  expect(state.messages.map((entry) => entry.id)).toEqual(['d-3'])
  const apart = play([GRACE_DROP, graceDropped(4, other, 18, 12)])
  expect(apart.messages.map((entry) => entry.id)).toEqual(['d-3', 'd-4'])
})

test('an offer quoted for less than the loan awaits the amount', () => {
  expect(lenderGap(awaitingMaxShort, '45000', null).amount).toBe(true)
  expect(lenderGap(awaitingMaxShort, '20000', null).amount).toBe(false)
  expect(lenderGap(awaitingMaxShort, '15000', null).amount).toBe(false)
})

test('an offer quoted for a term that does not reach the check awaits the term', () => {
  // awaitingMaxShort was quoted over 24 months.
  expect(lenderGap(awaitingMaxShort, '20000', null).term).toBe(false)
  expect(lenderGap(awaitingMaxShort, '20000', 24).term).toBe(false)
  expect(lenderGap(awaitingMaxShort, '20000', 54).term).toBe(true)
  expect(lenderGap(awaitingMaxShort, '20000', 12).term).toBe(true)
  const open = { ...awaitingMaxShort, max_term_months: 60 }
  expect(lenderGap(open, '20000', 54).term).toBe(false)
  expect(lenderGap(open, '20000', 72).term).toBe(true)
})

test('identified and unrecognized offers are entries of their own', () => {
  const state = play([offerIdentified(1, identifiedMax), offerUnrecognized(2, 'מקס')])
  expect(state.messages).toEqual([
    { id: 'i-1', role: 'identified', offer: identifiedMax },
    { id: 'n-2', role: 'unrecognized', lender: 'מקס' },
  ])
  expect(state.awaiting.size).toBe(0)
})

test('a message after a card leaves it unanswered and unsettled', () => {
  const state = play([
    questionAsked(1, { field: 'amount', text: null, choices: null }),
    offerAwaiting(2, awaitingAvis),
    userMessage(3, 'עוד הצעה'),
  ])
  expect(state.messages[1]).toMatchObject({ role: 'readings', settled: null })
  expect(state.awaiting.has('a-1')).toBe(true)
})

test('holdsOption is true for an example, a saved offer or an awaiting one', () => {
  expect(holdsOption(play([]))).toBe(false)
  expect(holdsOption(play([optionPrime36]))).toBe(true)
  expect(holdsOption(play([optionOfferFixed]))).toBe(true)
  expect(holdsOption(play([offerAwaiting(9, awaitingAvis)]))).toBe(true)
})

/** A recommendation of the offer, as presented with its data. */
function recommending(offer: typeof optionOfferFixed): CheckEvent {
  return {
    ...withSeq(recommendationPrime, 20),
    data: { ...recommendationPrime.data, preferred: offer.data },
  }
}

test('the terms chips wait for a recommendation and follow its option', () => {
  expect(termComparisons(play([optionPrime36]))).toEqual({ shorter: false, longer: false })
  expect(termComparisons(play([optionPrime36, recommendationPrime]))).toEqual({
    shorter: true,
    longer: true,
  })
})

test('an offer whose lender fixed its term offers no terms chip', () => {
  const state = play([optionOfferFixed, recommending(optionOfferFixed)])
  expect(termComparisons(state)).toEqual({ shorter: false, longer: false })
})

test('an offer at the longest term its lender allows offers only the shorter chip', () => {
  const open = { ...optionOfferFixed, data: { ...optionOfferFixed.data, max_term_months: 36 } }
  expect(termComparisons(play([open, recommending(open)]))).toEqual({
    shorter: true,
    longer: false,
  })
})

test("an option's schedule table stays current until the option is priced again", () => {
  const shown = [withSeq(optionPrime36, 1), scheduleShown(2)]
  expect(currentSchedule(play(shown), 'prime-36')).toBe('l-2')
  expect(currentSchedule(play(shown), 'fixed-36')).toBeNull()

  const repriced = withSeq(
    { ...optionPrime36, data: { ...optionPrime36.data, figures: optionFixed36.data.figures } },
    3,
  )
  expect(currentSchedule(play([...shown, repriced]), 'prime-36')).toBeNull()
})

test("an offer's schedule table is current for the loan taken on it once it holds that loan", () => {
  const offerId = optionOfferFixed.data.option_id
  // A loan priced from the day it was paid out has other figures than its offer.
  const confirmed = takenConfirmed(3, '2026-12-14', true)
  const offered = [withSeq(optionOfferFixed, 1), scheduleShown(2, scheduleOf(optionOfferFixed))]
  expect(currentSchedule(play(offered), offerId)).toBe('l-2')

  const taken = [...offered, takenProposed(3, true), { ...confirmed, seq: 4 }]
  expect(currentSchedule(play(taken), offerId)).toBeNull()

  const { loan, figures } = confirmed.data.loan
  const again = scheduleShown(5, { ...scheduleOf(optionOfferFixed), loan, figures })
  expect(currentSchedule(play([...taken, again]), offerId)).toBe('l-5')
})

test('a schedule table whose fields come in another order is still current', () => {
  const reversed = <T extends object>(value: T): T =>
    Object.fromEntries(Object.entries(value).reverse()) as T
  const table = scheduleShown(2)
  const reordered = {
    ...table,
    data: {
      ...table.data,
      figures: reversed(table.data.figures),
      loan: reversed(table.data.loan),
    },
  }
  expect(currentSchedule(play([withSeq(optionPrime36, 1), reordered]), 'prime-36')).toBe('l-2')
})

/** A statement.read event holding one track at the given rate. */
function statementRead(seq: number, rate: string, revised: boolean): CheckEvent {
  return {
    type: 'statement.read',
    seq,
    data: {
      bank: null,
      issued: null,
      total_payoff: null,
      total_payment: null,
      fees: null,
      missed: [],
      revised,
      tracks: [
        {
          name: 'מסלול 5',
          rate_kind: 'fixed',
          rate,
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
  } as unknown as CheckEvent
}

const statementRates = (state: ReturnType<typeof play>) =>
  state.messages.flatMap((entry) =>
    entry.role === 'statement' ? [entry.statement.tracks[0].rate] : [],
  )

test('each statement read is a card of its own in the conversation', () => {
  const state = play([statementRead(1, '3.99', false), statementRead(2, '4.10', false)])

  expect(statementRates(state)).toEqual(['3.99', '4.10'])
})

test("the person's corrections take the place of the statement they corrected", () => {
  const state = play([
    statementRead(1, '3.99', false),
    userMessage(2, 'שאלה'),
    statementRead(3, '4.10', true),
  ])

  expect(statementRates(state)).toEqual(['4.10'])
  expect(state.messages.map((entry) => entry.role)).toEqual(['statement', 'user'])
})

test('corrections of no statement are refused', () => {
  expect(() => play([statementRead(1, '4.10', true)])).toThrow('revises no statement')
})

test("a folder keeps the ceiling its chat stated and when its tracks' terms changed", () => {
  const state = play([
    { type: 'mortgage.folder', data: {}, seq: 1, at: '2026-12-26T10:00:00Z' },
    {
      type: 'ceiling.set',
      data: { payment_ceiling: '9000', ceiling_source: 'stated' },
      seq: 2,
      at: '2026-12-26T10:01:00Z',
    },
    {
      type: 'mortgage.terms_changed',
      data: {
        changed: [{ check_id: 't2', name: 'מסלול 2', term_months: 180, first_payment: '2800.10' }],
        first_payment: '8900.55',
        payment_ceiling: '9000',
      },
      seq: 3,
      at: '2026-12-26T10:02:00Z',
    },
  ])
  expect(state.ceiling?.amount).toBe('9000')
  expect(state.termChanges).toEqual(['2026-12-26T10:02:00Z'])
})

test("a rolling check's plan is held with what its two loans borrow together", () => {
  const state = play([rollingSet])
  expect(state.rolling).toEqual(rollingPlan)
  expect(state.loan).toBeNull()

  const changed = {
    ...rollingSet,
    data: {
      ...rollingSet.data,
      sale_price: '95000.50',
      regular: '54999.50',
      balloon: '45000.50',
    },
  }
  expect(play([rollingSet, withSeq(changed, 2)]).rolling).toMatchObject({
    regular: '54999.50',
    balloon: '45000.50',
    borrowed: '100000',
  })
})

const ROLLING_OFFERED = [rollingSet, optionRegular, optionBalloon]

test('a rolling recommendation is held as the agent serves it, with the ceiling test', () => {
  const recommended = (payment_ceiling: string | null) =>
    play([
      ...ROLLING_OFFERED,
      { ...rollingRecommended, data: { ...rollingRecommended.data, payment_ceiling } },
    ])
  const state = recommended(null)
  expect(state.recommendation).toBeNull()
  expect(state.optionsSinceRecommendation).toEqual([])
  expect(state.rollingRecommendation).toEqual({
    regular: { preferred_option_id: 'rolling-regular', alternative_option_id: null },
    balloon: { preferred_option_id: 'rolling-balloon', alternative_option_id: null },
    payment_together: '1581.76',
    payment_ceiling: null,
    checked: false,
    above_ceiling: false,
    example_parts: [],
    reasoning: rollingRecommended.data.reasoning,
  })
  const tested = (ceiling: string) => {
    const { checked, above_ceiling } = recommended(ceiling).rollingRecommendation!
    return { checked, above_ceiling }
  }
  // The sum is 1,581.76: an excess no whole shekel shows is none.
  expect(tested('1581.75')).toEqual({ checked: true, above_ceiling: false })
  expect(tested('1581.49')).toEqual({ checked: true, above_ceiling: true })
  expect(tested('1581.760')).toEqual({ checked: true, above_ceiling: false })
  // Compared as amounts: as text, "900" would pass "1581.76".
  expect(tested('900')).toEqual({ checked: true, above_ceiling: true })
})

test('a rolling recommendation leaves with its options, and offers after it are new', () => {
  const recommended = [...ROLLING_OFFERED, rollingRecommended]
  const later = { ...optionRegular, data: { ...optionRegular.data, option_id: 'later' } }
  const again = play([...recommended, withSeq(optionBalloon, 5), withSeq(later, 6)])
  expect(again.optionsSinceRecommendation).toEqual(['later'])
  const kept = play([...recommended, examplesRemoved(5, ['x'], false)])
  expect(kept.rollingRecommendation).not.toBeNull()
  const ended = play([...recommended, examplesRemoved(5, ['rolling-regular'], true)])
  expect(ended.rollingRecommendation).toBeNull()
  expect(ended.recommendationAt).toBeNull()
})

/** A dearer offer saved after a rolling recommendation: the save withdraws the recommendation
 * and removes no option. */
const DEARER_SAVED = [
  ...ROLLING_OFFERED,
  rollingRecommended,
  withSeq(optionRegularDearer, 5),
  optionsRemoved(6, [], true),
]

test('an offer saved after a rolling recommendation withdraws it and removes no option', () => {
  const state = play(DEARER_SAVED)
  expect(state.rollingRecommendation).toBeNull()
  expect(state.recommendationAt).toBeNull()
  expect([...state.options.keys()]).toEqual([
    'rolling-regular',
    'rolling-balloon',
    'rolling-regular-2',
  ])
  expect(state.optionsSinceRecommendation).toEqual(['rolling-regular-2'])
})

/** The preferred offer corrected after that: no recommendation is left to leave with it. */
const PREFERRED_REPLACED = [...DEARER_SAVED, optionsRemoved(7, ['rolling-regular'], false)]

test('an offer a withdrawn rolling recommendation named leaves the card and the status', () => {
  const state = play(PREFERRED_REPLACED)
  expect(state.rollingRecommendation).toBeNull()
  expect(state.recommendationAt).toBeNull()
  expect(recommendedOffers(state)).toEqual([])
  expect(buildRollingCard(state).groups[0].options.map(({ id }) => id)).toEqual([
    'rolling-regular-2',
  ])
  expect(play([...PREFERRED_REPLACED, statusShown(8)]).messages.at(-1)).toMatchObject({
    status: { rolling: { missing: [], recommended: null } },
  })
})

test('a changed plan leaves no recommendation, whether its offers are repriced or removed', () => {
  const changed = { ...rollingSet, data: { ...rollingSet.data, months: 60 }, seq: 5 }
  const repriced = play([
    ...ROLLING_OFFERED,
    rollingRecommended,
    changed,
    withSeq(optionRegular, 6),
  ])
  expect(repriced.rollingRecommendation).toBeNull()
  expect(repriced.recommendationAt).toBeNull()

  const dropped = play([
    ...ROLLING_OFFERED,
    rollingRecommended,
    changed,
    optionsRemoved(6, ['rolling-balloon'], false),
    statusShown(7),
  ])
  expect(recommendedOffers(dropped)).toEqual([])
  expect(() => buildRollingCard(dropped)).not.toThrow()
})

test('the reply after a rolling recommendation is the one that presented it', () => {
  const state = play([
    ...ROLLING_OFFERED,
    rollingRecommended,
    assistantMessage(5, 'm1', 'ההמלצה שלי'),
  ])
  expect(recommendationReplyId(state)).toBe('m1')
})

test('a rolling check holds the ceiling stated for its two payments', () => {
  expect(play([rollingSet, ceilingSet]).ceiling).toEqual({
    amount: '1900',
    source: 'stated',
    basis: null,
  })
})

const ROLLING_STATUS = {
  loan_amount: '100000',
  term_months: 48,
  payment_ceiling: null,
  term_card_open: false,
  real_offers: 1,
  awaiting_offers: 0,
  recommended: null,
  rolling: { missing: ['balloon'], recommended: null },
  taken: null,
}

test("a rolling check's status states what is borrowed in all, for the plan's months", () => {
  const state = play([rollingSet, optionRegular, statusShown(3)])
  expect(state.messages).toEqual([
    { id: 's-3', role: 'status', status: ROLLING_STATUS, at: undefined },
  ])
})

test("a rolling check's status names the parts with no offer, and what is recommended", () => {
  const missing = (...events: CheckEvent[]) => {
    const status = play([rollingSet, ...events, statusShown(30)]).messages.at(-1)
    if (status?.role !== 'status') throw new Error('no status was shown')
    return status.status.rolling!.missing
  }
  expect(missing(exampleRegular, exampleBalloon)).toEqual(['regular', 'balloon'])
  expect(missing(optionBalloon, exampleRegular)).toEqual(['regular'])
  // An offer that waits on its lender is an offer for its part.
  expect(missing(optionRegular, offerAwaiting(20, awaitingBalloonShort))).toEqual([])

  const offered = play([...ROLLING_OFFERED, rollingRecommended, statusShown(30)])
  expect(offered.messages).toMatchObject([
    {
      status: {
        rolling: {
          missing: [],
          recommended: {
            offers: [
              { part: 'regular', lender: 'קרן ההשתלמות' },
              { part: 'balloon', lender: 'חברת מימון' },
            ],
            payment_together: '1581.76',
            example_parts: [],
          },
        },
      },
    },
  ])
})

test("a rolling check's two payments above their ceiling are marked in the conversation", () => {
  const presented = (payment_ceiling: string | null) =>
    ceilingAlert(
      play([
        rollingSet,
        withSeq(optionRegular, 2),
        withSeq(optionBalloon, 3),
        userMessage(4, 'עד 1500'),
        {
          ...rollingRecommended,
          data: { ...rollingRecommended.data, payment_ceiling },
          seq: 5,
        },
      ]),
    )
  expect(presented('1500')).toEqual({
    text: 'מעל התקרה שלך: 1,582 ₪ מול 1,500 ₪',
    afterId: 'u-4',
  })
  expect(presented('1581.76')).toBeNull()
  // Both figures would read 1,582.
  expect(presented('1581.5')).toBeNull()
  expect(presented(null)).toBeNull()
})

test('a rolling check opened after a quiet period shows its status', () => {
  const state = play([
    at(rollingSet, '2026-12-01T08:00:00Z'),
    at(optionRegular, '2026-12-01T08:01:00Z'),
  ])
  expect(returnStatus(state, new Date('2026-12-01T20:00:00Z'))?.status).toEqual(ROLLING_STATUS)
})

test('a reported loan is a card that its confirmation settles into the check\'s taken loan', () => {
  const reported = play([loanSet, optionOfferFixed, takenProposed(8, true)])
  expect(reported.taken).toBeNull()
  expect(reported.messages.at(-1)).toMatchObject({ id: 'k-8', role: 'taken', settled: null })

  const confirmed = reduce(reported, takenConfirmed(9, '2026-11-01', true))
  expect(confirmed.taken?.started_on).toBe('2026-11-01')
  expect(confirmed.messages.at(-1)).toMatchObject({ id: 'k-8', settled: '2026-11-01' })
  // The offer stays in the check as its lender quoted it.
  expect(confirmed.options.get('offer-hapoalim')).toBe(reported.options.get('offer-hapoalim'))

  const withdrawn = reduce(confirmed, takenWithdrawn(10))
  expect(withdrawn.taken).toBeNull()
  // The card keeps what was confirmed on it, and the conversation ends on the take-back.
  expect(withdrawn.messages.slice(-2)).toMatchObject([
    { id: 'k-8', settled: '2026-11-01' },
    {
      id: 'kb-10',
      role: 'assistant',
      text: 'ההלוואה סומנה כלא נלקחה. הבדיקה חזרה להשוואת ההצעות.',
    },
  ])
})

test('a report taken back or replaced closes its waiting card', () => {
  const replaced = play([
    loanSet,
    optionOfferFixed,
    takenProposed(8, false),
    takenProposed(9, true),
  ])
  expect(replaced.messages.slice(-2)).toMatchObject([
    { id: 'k-8', settled: 'withdrawn' },
    { id: 'k-9', settled: null },
  ])
  expect(reduce(replaced, takenWithdrawn(10)).messages.at(-1)).toMatchObject({
    id: 'k-9',
    settled: 'withdrawn',
  })
})
