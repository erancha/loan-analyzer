import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import type {
  CheckSummary,
  FolderSummary,
  LoanCheckSummary,
  TrackCheckSummary,
  User,
} from '../api/types.ts'
import { FakeEventSource } from '../test/fakeEventSource.ts'
import { checkTitle, FOLD_TITLE, FOLDER_TITLE, TO_CARD } from '../check/copy.ts'
import {
  assistantMessage,
  awaitingAvis,
  financesUpdated,
  loan,
  loanSet,
  offerAwaiting,
  optionFixed36,
  optionPrime36,
  questionAsked,
  tracksAdded,
  recommendationPrime,
  turnStatus,
  userMessage,
  withSeq,
  MARKET_RATES,
  listedCheck,
  listedFolder,
  listedRolling,
  listedTrack,
  optionBalloon,
  optionRegular,
  rollingRecommended,
  rollingSet,
  statusShown,
  totalled,
} from '../test/fixtures.ts'
import {
  ARCHIVE_WHILE_ANSWERING,
  archiveFailed,
  FOLDER_TRACKS_TITLE,
  openTrack,
} from './copy.ts'
import { restoreScrollIntoView, stubScrollIntoView } from '../test/scrollIntoView.ts'
import { Shell } from './Shell.tsx'
import { wholeText } from '../test/wholeText.ts'

const LOAN_TITLE = checkTitle(loan)
const dana: User = {
  id: '1001',
  email: 'dana@example.com',
  name: 'Dana',
  messages: { limit: 20, left: 20, next_free: null },
}

const NO_FINANCES = { net_fixed_income: null, fixed_expenses: null }

/** A check the person wrote to on the day it was made, unless over says otherwise. */
function summary(
  id: string,
  created_at: string,
  over: Parameters<typeof listedCheck>[2] = {},
): CheckSummary {
  return listedCheck(id, created_at, {
    messages: { first_at: created_at, last_at: created_at },
    ...over,
  })
}

const RECOMMENDATION = {} as LoanCheckSummary['recommendation']

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status })
}

/** Stubs fetch: the account's data answers from `lists` in turn (the last repeats), as the list's
 * live checks and the count of its archived ones; the archived checks answer from the list the
 * account's data served last. */
function stubApi(
  lists: Array<CheckSummary[] | Response>,
  create: () => Response = () => jsonResponse(201, { id: 'new' }),
) {
  let served = 0
  const fetchStub = vi.fn((path: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    if (path === '/api/account-data' && method === 'GET') {
      const next = lists[Math.min(served++, lists.length - 1)]
      return Promise.resolve(
        next instanceof Response
          ? next
          : jsonResponse(200, {
              checks: totalled(next.filter((check) => !check.archived)),
              archived_count: next.filter((check) => check.archived).length,
              market_rates: MARKET_RATES,
              finances: NO_FINANCES,
            }),
      )
    }
    if (path === '/api/archived-checks' && method === 'GET') {
      const last = lists[Math.min(served, lists.length) - 1]
      if (last instanceof Response) throw new Error('the archived checks follow a served list')
      return Promise.resolve(jsonResponse(200, totalled(last.filter((check) => check.archived))))
    }
    if (path === '/api/checks' && method === 'POST') return Promise.resolve(create())
    if (method === 'DELETE') return Promise.resolve(new Response(null, { status: 204 }))
    if (/\/(archive|restore)$/.test(path) && method === 'POST') {
      return Promise.resolve(new Response(null, { status: 204 }))
    }
    if (path.endsWith('/clone') && method === 'POST') {
      return Promise.resolve(jsonResponse(201, { id: 'copy' }))
    }
    return Promise.reject(new Error(`unexpected request ${method} ${path}`))
  })
  vi.stubGlobal('fetch', fetchStub)
  return fetchStub
}

/** Unfolds the archived group, where the restore icons are. */
async function openArchive(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByText(/^בדיקות בארכיון/))
}

const ARCHIVED = { archived: true }

function openedStreams(): string[] {
  return FakeEventSource.instances.map((source) => source.url)
}

beforeEach(() => {
  FakeEventSource.reset()
  vi.stubGlobal('EventSource', FakeEventSource)
  window.history.replaceState(null, '', '/')
})
// A page still mounting opens its check's stream, so it unmounts before the stubs go.
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  restoreScrollIntoView()
})

test('the account menu names the person and signs out', async () => {
  stubApi([[summary('a', '2026-01-01T00:00:00Z')]])
  const onSignOut = vi.fn()
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={onSignOut} onMessagesChanged={vi.fn()} />)

  expect(screen.getByRole('heading', { level: 1, name: 'עוזר אישי לניתוח ותכנון הלוואות' })).toBeInTheDocument()
  expect(screen.queryByText('Dana')).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'תפריט חשבון' }))
  expect(screen.getByText('Dana')).toBeInTheDocument()
  expect(screen.getByText('dana@example.com')).toBeInTheDocument()
  await user.click(screen.getByRole('menuitem', { name: 'התנתקות' }))
  expect(onSignOut).toHaveBeenCalledOnce()
  expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  await waitFor(() => expect(window.location.hash).toBe(''))
})

test('the account menu closes on Escape and on a press outside it', async () => {
  stubApi([[], [summary('new', '2026-02-01T00:00:00Z')]])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await user.click(screen.getByRole('button', { name: 'תפריט חשבון' }))
  await user.keyboard('{Escape}')
  expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'תפריט חשבון' }))
  await user.click(screen.getByRole('heading', { level: 1 }))
  expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  await waitFor(() => expect(window.location.hash).toBe('#check=new'))
})

test('the account menu falls back to the email, then the id', async () => {
  stubApi([[], [summary('new', '2026-02-01T00:00:00Z')]])
  const user = userEvent.setup()
  const { rerender } = render(
    <Shell user={{ ...dana, name: null }} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />,
  )
  await user.click(screen.getByRole('button', { name: 'תפריט חשבון' }))
  expect(screen.getByText('dana@example.com')).toBeInTheDocument()
  const nameless = { ...dana, id: '7', email: null, name: null }
  rerender(<Shell user={nameless} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  expect(screen.getByText('7')).toBeInTheDocument()
  await waitFor(() => expect(window.location.hash).toBe('#check=new'))
})

test('no checks: a new check is created and opened', async () => {
  const fetchStub = stubApi([[], [summary('new', '2026-02-01T00:00:00Z')]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/new/events']))
  expect(window.location.hash).toBe('#check=new')
  const posts = fetchStub.mock.calls.filter(([p, i]) => p === '/api/checks' && i?.method === 'POST')
  expect(posts).toHaveLength(1)
})

test('with an unused live check, the new-check button is disabled', async () => {
  stubApi([
    [
      summary('a', '2026-01-01T00:00:00Z'),
      summary('empty', '2026-02-01T00:00:00Z', { messages: null }),
    ],
  ])
  window.history.replaceState(null, '', '#check=a')
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/a/events']))
  expect(screen.getByRole('button', { name: 'פתיחת בדיקה חדשה' })).toBeDisabled()
})

test('lists checks with their loan title and recommendation chip; the newest opens', async () => {
  stubApi([
    [
      summary('old', '2026-01-01T00:00:00Z', {
        loan,
        recommendation: RECOMMENDATION,
        compares_options: true,
      }),
      summary('new', '2026-03-01T00:00:00Z'),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const items = within(list).getAllByRole('listitem')
  expect(items).toHaveLength(2)
  const old = items.find((item) => within(item).queryByText('המלצה מוכנה'))!
  expect(old).toHaveTextContent('רכב · הלוואה רגילה · 29,000 ₪')
  const fresh = items.find((item) => item !== old)!
  expect(fresh).toHaveTextContent('בדיקה חדשה')
  expect(fresh.querySelector('[aria-current="true"]')).not.toBeNull()
  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/new/events']))
  expect(window.location.hash).toBe('#check=new')
})

test('a check with messages shows the day of its first and the day and minute of its latest', async () => {
  const first = new Date(2026, 11, 15, 18, 40)
  const last = new Date(2026, 11, 16, 12, 52, 28)
  stubApi([
    [
      summary('dated', '2026-03-01T00:00:00Z', {
        messages: { first_at: first.toISOString(), last_at: last.toISOString() },
      }),
      summary('empty', '2026-02-01T00:00:00Z', { messages: null }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const dates = list.querySelectorAll('.check-dates')
  expect(dates).toHaveLength(1)
  expect(dates[0]).toHaveTextContent('15.12.2026 עד 16.12.2026 12:52')
})

test('picking a check opens its recommendation if it has one, else its chat', async () => {
  stubApi([
    [
      summary('ready', '2026-03-01T00:00:00Z', { loan, recommendation: RECOMMENDATION }),
      summary('open', '2026-01-01T00:00:00Z', { loan }),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const [ready, open] = within(list).getAllByRole('listitem')
  await user.click(screen.getByRole('tab', { name: 'בדיקות' }))

  await user.click(within(ready).getAllByRole('button')[0])
  expect(document.querySelector('.check-page')).toHaveAttribute('data-active-pane', 'card')
  await user.click(within(open).getAllByRole('button')[0])
  expect(document.querySelector('.check-page')).toHaveAttribute('data-active-pane', 'chat')
})

test('the open check scrolls into view in the list once each time another check opens', async () => {
  stubApi([
    [
      summary('newest', '2026-03-01T00:00:00Z', { loan }),
      summary('older', '2026-01-01T00:00:00Z', { loan }),
    ],
  ])
  const scrolled = stubScrollIntoView()
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  // Each item's button is named by its title's element, whose id holds the check's id.
  const scrolledChecks = () =>
    (scrolled.mock.contexts as Element[]).map((item) =>
      item.getAttribute('aria-labelledby')!.includes('newest-title') ? 'newest' : 'older',
    )
  await waitFor(() => expect(scrolled).toHaveBeenCalledOnce())

  await user.click(within(within(list).getAllByRole('listitem')[1]).getAllByRole('button')[0])

  await waitFor(() => expect(scrolled).toHaveBeenCalledTimes(2))
  expect(scrolledChecks()).toEqual(['newest', 'older'])
  expect(scrolled.mock.calls[1]).toEqual([{ block: 'nearest' }])
})

test('the ready chip is for a comparison: examples and one offer alone have their own', async () => {
  stubApi([
    [
      summary('examples', '2026-03-01T00:00:00Z', {
        loan,
        recommendation: RECOMMENDATION,
        recommends_examples_only: true,
      }),
      summary('offers', '2026-02-01T00:00:00Z', {
        loan,
        recommendation: RECOMMENDATION,
        compares_options: true,
      }),
      summary('offer', '2026-01-01T00:00:00Z', { loan, recommendation: RECOMMENDATION }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const [examples, offers, offer] = within(list).getAllByRole('listitem')
  expect(within(examples).queryByText('המלצה מוכנה')).not.toBeInTheDocument()
  expect(within(examples).getByText('דוגמא')).toBeInTheDocument()
  expect(within(offers).getByText('המלצה מוכנה')).toHaveClass('chip', 'chip-green')
  expect(within(offers).queryByText('דוגמא')).not.toBeInTheDocument()
  // One real offer alone is evaluated, not recommended.
  expect(within(offer).getByText('הצעה נבדקה')).toHaveClass('chip', 'chip-green')
  expect(within(offer).queryByText('המלצה מוכנה')).not.toBeInTheDocument()
})

test('the hash selects a check; clicking another switches stream and hash', async () => {
  stubApi([[summary('a', '2026-01-01T00:00:00Z'), summary('b', '2026-03-01T00:00:00Z')]])
  window.history.replaceState(null, '', '#check=a')
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/a/events']))
  const [newest] = screen.getAllByRole('listitem')
  await user.click(within(newest).getByRole('button', { name: 'בדיקה חדשה' }))

  await waitFor(() => expect(window.location.hash).toBe('#check=b'))
  expect(openedStreams()).toEqual(['/api/checks/a/events', '/api/checks/b/events'])
})

test('a hash naming an unknown check falls back to the newest and rewrites the hash', async () => {
  stubApi([[summary('a', '2026-01-01T00:00:00Z'), summary('b', '2026-03-01T00:00:00Z')]])
  window.history.replaceState(null, '', '#check=gone')
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/b/events']))
  expect(window.location.hash).toBe('#check=b')
})

test('the list orders checks by their latest message, newest first', async () => {
  stubApi([
    [
      summary('created-later', '2026-03-01T00:00:00Z'),
      summary('written-later', '2026-01-01T00:00:00Z', {
        loan,
        messages: { first_at: '2026-01-01T00:00:00Z', last_at: '2026-04-01T00:00:00Z' },
      }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  expect(within(list).getAllByRole('listitem')[0]).toHaveTextContent('29,000')
  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/written-later/events']))
})

test('with no check in the hash the newest live check opens, past a newer archived one', async () => {
  stubApi([
    [
      summary('live', '2026-01-01T00:00:00Z'),
      summary('shelved', '2026-03-01T00:00:00Z', { archived: true }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/live/events']))
  expect(window.location.hash).toBe('#check=live')
})

test('the link under the reply that presents a recommendation shows the recommendation pane', async () => {
  stubApi([[summary('a', '2026-01-01T00:00:00Z')]])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/a/events']))
  const stream = FakeEventSource.last()
  const events = [
    userMessage(1, 'אפשר לראות דוגמאות?'),
    withSeq(optionPrime36, 2),
    withSeq(optionFixed36, 3),
    withSeq(recommendationPrime, 4),
    assistantMessage(5, 'a1', 'הנה ההמלצה'),
    turnStatus(6, 'idle'),
  ]
  act(() => {
    for (const event of events) {
      stream.emit(event.type, JSON.stringify(event.data), String(event.seq))
    }
  })
  const page = document.querySelector('.check-page')!
  expect(page).toHaveAttribute('data-active-pane', 'chat')

  stubScrollIntoView()
  await user.click(screen.getByRole('button', { name: TO_CARD }))

  expect(page).toHaveAttribute('data-active-pane', 'card')
  expect(screen.getByRole('tab', { name: 'המלצה' })).toHaveAttribute('aria-selected', 'true')
  await waitFor(() => expect(document.querySelector('details.fold')).toHaveClass('fold-flash'))
  restoreScrollIntoView()
})

test('the link under a recommendation names the table it leads to', () => {
  expect(TO_CARD).toContain(FOLD_TITLE)
})

/** Gives the open check a saved option, which enables the recommendation tab. */
async function holdAnOption() {
  await waitFor(() => expect(openedStreams()).not.toEqual([]))
  const event = withSeq(optionPrime36, 1)
  act(() => {
    FakeEventSource.last().emit(event.type, JSON.stringify(event.data), String(event.seq))
  })
}

test('the recommendation tab is disabled until the check holds an option', async () => {
  stubApi([[summary('a', '2026-01-01T00:00:00Z')]])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const page = document.querySelector('.check-page')!
  const card = screen.getByRole('tab', { name: 'המלצה' })

  expect(card).toBeDisabled()
  await user.click(card)
  expect(page).toHaveAttribute('data-active-pane', 'chat')
  fireEvent.touchStart(page, { touches: [{ clientX: 500, clientY: 300 }] })
  fireEvent.touchEnd(page, { changedTouches: [{ clientX: 600, clientY: 300 }] })
  expect(page).toHaveAttribute('data-active-pane', 'side')

  await holdAnOption()
  expect(card).toBeEnabled()
})

test('the tab bar switches the active pane', async () => {
  stubApi([[summary('a', '2026-01-01T00:00:00Z')]])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  await holdAnOption()
  const page = document.querySelector('.check-page')!

  expect(page).toHaveAttribute('data-active-pane', 'chat')
  expect(screen.getByRole('tab', { name: 'שיחה' })).toHaveAttribute('aria-selected', 'true')
  await user.click(screen.getByRole('tab', { name: 'המלצה' }))
  expect(page).toHaveAttribute('data-active-pane', 'card')
  expect(screen.getByRole('tab', { name: 'המלצה' })).toHaveAttribute('aria-selected', 'true')
  await user.click(screen.getByRole('tab', { name: 'בדיקות' }))
  expect(page).toHaveAttribute('data-active-pane', 'side')
})

test('a sideways swipe moves through the panes in Hebrew order, around the tab bar', async () => {
  stubApi([[summary('a', '2026-01-01T00:00:00Z')]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  await holdAnOption()
  const page = document.querySelector('.check-page')!
  const swipe = (dx: number, dy = 0, at: Element = page, x = 500) => {
    fireEvent.touchStart(at, { touches: [{ clientX: x, clientY: 300 }] })
    fireEvent.touchEnd(at, { changedTouches: [{ clientX: x + dx, clientY: 300 + dy }] })
  }

  swipe(100)
  expect(page).toHaveAttribute('data-active-pane', 'card')
  swipe(100)
  expect(page).toHaveAttribute('data-active-pane', 'side')
  swipe(-100)
  expect(page).toHaveAttribute('data-active-pane', 'card')
  swipe(-100)
  expect(page).toHaveAttribute('data-active-pane', 'chat')
  expect(screen.getByRole('tab', { name: 'שיחה' })).toHaveAttribute('aria-selected', 'true')
})

test('a short, vertical, edge or in-scroller swipe leaves the pane alone', async () => {
  stubApi([[summary('a', '2026-01-01T00:00:00Z')]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const page = document.querySelector('.check-page')!
  const swipe = (dx: number, dy: number, at: Element, x = 500) => {
    fireEvent.touchStart(at, { touches: [{ clientX: x, clientY: 300 }] })
    fireEvent.touchEnd(at, { changedTouches: [{ clientX: x + dx, clientY: 300 + dy }] })
  }
  const scroller = document.createElement('div')
  scroller.style.overflowX = 'auto'
  Object.defineProperty(scroller, 'scrollWidth', { value: 800 })
  Object.defineProperty(scroller, 'clientWidth', { value: 300 })
  page.append(scroller)

  swipe(40, 0, page)
  swipe(100, 80, page)
  swipe(100, 0, page, 10)
  swipe(100, 0, scroller)
  expect(page).toHaveAttribute('data-active-pane', 'chat')
})

test('the side tab is named בדיקות', async () => {
  stubApi([[summary('a', '2026-01-01T00:00:00Z')]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  expect(screen.getByRole('tab', { name: 'בדיקות' })).toBeInTheDocument()
  expect(screen.queryByRole('tab', { name: 'פרופיל' })).not.toBeInTheDocument()
})

test('a failing list shows an alert', async () => {
  stubApi([jsonResponse(500, { detail: 'db down' })])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  expect(await screen.findByRole('alert')).toHaveTextContent('לא הצלחנו לטעון את הבדיקות: db down')
})

test('a failing create is reported; its button tries again', async () => {
  const fetchStub = stubApi([[]], () => jsonResponse(500, { detail: 'no room' }))
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  expect(await screen.findByRole('alert')).toHaveTextContent('לא הצלחנו לפתוח בדיקה חדשה: no room')
  await user.click(screen.getByRole('button', { name: 'פתיחת בדיקה חדשה' }))

  const posts = () =>
    fetchStub.mock.calls.filter(([p, i]) => p === '/api/checks' && i?.method === 'POST')
  await waitFor(() => expect(posts()).toHaveLength(2))
  expect(openedStreams()).toEqual([])
})

test('a refresh answered late does not overwrite a newer list', async () => {
  const listAnswers: Array<(response: Response) => void> = []
  vi.stubGlobal(
    'fetch',
    vi.fn((_path: string, init?: RequestInit) => {
      if (init?.method === 'POST') return Promise.resolve(jsonResponse(201, { id: 'n' }))
      return new Promise<Response>((resolve) => listAnswers.push(resolve))
    }),
  )
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await waitFor(() => expect(listAnswers).toHaveLength(1))
  const listed = (checks: CheckSummary[]) =>
    jsonResponse(200, { checks, market_rates: MARKET_RATES, finances: NO_FINANCES })
  const a = summary('a', '2026-01-01T00:00:00Z')
  listAnswers[0](listed([a]))
  const create = await screen.findByRole('button', { name: 'פתיחת בדיקה חדשה' })
  await user.click(create)
  await waitFor(() => expect(listAnswers).toHaveLength(2))
  // Any change of a check asks for the list again; archiving one is such a change.
  await user.click(screen.getByRole('button', { name: /^העברה לארכיון/ }))
  await waitFor(() => expect(listAnswers).toHaveLength(3))

  listAnswers[2](listed([summary('n', '2026-02-01T00:00:00Z'), a]))
  await waitFor(() => expect(window.location.hash).toBe('#check=n'))
  listAnswers[1](listed([a]))
  await waitFor(() => expect(screen.getAllByRole('navigation')).not.toHaveLength(0))
  expect(window.location.hash).toBe('#check=n')
  expect(openedStreams().at(-1)).toBe('/api/checks/n/events')
})

test('no check offers a delete icon: live, not yet started, or archived', async () => {
  stubApi([
    [
      summary('empty', '2026-03-01T00:00:00Z', { messages: null }),
      summary('live', '2026-02-01T00:00:00Z', { loan }),
      summary('old', '2026-01-01T00:00:00Z', { loan, ...ARCHIVED }),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await openArchive(user)

  expect(await screen.findByRole('button', { name: `שחזור מהארכיון: ${LOAN_TITLE}` })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^מחיקת הבדיקה/ })).not.toBeInTheDocument()
})

test('the duplicate icon clones a check and opens the copy', async () => {
  const fetchStub = stubApi([
    [summary('old', '2026-01-01T00:00:00Z', { loan })],
    [
      summary('old', '2026-01-01T00:00:00Z', { loan }),
      summary('copy', '2026-02-01T00:00:00Z', { loan }),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await user.click(await screen.findByRole('button', { name: `שכפול הבדיקה: ${LOAN_TITLE}` }))

  await waitFor(() => expect(window.location.hash).toBe('#check=copy'))
  const clones = fetchStub.mock.calls.filter(([p]) => p === '/api/checks/old/clone')
  expect(clones).toHaveLength(1)
})

test('an archived check is grouped and marked archived only, not ready', async () => {
  stubApi([
    [
      summary('old', '2026-01-01T00:00:00Z', {
        loan,
        archived: true,
        recommendation: RECOMMENDATION,
      }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  expect(within(list).getByText('בדיקות בארכיון (1)')).toBeInTheDocument()
  expect(within(list).getByText('בארכיון')).toHaveClass('chip', 'chip-gray')
  expect(within(list).queryByText('המלצה מוכנה')).not.toBeInTheDocument()
})

test('archived checks are counted in a collapsed section and fetched when it first unfolds', async () => {
  const fetchStub = stubApi([
    [
      summary('live', '2026-03-01T00:00:00Z'),
      summary('gone-1', '2026-02-01T00:00:00Z', { archived: true }),
      summary('gone-2', '2026-01-01T00:00:00Z', { archived: true }),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const group = list.querySelector<HTMLDetailsElement>('details.checks-archived')!
  expect(group).not.toHaveAttribute('open')
  expect(within(group).getByText('בדיקות בארכיון (2)')).toBeInTheDocument()
  expect(within(group).queryAllByRole('listitem', { hidden: true })).toHaveLength(0)
  const live = within(list).getAllByRole('listitem').filter((item) => !group.contains(item))
  expect(live).toHaveLength(1)
  const archivedRequests = () =>
    fetchStub.mock.calls.filter(([path]) => path === '/api/archived-checks').length
  expect(archivedRequests()).toBe(0)

  await user.click(within(group).getByText('בדיקות בארכיון (2)'))
  expect(group).toHaveAttribute('open')
  await waitFor(() => expect(within(group).getAllByRole('listitem')).toHaveLength(2))

  await user.click(within(group).getByText('בדיקות בארכיון (2)'))
  await user.click(within(group).getByText('בדיקות בארכיון (2)'))
  expect(group).toHaveAttribute('open')
  expect(archivedRequests()).toBe(1)
})

test('a page that loads on live checks never asks for the archived ones', async () => {
  const fetchStub = stubApi([
    [
      summary('live', '2026-03-01T00:00:00Z'),
      summary('gone', '2026-02-01T00:00:00Z', { archived: true }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/live/events']))
  expect(fetchStub.mock.calls.map(([path]) => path)).toEqual(['/api/account-data'])
})

test('a chevron folds away the live checks after the newest; folding over the open check opens the newest', async () => {
  window.history.replaceState(null, '', '#check=older')
  stubApi([
    [
      summary('newest', '2026-03-01T00:00:00Z'),
      summary('older', '2026-02-01T00:00:00Z'),
      summary('oldest', '2026-01-01T00:00:00Z'),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const list = () => screen.getByRole('navigation', { name: 'הבדיקות שלי' })
  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/older/events']))
  expect(within(list()).getAllByRole('listitem')).toHaveLength(3)

  await user.click(within(list()).getByRole('button', { name: 'הצגת פחות בדיקות' }))
  await waitFor(() => expect(openedStreams()).toContain('/api/checks/newest/events'))
  await waitFor(() => expect(within(list()).getAllByRole('listitem')).toHaveLength(1))

  await user.click(within(list()).getByRole('button', { name: 'הצגת 2 בדיקות נוספות' }))
  expect(within(list()).getAllByRole('listitem')).toHaveLength(3)
})

test('a new check stays in view with the newest used check when the rest are folded away', async () => {
  stubApi([
    [
      summary('empty', '2026-03-01T00:00:00Z', { messages: null }),
      summary('used', '2026-02-01T00:00:00Z', { loan }),
      summary('oldest', '2026-01-01T00:00:00Z'),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  await user.click(within(list).getByRole('button', { name: 'הצגת פחות בדיקות' }))
  const items = within(list).getAllByRole('listitem')
  expect(items).toHaveLength(2)
  expect(items[1]).toHaveTextContent(LOAN_TITLE)
  expect(within(list).getByRole('button', { name: 'הצגת בדיקה נוספת' })).toBeInTheDocument()
})

test('the cancel icon deletes a new check and opens the newest check left', async () => {
  const used = summary('used', '2026-02-01T00:00:00Z', { loan })
  const fetchStub = stubApi([
    [summary('empty', '2026-03-01T00:00:00Z', { messages: null }), used],
    [used],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await user.click(await screen.findByRole('button', { name: 'ביטול הבדיקה החדשה' }))

  await waitFor(() => expect(window.location.hash).toBe('#check=used'))
  expect(fetchStub).toHaveBeenCalledWith(
    '/api/checks/empty',
    expect.objectContaining({ method: 'DELETE' }),
  )
  expect(screen.queryByRole('button', { name: 'ביטול הבדיקה החדשה' })).not.toBeInTheDocument()
})

/** Holds back the requests held picks, each until the returned function answers them all. */
function holdBack(
  fetchStub: ReturnType<typeof stubApi>,
  held: (path: string, method: string) => boolean,
): () => void {
  const answer = fetchStub.getMockImplementation()
  if (answer === undefined) throw new Error('the stub answers requests')
  const waiting: Array<() => void> = []
  fetchStub.mockImplementation((path: string, init?: RequestInit) => {
    if (!held(path, init?.method ?? 'GET')) return answer(path, init)
    return new Promise<Response>((resolve) => waiting.push(() => resolve(answer(path, init))))
  })
  return () => waiting.splice(0).forEach((release) => release())
}

const NEW_CHECK_BUTTON = { name: 'פתיחת בדיקה חדשה' }
const CANCEL_BUTTON = { name: 'ביטול הבדיקה החדשה' }

test('a second click on the new-check button while a check is created adds no other', async () => {
  const used = summary('used', '2026-02-01T00:00:00Z', { loan })
  const fetchStub = stubApi([
    [used],
    [summary('new', '2026-03-01T00:00:00Z', { messages: null }), used],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await waitFor(() => expect(window.location.hash).toBe('#check=used'))
  const release = holdBack(fetchStub, (path, method) => path === '/api/checks' && method === 'POST')

  await user.click(screen.getByRole('button', NEW_CHECK_BUTTON))
  expect(screen.getByRole('button', NEW_CHECK_BUTTON)).toBeDisabled()
  await user.click(screen.getByRole('button', NEW_CHECK_BUTTON))
  release()

  await waitFor(() => expect(window.location.hash).toBe('#check=new'))
  const posts = fetchStub.mock.calls.filter(([p, i]) => p === '/api/checks' && i?.method === 'POST')
  expect(posts).toHaveLength(1)
})

test('a new check is listed and opened before the list is loaded again', async () => {
  const used = summary('used', '2026-02-01T00:00:00Z', { loan })
  const fetchStub = stubApi([
    [used],
    [summary('new', '2026-03-01T00:00:00Z', { messages: null }), used],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await waitFor(() => expect(window.location.hash).toBe('#check=used'))
  const release = holdBack(fetchStub, (path) => path === '/api/account-data')

  await user.click(screen.getByRole('button', NEW_CHECK_BUTTON))

  await waitFor(() => expect(window.location.hash).toBe('#check=new'))
  expect(screen.getByRole('button', CANCEL_BUTTON)).toBeInTheDocument()
  expect(screen.getByRole('button', NEW_CHECK_BUTTON)).toBeDisabled()
  release()
})

test('the cancel icon takes the new check off the list before the server answers', async () => {
  const used = summary('used', '2026-02-01T00:00:00Z', { loan })
  const fetchStub = stubApi([
    [summary('empty', '2026-03-01T00:00:00Z', { messages: null }), used],
    [used],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  const cancel = await screen.findByRole('button', CANCEL_BUTTON)
  const release = holdBack(fetchStub, (_path, method) => method === 'DELETE')

  await user.click(cancel)

  expect(screen.queryByRole('button', CANCEL_BUTTON)).not.toBeInTheDocument()
  await waitFor(() => expect(window.location.hash).toBe('#check=used'))
  release()
})

test('a cancel the server refuses is reported, and the check is listed again', async () => {
  const empty = summary('empty', '2026-03-01T00:00:00Z', { messages: null })
  const fetchStub = stubApi([[empty, summary('used', '2026-02-01T00:00:00Z', { loan })]])
  const answer = fetchStub.getMockImplementation()
  if (answer === undefined) throw new Error('the stub answers requests')
  fetchStub.mockImplementation((path: string, init?: RequestInit) =>
    init?.method === 'DELETE'
      ? Promise.resolve(jsonResponse(500, { detail: 'db down' }))
      : answer(path, init),
  )
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await user.click(await screen.findByRole('button', CANCEL_BUTTON))

  expect(await screen.findByRole('alert')).toHaveTextContent('db down')
  expect(await screen.findByRole('button', CANCEL_BUTTON)).toBeInTheDocument()
})

test('a new check that is the only check has no cancel icon', async () => {
  stubApi([[summary('empty', '2026-03-01T00:00:00Z', { messages: null })]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  expect(screen.queryByRole('button', { name: 'ביטול הבדיקה החדשה' })).not.toBeInTheDocument()
})

test('the archived group starts collapsed even when the open check is archived', async () => {
  window.history.replaceState(null, '', '#check=gone')
  stubApi([
    [
      summary('live', '2026-03-01T00:00:00Z'),
      summary('gone', '2026-02-01T00:00:00Z', { archived: true }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/gone/events']))
  expect(list.querySelector<HTMLDetailsElement>('details.checks-archived')).not.toHaveAttribute('open')
})

test('the archived group starts unfolded when every check is archived', async () => {
  stubApi([
    [
      summary('gone-1', '2026-02-01T00:00:00Z', { archived: true }),
      summary('gone-2', '2026-01-01T00:00:00Z', { archived: true }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  expect(list.querySelector<HTMLDetailsElement>('details.checks-archived')).toHaveAttribute('open')
})

test('a live check has an archive icon; archiving refreshes the list', async () => {
  const fetchStub = stubApi([
    [summary('a', '2026-01-01T00:00:00Z')],
    [summary('new', '2026-02-01T00:00:00Z'), summary('a', '2026-01-01T00:00:00Z', ARCHIVED)],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const archive = await screen.findByRole('button', { name: 'העברה לארכיון: בדיקה חדשה' })
  await user.click(archive)

  expect(await screen.findByText('בדיקות בארכיון (1)')).toBeInTheDocument()
  expect(fetchStub).toHaveBeenCalledWith(
    '/api/checks/a/archive',
    expect.objectContaining({ method: 'POST' }),
  )
})

test('a check with a confirmed term shows it under its title', async () => {
  stubApi([
    [
      summary('termed', '2026-02-01T00:00:00Z', { loan, term_months: 72 }),
      summary('open', '2026-01-01T00:00:00Z', { loan }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const [termed, open] = await screen.findAllByRole('button', { name: new RegExp(`^${LOAN_TITLE}`) })
  expect(termed).toHaveAccessibleName(`${LOAN_TITLE} 72 חודשים`)
  expect(within(termed.closest('li')!).getByText(wholeText('72 חודשים'))).toBeInTheDocument()
  expect(open.closest('li')).not.toHaveTextContent('חודשים')
})

test('a check showing only the opening card has no duplicate or archive icon', async () => {
  stubApi([[summary('empty', '2026-01-01T00:00:00Z', { messages: null })]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  expect(await screen.findByRole('button', { name: /^בדיקה חדשה/ })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^שכפול/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^העברה לארכיון/ })).not.toBeInTheDocument()
})

test('archiving the open check opens the newest live one in its place', async () => {
  stubApi([
    [
      summary('open', '2026-03-01T00:00:00Z'),
      summary('live-new', '2026-02-01T00:00:00Z'),
      summary('live-old', '2026-01-01T00:00:00Z'),
    ],
    [
      summary('live-new', '2026-02-01T00:00:00Z'),
      summary('live-old', '2026-01-01T00:00:00Z'),
      summary('open', '2026-03-01T00:00:00Z', ARCHIVED),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await waitFor(() => expect(window.location.hash).toBe('#check=open'))

  const live = await screen.findAllByRole('button', { name: /^העברה לארכיון/ })
  await user.click(live[0])

  await waitFor(() => expect(window.location.hash).toBe('#check=live-new'))
})

test('archiving the last live check opens a new check', async () => {
  const fetchStub = stubApi([
    [summary('open', '2026-02-01T00:00:00Z'), summary('gone', '2026-01-01T00:00:00Z', ARCHIVED)],
    [
      summary('new', '2026-03-01T00:00:00Z'),
      summary('open', '2026-02-01T00:00:00Z', ARCHIVED),
      summary('gone', '2026-01-01T00:00:00Z', ARCHIVED),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await waitFor(() => expect(window.location.hash).toBe('#check=open'))

  await user.click(await screen.findByRole('button', { name: /^העברה לארכיון/ }))

  await waitFor(() => expect(window.location.hash).toBe('#check=new'))
  const posts = fetchStub.mock.calls.filter(([p, i]) => p === '/api/checks' && i?.method === 'POST')
  expect(posts).toHaveLength(1)
})

test('archiving a check that is not open keeps the open one', async () => {
  const fetchStub = stubApi([
    [summary('open', '2026-02-01T00:00:00Z'), summary('other', '2026-01-01T00:00:00Z')],
    [summary('open', '2026-02-01T00:00:00Z'), summary('other', '2026-01-01T00:00:00Z', ARCHIVED)],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await waitFor(() => expect(window.location.hash).toBe('#check=open'))

  const live = await screen.findAllByRole('button', { name: /^העברה לארכיון/ })
  await user.click(live[1])

  expect(await screen.findByText('בדיקות בארכיון (1)')).toBeInTheDocument()
  expect(window.location.hash).toBe('#check=open')
  const posts = fetchStub.mock.calls.filter(([p, i]) => p === '/api/checks' && i?.method === 'POST')
  expect(posts).toHaveLength(0)
})

/** Holds the archive request, which answers `status` once released. */
function holdArchive(fetchStub: ReturnType<typeof stubApi>, status: number): () => void {
  const answer = fetchStub.getMockImplementation()
  if (answer === undefined) throw new Error('the stub answers requests')
  let release = () => {}
  const released = new Promise<void>((resolve) => (release = resolve))
  fetchStub.mockImplementation(async (path: string, init?: RequestInit) => {
    if (!path.endsWith('/archive')) return answer(path, init)
    await released
    return status === 204 ? answer(path, init) : jsonResponse(status, { detail: 'db down' })
  })
  return () => release()
}

const ARCHIVE_BUTTONS = { name: /^העברה לארכיון/ }
const archiveButtons = () => screen.queryAllByRole('button', ARCHIVE_BUTTONS)
const accountLoads = (fetchStub: ReturnType<typeof stubApi>) =>
  fetchStub.mock.calls.filter(([path]) => path === '/api/account-data').length

async function renderOpenedOn(id: string) {
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await waitFor(() => expect(window.location.hash).toBe(`#check=${id}`))
}

test('an archived check leaves its place at the click, before the server answers', async () => {
  const newer = summary('open', '2026-02-01T00:00:00Z')
  const older = summary('older', '2026-01-01T00:00:00Z')
  const fetchStub = stubApi([[newer, older], [older, { ...newer, archived: true }]])
  const user = userEvent.setup()
  await renderOpenedOn('open')
  const release = holdArchive(fetchStub, 204)

  await user.click(archiveButtons()[0])

  expect(screen.getByText('בדיקות בארכיון (1)')).toBeInTheDocument()
  expect(archiveButtons()).toHaveLength(1)
  expect(window.location.hash).toBe('#check=older')
  expect(accountLoads(fetchStub)).toBe(1)
  release()
  await waitFor(() => expect(accountLoads(fetchStub)).toBe(2))
  expect(archiveButtons()).toHaveLength(1)
})

test.each([
  [409, ARCHIVE_WHILE_ANSWERING],
  [500, archiveFailed('db down')],
])('an archive answered %i puts the check back, reopened, and says why', async (status, line) => {
  const fetchStub = stubApi([
    [summary('open', '2026-02-01T00:00:00Z'), summary('older', '2026-01-01T00:00:00Z')],
  ])
  const user = userEvent.setup()
  await renderOpenedOn('open')
  const release = holdArchive(fetchStub, status)

  await user.click(archiveButtons()[0])
  expect(window.location.hash).toBe('#check=older')
  release()

  expect(await screen.findByRole('alert')).toHaveTextContent(line)
  // The address follows the reopened check in an effect, a moment after the alert is drawn.
  await waitFor(() => expect(window.location.hash).toBe('#check=open'))
  expect(archiveButtons()).toHaveLength(2)
  expect(screen.queryByText(/^בדיקות בארכיון/)).not.toBeInTheDocument()
})

test.each([204, 500])("a folder's tracks leave with it at the click, answered %i", async (status) => {
  const folder = listedFolder('folder', '2026-02-01T00:00:00Z')
  const track = listedTrack('track', '2026-02-01T00:00:00Z', 'folder', {
    loan,
    track: null,
  })
  const other = summary('other', '2026-01-01T00:00:00Z')
  const gone = [{ ...folder, archived: true }, { ...track, archived: true }, other]
  const fetchStub = stubApi([[folder, track, other], status === 204 ? gone : [folder, track, other]])
  const user = userEvent.setup()
  await renderOpenedOn('folder')
  const before = archiveButtons().length
  const release = holdArchive(fetchStub, status)

  await user.click(archiveButtons()[0])

  expect(screen.getByText('בדיקות בארכיון (2)')).toBeInTheDocument()
  expect(window.location.hash).toBe('#check=other')
  release()
  await waitFor(() => expect(accountLoads(fetchStub)).toBe(2))
  if (status === 204) {
    expect(screen.getByText('בדיקות בארכיון (2)')).toBeInTheDocument()
  } else {
    // The address follows the reopened check in an effect, after the load is sent.
    await waitFor(() => expect(window.location.hash).toBe('#check=folder'))
    expect(archiveButtons()).toHaveLength(before)
    expect(screen.queryByText(/^בדיקות בארכיון/)).not.toBeInTheDocument()
  }
})

test.each([204, 500])(
  'archiving the last live check opens a new one at the click, answered %i',
  async (status) => {
    const last = summary('open', '2026-02-01T00:00:00Z')
    const made = summary('new', '2026-03-01T00:00:00Z', { messages: null })
    // The list the new check's creation loads still holds the check live.
    const fetchStub = stubApi([
      [last],
      [made, last],
      [made, status === 204 ? { ...last, archived: true } : last],
    ])
    const user = userEvent.setup()
    await renderOpenedOn('open')
    const release = holdArchive(fetchStub, status)

    await user.click(archiveButtons()[0])

    await waitFor(() => expect(window.location.hash).toBe('#check=new'))
    await waitFor(() => expect(accountLoads(fetchStub)).toBe(2))
    await act(() => new Promise((resolve) => setTimeout(resolve)))
    expect(archiveButtons()).toHaveLength(0)
    release()
    await waitFor(() => expect(accountLoads(fetchStub)).toBe(3))
    if (status === 204) {
      expect(window.location.hash).toBe('#check=new')
      expect(archiveButtons()).toHaveLength(0)
    } else {
      // The new check, unused, stays in the list with its cancel icon.
      expect(window.location.hash).toBe('#check=open')
      expect(archiveButtons()).toHaveLength(1)
      expect(screen.getByRole('button', CANCEL_BUTTON)).toBeInTheDocument()
    }
  },
)

test('an archived check has a restore icon; restoring refreshes the list', async () => {
  const fetchStub = stubApi([
    [
      summary('mine', '2026-02-01T00:00:00Z', { loan, archived: true }),
      summary('stale', '2026-01-01T00:00:00Z', ARCHIVED),
    ],
    [
      summary('mine', '2026-02-01T00:00:00Z', { loan }),
      summary('stale', '2026-01-01T00:00:00Z', ARCHIVED),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await openArchive(user)

  expect(screen.getAllByRole('button', { name: /^שחזור מהארכיון/ })).toHaveLength(2)
  await user.click(screen.getByRole('button', { name: `שחזור מהארכיון: ${LOAN_TITLE}` }))

  expect(await screen.findByText('בדיקות בארכיון (1)')).toBeInTheDocument()
  expect(fetchStub).toHaveBeenCalledWith(
    '/api/checks/mine/restore',
    expect.objectContaining({ method: 'POST' }),
  )
})

test('collapsing the archived group over the open check opens the newest live one', async () => {
  stubApi([
    [
      summary('live-new', '2026-03-01T00:00:00Z'),
      summary('live-old', '2026-01-01T00:00:00Z'),
      summary('gone', '2026-02-01T00:00:00Z', ARCHIVED),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await openArchive(user)
  const archivedGroup = () =>
    screen.getByRole('navigation', { name: 'הבדיקות שלי' }).querySelector<HTMLDetailsElement>('details.checks-archived')!
  await user.click(within(archivedGroup()).getByRole('button', { name: /^בדיקה חדשה/ }))
  await waitFor(() => expect(window.location.hash).toBe('#check=gone'))

  await user.click(screen.getByText(/^בדיקות בארכיון/))

  await waitFor(() => expect(window.location.hash).toBe('#check=live-new'))
  expect(archivedGroup()).not.toHaveAttribute('open')
})

const AVIS = { id: 'a-1', lender: 'סוכנות אוויס רכבים', monthly_payment: '969' }
const DIRECT = { id: 'a-2', lender: 'מימון ישיר', monthly_payment: null }
const AVIS_LINK = 'סוכנות אוויס רכבים · 969 ₪ בחודש'
const ONE_TIP = 'הצעה אחת ממתינה לבירור מול הגורם המממן'
const AWAITING_BUBBLE = /ממתינ.* לבירור/

test('a check with one awaiting offer shows a bubble with 1 and the singular tooltip', async () => {
  stubApi([[summary('c', '2026-01-01T00:00:00Z', { loan, awaiting_offers: [AVIS] })]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const bubble = await screen.findByRole('button', { name: ONE_TIP })
  expect(bubble).toHaveTextContent('1')
})

test('three awaiting offers show 3 and the plural tooltip', async () => {
  const three = [AVIS, DIRECT, { ...AVIS, id: 'a-3' }]
  stubApi([[summary('c', '2026-01-01T00:00:00Z', { loan, awaiting_offers: three })]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const bubble = await screen.findByRole('button', {
    name: '3 הצעות ממתינות לבירור מול הגורם המממן',
  })
  expect(bubble).toHaveTextContent('3')
})

test('a check with no awaiting offer has no bubble', async () => {
  stubApi([[summary('c', '2026-01-01T00:00:00Z', { loan })]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await screen.findByRole('button', { name: `שכפול הבדיקה: ${LOAN_TITLE}` })
  expect(screen.queryByRole('button', { name: AWAITING_BUBBLE })).not.toBeInTheDocument()
})

test('the bubble opens and closes a list of links under its check', async () => {
  stubApi([[summary('c', '2026-01-01T00:00:00Z', { loan, awaiting_offers: [AVIS, DIRECT] })]])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const bubble = await screen.findByRole('button', {
    name: '2 הצעות ממתינות לבירור מול הגורם המממן',
  })
  expect(bubble).toHaveAttribute('aria-expanded', 'false')
  expect(screen.queryByText('ממתינות לבירור מול הגורם המממן')).not.toBeInTheDocument()

  await user.click(bubble)
  expect(bubble).toHaveAttribute('aria-expanded', 'true')
  expect(screen.getByText('ממתינות לבירור מול הגורם המממן')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: AVIS_LINK })).toBeVisible()
  expect(screen.getByRole('button', { name: 'מימון ישיר' })).toBeVisible()

  await user.click(bubble)
  expect(screen.queryByRole('button', { name: 'מימון ישיר' })).not.toBeInTheDocument()
})

test('a link opens its check on the conversation', async () => {
  stubApi([
    [
      summary('other', '2026-02-01T00:00:00Z', { loan, recommendation: RECOMMENDATION }),
      summary('c', '2026-01-01T00:00:00Z', { loan, awaiting_offers: [AVIS] }),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await user.click(await screen.findByRole('button', { name: ONE_TIP }))
  await user.click(screen.getByRole('button', { name: AVIS_LINK }))

  await waitFor(() => expect(window.location.hash).toBe('#check=c'))
  expect(screen.getByRole('tab', { name: 'שיחה' })).toHaveAttribute('aria-selected', 'true')
})

test('a link of the bubble opens its check and names the card to focus, on every tap', async () => {
  stubApi([
    [
      summary('other', '2026-02-01T00:00:00Z', { loan, recommendation: RECOMMENDATION }),
      summary('c', '2026-01-01T00:00:00Z', { loan, awaiting_offers: [AVIS] }),
    ],
  ])
  const scrolled = stubScrollIntoView()
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await user.click(await screen.findByRole('button', { name: ONE_TIP }))
  await user.click(screen.getByRole('button', { name: AVIS_LINK }))
  await waitFor(() => expect(openedStreams()).toContain('/api/checks/c/events'))
  const stream = FakeEventSource.last()
  act(() => {
    for (const event of [userMessage(1, '969 שח קבוע'), loanSet, offerAwaiting(4, awaitingAvis)]) {
      stream.emit(event.type, JSON.stringify(event.data), String(event.seq))
    }
  })

  const card = document.getElementById('awaiting-a-1')!
  // The list also scrolls the check it opened into view; these count the card's scrolls alone.
  const cardScrolls = () => scrolled.mock.contexts.filter((element) => element === card).length
  expect(cardScrolls()).toBe(1)
  expect(card).toHaveClass('card-focus')

  // The list is drawn anew with the check it opened, so its bubble starts folded again.
  await user.click(screen.getByRole('button', { name: ONE_TIP }))
  await user.click(screen.getByRole('button', { name: AVIS_LINK }))
  expect(cardScrolls()).toBe(2)
})

test('an archived check shows no bubble', async () => {
  stubApi([[summary('c', '2026-01-01T00:00:00Z', { loan, archived: true, awaiting_offers: [AVIS] })]])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await user.click(await screen.findByText('בדיקות בארכיון (1)'))
  expect(screen.queryByRole('button', { name: AWAITING_BUBBLE })).not.toBeInTheDocument()
})

const FINANCES_LINK = 'פרטים כספיים'

test('only a check with finances has the finances link, on its months row', async () => {
  stubApi([
    [
      summary('told', '2026-03-01T00:00:00Z', { loan, term_months: 30, has_finances: true }),
      summary('untold', '2026-01-01T00:00:00Z', { loan, term_months: 30 }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const [told, untold] = within(list).getAllByRole('listitem')
  const link = within(told).getByRole('button', { name: FINANCES_LINK })
  expect(link.closest('.check-term-row')).toHaveTextContent('30 חודשים · פרטים כספיים')
  expect(link).toHaveAttribute('aria-expanded', 'false')
  expect(within(untold).queryByRole('button', { name: FINANCES_LINK })).not.toBeInTheDocument()
})

test('the finances link opens its check on the chat with the line; again hides it', async () => {
  stubApi([
    [
      summary('other', '2026-03-01T00:00:00Z', { loan, recommendation: RECOMMENDATION }),
      summary('told', '2026-01-01T00:00:00Z', { loan, has_finances: true }),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await user.click(await screen.findByRole('button', { name: FINANCES_LINK }))
  await waitFor(() => expect(window.location.hash).toBe('#check=told'))
  expect(screen.getByRole('tab', { name: 'שיחה' })).toHaveAttribute('aria-selected', 'true')
  const stream = FakeEventSource.last()
  act(() => {
    for (const event of [financesUpdated, turnStatus(3, 'idle')]) {
      stream.emit(event.type, JSON.stringify(event.data), String(event.seq))
    }
  })
  expect(document.querySelector('.finances-panel')).not.toBeNull()
  const link = screen.getByRole('button', { name: FINANCES_LINK })
  expect(link).toHaveAttribute('aria-expanded', 'true')

  await user.click(link)
  expect(document.querySelector('.finances-panel')).toBeNull()
  expect(screen.getByRole('button', { name: FINANCES_LINK })).toHaveAttribute(
    'aria-expanded',
    'false',
  )
})

test('the open check hides its finances link while its term card takes the ceiling', async () => {
  stubApi([[summary('told', '2026-01-01T00:00:00Z', { loan, has_finances: true })]])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await user.click(await screen.findByRole('button', { name: FINANCES_LINK }))
  const stream = FakeEventSource.last()
  const term = questionAsked(4, { kind: 'term', term_months: 60, first_payment: '910.00' })
  act(() => {
    for (const event of [financesUpdated, turnStatus(3, 'idle'), term]) {
      stream.emit(event.type, JSON.stringify(event.data), String(event.seq))
    }
  })
  expect(screen.queryByRole('button', { name: FINANCES_LINK })).not.toBeInTheDocument()
  expect(document.querySelector('.finances-panel')).toBeNull()
})

test('opening a check with finances starts with the finances line hidden', async () => {
  stubApi([[summary('told', '2026-01-01T00:00:00Z', { loan, has_finances: true })]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  await waitFor(() => expect(openedStreams()).toEqual(['/api/checks/told/events']))
  const stream = FakeEventSource.last()
  act(() => {
    for (const event of [financesUpdated, turnStatus(3, 'idle')]) {
      stream.emit(event.type, JSON.stringify(event.data), String(event.seq))
    }
  })
  expect(document.querySelector('.finances-panel')).toBeNull()
})

const MORTGAGE = { purpose: 'משכנתא', amount: '900000', mortgage: true }
const MORTGAGE_TITLE = checkTitle(MORTGAGE)

test('the mortgages checkbox leaves the mortgage checks and a new check in the list', async () => {
  stubApi([
    [
      summary('fresh', '2026-04-01T00:00:00Z', { messages: null }),
      summary('home', '2026-03-01T00:00:00Z', { loan: MORTGAGE }),
      summary('car', '2026-02-01T00:00:00Z', { loan }),
      summary('gone-car', '2026-01-01T00:00:00Z', { loan, archived: true }),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const only = within(list).getByRole('checkbox', { name: 'משכנתאות' })
  expect(list).toHaveTextContent(LOAN_TITLE)

  await user.click(only)
  expect(list).not.toHaveTextContent(LOAN_TITLE)
  expect(list).toHaveTextContent(MORTGAGE_TITLE)
  expect(within(list).getByText('בדיקה חדשה')).toBeInTheDocument()
  // No archived check is a mortgage check, so the archived group is gone.
  expect(list.querySelector('details.checks-archived')).toBeNull()

  await user.click(only)
  expect(list).toHaveTextContent(LOAN_TITLE)
  expect(within(list).getByText('בדיקות בארכיון (1)')).toBeInTheDocument()
})

test('the mortgages checkbox keeps the archived group for an archived mortgage check', async () => {
  stubApi([
    [
      summary('home', '2026-03-01T00:00:00Z', { loan: MORTGAGE }),
      summary('car', '2026-02-01T00:00:00Z', { loan }),
      summary('gone-car', '2026-01-02T00:00:00Z', { loan, archived: true }),
      summary('gone-home', '2026-01-01T00:00:00Z', { loan: MORTGAGE, archived: true }),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  expect(within(list).getByText('בדיקות בארכיון (2)')).toBeInTheDocument()

  // Ticking fetches the archived checks, and the group counts the mortgage checks among them.
  await user.click(within(list).getByRole('checkbox', { name: 'משכנתאות' }))
  expect(await within(list).findByText('בדיקות בארכיון (1)')).toBeInTheDocument()
})

test('the mortgages checkbox shows only beside both mortgage checks and others', async () => {
  stubApi([
    [summary('car', '2026-02-01T00:00:00Z', { loan }), summary('fresh', '2026-04-01T00:00:00Z')],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  expect(list).toHaveTextContent(LOAN_TITLE)
  expect(within(list).queryByRole('checkbox', { name: 'משכנתאות' })).toBeNull()
})

test('the mortgages tick stays while the person opens other checks', async () => {
  stubApi([
    [
      summary('home', '2026-03-01T00:00:00Z', { loan: MORTGAGE }),
      summary('flat', '2026-02-15T00:00:00Z', { loan: MORTGAGE }),
      summary('car', '2026-02-01T00:00:00Z', { loan }),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  await user.click(within(list).getByRole('checkbox', { name: 'משכנתאות' }))

  await user.click(within(within(list).getAllByRole('listitem')[1]).getAllByRole('button')[0])
  await waitFor(() => expect(openedStreams()).toContain('/api/checks/flat/events'))

  const after = screen.getByRole('navigation', { name: 'הבדיקות שלי' })
  expect(within(after).getByRole('checkbox', { name: 'משכנתאות' })).toBeChecked()
  expect(after).not.toHaveTextContent(LOAN_TITLE)
})

test('a link to a check the list shows opens it without listing the checks again', async () => {
  const fetchStub = stubApi([
    [
      summary('source', '2026-03-01T00:00:00Z', { loan }),
      summary('track-2', '2026-03-02T00:00:00Z', { loan: MORTGAGE, messages: null }),
    ],
  ])
  window.location.hash = '#check=source'
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await waitFor(() => expect(openedStreams()).toContain('/api/checks/source/events'))
  // The stream carries an event's stored time in its data; this one is from before the opening.
  const { type, data } = tracksAdded(1)
  const frame = JSON.stringify({ ...data, at: '2020-01-01T08:00:00Z' })
  act(() => FakeEventSource.last().emit(type, frame, '1'))
  const listings = () =>
    fetchStub.mock.calls.filter(([path]) => path === '/api/account-data').length
  const before = listings()

  await user.click(await screen.findByRole('button', { name: '2' }))

  await waitFor(() => expect(openedStreams()).toContain('/api/checks/track-2/events'))
  expect(listings()).toBe(before)
})

test('a loaded track with no message of the person has duplicate and archive icons, no cancel', async () => {
  stubApi([
    [
      summary('track', '2026-03-01T00:00:00Z', {
        loan: MORTGAGE,
        messages: null,
        recommendation: RECOMMENDATION,
      }),
      summary('car', '2026-02-01T00:00:00Z', { loan }),
    ],
  ])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const [track] = within(list).getAllByRole('listitem')

  expect(within(track).getByRole('button', { name: /^שכפול/ })).toBeInTheDocument()
  expect(within(track).getByRole('button', { name: /^העברה לארכיון/ })).toBeInTheDocument()
  expect(within(track).queryByRole('button', { name: /^ביטול/ })).not.toBeInTheDocument()
})

test('a mortgage folder is titled as one, stays under the tick and has no duplicate icon', async () => {
  stubApi([
    [
      listedFolder('folder', '2026-03-01T00:00:00Z'),
      summary('car', '2026-02-01T00:00:00Z', { loan }),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  const [folder] = within(list).getAllByRole('listitem')
  expect(within(folder).getByRole('button', { name: FOLDER_TITLE })).toBeInTheDocument()
  expect(within(folder).queryByRole('button', { name: /^שכפול/ })).not.toBeInTheDocument()
  expect(within(folder).queryByRole('button', { name: /^הצגת המסלולים|^הסתרת המסלולים/ })).toBeNull()
  expect(within(folder).getByRole('button', { name: /^העברה לארכיון/ })).toBeInTheDocument()
  expect(within(folder).queryByRole('button', { name: /^ביטול/ })).not.toBeInTheDocument()

  await user.click(within(list).getByRole('checkbox', { name: 'משכנתאות' }))
  expect(list).not.toHaveTextContent(LOAN_TITLE)
  expect(within(list).getByRole('button', { name: FOLDER_TITLE })).toBeInTheDocument()
})

test('a mortgage folder is titled by the bank its tracks come from', async () => {
  stubApi([[listedFolder('folder', '2026-03-01T00:00:00Z', { lender: 'לאומי' })]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  expect(within(list).getByRole('button', { name: `${FOLDER_TITLE} · לאומי` })).toBeInTheDocument()
})

describe('a mortgage folder with tracks', () => {
  const FOLDER_NAME = `${FOLDER_TITLE} · לאומי`
  const track = (
    id: string,
    amount: string,
    { folder_id = 'folder', ...over }: Partial<TrackCheckSummary> = {},
  ) =>
    listedTrack(id, '2026-03-02T00:00:00Z', folder_id, {
      loan: { ...MORTGAGE, amount },
      term_months: 120,
      track: {
        name: `מסלול ${id.slice(1)}`,
        position: Number(id.slice(1)),
        rate_kind: 'fixed',
        rate_today: '4.10',
        cpi_linked: false,
        first_payment: '1442.25',
        total_paid: '201500.40',
      },
      ...over,
    })
  const folder = (over: Partial<FolderSummary> = {}) =>
    listedFolder('folder', '2026-03-01T00:00:00Z', {
      messages: { first_at: '2026-03-01T00:00:00Z', last_at: '2026-03-01T00:00:00Z' },
      lender: 'לאומי',
      ...over,
    })

  async function renderList(checks: CheckSummary[], hash = '#check=folder') {
    location.hash = hash
    stubApi([checks])
    render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
    return screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  }
  /** The list as it stands: opening another check draws it anew. */
  const shownList = () => screen.getByRole('navigation', { name: 'הבדיקות שלי' })
  /** Shows the folder's tracks with its chevron, since a folder starts folded. */
  const unfold = (user: ReturnType<typeof userEvent.setup>) =>
    user.click(within(shownList()).getByRole('button', { name: `הצגת המסלולים: ${FOLDER_NAME}` }))

  test('shows its tracks on a click on the count of tracks beside the chevron', async () => {
    const user = userEvent.setup()
    const list = await renderList([track('t1', '141780'), folder()])

    await user.click(within(list).getByText('מסלול אחד'))

    expect(within(shownList()).getByRole('button', { name: /141,780₪ ?עד/ })).toBeVisible()
  })

  test('starts folded, and shows its tracks with the chevron', async () => {
    const user = userEvent.setup()
    const list = await renderList([track('t1', '141780'), folder()])

    const chevron = within(list).getByRole('button', { name: `הצגת המסלולים: ${FOLDER_NAME}` })
    expect(chevron).toHaveAttribute('aria-expanded', 'false')
    expect(list).not.toHaveTextContent('עד 03/2036')
    expect(list).toHaveTextContent('מסלול אחד')

    await unfold(user)
    expect(within(shownList()).getByRole('button', { name: /141,780₪ ?עד/ })).toBeVisible()
  })

  test('lists its tracks under it, a line each, and counts them', async () => {
    const user = userEvent.setup()
    await renderList([
      track('t1', '141780'),
      track('t2', '56313'),
      folder(),
      summary('car', '2026-02-01T00:00:00Z', { loan }),
    ])
    await unfold(user)

    const [entry, , , car] = within(shownList()).getAllByRole('listitem')
    expect(within(entry).getByRole('button', { name: new RegExp(`^${FOLDER_NAME}`) })).toHaveTextContent(
      FOLDER_NAME,
    )
    expect(entry).toHaveTextContent('2 מסלולים')
    expect(entry).toHaveTextContent('1קל"צ4.10%141,780₪עד 03/2036')
    expect(within(entry).getByTitle('מסלול 2')).toHaveTextContent('2')
    expect(within(entry).getAllByTitle('קבועה לא צמודה')).toHaveLength(2)
    expect(within(entry).getAllByTitle('120 חודשים')).toHaveLength(2)
    expect(within(entry).getByRole('button', { name: /141,780₪/ })).toBeVisible()
    expect(within(entry).getByRole('button', { name: /56,313₪/ })).toBeVisible()
    expect(within(entry).queryAllByRole('button', { name: /^העברה לארכיון/ })).toHaveLength(1)
    expect(car).toHaveTextContent(LOAN_TITLE)
  })

  test('a track named by no number, or not named, shows no number on its line', async () => {
    const user = userEvent.setup()
    const fixed = track('t1', '141780').track!
    await renderList([
      track('t1', '141780', { track: { ...fixed, name: 'משתנה כל 5' } }),
      track('t2', '56313', { track: { ...fixed, name: 'פריים', position: 2 } }),
      track('t3', '8211', { track: { ...fixed, name: null, position: 3 } }),
      folder(),
    ])
    await unfold(user)

    const [entry] = within(shownList()).getAllByRole('listitem')
    expect(within(entry).getByTitle('משתנה כל 5')).toHaveTextContent('5')
    expect(within(entry).getByTitle('פריים')).toBeEmptyDOMElement()
    expect(entry).toHaveTextContent('קל"צ4.10%8,211₪')
  })

  test('lists its tracks by their position', async () => {
    const user = userEvent.setup()
    const fixed = track('t1', '141780').track!
    await renderList([
      track('t2', '2000'),
      track('tx', '9000', { track: { ...fixed, name: null, position: 11 } }),
      track('t10', '10000'),
      track('t1', '1000'),
      folder(),
    ])
    await unfold(user)

    const lines = within(shownList())
      .getAllByRole('button', { name: /₪ ?עד/ })
      .map((line) => /[\d,]+(?=₪)/.exec(line.textContent ?? '')?.[0])
    expect(lines).toEqual(['1,000', '2,000', '10,000', '9,000'])
  })

  test('opens its folder, folded, when no check is named and a track moved last', async () => {
    const list = await renderList(
      [
        track('t1', '141780', {
          messages: { first_at: '2026-03-03T00:00:00Z', last_at: '2026-03-03T00:00:00Z' },
        }),
        folder(),
      ],
      '',
    )

    await waitFor(() => expect(location.hash).toBe('#check=folder'))
    expect(
      within(list).getByRole('button', { name: `הצגת המסלולים: ${FOLDER_NAME}` }),
    ).toHaveAttribute('aria-expanded', 'false')
  })

  test("the folder's card tables its tracks and their payments, and opens one", async () => {
    const user = userEvent.setup()
    await renderList([
      track('t2', '56313.30', {
        track: { ...track('t2', '0').track!, rate_kind: 'prime' },
      }),
      track('t1', '141780.40'),
      folder(),
    ])

    const table = within(document.querySelector('.pane-card') as HTMLElement).getByRole('table', {
      name: FOLDER_TRACKS_TITLE,
    })
    const rows = within(table)
      .getAllByRole('row')
      .map((row) => row.textContent)
    expect(rows).toEqual([
      '#מסלולריביתיתרהעדהחזר חודשיכולל ריבית',
      '1קל"צ4.10%141,780₪03/20361,442₪201,500₪',
      '2פריים4.10%56,313₪03/20361,442₪201,500₪',
      'סה״כ198,094₪2,885₪403,001₪',
    ])

    await user.click(within(table).getByRole('button', { name: openTrack('2') }))
    expect(location.hash).toBe('#check=t2')
  })

  test('totals its tracks: what they owe, what they repay with interest, and a month', async () => {
    const list = await renderList([track('t1', '141780.40'), track('t2', '56313.30'), folder()])

    const [entry] = within(list).getAllByRole('listitem')
    expect(entry).toHaveTextContent('198,094₪←403,001₪2 מסלולים2,885₪ לחודש')
    expect(within(entry).getByTitle('סכום המשכנתא')).toHaveTextContent('198,094₪')
    expect(within(entry).getByTitle('סך התשלומים, כולל ריבית')).toHaveTextContent('403,001₪')
    expect(
      within(entry).getByRole('button', { name: /198,094₪ 403,001₪ 2 מסלולים 2,885₪ לחודש/ }),
    ).toBeVisible()
  })

  test('shows the open track as a usual item, with archive and no duplicate', async () => {
    const user = userEvent.setup()
    await renderList([track('t1', '141780'), track('t2', '56313'), folder()])
    await unfold(user)

    await user.click(within(shownList()).getByRole('button', { name: /56,313₪/ }))

    const open = within(shownList()).getByRole('button', { current: true })
    expect(open).toHaveTextContent('משכנתא · מסלול · 56,313 ₪')
    expect(open.closest('li')).toHaveTextContent('קל"צ (קבועה לא צמודה) · 4.10%')
    expect(open.closest('li')).toHaveTextContent('עד 03/2036 (120 חודשים)')
    const item = open.closest('li')!
    expect(within(item).getByRole('button', { name: /^העברה לארכיון: משכנתא · מסלול/ })).toBeVisible()
    expect(within(item).queryByRole('button', { name: /^שכפול/ })).toBeNull()
    expect(within(shownList()).getByRole('button', { name: /141,780₪/ })).toBeVisible()
  })

  test('hides its tracks with the chevron, and opens in place of an open track', async () => {
    const user = userEvent.setup()
    const list = await renderList([track('t1', '141780'), folder()], '#check=t1')
    await within(list).findByRole('button', { current: true })

    await user.click(within(list).getByRole('button', { name: `הסתרת המסלולים: ${FOLDER_NAME}` }))

    expect(shownList()).not.toHaveTextContent('עד 03/2036')
    expect(within(shownList()).getByRole('button', { current: true })).toHaveTextContent(FOLDER_NAME)
    await user.click(
      within(shownList()).getByRole('button', { name: `הצגת המסלולים: ${FOLDER_NAME}` }),
    )
    expect(within(shownList()).getByRole('button', { name: /141,780₪ ?עד/ })).toBeVisible()
  })

  test('archiving it while open opens the newest live check, not one of its tracks', async () => {
    const car = summary('car', '2026-02-01T00:00:00Z', { loan })
    stubApi([
      [track('t1', '141780'), folder(), car],
      [car, track('t1', '141780', { archived: true }), folder({ archived: true })],
    ])
    location.hash = '#check=folder'
    const user = userEvent.setup()
    render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

    await user.click(
      await screen.findByRole('button', { name: `העברה לארכיון: ${FOLDER_NAME}` }),
    )

    await waitFor(() => expect(window.location.hash).toBe('#check=car'))
  })

  test('archived, holds its tracks with one restore; a track archived alone stands alone', async () => {
    const user = userEvent.setup()
    const list = await renderList(
      [
        summary('car', '2026-04-01T00:00:00Z', { loan }),
        track('t1', '141780', { archived: true }),
        folder({ archived: true }),
        track('solo', '8210', { archived: true, folder_id: 'live-folder' }),
        listedFolder('live-folder', '2026-01-01T00:00:00Z', {
          messages: { first_at: '2026-01-01T00:00:00Z', last_at: '2026-01-01T00:00:00Z' },
        }),
      ],
      '#check=car',
    )

    await user.click(within(list).getByText(/^בדיקות בארכיון/))
    const group = (await within(list).findByText(/^בדיקות בארכיון/)).closest('details')!
    await user.click(
      await within(group).findByRole('button', { name: `הצגת המסלולים: ${FOLDER_NAME}` }),
    )

    await within(group).findByRole('button', { name: /141,780₪ ?עד/ })
    const restores = within(group).getAllByRole('button', { name: /^שחזור מהארכיון/ })
    expect(restores.map((button) => button.getAttribute('aria-label')).sort()).toEqual(
      [`שחזור מהארכיון: ${FOLDER_NAME}`, 'שחזור מהארכיון: משכנתא · מסלול · 8,210 ₪'].sort(),
    )
  })
})

const ROLLING_TITLE = 'הלוואה מתגלגלת · 100,000 ₪'

test('the mortgages checkbox hides a rolling check', async () => {
  stubApi([
    [
      summary('home', '2026-03-01T00:00:00Z', { loan: MORTGAGE }),
      listedRolling('rolling', '2026-02-01T00:00:00Z'),
      listedRolling('gone', '2026-01-01T00:00:00Z', ARCHIVED),
    ],
  ])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const list = await screen.findByRole('navigation', { name: 'הבדיקות שלי' })
  expect(list).toHaveTextContent(ROLLING_TITLE)
  await user.click(within(list).getByRole('checkbox', { name: 'משכנתאות' }))
  expect(list).not.toHaveTextContent(ROLLING_TITLE)
  expect(list).toHaveTextContent(MORTGAGE_TITLE)
  expect(list.querySelector('details.checks-archived')).toBeNull()
})

test('a rolling check is archived and restored by its name', async () => {
  const live = listedRolling('rolling', '2026-02-01T00:00:00Z', { purpose: 'קונה' })
  const other = summary('car', '2026-03-01T00:00:00Z', { loan })
  const shelved = [other, { ...live, archived: true }]
  // Unfolding the archived group asks for the list again.
  const fetchStub = stubApi([[other, live], shelved, shelved, [other, live]])
  const user = userEvent.setup()
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)

  const name = `קונה · ${ROLLING_TITLE}`
  await user.click(await screen.findByRole('button', { name: `העברה לארכיון: ${name}` }))
  await openArchive(user)
  await user.click(await screen.findByRole('button', { name: `שחזור מהארכיון: ${name}` }))
  await screen.findByRole('button', { name: `העברה לארכיון: ${name}` })
  const posted = fetchStub.mock.calls
    .filter(([, init]) => init?.method === 'POST')
    .map(([path]) => path)
  expect(posted).toEqual(['/api/checks/rolling/archive', '/api/checks/rolling/restore'])
})

test('a rolling check opens on its conversation and card, with the list up to date', async () => {
  const listed = listedRolling('rolling', '2026-02-01T00:00:00Z', {
    recommendation: {
      regular: { preferred_option_id: 'rolling-regular', alternative_option_id: null },
      balloon: { preferred_option_id: 'rolling-balloon', alternative_option_id: null },
      payment_together: '1581.76',
      payment_ceiling: null,
      checked: false,
      above_ceiling: false,
      example_parts: [],
    },
    awaiting_offers: [
      {
        id: awaitingAvis.awaiting_id,
        lender: awaitingAvis.lender,
        monthly_payment: awaitingAvis.monthly_payment,
        part: 'regular',
      },
    ],
  })
  const fetchStub = stubApi([[listed]])
  render(<Shell user={dana} onSignOut={vi.fn()} onMessagesChanged={vi.fn()} />)
  await waitFor(() => expect(openedStreams()).toContain('/api/checks/rolling/events'))
  const listings = () =>
    fetchStub.mock.calls.filter(([path]) => path === '/api/account-data').length
  const before = listings()

  const events = [
    rollingSet,
    optionRegular,
    optionBalloon,
    rollingRecommended,
    offerAwaiting(5, awaitingAvis),
    assistantMessage(6, 'm1', 'שמרתי את ההצעה.'),
    statusShown(7),
  ]
  act(() => {
    for (const { type, data, seq } of events) {
      FakeEventSource.last().emit(type, JSON.stringify(data), String(seq))
    }
  })

  expect(document.getElementById('awaiting-a-1')).toHaveTextContent(
    'האם תוכלו להציע 60,000 ₪ ל-48 חודשים באותם תנאים?',
  )
  expect(document.querySelector('.bubble-assistant:not(.readings-card)')).toHaveTextContent(
    'שמרתי את ההצעה.',
  )
  expect(
    screen.getByText(wholeText(/^הבדיקה הנוכחית היא של הלוואה מתגלגלת בסך 100,000 ₪ ל-48 חודשים/)),
  ).toBeInTheDocument()
  expect(document.querySelector('.pane-card')).toHaveTextContent('קרן ההשתלמות')
  expect(listings()).toBe(before)

  act(() => {
    const changed = { ...rollingSet.data, price: '160000', regular: '70000' }
    FakeEventSource.last().emit('rolling.set', JSON.stringify(changed), '8')
  })
  await waitFor(() => expect(listings()).toBe(before + 1))
})
