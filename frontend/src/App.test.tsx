import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { SIGNED_OUT_EVENT } from './api/client.ts'
import type { User } from './api/types.ts'
import { App } from './App.tsx'
import { MARKET_RATES, PLAN_AVERAGES } from './test/fixtures.ts'

const dana: User = {
  id: '1001',
  email: 'dana@example.com',
  name: 'Dana',
  messages: { limit: 20, left: 20, next_free: null },
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status })
}

/** Stubs fetch with one handler per `METHOD path`; an unlisted call fails the test. */
function stubApi(routes: Record<string, () => Response>) {
  const fetchStub = vi.fn((path: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${path}`
    const route = routes[key]
    if (route === undefined) return Promise.reject(new Error(`unexpected request ${key}`))
    return Promise.resolve(route())
  })
  vi.stubGlobal('fetch', fetchStub)
  return fetchStub
}

// A person with no check gets one created; the list stays empty, so no check page opens.
const noChecks = {
  'GET /api/account-data': () =>
    jsonResponse(200, {
      checks: [],
      archived_count: 0,
      market_rates: MARKET_RATES,
      mortgage_market_rates: MARKET_RATES,
      mortgage_plan_rates: PLAN_AVERAGES,
      finances: { net_fixed_income: null, fixed_expenses: null },
    }),
  'POST /api/checks': () => jsonResponse(201, { id: 'new' }),
}

const signedOut = {
  'GET /api/auth/me': () => jsonResponse(401, { detail: 'sign in to continue' }),
  'GET /api/auth/config': () => jsonResponse(200, { clientId: 'loan-test-client' }),
}

const SIGN_IN = 'התחברות עם Google'

/** An unsigned token whose payload carries the nonce, in the base64url form Google uses. */
function tokenWithNonce(nonce: string): string {
  const payload = btoa(JSON.stringify({ nonce })).replace(/\+/g, '-').replace(/\//g, '_')
  return `header.${payload.replace(/=+$/, '')}.signature`
}

/** Loads the page as Google's redirect leaves it, after this tab stored its nonce. */
function returnFromGoogle(fragment: string, storedNonce = 'tab-nonce') {
  sessionStorage.setItem('google-sign-in-nonce', storedNonce)
  history.replaceState(null, '', `/#${fragment}`)
}

afterEach(() => {
  vi.unstubAllGlobals()
  sessionStorage.clear()
  history.replaceState(null, '', '/')
})

test('the page is Hebrew and right to left', () => {
  stubApi(signedOut)
  render(<App />)
  expect(document.documentElement.lang).toBe('he')
  expect(document.documentElement.dir).toBe('rtl')
})

test('signed out shows our own Google button and the product name', async () => {
  stubApi(signedOut)
  render(<App />)

  expect(screen.getByText('בודקים מי מחובר…')).toBeInTheDocument()
  expect(await screen.findByRole('button', { name: SIGN_IN })).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'ניתוח הלוואות' })).toBeInTheDocument()
  const steps = screen.getAllByRole('listitem')
  expect(steps).toHaveLength(3)
  // Each step's title is bold; the last also ends on a bold sentence.
  expect(steps.map((step) => step.querySelectorAll('strong').length)).toEqual([1, 1, 2])
  expect(steps.map((step) => step.querySelector('strong')?.textContent)).toEqual([
    'מתארים לעוזר האישי את ההלוואה המבוקשת',
    'מעבירים לעוזר האישי הצעות שקיבלתם',
    'העוזר האישי מנתח ומסביר את המחיר האמיתי של כל הצעה',
  ])
  expect(steps.map((step) => step.textContent).join(' ')).not.toMatch(/הכנסה|הוצאות/)
  expect(screen.queryByText('כניסה רק עם חשבון Google')).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'תפריט חשבון' })).not.toBeInTheDocument()
})

test('a person the server knows goes straight into the app', async () => {
  stubApi({ ...noChecks, 'GET /api/auth/me': () => jsonResponse(200, dana) })
  render(<App />)
  expect(await screen.findByRole('button', { name: 'תפריט חשבון' })).toBeInTheDocument()
})

test('showing the tab again asks the server for the person once more', async () => {
  const fetchStub = stubApi({ ...noChecks, 'GET /api/auth/me': () => jsonResponse(200, dana) })
  render(<App />)
  await screen.findByRole('button', { name: 'תפריט חשבון' })
  // The menu shows before the effect that listens for the tab's visibility has run.
  await act(async () => {})

  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })

  await waitFor(() =>
    expect(fetchStub.mock.calls.filter(([path]) => path === '/api/auth/me')).toHaveLength(2),
  )
})

test('clicking the button leaves for Google with a nonce this tab keeps', async () => {
  stubApi(signedOut)
  const assign = vi.fn()
  vi.stubGlobal('location', { origin: 'http://localhost:8101', hash: '', assign })
  render(<App />)

  await userEvent.click(await screen.findByRole('button', { name: SIGN_IN }))

  await waitFor(() => expect(assign).toHaveBeenCalledOnce())
  const url = new URL(assign.mock.calls[0][0] as string)
  expect(`${url.origin}${url.pathname}`).toBe('https://accounts.google.com/o/oauth2/v2/auth')
  expect(url.searchParams.get('client_id')).toBe('loan-test-client')
  expect(url.searchParams.get('redirect_uri')).toBe('http://localhost:8101/')
  expect(url.searchParams.get('response_type')).toBe('id_token')
  expect(url.searchParams.get('scope')).toBe('openid email profile')
  expect(url.searchParams.get('nonce')).toBe(sessionStorage.getItem('google-sign-in-nonce'))
  expect(url.searchParams.get('nonce')).not.toBeNull()
})

test('a client id that cannot be fetched is shown on the landing', async () => {
  stubApi({
    'GET /api/auth/me': () => jsonResponse(401, { detail: 'sign in to continue' }),
    'GET /api/auth/config': () => jsonResponse(500, { detail: 'no client id' }),
  })
  render(<App />)

  await userEvent.click(await screen.findByRole('button', { name: SIGN_IN }))

  expect(await screen.findByRole('alert')).toHaveTextContent('no client id')
})

test('a token that answers this tab is posted and enters the app', async () => {
  const token = tokenWithNonce('tab-nonce')
  returnFromGoogle(`id_token=${token}&authuser=0`)
  const fetchStub = stubApi({ ...noChecks, 'POST /api/auth/session': () => jsonResponse(200, dana) })
  render(<App />)

  expect(await screen.findByRole('button', { name: 'תפריט חשבון' })).toBeInTheDocument()
  const post = fetchStub.mock.calls.find(([path]) => path === '/api/auth/session')
  expect(JSON.parse(post?.[1]?.body as string)).toEqual({ credential: token })
  expect(window.location.hash).toBe('')
  expect(sessionStorage.getItem('google-sign-in-nonce')).toBeNull()
})

test('a token the server refuses shows the refusal line on the sign-in screen', async () => {
  returnFromGoogle(`id_token=${tokenWithNonce('tab-nonce')}`)
  stubApi({
    ...signedOut,
    'POST /api/auth/session': () => jsonResponse(401, { detail: 'the token is not valid' }),
  })
  render(<App />)

  expect(await screen.findByRole('alert')).toHaveTextContent('הכניסה עם Google לא הושלמה')
  expect(screen.getByRole('button', { name: SIGN_IN })).toBeInTheDocument()
})

test('a token with another nonce is refused and nothing is posted', async () => {
  returnFromGoogle(`id_token=${tokenWithNonce('injected-nonce')}`)
  const fetchStub = stubApi(signedOut)
  render(<App />)

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'הכניסה עם Google לא הושלמה. אפשר לנסות שוב.',
  )
  expect(screen.getByRole('button', { name: SIGN_IN })).toBeInTheDocument()
  expect(fetchStub.mock.calls.map(([path]) => path)).not.toContain('/api/auth/session')
  expect(window.location.hash).toBe('')
})

test('a person who cancels at Google lands on the sign-in screen without an error', async () => {
  returnFromGoogle('error=access_denied')
  stubApi(signedOut)
  render(<App />)

  expect(await screen.findByRole('button', { name: SIGN_IN })).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(window.location.hash).toBe('')
})

test('an error other than a cancellation shows the refusal line', async () => {
  returnFromGoogle('error=server_error')
  stubApi(signedOut)
  render(<App />)

  expect(await screen.findByRole('alert')).toHaveTextContent('הכניסה עם Google לא הושלמה')
})

test('a 401 from any call drops back to the sign-in screen', async () => {
  stubApi({ ...signedOut, ...noChecks, 'GET /api/auth/me': () => jsonResponse(200, dana) })
  render(<App />)
  await screen.findByRole('button', { name: 'תפריט חשבון' })

  act(() => window.dispatchEvent(new Event(SIGNED_OUT_EVENT)))

  await waitFor(() =>
    expect(screen.getByRole('button', { name: SIGN_IN })).toBeInTheDocument(),
  )
  expect(screen.queryByRole('button', { name: 'תפריט חשבון' })).not.toBeInTheDocument()
})

test('a server that cannot be reached shows a failure, not sign-in', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('connection refused')))
  render(<App />)

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'לא הצלחנו להגיע לשרת: connection refused',
  )
  expect(screen.queryByRole('button', { name: SIGN_IN })).not.toBeInTheDocument()
})

test('a failed sign-out says so and keeps the person in the app', async () => {
  stubApi({
    ...noChecks,
    'GET /api/auth/me': () => jsonResponse(200, dana),
    'DELETE /api/auth/session': () => jsonResponse(500, { detail: 'boom' }),
  })
  render(<App />)
  await userEvent.click(await screen.findByRole('button', { name: 'תפריט חשבון' }))
  await userEvent.click(screen.getByRole('menuitem', { name: 'התנתקות' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('היציאה לא הצליחה: boom')
  expect(screen.getByRole('button', { name: 'תפריט חשבון' })).toBeInTheDocument()
})

test('signed out names the tagline and the build under the title', async () => {
  stubApi(signedOut)
  render(<App />)
  await screen.findByRole('button', { name: SIGN_IN })

  expect(screen.getByText(/^גירסה \d+\.\d+\.\d+, \d{2}\/\d{2}\/\d{4}$/)).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'ניתוח הלוואות' })).toBeInTheDocument()
  expect(screen.getByText('עוזר אישי מבוסס בינה מלאכותית')).toBeInTheDocument()
})

test('signed out leads with its questions alone, then the steps with the personal assistant', async () => {
  stubApi(signedOut)
  render(<App />)
  await screen.findByRole('button', { name: SIGN_IN })

  const lead =
    'קיבלתם הצעות להלוואה ולא ברור איזו משתלמת? רוצים להגיע מוכנים לפגישה בבנק למשכנתאות?'
  const question = screen.getByText(lead)
  expect(question.tagName).toBe('STRONG')
  expect(question.parentElement?.textContent).toBe(lead)
  // The sentence about the chat waits in the details, so the card is short on a phone.
  expect(screen.queryByText("הכל בצ'אט, במילים שלכם, בלי ידע מוקדם:")).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: 'יותר' }))
  const chat = screen.getByText("הכל בצ'אט, במילים שלכם, בלי ידע מוקדם:")
  expect(chat.closest('li')).toHaveTextContent(
    "הכל בצ'אט, במילים שלכם, בלי ידע מוקדם: העוזר שואל מה שצריך, ואפשר לשאול אותו כל דבר" +
      ' בדרך.',
  )
  const [loanStep, offersStep, priceStep] = screen.getAllByRole('listitem')
  expect(loanStep).toHaveTextContent(
    /^מתארים לעוזר האישי את ההלוואה המבוקשת: בצ'אט או בטופס קצר\.$/,
  )
  expect(offersStep).toHaveTextContent(
    /^מעבירים לעוזר האישי הצעות שקיבלתם מגורמים מממנים: בצ'אט או בטופס\.$/,
  )
  expect(priceStep).toHaveTextContent(
    /^העוזר האישי מנתח ומסביר את המחיר האמיתי של כל הצעה: כמה ריבית תשלמו.*זולה יותר\. אפשר לשאול אותו שאלות המשך בצ'אט\.$/,
  )
  expect(within(priceStep).getByText("אפשר לשאול אותו שאלות המשך בצ'אט.").tagName).toBe('STRONG')
  expect(within(offersStep).getByRole('link', { name: 'גורמים מממנים' }).closest('strong')).toBeNull()
})

test('the lender words of the offers step open the details at where offers come from', async () => {
  const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView')
  stubApi(signedOut)
  render(<App />)
  await screen.findByRole('button', { name: SIGN_IN })

  await userEvent.click(screen.getByRole('link', { name: 'גורמים מממנים' }))
  const lenders = screen.getByText('מגורמים מממנים', { selector: 'strong' })
  expect(lenders.tagName).toBe('STRONG')
  const sources = lenders.parentElement as HTMLElement
  expect(sources).toHaveTextContent(/^הצעות להלוואות אפשר לבקש מגורמים מממנים, לדוגמא בנקים/)
  expect(sources).toHaveAttribute('id', 'offer-sources')
  expect(sources).toHaveClass('landing-flash')
  expect(scrolled.mock.contexts).toEqual([sources])
  expect(screen.getByRole('button', { name: 'פחות' })).toHaveAttribute('aria-expanded', 'true')
})

test('signed out links to the demo, the WhatsApp invite, the source and the sample', async () => {
  stubApi(signedOut)
  render(<App />)
  await screen.findByRole('button', { name: SIGN_IN })

  const demo = screen.getByRole('link', { name: 'הדגמה' })
  expect(demo).toHaveAttribute('href', '/demo.html')
  // Inside the card, on the line of the sign-in question, where a phone's first screen shows it.
  const signInQuestion = screen.getByRole('button', { name: 'למה להתחבר עם Google?' })
  expect(demo.parentElement).toBe(signInQuestion.parentElement)
  // The demo's tab keeps its tie to this one, so its link into the analyzer can return here.
  expect(demo).toHaveAttribute('rel', 'opener')
  expect(demo).toHaveAttribute('title', 'הדגמה אינטראקטיבית ב-10 צעדים, או צפייה של 130 שניות')
  const invite = new URL(
    screen.getByRole('link', { name: 'הזמנת חברים ב-WhatsApp' }).getAttribute('href') as string,
  )
  expect(`${invite.origin}${invite.pathname}`).toBe('https://wa.me/')
  const message = invite.searchParams.get('text') as string
  // An empty line between paragraphs; each address sits right under the line that leads into it.
  const paragraphs = message.split('\n\n')
  expect(paragraphs).toEqual([
    "היי! 👋 מתלבטים בין הצעות להלוואה? כותבים בצ'אט מה הציעו לכם, ועוזר אישי מבוסס בינה מלאכותית" +
      ' משווה ביניהן, מסביר וממליץ. 🏠 חדש: תיק משכנתא עם מסלולים.',
    `▶️ הדגמה קצרה, בלי להירשם:\n${window.location.origin}/demo.html`,
    `🎁 והשימוש עצמו בחינם:\n${window.location.origin}`,
  ])
  const source = screen.getByRole('link', { name: 'קוד המקור ב-GitHub' })
  expect(source).toHaveAttribute('href', 'https://github.com/erancha/loan-analyzer')
  expect(source.parentElement).toHaveClass('landing-links')
  expect(screen.queryByRole('link', { name: 'משכנתא לדוגמא' })).not.toBeInTheDocument()
})

test('the more toggle adds the details under the pitch', async () => {
  stubApi(signedOut)
  render(<App />)
  const more = await screen.findByRole('button', { name: 'יותר' })
  expect(screen.queryByText(/בעשר השנים האחרונות/)).not.toBeInTheDocument()

  await userEvent.click(more)
  expect(screen.getByText(/בעשר השנים האחרונות/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'פחות' })).toHaveAttribute('aria-expanded', 'true')
})

test('opening the sign-in explanation folds the details back', async () => {
  stubApi(signedOut)
  render(<App />)
  const more = await screen.findByRole('button', { name: 'יותר' })
  fireEvent.click(more)
  fireEvent.click(document.querySelector('.sign-in-why') as HTMLElement)
  expect(document.querySelector('.landing-card > .landing-details')).toBeNull()
  expect(more).toHaveAttribute('aria-expanded', 'false')
})
