import { act, cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { createDemoClock } from './clock.ts'
import { DemoControls, playbackTime } from './DemoControls.tsx'

afterEach(() => {
  vi.useRealTimers()
  // React unmounts what it placed in the page before the page's own nodes go.
  cleanup()
  document.body.innerHTML = ''
})

const TOTAL_MS = 125_000
const PLAYING = new Promise<void>(() => {})
const noSeek = () => {}

/** The app's header, which the bar sits under. */
function renderHeader() {
  const shell = document.createElement('div')
  shell.className = 'shell'
  shell.innerHTML = '<header class="shell-header"></header><main></main>'
  document.body.append(shell)
  return shell
}

test('the time reads as a video player shows it', () => {
  expect(playbackTime(0, TOTAL_MS)).toBe('0:00 / 2:05')
  expect(playbackTime(42_600, TOTAL_MS)).toBe('0:42 / 2:05')
  expect(playbackTime(130_000, TOTAL_MS)).toBe('2:05 / 2:05')
})

test('the bar sits right under the app header', async () => {
  const shell = renderHeader()
  render(
    <DemoControls clock={createDemoClock()} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} />,
  )

  const pause = await screen.findByRole('button', { name: 'השהיה' })
  expect(shell.children[1]).toContainElement(pause)
  // The tooltip names the other ways to pause: a tap on the conversation and the space bar.
  expect(pause).toHaveAttribute('title', 'אפשר גם בלחיצה על אזור ריק בשיחה, או במקש הרווח')
  expect(shell.children[2].tagName).toBe('MAIN')
})

test('pause holds the clock and turns into resume, which runs it again', async () => {
  const user = userEvent.setup()
  renderHeader()
  const clock = createDemoClock()
  render(<DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} />)

  await user.click(await screen.findByRole('button', { name: 'השהיה' }))
  expect(clock.paused()).toBe(true)
  await user.click(screen.getByRole('button', { name: 'המשך' }))
  expect(clock.paused()).toBe(false)
  expect(screen.getByRole('button', { name: 'השהיה' })).toBeInTheDocument()
})

test('the speed buttons set the rate and show which one is on', async () => {
  const user = userEvent.setup()
  renderHeader()
  const clock = createDemoClock()
  render(<DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} />)

  const double = await screen.findByRole('button', { name: '2×' })
  expect(screen.getByRole('button', { name: '1×' })).toHaveAttribute('aria-pressed', 'true')
  // A right-to-left page would otherwise draw the sign before the digit.
  expect(double).toHaveAttribute('dir', 'ltr')
  expect(double).toHaveAttribute('title', 'מהירות כפולה')
  expect(screen.getByRole('button', { name: '1×' })).toHaveAttribute('title', 'מהירות רגילה')
  await user.click(double)
  expect(clock.rate()).toBe(2)
  expect(double).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByRole('button', { name: '1×' })).toHaveAttribute('aria-pressed', 'false')
})

test('the time follows the clock, and the end disables pause and shows the total', async () => {
  vi.useFakeTimers()
  renderHeader()
  const clock = createDemoClock()
  let end = () => {}
  const replay = new Promise<void>((resolve) => {
    end = resolve
  })
  render(<DemoControls clock={clock} totalMs={TOTAL_MS} replay={replay} seek={noSeek} />)
  await act(async () => {
    void clock.wait(TOTAL_MS)
    await vi.advanceTimersByTimeAsync(42_000)
  })
  expect(screen.getByText('0:42 / 2:05')).toBeInTheDocument()

  await act(async () => {
    end()
    await replay
  })
  expect(screen.getByRole('button', { name: 'השהיה' })).toBeDisabled()
  expect(screen.getByText('2:05 / 2:05')).toBeInTheDocument()
})

/** The app's header and a conversation with a bubble and a button on a card. */
function renderChat() {
  const shell = renderHeader()
  shell.querySelector('main')!.innerHTML =
    '<div class="chat-log"><p>בועה</p><button type="button">כרטיס</button></div>' +
    '<textarea aria-label="הודעה"></textarea>'
}

test('a tap on the conversation pauses and resumes, with a short sign of which', async () => {
  const user = userEvent.setup()
  renderChat()
  const clock = createDemoClock()
  render(<DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} />)

  await user.click(screen.getByText('בועה'))
  expect(clock.paused()).toBe(true)
  expect(document.querySelector('.demo-flash')).toHaveTextContent('⏸')
  await user.click(screen.getByText('בועה'))
  expect(clock.paused()).toBe(false)
  expect(document.querySelector('.demo-flash')).toHaveTextContent('▶')
})

test('a tap on a control, or outside the conversation, leaves the replay playing', async () => {
  const user = userEvent.setup()
  renderChat()
  const clock = createDemoClock()
  render(<DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} />)

  await user.click(screen.getByRole('button', { name: 'כרטיס' }))
  await user.click(screen.getByRole('textbox', { name: 'הודעה' }))
  expect(clock.paused()).toBe(false)
  expect(document.querySelector('.demo-flash')).toBeNull()
})

test('the space bar pauses and resumes, except while typing in a box', async () => {
  const user = userEvent.setup()
  renderChat()
  const clock = createDemoClock()
  render(<DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} />)

  await user.keyboard(' ')
  expect(clock.paused()).toBe(true)
  await user.keyboard(' ')
  expect(clock.paused()).toBe(false)
  await user.type(screen.getByRole('textbox', { name: 'הודעה' }), ' ')
  expect(clock.paused()).toBe(false)
})

test('once the replay ends, a tap on the conversation changes nothing', async () => {
  const user = userEvent.setup()
  renderChat()
  const clock = createDemoClock()
  render(<DemoControls clock={clock} totalMs={TOTAL_MS} replay={Promise.resolve()} seek={noSeek} />)
  await screen.findByText(/2:05 \/ 2:05/)

  await user.click(screen.getByText('בועה'))
  expect(clock.paused()).toBe(false)
})

test('the jumps start the replay ten seconds back or ahead, and the restart at its beginning', async () => {
  const user = userEvent.setup()
  renderHeader()
  const seek = vi.fn()
  render(
    <DemoControls
      clock={createDemoClock(42_000)}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={seek}
    />,
  )

  await user.click(await screen.findByRole('button', { name: '10 שניות אחורה' }))
  expect(seek).toHaveBeenLastCalledWith(expect.closeTo(32_000, -3))
  await user.click(screen.getByRole('button', { name: 'מההתחלה' }))
  expect(seek).toHaveBeenLastCalledWith(0)
  await user.click(screen.getByRole('button', { name: '10 שניות קדימה' }))
  expect(seek).toHaveBeenLastCalledWith(expect.closeTo(52_000, -3))
})

test('once the replay ends, the restart and the jump back are left', async () => {
  const user = userEvent.setup()
  renderHeader()
  const seek = vi.fn()
  render(
    <DemoControls
      clock={createDemoClock()}
      totalMs={TOTAL_MS}
      replay={Promise.resolve()}
      seek={seek}
    />,
  )

  await user.click(await screen.findByRole('button', { name: 'מההתחלה' }))
  expect(seek).toHaveBeenLastCalledWith(0)
  expect(screen.getByRole('button', { name: '10 שניות קדימה' })).toBeDisabled()
  await user.click(screen.getByRole('button', { name: '10 שניות אחורה' }))
  expect(seek).toHaveBeenLastCalledWith(TOTAL_MS - 10_000)
})

test('a first visit waits under a start panel: its speeds set the bar, and its button starts', async () => {
  const user = userEvent.setup()
  renderHeader()
  const clock = createDemoClock()
  clock.pause()
  render(<DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} start />)

  const panel = await screen.findByRole('dialog', { name: 'לפני שמתחילים' })
  expect(panel).toHaveTextContent('ההדגמה נמשכת 2:05 דקות')
  expect(panel).toHaveTextContent('במקש הרווח במחשב')
  expect(panel).toHaveTextContent('הכפתורים −10 ו-+10 בסרגל')
  expect(document.querySelector('.demo-shade')).not.toBeNull()

  await user.click(screen.getByRole('button', { name: 'מהירות כפולה' }))
  expect(clock.rate()).toBe(2)
  expect(clock.paused()).toBe(true)
  expect(screen.getByRole('button', { name: '2×' })).toHaveAttribute('aria-pressed', 'true')
  // The bar's speed control rings, so the visitor sees where the speed lives.
  expect(document.querySelector('.demo-speed')).toHaveClass('demo-speed-ring')
  expect(panel).toHaveTextContent('ההדגמה נמשכת 1:02 דקות')

  await user.click(screen.getByRole('button', { name: 'התחלת ההדגמה' }))
  expect(clock.paused()).toBe(false)
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(document.querySelector('.demo-shade')).toBeNull()
})

test('a resume from the bar also closes the start panel', async () => {
  const user = userEvent.setup()
  renderHeader()
  const clock = createDemoClock()
  clock.pause()
  render(<DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} start />)

  await screen.findByRole('dialog', { name: 'לפני שמתחילים' })
  await user.click(screen.getByRole('button', { name: 'המשך' }))
  expect(screen.queryByRole('dialog')).toBeNull()
})

test('a load that is no first visit opens no start panel', async () => {
  renderHeader()
  render(
    <DemoControls clock={createDemoClock()} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} />,
  )

  await screen.findByRole('button', { name: 'השהיה' })
  expect(screen.queryByRole('dialog')).toBeNull()
})
