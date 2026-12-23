import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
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
/** What a bar that watches needs beyond its clock: no gestures, seven sends, no choice made. */
const WATCHING = {
  mode: 'watch' as const,
  progress: () => ({ done: 0, total: 0 }),
  sends: 7,
  choose: () => {},
  step: () => ({ current: 1, total: 7 }),
  goToStep: () => {},
}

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
    <DemoControls
      clock={createDemoClock()}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      {...WATCHING}
    />,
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
  render(
    <DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} {...WATCHING} />,
  )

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
  render(
    <DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} {...WATCHING} />,
  )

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
  render(
    <DemoControls clock={clock} totalMs={TOTAL_MS} replay={replay} seek={noSeek} {...WATCHING} />,
  )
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
  render(
    <DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} {...WATCHING} />,
  )

  await user.click(screen.getByText('בועה'))
  expect(clock.paused()).toBe(true)
  expect(document.querySelector('.demo-flash')).toHaveTextContent('⏸')
  await user.click(screen.getByText('בועה'))
  expect(clock.paused()).toBe(false)
  expect(document.querySelector('.demo-flash')).toHaveTextContent('▶')
})

test('driving, the bar has no pause, and neither a tap nor the space bar pauses', async () => {
  const user = userEvent.setup()
  renderChat()
  const clock = createDemoClock()
  render(
    <DemoControls
      clock={clock}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      {...WATCHING}
      mode="drive"
    />,
  )

  expect(screen.queryByRole('button', { name: 'השהיה' })).toBeNull()
  await user.click(screen.getByText('בועה'))
  await user.keyboard(' ')
  expect(clock.paused()).toBe(false)
  expect(document.querySelector('.demo-flash')).toBeNull()
})

test('a tap on a control, or outside the conversation, leaves the replay playing', async () => {
  const user = userEvent.setup()
  renderChat()
  const clock = createDemoClock()
  render(
    <DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} {...WATCHING} />,
  )

  await user.click(screen.getByRole('button', { name: 'כרטיס' }))
  await user.click(screen.getByRole('textbox', { name: 'הודעה' }))
  expect(clock.paused()).toBe(false)
  expect(document.querySelector('.demo-flash')).toBeNull()
})

test('the space bar pauses and resumes, except while typing in a box', async () => {
  const user = userEvent.setup()
  renderChat()
  const clock = createDemoClock()
  render(
    <DemoControls clock={clock} totalMs={TOTAL_MS} replay={PLAYING} seek={noSeek} {...WATCHING} />,
  )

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
  render(
    <DemoControls
      clock={clock}
      totalMs={TOTAL_MS}
      replay={Promise.resolve()}
      seek={noSeek}
      {...WATCHING}
    />,
  )
  await screen.findByText(/2:05 \/ 2:05/)

  await user.click(screen.getByText('בועה'))
  expect(clock.paused()).toBe(false)
})

test('the jumps start the replay ten seconds back or ahead, the restart at its beginning, the end button at its end', async () => {
  const user = userEvent.setup()
  renderHeader()
  const seek = vi.fn()
  render(
    <DemoControls
      clock={createDemoClock(42_000)}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={seek}
      {...WATCHING}
    />,
  )

  await user.click(await screen.findByRole('button', { name: '10 שניות אחורה' }))
  expect(seek).toHaveBeenLastCalledWith(expect.closeTo(32_000, -3))
  await user.click(screen.getByRole('button', { name: 'מההתחלה' }))
  expect(seek).toHaveBeenLastCalledWith(0)
  await user.click(screen.getByRole('button', { name: '10 שניות קדימה' }))
  expect(seek).toHaveBeenLastCalledWith(expect.closeTo(52_000, -3))
  await user.click(screen.getByRole('button', { name: 'לסיום' }))
  expect(seek).toHaveBeenLastCalledWith(TOTAL_MS)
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
      {...WATCHING}
    />,
  )

  await user.click(await screen.findByRole('button', { name: 'מההתחלה' }))
  expect(seek).toHaveBeenLastCalledWith(0)
  expect(screen.getByRole('button', { name: '10 שניות קדימה' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'לסיום' })).toBeDisabled()
  await user.click(screen.getByRole('button', { name: '10 שניות אחורה' }))
  expect(seek).toHaveBeenLastCalledWith(TOTAL_MS - 10_000)
})

test('a first visit waits under a start panel: its speeds set the bar, and its button starts', async () => {
  const user = userEvent.setup()
  renderHeader()
  const clock = createDemoClock()
  clock.pause()
  render(
    <DemoControls
      clock={clock}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      {...WATCHING}
      start
    />,
  )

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
  render(
    <DemoControls
      clock={clock}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      {...WATCHING}
      start
    />,
  )

  await screen.findByRole('dialog', { name: 'לפני שמתחילים' })
  await user.click(screen.getByRole('button', { name: 'המשך' }))
  expect(screen.queryByRole('dialog')).toBeNull()
})

test('a load that is no first visit opens no start panel', async () => {
  renderHeader()
  render(
    <DemoControls
      clock={createDemoClock()}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      {...WATCHING}
    />,
  )

  await screen.findByRole('button', { name: 'השהיה' })
  expect(screen.queryByRole('dialog')).toBeNull()
})

test('the start panel chooses the demo and the mode: a loan, driven, unless the visitor picks', async () => {
  const user = userEvent.setup()
  renderHeader()
  const clock = createDemoClock()
  clock.pause()
  const choose = vi.fn()
  render(
    <DemoControls
      clock={clock}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      start
      {...WATCHING}
      mode="drive"
      choose={choose}
    />,
  )

  const what = await screen.findByRole('group', { name: 'מה להדגים?' })
  expect(within(what).getByRole('button', { name: 'הלוואה' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await user.click(within(what).getByRole('button', { name: 'משכנתא' }))
  expect(choose).toHaveBeenCalledWith({ demo: 'mortgage', mode: 'drive' })
  await user.click(within(what).getByRole('button', { name: 'הלוואה' }))
  expect(choose).toHaveBeenCalledTimes(1)
  const how = screen.getByRole('group', { name: 'איך?' })
  expect(within(how).getByRole('button', { name: 'לנסות בעצמי' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await user.click(within(how).getByRole('button', { name: 'רק לצפות' }))
  expect(choose).toHaveBeenLastCalledWith({ demo: 'loan', mode: 'watch' })
})

test('the start panel offers a way to the assistant itself, below the start button', async () => {
  renderHeader()
  const clock = createDemoClock()
  clock.pause()
  render(
    <DemoControls
      clock={clock}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      start
      {...WATCHING}
    />,
  )

  const panel = await screen.findByRole('dialog', { name: 'לפני שמתחילים' })
  const skip = within(panel).getByRole('link', { name: 'דילוג ומעבר לעוזר האישי' })
  expect(skip).toHaveAttribute('href', '/')
  const start = within(panel).getByRole('button', { name: 'התחלת ההדגמה' })
  expect(start.compareDocumentPosition(skip) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

test('the start panel suggests a computer first, in a line its style shows on a touch screen only', async () => {
  renderHeader()
  const clock = createDemoClock()
  clock.pause()
  render(
    <DemoControls
      clock={clock}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      start
      {...WATCHING}
    />,
  )

  const panel = await screen.findByRole('dialog', { name: 'לפני שמתחילים' })
  const line = within(panel).getByText(
    'ההדגמה עובדת היטב גם בנייד, אבל מומלץ לחוות אותה לראשונה במחשב.',
  )
  expect(line).toHaveClass('demo-start-device')
  const start = within(panel).getByRole('button', { name: 'התחלת ההדגמה' })
  expect(line.compareDocumentPosition(start) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

/** The start panel of that demo in that mode, on fake timers: as a first visit meets it, or as
 * a choice the visitor made there loads it again. */
function renderStartPanel(demo: 'loan' | 'mortgage', mode: 'drive' | 'watch', tour = true) {
  vi.useFakeTimers()
  renderHeader()
  const clock = createDemoClock()
  clock.pause()
  const choose = vi.fn()
  render(
    <DemoControls
      clock={clock}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      start
      {...WATCHING}
      demo={demo}
      mode={mode}
      choose={choose}
      tour={tour}
    />,
  )
  return choose
}

const passes = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
const tapSign = () => document.querySelector('.demo-tap:not(.demo-tap-waiting)')
/** The names of the start panel's choices that show as selected. */
const selected = () =>
  [...document.querySelectorAll('.demo-start .opening-choice[aria-pressed="true"]')].map(
    (button) => button.textContent,
  )

test('a start panel left alone shows a tap on each choice, a second apart, and ends as it opened', async () => {
  const choose = renderStartPanel('loan', 'drive')
  await passes(999)
  expect([selected(), tapSign()]).toEqual([['הלוואה', 'לנסות בעצמי'], null])
  for (const shown of [
    ['משכנתא', 'לנסות בעצמי'],
    ['הלוואה', 'לנסות בעצמי'],
    ['הלוואה', 'רק לצפות'],
    ['הלוואה', 'לנסות בעצמי'],
  ]) {
    await passes(tapSign() === null ? 1 : 1_000)
    expect(selected()).toEqual(shown)
    expect(tapSign()).not.toBeNull()
  }
  // The taps only show the choices: none of them loads another demo.
  expect(choose).not.toHaveBeenCalled()
})

test('the taps end on the demo and the mode the address opened', async () => {
  renderStartPanel('mortgage', 'watch')
  const seen = []
  await passes(1_000)
  for (let tap = 0; tap < 4; tap += 1) {
    seen.push(selected().slice(0, 2))
    await passes(1_000)
  }
  expect(seen).toEqual([
    ['הלוואה', 'רק לצפות'],
    ['משכנתא', 'רק לצפות'],
    ['משכנתא', 'לנסות בעצמי'],
    ['משכנתא', 'רק לצפות'],
  ])
})

test('a visitor who touches the start panel sees no further taps on its choices', async () => {
  renderStartPanel('loan', 'drive')
  await passes(1_500)
  expect(selected()).toEqual(['משכנתא', 'לנסות בעצמי'])
  await act(async () => {
    fireEvent.pointerDown(screen.getByRole('dialog', { name: 'לפני שמתחילים' }))
  })
  expect(selected()).toEqual(['הלוואה', 'לנסות בעצמי'])
  await passes(1_500)
  expect([selected(), tapSign()]).toEqual([['הלוואה', 'לנסות בעצמי'], null])
})

const waitingSign = () => document.querySelector('.demo-tap-waiting')

test('after the taps on its choices, the start button holds the waiting sign for 5 seconds', async () => {
  renderStartPanel('loan', 'watch')
  for (const [ms, shown] of [
    [4_999, false],
    [1, true],
    [4_999, true],
    [1, false],
  ] as const) {
    await passes(ms)
    expect(waitingSign() !== null).toBe(shown)
    // The start button takes the waiting sign alone, with no tap before it.
    if (shown) expect(tapSign()).toBeNull()
  }
})

test('a start panel the visitor chose in shows no taps, and signs its start button after 2 seconds', async () => {
  renderStartPanel('mortgage', 'drive', false)
  for (const [ms, shown] of [
    [1_999, false],
    [1, true],
    [4_999, true],
    [1, false],
  ] as const) {
    await passes(ms)
    expect([selected(), tapSign(), waitingSign() !== null]).toEqual([
      ['משכנתא', 'לנסות בעצמי'],
      null,
      shown,
    ])
  }
})

test('driving, the start panel counts the steps and says the demo waits at each', async () => {
  renderHeader()
  const clock = createDemoClock()
  clock.pause()
  render(
    <DemoControls
      clock={clock}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      start
      {...WATCHING}
      mode="drive"
    />,
  )

  const panel = await screen.findByRole('dialog', { name: 'לפני שמתחילים' })
  expect(panel).toHaveTextContent('7 צעדים')
  expect(panel).toHaveTextContent('ההדגמה עוצרת בכל צעד ומסמנת איפה ללחוץ.')
  expect(panel).not.toHaveTextContent('ההדגמה נמשכת')
  expect(panel).not.toHaveTextContent('במקש הרווח במחשב')
  expect(panel).not.toHaveTextContent('הכפתורים −10 ו-+10 בסרגל')
  expect(panel).not.toHaveTextContent('באיזו מהירות לצפות?')
  expect(within(panel).queryByRole('button', { name: 'מהירות כפולה' })).toBeNull()
  expect(screen.queryByRole('group', { name: 'מהירות' })).toBeNull()
})

test('watching, the progress bar fills with the time played, a colour per quarter', async () => {
  vi.useFakeTimers()
  renderHeader()
  const clock = createDemoClock()
  render(
    <DemoControls clock={clock} totalMs={100_000} replay={PLAYING} seek={noSeek} {...WATCHING} />,
  )
  const progress = screen.getByRole('progressbar', { name: 'התקדמות ההדגמה' })
  const fill = () => progress.firstElementChild as Element
  expect(progress).toHaveAttribute('aria-valuenow', '0')
  expect(fill()).toHaveClass('demo-progress-q1')
  void clock.wait(100_000)
  for (const [ms, now, quarter] of [
    [24_000, '24', 'q1'],
    [1_000, '25', 'q2'],
    [25_000, '50', 'q3'],
    [25_000, '75', 'q4'],
  ] as const) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms)
    })
    expect(progress).toHaveAttribute('aria-valuenow', now)
    expect(fill()).toHaveClass(`demo-progress-${quarter}`)
  }
  expect(screen.getByText('1:15 / 1:40')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: '10 שניות קדימה' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'צעד הבא' })).toBeNull()
})

test('driving, the progress bar fills with the gestures made, and the jumps and time are hidden', async () => {
  vi.useFakeTimers()
  renderHeader()
  const made = { done: 1, total: 4 }
  render(
    <DemoControls
      clock={createDemoClock()}
      totalMs={TOTAL_MS}
      replay={PLAYING}
      seek={noSeek}
      {...WATCHING}
      mode="drive"
      progress={() => made}
    />,
  )
  const progress = screen.getByRole('progressbar', { name: 'התקדמות ההדגמה' })
  await act(async () => {
    await vi.advanceTimersByTimeAsync(300)
  })
  expect(progress).toHaveAttribute('aria-valuenow', '25')
  made.done = 3
  await act(async () => {
    await vi.advanceTimersByTimeAsync(300)
  })
  expect(progress).toHaveAttribute('aria-valuenow', '75')
  expect(progress.firstElementChild).toHaveClass('demo-progress-q4')
  expect(screen.queryByRole('button', { name: '10 שניות קדימה' })).toBeNull()
  expect(screen.queryByRole('button', { name: '10 שניות אחורה' })).toBeNull()
  expect(screen.queryByText(/ \/ /)).toBeNull()
  expect(screen.getByRole('button', { name: 'מההתחלה' })).toBeInTheDocument()
})

/** A driven bar at a step, with the jumps it asks for. */
function renderDriven(current: number, replay: Promise<void> = PLAYING) {
  renderHeader()
  const goToStep = vi.fn()
  render(
    <DemoControls
      clock={createDemoClock()}
      totalMs={TOTAL_MS}
      replay={replay}
      seek={noSeek}
      {...WATCHING}
      mode="drive"
      step={() => ({ current, total: 7 })}
      goToStep={goToStep}
    />,
  )
  return goToStep
}

test('driving, the bar names the step and moves a sent message back or ahead', async () => {
  const user = userEvent.setup()
  const goToStep = renderDriven(3)
  expect(screen.getByText('צעד 3 מתוך 7')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'צעד קודם' }))
  expect(goToStep).toHaveBeenLastCalledWith(2)
  await user.click(screen.getByRole('button', { name: 'צעד הבא' }))
  expect(goToStep).toHaveBeenLastCalledWith(4)
})

test('driving, the first step has no step back, and a step ahead from the last goes to the end', async () => {
  const user = userEvent.setup()
  renderDriven(1)
  expect(screen.getByRole('button', { name: 'צעד קודם' })).toBeDisabled()
  cleanup()
  const goToStep = renderDriven(7)
  expect(screen.getByRole('button', { name: 'צעד קודם' })).toBeEnabled()
  await user.click(screen.getByRole('button', { name: 'צעד הבא' }))
  expect(goToStep).toHaveBeenLastCalledWith(8)
})

test('driving, the end button goes to the end from any step', async () => {
  const user = userEvent.setup()
  const goToStep = renderDriven(2)
  await user.click(screen.getByRole('button', { name: 'לסיום' }))
  expect(goToStep).toHaveBeenLastCalledWith(8)
})

test('driving, once the replay ends, there is no step ahead and no end button', async () => {
  renderDriven(7, Promise.resolve())
  await act(async () => {})
  expect(screen.getByRole('button', { name: 'צעד הבא' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'לסיום' })).toBeDisabled()
})

test('driving, once the replay ends, a step back returns to the start of the last step', async () => {
  const user = userEvent.setup()
  const goToStep = renderDriven(7, Promise.resolve())
  // The replay's end reaches the bar a microtask after it renders.
  await act(async () => {})
  await user.click(screen.getByRole('button', { name: 'צעד קודם' }))
  expect(goToStep).toHaveBeenLastCalledWith(7)
})
