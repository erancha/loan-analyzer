import { act, cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import {
  DEMO_BANNER,
  DEMO_ENDED,
  DEMO_ENTER,
  DEMO_NOTICE_CLOSE,
  DEMO_UNAVAILABLE,
} from '../copy.ts'
import { NEW_CHECK } from '../shell/copy.ts'
import { DEMO_UNAVAILABLE_EVENT } from './backend.ts'
import { FOLD_ID } from '../check/RecommendationCard.tsx'
import { DemoBanner } from './DemoBanner.tsx'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const ENDED = Promise.resolve()
/** A replay still playing, so the panel its end brings stays away. */
const PLAYING = new Promise<void>(() => {})

function refuseAnAction() {
  act(() => {
    window.dispatchEvent(new Event(DEMO_UNAVAILABLE_EVENT))
  })
}

test('the banner alone shows until an action is unavailable', () => {
  render(<DemoBanner replay={PLAYING} />)
  expect(screen.getByText(DEMO_BANNER)).toBeInTheDocument()
  expect(screen.queryByRole('status')).toBeNull()
})

test('an unavailable action shows the notice, with a link into the analyzer in the same tab', () => {
  render(<DemoBanner replay={PLAYING} />)
  refuseAnAction()
  expect(screen.getByRole('status')).toHaveTextContent(DEMO_UNAVAILABLE)
  const link = screen.getByRole('link', { name: DEMO_ENTER })
  expect(link).toHaveAttribute('href', '/')
  expect(link).not.toHaveAttribute('target')
})

test('the notice closes, and the next unavailable action shows it again', async () => {
  const user = userEvent.setup()
  render(<DemoBanner replay={PLAYING} />)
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
  render(<DemoBanner replay={PLAYING} />)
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
      <DemoBanner replay={replay} />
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

test('once the replay ends, a panel says so, with one button into the analyzer', async () => {
  render(<DemoBanner replay={ENDED} />)

  const panel = await screen.findByRole('dialog', { name: DEMO_ENDED.title })
  const enter = within(panel).getByRole('link', { name: DEMO_ENDED.enter })
  expect(enter).toHaveAttribute('href', '/')
  expect(enter).toHaveClass('primary')
  expect(panel).toHaveTextContent(`${DEMO_ENDED.title}${DEMO_ENDED.enter}`)
})

test('the end panel stays away while the replay plays, and closes to show the last screen', async () => {
  const user = userEvent.setup()
  const { rerender } = render(<DemoBanner replay={PLAYING} />)
  expect(screen.queryByRole('dialog')).toBeNull()

  rerender(<DemoBanner replay={ENDED} />)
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
      <DemoBanner replay={ENDED} />
    </>,
  )
}

test('on a phone the end panel sits in the page, before the table of figures', async () => {
  renderOverFigures(true)
  const panel = await screen.findByRole('dialog', { name: DEMO_ENDED.title })
  expect(panel.parentElement?.nextElementSibling).toBe(document.getElementById(FOLD_ID))
})

test('on a computer the end panel stays out of the page', async () => {
  renderOverFigures(false)
  const panel = await screen.findByRole('dialog', { name: DEMO_ENDED.title })
  expect(panel.closest('.card')).toBeNull()
})
