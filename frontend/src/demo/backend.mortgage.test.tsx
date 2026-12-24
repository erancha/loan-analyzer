import { afterEach, expect, test, vi } from 'vitest'
import { CONTINUE, FOLDER_PLAN_CHIP, MORTGAGE_PLAN_FORM } from '../check/copy.ts'
import type { CheckSummary } from '../api/types.ts'
import { DEMO_ENDED } from '../copy.ts'
import { formatShekels } from '../money.ts'
import { TABS, trackSums } from '../shell/copy.ts'
import { createDemoBackend } from './backend.ts'
import type { Action, Entry, Recording, Sends } from './backend.ts'
import mortgage from './recording.mortgage.json'

const recording = mortgage as Recording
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
// What a replay that starts at the plan form does first: the card's amount never reached the page.
const PLAN_FORM_OPEN = [
  { press: FOLDER_PLAN_CHIP, within: '.folder-note' },
  { box: MORTGAGE_PLAN_FORM.amount, value: '1000000' },
]

// The earlier folder's row in the checks list, reached on a phone through the list's tab.
const EARLIER_OPENED = [
  { press: TABS[0].label, within: '.tab-bar' },
  { press: "משכנתא - בנק א'", within: '.checks-list' },
]

// The planned folder's row, the list's first, which the replay returns to at its end, and then
// the list's tab again, so a phone ends on the list of both folders.
const PLANNED_OPENED = [
  { press: TABS[0].label, within: '.tab-bar' },
  { press: "משכנתא - בנק א'", within: '.checks-list .check-entry:first-child' },
  { press: TABS[0].label, within: '.tab-bar' },
]

async function listed(backend: ReturnType<typeof createDemoBackend>): Promise<CheckSummary[]> {
  return (await (await backend.fetch('/api/account-data')).json()).checks
}

/** A driven replay whose gestures the test makes: asked holds each one the replay waits for. */
function driven(start: number | { step: number } = 0) {
  const asked: { target: Action | Sends; make: () => void }[] = []
  const shown: Entry[] = []
  const backend = createDemoBackend(
    recording,
    PACE,
    (entry) => {
      shown.push(entry)
      return () => {}
    },
    start,
    {
      mode: 'drive',
      awaitGesture: (target) => new Promise((make) => asked.push({ target, make })),
      showEmphasis: () => () => {},
    },
  )
  return { backend, asked, shown }
}

/** Makes every gesture the replay asks for, to its end. */
async function driveToEnd({ backend, asked }: ReturnType<typeof driven>) {
  let made = 0
  let ended = false
  void backend.finished.then(() => (ended = true))
  while (!ended) {
    await vi.waitFor(() => expect(ended || asked.length > made).toBe(true))
    while (made < asked.length) {
      asked[made].make()
      made += 1
    }
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

test('the folder is listed without tracks until the replay loads them, then with them under it', async () => {
  const folderOnly = { ...recording, events: recording.events.slice(0, 1) }
  const opened = createDemoBackend(folderOnly, PACE, noEntry)
  await opened.finished
  expect((await listed(opened))[0]).toMatchObject({
    id: 'demo',
    folder: true,
    folder_lender: null,
    folder_id: null,
    track: null,
  })

  const backend = createDemoBackend(recording, PACE, noEntry)
  await backend.finished
  const checks = await listed(backend)
  expect(checks[0]).toMatchObject({ id: 'demo', folder: true, folder_lender: "בנק א'" })
  const track = (line: object) => ['demo', expect.objectContaining(line)]
  expect(checks.slice(1, 4).map((check) => [check.folder_id, check.track])).toEqual([
    track({ name: 'מסלול 1', rate_kind: 'fixed', first_payment: '2565.10' }),
    track({ name: 'מסלול 2', rate_kind: 'prime', total_paid: '462269.13' }),
    track({ name: 'מסלול 3', rate_kind: 'fixed', rate_today: '3.59' }),
  ])
})

test('each recorded track carries its position', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  await backend.finished
  const tracks = (await listed(backend)).filter((check) => check.folder_id === 'demo')
  expect(tracks.map((check) => [check.track?.name, check.track?.position])).toEqual([
    ['מסלול 1', 1],
    ['מסלול 2', 2],
    ['מסלול 3', 3],
  ])
})

test('the earlier folder is listed from the start with its tracks, older than the demo', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry, 0, {
    mode: 'drive',
    awaitGesture: () => new Promise(() => {}),
    showEmphasis: () => () => {},
  })
  const [demo, earlier, ...tracks] = await listed(backend)
  expect(demo).toMatchObject({ id: 'demo', folder: false, messages: null })
  expect(earlier).toMatchObject({ id: 'demo-earlier', folder: true, folder_lender: "בנק א'" })
  expect(Date.parse(earlier.messages!.last_at)).toBeLessThan(Date.parse(demo.created_at))
  expect(tracks.map((check) => check.folder_id)).toEqual(Array(3).fill('demo-earlier'))
  expect(trackSums(tracks)).toMatchObject({ monthly: '4970.29', repaid: '1988324.34' })
})

test("the earlier folder's stream and its tracks' send their whole history at once", async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  const folder = new backend.EventSource('/api/checks/demo-earlier/events')
  const shown: string[] = []
  folder.addEventListener('refinance.shown', (frame) => shown.push(frame.lastEventId))
  const [track] = recording.earlier!.tracks
  const stream = new backend.EventSource(`/api/checks/${track.id}/events`)
  let source = ''
  stream.addEventListener('track.loaded', (frame) => {
    ;({ source_check_id: source } = JSON.parse(frame.data))
  })
  await vi.waitFor(() => expect(shown).toHaveLength(1))
  expect(source).toBe('demo-earlier')
  const view = await (await backend.fetch('/api/checks/demo-earlier')).json()
  expect(view).toMatchObject({ id: 'demo-earlier', folder: true, folder_lender: "בנק א'" })
})

test("a track's stream sends its whole history at once, naming the demo's folder as its source", async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  const [track] = recording.tracks!
  const stream = new backend.EventSource(`/api/checks/${track.id}/events`)
  const frames: string[] = []
  let source = ''
  let at: unknown
  for (const type of ['message.user', 'track.loaded', 'recommendation.presented']) {
    stream.addEventListener(type, (frame) => {
      frames.push(`${frame.type}:${frame.lastEventId}`)
      if (type === 'track.loaded') ({ source_check_id: source, at } = JSON.parse(frame.data))
    })
  }
  await vi.waitFor(() =>
    expect(frames).toEqual(['message.user:1', 'track.loaded:2', 'recommendation.presented:6']),
  )
  expect(source).toBe('demo')
  expect(at).toEqual(expect.any(String))
})

test('the account data holds the averages the plan form hints at, and the plan is accepted', async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  const data = await (await backend.fetch('/api/account-data')).json()
  expect(data.mortgage_plan_rates).toEqual({
    fixed_rate: '4.62',
    linked_rate: '3.29',
    prime_margin: '-0.59',
  })
  for (const route of ['folder', 'mortgage-plan']) {
    const answer = await backend.fetch(`/api/checks/demo/${route}`, { method: 'POST' })
    expect(answer.status).toBe(202)
  }
})

test("a track's note reads its folder's view, titled by the bank", async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  await backend.finished
  const view = await (await backend.fetch('/api/checks/demo')).json()
  expect(view).toMatchObject({ id: 'demo', folder: true, folder_lender: "בנק א'", loan: null })
})

test('the replay has four steps: the folder, its plan, the earlier folder opened, and the plan again', () => {
  const { backend } = driven()
  expect(backend.sends).toBe(4)
  expect(backend.step().total).toBe(4)
})

test("driving, the gestures end with a press on the earlier folder's row, then on the planned one's", async () => {
  const run = driven()
  await driveToEnd(run)
  const targets = run.asked.map(({ target }) => target)
  expect(targets[0]).toEqual({ tick: 2, within: '.opening-card' })
  expect(targets).toContainEqual({ box: MORTGAGE_PLAN_FORM.offer.lender, value: "בנק א'" })
  expect(targets.slice(-6)).toEqual([
    { sends: '.plan-form' },
    ...EARLIER_OPENED,
    ...PLANNED_OPENED,
  ])
  expect(run.shown.slice(-5)).toEqual([...EARLIER_OPENED, ...PLANNED_OPENED])
  expect(run.backend.progress()).toEqual({ done: targets.length, total: targets.length })
})

test('a replay from its start reaches the plan form open, and opens nothing itself', async () => {
  const run = driven()
  await driveToEnd(run)
  expect(run.shown).not.toContainEqual(PLAN_FORM_OPEN[0])
})

test('driving, the plan is step 2: it starts again at the open plan form', async () => {
  const { backend, asked, shown } = driven({ step: 2 })
  await vi.waitFor(() => expect(asked).toHaveLength(1))
  expect(shown).toEqual(PLAN_FORM_OPEN)
  expect(backend.step()).toEqual({ current: 2, total: 4 })
  expect(asked[0].target).toEqual({ press: CONTINUE, within: '.plan-form' })
  expect((await listed(backend))[1].id).toBe('demo-earlier')
})

test('driving, step 3 waits on the earlier folder, with the plan already played', async () => {
  const { backend, asked } = driven({ step: 3 })
  await vi.waitFor(() => expect(asked).toHaveLength(1))
  expect(backend.step()).toEqual({ current: 3, total: 4 })
  expect(asked[0].target).toEqual(EARLIER_OPENED[0])
  expect((await listed(backend))[0]).toMatchObject({ id: 'demo', folder_lender: "בנק א'" })
})

test('driving, the last step waits on the way back to the planned folder', async () => {
  const { backend, asked } = driven({ step: 4 })
  await vi.waitFor(() => expect(asked).toHaveLength(1))
  expect(backend.step()).toEqual({ current: 4, total: 4 })
  expect(asked[0].target).toEqual(PLANNED_OPENED[0])
})

test("watching, the replay ends on the list's tab, after a press on the earlier folder's row and one on the planned folder's", async () => {
  const shown: Entry[] = []
  const backend = createDemoBackend(recording, PACE, (entry) => {
    shown.push(entry)
    return () => {}
  })
  await backend.finished
  expect(shown.slice(-8, -6)).toEqual([{ points: EARLIER_OPENED[1] }, EARLIER_OPENED[1]])
  expect(shown.slice(-4, -2)).toEqual([{ points: PLANNED_OPENED[1] }, PLANNED_OPENED[1]])
  expect(shown.slice(-2)).toEqual([{ points: PLANNED_OPENED[2] }, PLANNED_OPENED[2]])
})

test('the replay ends a pause after the earlier folder is opened, once the page shows it', async () => {
  let pressedAt = 0
  const backend = createDemoBackend({ ...recording }, { ...PACE, pauseMs: 60 }, (entry) => {
    if (!('points' in entry) && 'press' in entry) pressedAt = performance.now()
    return () => {}
  })
  await backend.finished
  expect(performance.now() - pressedAt).toBeGreaterThanOrEqual(50)
})

test("the end panel's figures are the recording's: both folders' sums, terms and gaps", async () => {
  const backend = createDemoBackend(recording, PACE, noEntry)
  await backend.finished
  const checks = await listed(backend)
  const sums = (folder: string) => trackSums(checks.filter((check) => check.folder_id === folder))
  const of = (events: Recording['events']) => {
    const planned = events.find((event) => event.type === 'mortgage.planned')
    const compared = events.find((event) => event.type === 'refinance.shown')
    if (planned === undefined || compared === undefined) throw new Error('a folder has no plan')
    return { months: planned.data.term_months, gap: compared.data.totals.difference! }
  }
  const [now, before] = [of(recording.events), of(recording.earlier!.events)]
  const [payment, gap] = DEMO_ENDED.demos.mortgage.lessons.map((lesson) => lesson.said)
  for (const folder of ['demo-earlier', 'demo']) {
    expect(payment).toContain(formatShekels(sums(folder).monthly!))
    expect(payment).toContain(formatShekels(sums(folder).repaid!))
  }
  expect(payment).toContain(`מ-${before.months / 12} שנים ל-${now.months / 12},`)
  expect(gap).toContain(formatShekels(before.gap))
  expect(gap).toContain(formatShekels(now.gap))
  expect(DEMO_ENDED.demos.mortgage.lessons.map((lesson) => lesson.steps)).toEqual([[2], [3, 4]])
})
