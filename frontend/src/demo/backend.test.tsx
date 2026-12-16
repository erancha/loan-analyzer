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
import type { Entry, Recording } from './backend.ts'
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
  const backend = createDemoBackend({ events: recording.events.slice(0, 1), source: null }, PACE, noEntry)
  const [empty] = (await (await backend.fetch('/api/account-data')).json()).checks
  expect(empty).toMatchObject({
    id: 'demo',
    loan: null,
    term_months: null,
    recommendation: null,
    compares_options: false,
    archived: false,
    messages: null,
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
  }
  const timed = createDemoBackend({ events, source: null }, paced, noEntry)
  // The empty card shows for the pause; its goal is ticked a tap's moment after the sign, its five
  // digits typed, and it stays a moment before the sign on its send button, which sends as long
  // after. The typed message's sixteen keys stay in its box as long, and are sent the same way.
  const opening = 100 + 20 + 50 + 4 * 10 + 700 + 20
  const message = 100 + 15 * 10 + 700 + 20
  expect(timed.totalMs).toBe(opening + 3 * 100 + message)

  createDemoBackend({ events, source: null }, PACE, (entry) => {
    shown.push(entry)
    return () => shown.push('cleared')
  })
  await vi.waitFor(() => expect(shown.at(-1)).toBe('cleared'))
  expect(shown.slice(0, 9)).toEqual([
    { points: { tick: 0, within: '.opening-card' } },
    { tick: 0, within: '.opening-card' },
    { box: 'סכום ההלוואה', value: '2' },
    { box: 'סכום ההלוואה', value: '29' },
    { box: 'סכום ההלוואה', value: '290' },
    { box: 'סכום ההלוואה', value: '2900' },
    { box: 'סכום ההלוואה', value: '29000' },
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
    // The opening card is sent at 890 and the turn ends at 1190; the message's keys start at 1290,
    // so 1300 lands on its second key.
    const backend = createDemoBackend({ events, source: null }, paced, (entry) => {
      shown.push(entry)
      return () => {}
    }, 1300)
    expect(backend.clock.elapsed()).toBe(1190)
    const [summary] = (await (await backend.fetch('/api/account-data')).json()).checks
    expect(summary).toMatchObject({ loan: { amount: '29000' }, messages: { first_at: summary.created_at } })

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
    expect(listed.map((check: { id: string; term_months: number }) => [check.id, check.term_months]))
      .toEqual([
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
    createDemoBackend({ events: recording.events, source: { sharedThroughSeq: 12 } }, PACE, noEntry),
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
    turnStatus(4, 'idle'),
    offerSettled(5, awaitingAvis.awaiting_id, avisReading('fixed_unlinked')),
    turnStatus(6, 'running'),
    questionAsked(7, { field: null, text: 'לאיזו תקופה?', choices: ['36 חודשים', 'אחר'] }),
    turnStatus(8, 'idle'),
    userMessage(9, 'לאיזו תקופה? 36 חודשים'),
  ]
  const paced = { ...PACE, pauseMs: 100, quietMs: 100, fieldMs: 50, entryMs: 700, sendMs: 1000 }
  const timed = createDemoBackend({ events, source: null }, paced, noEntry)
  // The typed message shows for the pause and stays the entry's moment; so does the card's answer,
  // with a field's pause before each of its three taps on the checks list and its tick. The tap on
  // a choice, which fills nothing, waits the send's moment beside its pause.
  expect(timed.totalMs).toBe(2 * (100 + 700) + 3 * 50 + 6 * 100 + (100 + 1000))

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
