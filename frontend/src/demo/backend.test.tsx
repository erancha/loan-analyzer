import { render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { App } from '../App.tsx'
import {
  assistantMessage,
  awaitingAvis,
  loanSet,
  offerAwaiting,
  avisReading,
  offerSettled,
  questionAsked,
  optionFixed36,
  optionOfferFixed,
  optionPrime36,
  recommendationPrime,
  REFERENCE_DECISION,
  termSet,
  turnStatus,
  userMessage,
  withSeq,
} from '../test/fixtures.ts'
import { createDemoBackend, DEMO_UNAVAILABLE_EVENT } from './backend.ts'
import { asReplay } from './fillBox.ts'
import type { Action, Emphasis, Entry, Recording, Sends, StoredEvent } from './backend.ts'
import {
  OFFER_LENDER_LABEL,
  OFFER_MONTHS_LABEL,
  offerRateBox,
  OPENING_AMOUNT_LABEL,
} from '../check/copy.ts'
import loan from './recording.loan.json'
import { awaitingLink } from '../shell/copy.ts'
import { wholeText } from '../test/wholeText.ts'

const REPLY = 'הנה ההמלצה: מסלול הפריים.'
const PACE = {
  pauseMs: 0,
  quietMs: 0,
  typingMs: 0,
  typedChars: 8,
  keyMs: 0,
  fieldMs: 0,
  entryMs: 0,
  sendMs: 0,
  tapMs: 0,
  fastKeyMs: 0,
  emphasisMs: 0,
}
const noEntry = () => () => {}
/** What the replay did of what it showed, without the signs of the taps to come. */
function done<T extends Entry | 'cleared'>(shown: T[]): T[] {
  return shown.filter((entry) => typeof entry === 'string' || !('points' in (entry as Entry)))
}

const recording: Recording = {
  events: [
    userMessage(1, 'אני רוצה לקנות רכב ב-55,000 ₪'),
    turnStatus(2, 'running'),
    withSeq(loanSet, 3),
    withSeq(termSet, 4),
    withSeq(optionPrime36, 5),
    withSeq(optionFixed36, 6),
    withSeq(recommendationPrime, 7),
    assistantMessage(8, 'm1', REPLY),
    turnStatus(9, 'idle'),
  ],
  source: null,
}

/** Installs the demo backend with no pauses, the way demo/main.tsx installs it with its pace. */
function installDemo() {
  const backend = createDemoBackend(recording, PACE, noEntry)
  vi.stubGlobal('fetch', backend.fetch)
  vi.stubGlobal('EventSource', backend.EventSource)
}

afterEach(() => {
  vi.unstubAllGlobals()
  history.replaceState(null, '', '/')
})

test('the demo signs in and replays the recorded check into the page, which asks for no action', async () => {
  installDemo()
  const unavailable = vi.fn()
  window.addEventListener(DEMO_UNAVAILABLE_EVENT, unavailable)
  render(<App />)

  // The chat also announces the reply in a hidden live region; the bubble is the one shown. The
  // replay draws the card on the way, which takes jsdom over a second.
  const shown = { ignore: '.visually-hidden, script, style' }
  expect(await screen.findByText(REPLY, shown, { timeout: 3000 })).toBeInTheDocument()
  expect(screen.getByText('אני רוצה לקנות רכב ב-55,000 ₪', shown)).toBeInTheDocument()
  expect(screen.getByText(wholeText(REFERENCE_DECISION))).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'תפריט חשבון' })).toBeInTheDocument()
  window.removeEventListener(DEMO_UNAVAILABLE_EVENT, unavailable)
  expect(unavailable).not.toHaveBeenCalled()
})

test('the demo lists the check with the loan and term the replay has set so far', async () => {
  const backend = createDemoBackend(
    { events: recording.events.slice(0, 1), source: null },
    PACE,
    noEntry,
  )
  const [empty] = (await (await backend.fetch('/api/account-data')).json()).checks
  expect(empty).toEqual({
    id: 'demo',
    created_at: empty.created_at,
    kind: 'new',
    archived: false,
    messages: null,
    has_finances: false,
  })

  const played = createDemoBackend(recording, PACE, noEntry)
  await vi.waitFor(async () => {
    const [summary] = (await (await played.fetch('/api/account-data')).json()).checks
    expect(summary).toMatchObject({
      loan: { purpose: 'רכב', amount: '29000' },
      term_months: 36,
      recommendation: {
        preferred_option_id: 'prime-36',
        loan_amount: '29000.00',
        payment_ceiling: '1900.00',
        checked: true,
      },
      compares_options: true,
      messages: { first_at: summary.created_at, last_at: summary.created_at },
    })
  })
})

test('the demo lists a recommendation of one offer alone as not comparing options', async () => {
  const only = withSeq(
    {
      ...recommendationPrime,
      data: { ...recommendationPrime.data, preferred: optionOfferFixed.data, alternative: null },
    },
    8,
  )
  const events = [...recording.events.slice(0, 4), withSeq(optionOfferFixed, 7), only]
  const backend = createDemoBackend({ events, source: null }, PACE, noEntry)
  await vi.waitFor(async () => {
    const [summary] = (await (await backend.fetch('/api/account-data')).json()).checks
    expect(summary.recommendation).not.toBeNull()
    expect(summary.compares_options).toBe(false)
  })
})

test('the demo accepts the offer chip, which a visitor may tap', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  const response = await backend.fetch('/api/checks/demo/offer-sample', { method: 'POST' })
  expect(response.status).toBe(202)
})

test('the demo answers the opening, term, ceiling, unanswered and reading routes', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  for (const route of ['opening', 'term-confirmation', 'term-ceiling', 'unanswered']) {
    const response = await backend.fetch(`/api/checks/demo/${route}`, { method: 'POST' })
    expect(response.status).toBe(202)
  }
  const reading = await backend.fetch('/api/checks/demo/awaiting-offers/a-1', { method: 'PUT' })
  expect(reading.status).toBe(204)
})

test('the demo lists the offers still awaiting their lender, each in its first place', async () => {
  const unpaid = { ...awaitingAvis, monthly_payment: null }
  const direct = { ...unpaid, awaiting_id: 'a-2', lender: 'מימון ישיר' }
  const bank = { ...unpaid, awaiting_id: 'a-3', lender: 'בנק' }
  const events = [
    withSeq(loanSet, 0),
    userMessage(1, '969 שח קבוע'),
    turnStatus(2, 'running'),
    offerAwaiting(3, awaitingAvis),
    offerAwaiting(4, direct),
    offerAwaiting(5, awaitingAvis),
    offerAwaiting(6, bank),
    turnStatus(7, 'idle'),
    offerSettled(8, 'a-2', avisReading('fixed_unlinked')),
  ]
  const backend = createDemoBackend({ events, source: null }, PACE, noEntry)
  await vi.waitFor(async () => {
    const [summary] = (await (await backend.fetch('/api/account-data')).json()).checks
    expect(summary.awaiting_offers).toEqual([
      { id: 'a-1', lender: 'סוכנות אוויס רכבים', monthly_payment: '969' },
      { id: 'a-3', lender: 'בנק', monthly_payment: null },
    ])
  })
})

test('the demo reports the end of its replay once every recorded event was played', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  await backend.finished
  const [summary] = (await (await backend.fetch('/api/account-data')).json()).checks
  expect(summary.recommendation).toMatchObject({ preferred_option_id: 'prime-36' })
})

/** Counts the times the demo says an action is unavailable while the given calls run. */
async function unavailableCount(run: () => Promise<void>): Promise<number> {
  const heard = vi.fn()
  window.addEventListener(DEMO_UNAVAILABLE_EVENT, heard)
  try {
    await run()
  } finally {
    window.removeEventListener(DEMO_UNAVAILABLE_EVENT, heard)
  }
  return heard.mock.calls.length
}

test('an action the demo has no answer for says so and never settles, so the page shows no failure', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  const settled = vi.fn()
  const count = await unavailableCount(async () => {
    void backend.fetch('/api/checks', { method: 'POST' }).then(settled, settled)
    await new Promise((resolve) => setTimeout(resolve, 0))
  })
  expect(count).toBe(1)
  expect(settled).not.toHaveBeenCalled()
})

test("a send one of the replay's own presses makes is accepted and says nothing", async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  const count = await unavailableCount(async () => {
    let sent: Promise<Response> | null = null
    asReplay(() => {
      sent = backend.fetch('/api/checks/demo/folder', { method: 'POST' })
    })
    expect((await sent!).status).toBe(202)
  })
  expect(count).toBe(0)
})

test('an action the demo accepts says it is unavailable too; reading the page says nothing', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  const sent = await unavailableCount(async () => {
    await backend.fetch('/api/checks/demo/messages', { method: 'POST' })
    await backend.fetch('/api/checks/demo/awaiting-offers/a-1', { method: 'PUT' })
  })
  expect(sent).toBe(2)
  const read = await unavailableCount(async () => {
    await backend.fetch('/api/account-data')
    await backend.fetch('/api/auth/me')
  })
  expect(read).toBe(0)
})

test('the demo refuses a profile request, which the page never makes', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  await expect(backend.fetch('/api/profile')).rejects.toThrow('GET /api/profile')
})

test('the demo refuses a request the page is not known to make', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  await expect(backend.fetch('/api/unknown')).rejects.toThrow('GET /api/unknown')
})

test('the demo types what the person typed before each message key by key, nothing for a tap', async () => {
  const shown: Array<Entry | 'cleared'> = []
  const events = [
    userMessage(1, 'אני רוצה לקנות רכב'),
    turnStatus(2, 'running'),
    questionAsked(3, { field: 'net_fixed_income', text: null, choices: null }),
    turnStatus(4, 'idle'),
    userMessage(5, 'הכנסה קבועה: 8,300 ₪'),
    turnStatus(6, 'running'),
    questionAsked(7, { field: 'payment_ceiling', text: null, choices: null }),
    turnStatus(8, 'idle'),
    userMessage(9, 'דילוג על: מה ההחזר החודשי הגבוה ביותר שנוח לך?'),
    turnStatus(10, 'running'),
    questionAsked(11, { field: null, text: 'לאיזו תקופה?', choices: ['36 חודשים', 'אחר'] }),
    turnStatus(12, 'idle'),
    userMessage(13, 'לאיזו תקופה? 36 חודשים'),
    turnStatus(14, 'running'),
    questionAsked(15, { field: null, text: 'מה עוד חשוב?', choices: null }),
    turnStatus(16, 'idle'),
    userMessage(17, 'מה עוד חשוב? החזר נמוך'),
  ]
  createDemoBackend({ events, source: null }, PACE, (entry) => {
    shown.push(entry)
    return () => shown.push('cleared')
  })

  await vi.waitFor(() => expect(shown.filter((entry) => entry === 'cleared')).toHaveLength(3))
  expect(shown.slice(0, 2)).toEqual([
    { box: 'הודעה לעוזר', value: 'א' },
    { box: 'הודעה לעוזר', value: 'אנ' },
  ])
  // What each box held when its message was sent, and that it emptied then.
  const acts = done(shown)
  const sent = acts.filter((entry, at) => entry === 'cleared' || acts[at + 1] === 'cleared')
  expect(sent).toEqual([
    { box: 'הודעה לעוזר', value: 'אני רוצה לקנות רכב' },
    'cleared',
    { box: 'הכנסה קבועה', value: '8,300' },
    'cleared',
    { box: 'מה עוד חשוב?', value: 'החזר נמוך' },
    'cleared',
  ])
})

test('a sent message empties the box it was typed in, past the sign on its send button', async () => {
  const emptied: Entry[] = []
  const events = [userMessage(1, 'שלום'), turnStatus(2, 'running')]
  const backend = createDemoBackend({ events, source: null }, PACE, (entry) => () => {
    emptied.push(entry)
  })
  await backend.finished
  expect(emptied).toEqual([{ box: 'הודעה לעוזר', value: 'שלום' }])
})

test('an answer to the update-or-clone question other than its buttons is typed in the chat box', async () => {
  const shown: Entry[] = []
  const clone = { field: null, text: null, choices: null, offer_clone: true } as const
  const events = [
    userMessage(1, 'אני רוצה הלוואה בסך 20'),
    turnStatus(2, 'running'),
    questionAsked(3, clone),
    turnStatus(4, 'idle'),
    userMessage(5, 'טעות שלי'),
    turnStatus(6, 'running'),
    questionAsked(7, clone),
    turnStatus(8, 'idle'),
    userMessage(9, 'לעדכן את הבדיקה הזאת'),
  ]
  const backend = createDemoBackend({ events, source: null }, PACE, (entry) => {
    shown.push(entry)
    return () => {}
  })
  await backend.finished
  // The typed correction reaches the chat box key by key, and its send button gets the sign of a
  // tap; the button's line is typed nowhere.
  expect(shown.slice(-2)).toEqual([
    { box: 'הודעה לעוזר', value: 'טעות שלי' },
    { points: { sends: '.chat-input' } },
  ])
})

test("the demo fills the opening card before its loan, and types the card's line nowhere", async () => {
  const shown: Array<Entry | 'cleared'> = []
  const events = [
    withSeq(loanSet, 1),
    userMessage(2, 'רכב: הלוואה בסך 29,000 ₪'),
    turnStatus(3, 'running'),
    turnStatus(4, 'idle'),
    userMessage(5, 'מה עם 48 חודשים?'),
  ]
  const paced = {
    ...PACE,
    pauseMs: 100,
    quietMs: 100,
    keyMs: 10,
    fieldMs: 50,
    entryMs: 700,
    tapMs: 20,
    fastKeyMs: 0,
    emphasisMs: 0,
  }
  const timed = createDemoBackend({ events, source: null }, paced, noEntry)
  // The empty card shows for the pause; its loan type is ticked a tap's moment after the sign, its
  // five digits and its goal's three letters typed, and it stays a moment before the sign on its
  // send button, which sends as long after. The typed message's sixteen keys stay in its box as long, and are sent the same way.
  const opening = 100 + 20 + 50 + 4 * 10 + 50 + 2 * 10 + 700 + 20
  const message = 100 + 15 * 10 + 700 + 20
  expect(timed.totalMs).toBe(opening + 3 * 100 + message)

  createDemoBackend({ events, source: null }, PACE, (entry) => {
    shown.push(entry)
    return () => shown.push('cleared')
  })
  await vi.waitFor(() => expect(shown.at(-1)).toBe('cleared'))
  expect(shown.slice(0, 12)).toEqual([
    { points: { tick: 0, within: '.opening-card' } },
    { tick: 0, within: '.opening-card' },
    { box: 'סכום ההלוואה', value: '2' },
    { box: 'סכום ההלוואה', value: '29' },
    { box: 'סכום ההלוואה', value: '290' },
    { box: 'סכום ההלוואה', value: '2900' },
    { box: 'סכום ההלוואה', value: '29000' },
    { box: 'מטרה (לא חובה)', value: 'ר' },
    { box: 'מטרה (לא חובה)', value: 'רכ' },
    { box: 'מטרה (לא חובה)', value: 'רכב' },
    { points: { sends: '.opening-card' } },
    { box: 'הודעה לעוזר', value: 'מ' },
  ])
  expect(shown.slice(-3)).toEqual([
    { box: 'הודעה לעוזר', value: 'מה עם 48 חודשים?' },
    { points: { sends: '.chat-input' } },
    'cleared',
  ])
})

test('the replay ends by opening the recommended offer from the heading of its reply', async () => {
  const shown: Entry[] = []
  const backend = createDemoBackend(recording, PACE, (entry) => {
    shown.push(entry)
    return () => {}
  })
  await backend.finished
  const press = { press: 'ההמלצה שלי', within: '.chat-log' }
  expect(shown.slice(-2)).toEqual([{ points: press }, press])
})

test('a replay that starts midway has played what was due, and fills a form from its start', async () => {
  vi.useFakeTimers()
  try {
    const shown: Entry[] = []
    const events = [
      withSeq(loanSet, 1),
      userMessage(2, 'רכב: הלוואה בסך 29,000 ₪'),
      turnStatus(3, 'running'),
      turnStatus(4, 'idle'),
      userMessage(5, 'מה עם 48 חודשים?'),
    ]
    const paced = { ...PACE, pauseMs: 100, quietMs: 100, keyMs: 10, fieldMs: 50, entryMs: 700 }
    // The opening card is sent at 960 and the turn ends at 1260; the message's keys start at 1360,
    // so 1370 lands on its second key.
    const backend = createDemoBackend(
      { events, source: null },
      paced,
      (entry) => {
        shown.push(entry)
        return () => {}
      },
      1370,
    )
    expect(backend.clock.elapsed()).toBe(1260)
    const [summary] = (await (await backend.fetch('/api/account-data')).json()).checks
    expect(summary).toMatchObject({
      loan: { amount: '29000' },
      messages: { first_at: summary.created_at },
    })

    await vi.runAllTimersAsync()
    await backend.finished
    expect(shown[0]).toEqual({ box: 'הודעה לעוזר', value: 'מ' })
    expect(done(shown)).toHaveLength('מה עם 48 חודשים?'.length)
  } finally {
    vi.useRealTimers()
  }
})

test('a replay that starts past its end still opens the recommended offer', async () => {
  const shown: Entry[] = []
  const backend = createDemoBackend(
    recording,
    PACE,
    (entry) => {
      shown.push(entry)
      return () => {}
    },
    60_000,
  )
  await backend.finished
  const press = { press: 'ההמלצה שלי', within: '.chat-log' }
  expect(shown).toEqual([{ points: press }, press])
})

test('a recorded clone lists its source once the replay passes the clone, with its whole history', async () => {
  const clone: Recording = {
    events: [
      ...recording.events,
      userMessage(10, 'לשכפל ולבדוק בנפרד: ננסה עם 48 חודשים'),
      withSeq({ ...termSet, data: { term_months: 48 } }, 11),
    ],
    source: { sharedThroughSeq: 9 },
  }
  const sharedOnly = createDemoBackend({ ...clone, events: recording.events }, PACE, noEntry)
  await vi.waitFor(async () => {
    const listed = (await (await sharedOnly.fetch('/api/account-data')).json()).checks
    expect(listed.map((check: { id: string }) => check.id)).toEqual(['demo'])
    expect(listed[0].recommendation).not.toBeNull()
  })

  const backend = createDemoBackend(clone, PACE, noEntry)
  await vi.waitFor(async () => {
    const listed = (await (await backend.fetch('/api/account-data')).json()).checks
    expect(
      listed.map((check: { id: string; term_months: number }) => [check.id, check.term_months]),
    ).toEqual([
      ['demo', 48],
      ['demo-source', 36],
    ])
  })
  const stream = new backend.EventSource('/api/checks/demo-source/events')
  const types: string[] = []
  for (const type of ['message.user', 'check.cloned']) {
    stream.addEventListener(type, (frame) => types.push(`${frame.type}:${frame.lastEventId}`))
  }
  await vi.waitFor(() => expect(types).toEqual(['message.user:1', 'check.cloned:10']))
})

test('a recorded clone whose source ends at an event it lacks is refused', () => {
  expect(() =>
    createDemoBackend(
      { events: recording.events, source: { sharedThroughSeq: 12 } },
      PACE,
      noEntry,
    ),
  ).toThrow('no event 12')
})

test("the replay's total is its length at 1×, and at 2× it plays in half that", async () => {
  vi.useFakeTimers()
  try {
    const paced = {
      pauseMs: 1000,
      quietMs: 1000,
      typingMs: 100,
      typedChars: 8,
      keyMs: 50,
      fieldMs: 300,
      entryMs: 500,
      sendMs: 2000,
      tapMs: 400,
      fastKeyMs: 0,
      emphasisMs: 0,
    }
    const atOne = createDemoBackend(recording, paced, noEntry)
    let started = Date.now()
    await vi.runAllTimersAsync()
    await atOne.finished
    expect(Date.now() - started).toBe(atOne.totalMs)

    const atTwo = createDemoBackend(recording, paced, noEntry)
    atTwo.clock.setRate(2)
    started = Date.now()
    await vi.runAllTimersAsync()
    await atTwo.finished
    expect(Date.now() - started).toBe(atTwo.totalMs / 2)
    expect(atTwo.clock.elapsed()).toBe(atTwo.totalMs)
  } finally {
    vi.useRealTimers()
  }
})

test('an event the conversation does not show waits only the short pause', () => {
  const events = [
    userMessage(1, 'אני רוצה לקנות רכב ב-55,000 ₪'),
    turnStatus(2, 'running'),
    withSeq(optionPrime36, 3),
    assistantMessage(4, 'm1', 'קצר'),
    turnStatus(5, 'idle'),
  ]
  const paced = { ...PACE, pauseMs: 1000, quietMs: 100, typedChars: 100 }
  const backend = createDemoBackend({ events, source: null }, paced, noEntry)

  // The two messages wait the full pause; the turn's two statuses and the saved option, which
  // only the thinking bubble and the card show, wait the short one.
  expect(backend.totalMs).toBe(2 * 1000 + 3 * 100)
})

test("a waiting offer's card is opened from the checks list and its reading ticked; a tap waits a moment", async () => {
  const events = [
    userMessage(1, 'אני רוצה רכב'),
    turnStatus(2, 'running'),
    offerAwaiting(3, awaitingAvis),
    // A reply after the card, so the card is no longer what the conversation ends with.
    assistantMessage(4, 'm0', 'קצר'),
    turnStatus(5, 'idle'),
    offerSettled(6, awaitingAvis.awaiting_id, avisReading('fixed_unlinked')),
    turnStatus(7, 'running'),
    questionAsked(8, { field: null, text: 'לאיזו תקופה?', choices: ['36 חודשים', 'אחר'] }),
    turnStatus(9, 'idle'),
    userMessage(10, 'לאיזו תקופה? 36 חודשים'),
  ]
  const paced = { ...PACE, pauseMs: 100, quietMs: 100, fieldMs: 50, entryMs: 700, sendMs: 1000 }
  const timed = createDemoBackend({ events, source: null }, paced, noEntry)
  // The typed message shows for the pause and stays the entry's moment; so does the card's answer,
  // with a field's pause before each of its three taps on the checks list and its tick. The tap on
  // a choice, which fills nothing, waits the send's moment beside its pause.
  expect(timed.totalMs).toBe(2 * (100 + 700) + 3 * 50 + 7 * 100 + (100 + 1000))

  const shown: Entry[] = []
  createDemoBackend({ events, source: null }, PACE, (entry) => {
    shown.push(entry)
    return () => {}
  })
  await vi.waitFor(() => expect(shown).toContainEqual({ tick: 0, within: '#awaiting-a-1' }))
  expect(done(shown).slice(-4)).toEqual([
    { press: 'בדיקות', within: '.tab-bar' },
    { expand: '1', within: '.checks-list' },
    {
      press: awaitingLink(awaitingAvis.lender, awaitingAvis.monthly_payment),
      within: '.check-awaiting-list',
    },
    { tick: 0, within: '#awaiting-a-1' },
  ])
})

const FAST_KEY_MS = 15

/** A gesture the replay waits on, and the call that makes it. */
interface Asked {
  target: Action | Sends
  first: boolean
  make: () => void
}

/** A backend that drives the car-loan recording from its start or from a step, with the gestures
 * it asks for as they come. */
function driven(start: number | { step: number } = 0) {
  const asked: Asked[] = []
  const shown: Entry[] = []
  const awaitGesture = (target: Action | Sends, first: boolean) =>
    new Promise<void>((resolve) => asked.push({ target, first, make: resolve }))
  const showEntry = (entry: Entry) => {
    shown.push(entry)
    return () => {}
  }
  const backend = createDemoBackend(
    loan as Recording,
    { ...PACE, fastKeyMs: FAST_KEY_MS },
    showEntry,
    start,
    { mode: 'drive', awaitGesture, showEmphasis: () => () => {} },
  )
  const played: string[] = []
  const source = new backend.EventSource('/api/checks/demo/events')
  for (const type of ['loan.set', 'message.user', 'turn.status', 'option.saved']) {
    source.addEventListener(type, () => played.push(type))
  }
  /** Makes every gesture asked so far, and lets the replay run on to the next one. */
  const makeAll = async (from: number) => {
    for (const gesture of asked.slice(from)) gesture.make()
    await vi.runAllTimersAsync()
  }
  return { backend, asked, shown, played, makeAll }
}

test('driving, the replay plays nothing until the visitor makes the gesture', async () => {
  vi.useFakeTimers()
  try {
    const { asked, played } = driven()
    await vi.runAllTimersAsync()
    expect(played).toEqual([])
    expect(asked.map((gesture) => gesture.target)).toEqual([{ tick: 0, within: '.opening-card' }])
  } finally {
    vi.useRealTimers()
  }
})

test('driving, each box, tap and send asks for one gesture, in the order of the fill', async () => {
  vi.useFakeTimers()
  try {
    const { backend, asked, makeAll } = driven()
    let made = 0
    await vi.runAllTimersAsync()
    while (made < asked.length) {
      const until = asked.length
      await makeAll(made)
      made = until
    }
    await backend.finished
    const targets = asked.map(({ target }) =>
      'box' in target ? `box ${target.box}` : 'sends' in target ? `sends ${target.sends}` : 'tap',
    )
    const form = targets.indexOf(`box ${OFFER_LENDER_LABEL}`)
    expect(targets.slice(form, form + 5)).toEqual([
      `box ${OFFER_LENDER_LABEL}`,
      'tap',
      `box ${offerRateBox(1)}`,
      `box ${OFFER_MONTHS_LABEL}`,
      'sends .offer-form',
    ])
    expect(targets.filter((target) => target.startsWith('sends'))).toHaveLength(10)
    expect(backend.progress()).toEqual({
      done: asked.length,
      total: asked.length,
    })
  } finally {
    vi.useRealTimers()
  }
})

test('driving, a box types its whole value at the fast pace after its gesture', async () => {
  vi.useFakeTimers()
  try {
    const { asked, shown, makeAll } = driven()
    await vi.runAllTimersAsync()
    await makeAll(0)
    const amount = asked[1]
    expect(amount.target).toEqual({ box: OPENING_AMOUNT_LABEL, value: '150000' })
    expect(shown.filter((entry) => 'box' in entry)).toEqual([])
    const started = Date.now()
    amount.make()
    await vi.advanceTimersByTimeAsync(5 * FAST_KEY_MS)
    expect(shown.at(-1)).toEqual({ box: OPENING_AMOUNT_LABEL, value: '150000' })
    expect(Date.now() - started).toBe(5 * FAST_KEY_MS)
  } finally {
    vi.useRealTimers()
  }
})

test('driving, progress counts the gestures made of all the replay asks for', async () => {
  vi.useFakeTimers()
  try {
    const { backend, makeAll } = driven()
    await vi.runAllTimersAsync()
    const { total } = backend.progress()
    expect(total).toBeGreaterThan(7)
    expect(backend.progress().done).toBe(0)
    await makeAll(0)
    expect(backend.progress()).toEqual({ done: 1, total })
  } finally {
    vi.useRealTimers()
  }
})

/** Makes every gesture the driven replay asks for, to its end, noting the step each came in. */
async function driveToEnd({ backend, asked, makeAll }: ReturnType<typeof driven>) {
  const steps: number[] = []
  await vi.runAllTimersAsync()
  for (let made = 0; made < asked.length;) {
    const until = asked.length
    steps.push(...asked.slice(made).map(() => backend.step().current))
    await makeAll(made)
    made = until
  }
  await backend.finished
  return steps
}

test('driving, the step counts the sends begun, one to ten', async () => {
  vi.useFakeTimers()
  try {
    const run = driven()
    const steps = await driveToEnd(run)
    expect(steps[0]).toBe(1)
    expect(steps.at(-1)).toBe(10)
    expect([...new Set(steps)]).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    expect(run.backend.step()).toEqual({ current: 10, total: 10 })
  } finally {
    vi.useRealTimers()
  }
})

test('driving, only the first gesture of the replay is asked as its first', async () => {
  vi.useFakeTimers()
  try {
    const whole = driven()
    await driveToEnd(whole)
    expect(whole.asked.map((gesture) => gesture.first).indexOf(true)).toBe(0)
    expect(whole.asked.filter((gesture) => gesture.first)).toHaveLength(1)

    const { asked } = driven({ step: 3 })
    await vi.runAllTimersAsync()
    expect(asked[0].first).toBe(false)
  } finally {
    vi.useRealTimers()
  }
})

test('driving, a replay started at a step has played the sends before it and asks for its first gesture', async () => {
  vi.useFakeTimers()
  try {
    const whole = driven()
    const steps = await driveToEnd(whole)
    const first = steps.indexOf(3)

    const { backend, asked } = driven({ step: 3 })
    await vi.runAllTimersAsync()
    expect(asked).toHaveLength(1)
    expect(asked[0].target).toEqual(whole.asked[first].target)
    expect(backend.step()).toEqual({ current: 3, total: 10 })
    expect(backend.progress()).toEqual({ done: first, total: whole.asked.length })
    expect(backend.clock.elapsed()).toBe(backend.stepStarts[2])
  } finally {
    vi.useRealTimers()
  }
})

test('driving, the step after the last rushes through the last step to the end within a second, its gestures made, no tap marked', async () => {
  vi.useFakeTimers()
  try {
    const whole = driven()
    await driveToEnd(whole)

    const { backend, asked, shown, played } = driven({ step: 11 })
    let ended = false
    void backend.finished.then(() => (ended = true))
    await vi.advanceTimersByTimeAsync(1000)
    expect(ended).toBe(true)
    expect(asked).toHaveLength(0)
    expect(shown.length).toBeGreaterThan(0)
    expect(shown.filter((entry) => 'points' in entry)).toEqual([])
    expect(played).toEqual(whole.played)
    expect(backend.step()).toEqual({ current: 10, total: 10 })
    expect(backend.progress()).toEqual({ done: whole.asked.length, total: whole.asked.length })
  } finally {
    vi.useRealTimers()
  }
})

test('watching, the replay waits on no gesture', async () => {
  vi.useFakeTimers()
  try {
    const backend = createDemoBackend(loan as Recording, PACE, noEntry)
    await vi.runAllTimersAsync()
    await backend.finished
    expect(backend.progress()).toEqual({ done: 0, total: 0 })
  } finally {
    vi.useRealTimers()
  }
})

const EMPHASIS_MS = 3000

/** A backend over the car-loan recording that records each emphasis with the last event played
 * and the last entry shown before it, and each removal of its circle. */
function emphasized(mode: 'drive' | 'watch') {
  const shown: Entry[] = []
  const played: StoredEvent[] = []
  const asked: Asked[] = []
  const emphases: { emphasis: Emphasis; after: StoredEvent | undefined; entry?: Entry }[] = []
  const removed: Emphasis[] = []
  const showEmphasis = (emphasis: Emphasis) => {
    emphases.push({ emphasis, after: played.at(-1), entry: shown.at(-1) })
    return () => removed.push(emphasis)
  }
  const backend = createDemoBackend(
    loan as Recording,
    { ...PACE, emphasisMs: EMPHASIS_MS },
    (entry) => {
      shown.push(entry)
      return () => {}
    },
    0,
    {
      mode,
      awaitGesture: (target, first) =>
        mode === 'watch'
          ? Promise.resolve()
          : new Promise<void>((resolve) => asked.push({ target, first, make: resolve })),
      showEmphasis,
    },
  )
  const source = new backend.EventSource('/api/checks/demo/events')
  for (const type of new Set(loan.events.map((event) => event.type))) {
    source.addEventListener(type, (frame) => {
      played.push({ type, seq: Number(frame.lastEventId) } as StoredEvent)
    })
  }
  return { backend, emphases, removed, played, asked }
}

test('a turn that brings a total marked as a large gap is followed by the gap emphasis', async () => {
  vi.useFakeTimers()
  try {
    const { backend, emphases } = emphasized('watch')
    await vi.runAllTimersAsync()
    await backend.finished
    const gaps = emphases.filter(({ emphasis }) => emphasis.mark === 'gap')
    expect(gaps).toHaveLength(1)
    // The pension fund's offer's turn: the dealer's total stands 20,527 ₪ above it.
    expect(gaps[0].after).toEqual({ type: 'turn.status', seq: 39 })
  } finally {
    vi.useRealTimers()
  }
})

test("a shorter term that lowers the recommended offer's interest is followed by the saving", async () => {
  vi.useFakeTimers()
  try {
    const { backend, emphases } = emphasized('watch')
    await vi.runAllTimersAsync()
    await backend.finished
    const savings = emphases.filter(({ emphasis }) => emphasis.mark === 'saving')
    // 22,951 ₪ of interest over 60 months, 20,599 ₪ over 54.
    expect(savings.map(({ emphasis }) => emphasis)).toEqual([{ mark: 'saving', amount: '2352' }])
    // The turn that shortened the term is not the last, so its saving follows it at once.
    expect(savings[0].entry).toEqual({ points: { sends: '.term-form' } })
  } finally {
    vi.useRealTimers()
  }
})

test("watching, each emphasis holds the replay for emphasisMs and the gap's circle is then removed", async () => {
  vi.useFakeTimers()
  try {
    const { emphases, removed, played } = emphasized('watch')
    while (emphases.length === 0) await vi.advanceTimersByTimeAsync(10)
    const count = played.length
    await vi.advanceTimersByTimeAsync(EMPHASIS_MS - 20)
    expect(played).toHaveLength(count)
    expect(removed).toEqual([])
    await vi.advanceTimersByTimeAsync(20)
    expect(removed).toEqual([{ mark: 'gap' }])
  } finally {
    vi.useRealTimers()
  }
})

test("watching, the saving's circle leaves after its hold, and the replay goes on", async () => {
  vi.useFakeTimers()
  try {
    const { backend, emphases, removed } = emphasized('watch')
    let ended = false
    void backend.finished.then(() => (ended = true))
    while (emphases.length < 2) await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(EMPHASIS_MS - 20)
    expect(removed).toEqual([{ mark: 'gap' }])
    await vi.advanceTimersByTimeAsync(20)
    expect(removed).toEqual([{ mark: 'gap' }, { mark: 'saving', amount: '2352' }])
    expect(ended).toBe(false)
  } finally {
    vi.useRealTimers()
  }
})

test("driving, the gap's circle holds before the next mark and leaves as that step starts", async () => {
  vi.useFakeTimers()
  try {
    const { emphases, removed, asked } = emphasized('drive')
    let made = 0
    while (emphases.length === 0) {
      await vi.advanceTimersByTimeAsync(10)
      for (const gesture of asked.slice(made)) gesture.make()
      made = asked.length
    }
    await vi.advanceTimersByTimeAsync(EMPHASIS_MS - 20)
    expect(asked).toHaveLength(made)
    await vi.advanceTimersByTimeAsync(20)
    expect(asked).toHaveLength(made + 1)
    expect(asked[made].target).toEqual({ sends: '.term-form' })
    expect(removed).toEqual([{ mark: 'gap' }])
  } finally {
    vi.useRealTimers()
  }
})

test('a recording with one offer only has no emphasis', async () => {
  vi.useFakeTimers()
  try {
    const emphases: Emphasis[] = []
    const backend = createDemoBackend(recording, { ...PACE, emphasisMs: EMPHASIS_MS }, noEntry, 0, {
      mode: 'watch',
      awaitGesture: () => Promise.resolve(),
      showEmphasis: (emphasis) => {
        emphases.push(emphasis)
        return () => {}
      },
    })
    await vi.runAllTimersAsync()
    await backend.finished
    expect(emphases).toEqual([])
  } finally {
    vi.useRealTimers()
  }
})

test('a demo that opens signed out answers nobody until it signs in', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry, 0, undefined, { signedIn: false })
  expect((await backend.fetch('/api/auth/me')).status).toBe(401)
  backend.signIn()
  expect(await (await backend.fetch('/api/auth/me')).json()).toMatchObject({ name: 'הדגמה' })
})

test('the backend counts the sends of its recording', () => {
  expect(createDemoBackend(loan as Recording, PACE, noEntry).sends).toBe(10)
})
