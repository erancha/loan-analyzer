import { act, cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import {
  DEMO_BANNER,
  DEMO_ENDED,
  DEMO_ENTER,
  DEMO_NOTICE_CLOSE,
  DEMO_STEPS_NAMED,
  DEMO_UNAVAILABLE,
} from '../copy.ts'
import { NEW_CHECK } from '../shell/copy.ts'
import { DEMO_UNAVAILABLE_EVENT } from './backend.ts'
import { FOLD_ID } from '../check/RecommendationCard.tsx'
import { DemoBanner, LESSON_LINKS_AFTER_MS } from './DemoBanner.tsx'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const ENDED = Promise.resolve()
const noJump = () => {}
/** A replay still playing, so the panel its end brings stays away. */
const PLAYING = new Promise<void>(() => {})

function refuseAnAction() {
  act(() => {
    window.dispatchEvent(new Event(DEMO_UNAVAILABLE_EVENT))
  })
}

test('the banner alone shows until an action is unavailable', () => {
  render(<DemoBanner replay={PLAYING} goToStep={noJump} />)
  expect(screen.getByText(DEMO_BANNER)).toBeInTheDocument()
  expect(screen.queryByRole('status')).toBeNull()
})

test('an unavailable action shows the notice, with a link into the analyzer in the same tab', () => {
  render(<DemoBanner replay={PLAYING} goToStep={noJump} />)
  refuseAnAction()
  expect(screen.getByRole('status')).toHaveTextContent(DEMO_UNAVAILABLE)
  const link = screen.getByRole('link', { name: DEMO_ENTER })
  expect(link).toHaveAttribute('href', '/')
  expect(link).not.toHaveAttribute('target')
})

test('the notice closes, and the next unavailable action shows it again', async () => {
  const user = userEvent.setup()
  render(<DemoBanner replay={PLAYING} goToStep={noJump} />)
  refuseAnAction()
  await user.click(screen.getByRole('button', { name: DEMO_NOTICE_CLOSE }))
  expect(screen.queryByRole('status')).toBeNull()
  refuseAnAction()
  expect(screen.getByRole('status')).toBeInTheDocument()
})

/**
 * Clicks the notice's link with the given tab as the one the demo was opened from, and returns
 * the spy on closing the demo's tab. jsdom loads no page, so the link's own navigation is held.
 */
async function enterWithOpener(opener: unknown) {
  vi.stubGlobal('opener', opener)
  const close = vi.spyOn(window, 'close').mockImplementation(() => {})
  render(<DemoBanner replay={PLAYING} goToStep={noJump} />)
  refuseAnAction()
  const link = screen.getByRole('link', { name: DEMO_ENTER })
  link.addEventListener('click', (event) => event.preventDefault())
  await userEvent.setup().click(link)
  return close
}

test('the link closes the demo tab when the tab it was opened from still shows the analyzer', async () => {
  const close = await enterWithOpener({ closed: false, location: { origin: location.origin } })
  expect(close).toHaveBeenCalledTimes(1)
})

test('the link loads the analyzer in the demo tab when no tab opened it, or that tab is closed', async () => {
  expect(await enterWithOpener(null)).not.toHaveBeenCalled()
  cleanup()
  expect(await enterWithOpener({ closed: true })).not.toHaveBeenCalled()
})

test('the link loads the analyzer in the demo tab when the opening tab moved to another site', async () => {
  const moved = {
    closed: false,
    get location(): Location {
      throw new DOMException('cross-origin', 'SecurityError')
    },
  }
  expect(await enterWithOpener(moved)).not.toHaveBeenCalled()
})

test('the new-check button is held while the recording replays, and released at its end', async () => {
  let end = () => {}
  const replay = new Promise<void>((resolve) => {
    end = resolve
  })
  render(
    <>
      <button type="button">{NEW_CHECK}</button>
      <DemoBanner replay={replay} goToStep={noJump} />
    </>,
  )
  const button = screen.getByRole('button', { name: NEW_CHECK })
  expect(button).toBeDisabled()
  await act(async () => {
    end()
    await replay
  })
  expect(button).toBeEnabled()
})

test.each([
  'loan',
  'mortgage',
] as const)('once the %s replay ends, a panel says what that demo showed, each with its steps, and leads into the analyzer', async (demo) => {
  render(<DemoBanner demo={demo} replay={ENDED} goToStep={noJump} />)

  const panel = await screen.findByRole('dialog', { name: DEMO_ENDED.title })
  const enter = within(panel).getByRole('link', { name: DEMO_ENDED.enter })
  expect(enter).toHaveAttribute('href', '/')
  expect(enter).toHaveClass('primary')
  const shown = DEMO_ENDED.demos[demo]
  const lessons = shown.lessons.map(
    ({ said, steps, then }) => `${said} (${DEMO_STEPS_NAMED(steps)})${then}`,
  )
  expect(panel).toHaveTextContent(
    `${DEMO_ENDED.title}${lessons.join('')}${shown.closing}${DEMO_ENDED.enter}`,
    { normalizeWhitespace: false },
  )
})

test('the end panel stays away while the replay plays, and closes to show the last screen', async () => {
  const user = userEvent.setup()
  const { rerender } = render(<DemoBanner replay={PLAYING} goToStep={noJump} />)
  expect(screen.queryByRole('dialog')).toBeNull()

  rerender(<DemoBanner replay={ENDED} goToStep={noJump} />)
  const panel = await screen.findByRole('dialog', { name: DEMO_ENDED.title })
  await user.click(within(panel).getByRole('button', { name: DEMO_NOTICE_CLOSE }))

  expect(screen.queryByRole('dialog')).toBeNull()
})

/** A page whose recommendation card shows its table of figures, on a screen the stub sizes. */
function renderOverFigures(narrow: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: narrow, media: query }))
  return render(
    <>
      <div className="card">
        <p>recommendation</p>
        <details id={FOLD_ID} />
      </div>
      <DemoBanner replay={ENDED} goToStep={noJump} />
    </>,
  )
}

test('on a phone the end panel sits in the page, before the table of figures', async () => {
  renderOverFigures(true)
  const panel = await screen.findByRole('dialog', { name: DEMO_ENDED.title })
  expect(panel.parentElement?.nextElementSibling).toBe(document.getElementById(FOLD_ID))
})

test("on a phone with no table of figures, the end panel sits before the chat's comparison", async () => {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query }))
  render(
    <>
      <div className="bubble" data-testid="comparison">
        <table className="refinance-table" />
      </div>
      <DemoBanner replay={ENDED} goToStep={noJump} demo="mortgage" />
    </>,
  )
  const panel = await screen.findByRole('dialog', { name: DEMO_ENDED.title })
  expect(panel.parentElement?.nextElementSibling).toBe(screen.getByTestId('comparison'))
})

/** A phone's page on that pane, with the checks list in its own pane and a comparison in the
 * chat's. */
function renderPhonePage(pane: 'side' | 'chat') {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query }))
  return render(
    <>
      <div className="check-page" data-active-pane={pane}>
        <div className="pane-side">
          <nav className="checks-list" data-testid="list" />
          <section data-testid="under-list" />
        </div>
        <div className="pane-chat">
          <div className="bubble" data-testid="comparison">
            <table className="refinance-table" />
          </div>
        </div>
      </div>
      <DemoBanner replay={ENDED} goToStep={noJump} demo="mortgage" />
    </>,
  )
}

test('on a phone that ended on the checks list, the end panel sits right under the list', async () => {
  renderPhonePage('side')
  const panel = await screen.findByRole('dialog', { name: DEMO_ENDED.title })
  expect(panel.parentElement?.previousElementSibling).toBe(screen.getByTestId('list'))
  expect(panel.parentElement?.nextElementSibling).toBe(screen.getByTestId('under-list'))
})

test("on a phone that ended on the chat, the checks list does not take the end panel", async () => {
  renderPhonePage('chat')
  const panel = await screen.findByRole('dialog', { name: DEMO_ENDED.title })
  expect(panel.parentElement?.nextElementSibling).toBe(screen.getByTestId('comparison'))
})

test('on a computer the end panel stays out of the page', async () => {
  renderOverFigures(false)
  const panel = await screen.findByRole('dialog', { name: DEMO_ENDED.title })
  expect(panel.closest('.card')).toBeNull()
})

test('5 seconds after the end, the steps of each claim restart the replay at the first of them', async () => {
  vi.useFakeTimers()
  try {
    const goToStep = vi.fn<(step: number) => void>()
    render(<DemoBanner replay={ENDED} goToStep={goToStep} />)
    await act(async () => {})
    const [first, second] = DEMO_ENDED.demos.loan.lessons
    const label = `(${DEMO_STEPS_NAMED(second.steps)})`
    expect(screen.queryByRole('button', { name: label })).toBeNull()

    act(() => void vi.advanceTimersByTime(LESSON_LINKS_AFTER_MS - 1))
    expect(screen.queryByRole('button', { name: label })).toBeNull()
    act(() => void vi.advanceTimersByTime(1))

    act(() => screen.getByRole('button', { name: label }).click())
    expect(goToStep).toHaveBeenCalledWith(second.steps[0])
    act(() => screen.getByRole('button', { name: `(${DEMO_STEPS_NAMED(first.steps)})` }).click())
    expect(goToStep).toHaveBeenLastCalledWith(first.steps[0])
  } finally {
    vi.useRealTimers()
  }
})
